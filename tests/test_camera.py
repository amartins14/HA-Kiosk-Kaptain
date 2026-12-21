"""Camera access: off, on demand (panel views only) and always streaming (camera entity)."""

import asyncio
import base64

from custom_components.kaptain.const import DOMAIN

from .helpers import INSTALL_ID, JPEG, JPEG_B64, FakeTablet, adopted_tablet


async def _configure(hass, admin, tablet, camera: dict, msg_id: int) -> None:
    await admin.send_json({"id": msg_id, "type": "kaptain/tablet/configure", "installation_ids": [INSTALL_ID],
                           "patch": {"camera": camera}})
    assert (await admin.receive_json())["success"]
    await tablet.until("config")
    await tablet.until("stream")
    await hass.async_block_till_done()


async def _answer(tablet: FakeTablet, image: str | None = None) -> dict:
    event = await tablet.until("action")
    reply = {"type": "kaptain/action_result", "action_id": event["action_id"], "result": "ok", "action": event["action"]}
    if image:
        reply["image"] = image
    assert (await tablet.call(reply))["success"]
    return event


async def test_camera_entity_only_when_always_streaming(hass, setup_entry, hass_ws_client):
    tablet, admin = await adopted_tablet(hass, hass_ws_client)
    assert hass.states.get("camera.my_tablet") is None

    await _configure(hass, admin, tablet, {"enabled": True}, 2)  # On demand.
    assert hass.states.get("camera.my_tablet") is None, "no camera entity on demand"

    await _configure(hass, admin, tablet, {"security": True}, 3)  # Always streaming.
    assert hass.states.get("camera.my_tablet") is not None
    assert hass.data[DOMAIN].streaming(INSTALL_ID) is True

    await _configure(hass, admin, tablet, {"security": False}, 4)  # Back to on demand.
    assert hass.states.get("camera.my_tablet") is None
    from homeassistant.helpers import entity_registry as er
    assert er.async_get(hass).async_get_entity_id("camera", DOMAIN, f"{INSTALL_ID}_camera") is None


async def test_security_switch_creates_the_camera(hass, setup_entry, hass_ws_client):
    tablet, _ = await adopted_tablet(hass, hass_ws_client)
    await hass.services.async_call("switch", "turn_on", {"entity_id": "switch.my_tablet_security_camera"}, blocking=True)
    config = await tablet.until("config")
    assert config["config"]["camera"] == {"enabled": True, "security": True, "rotation": 0, "orientation": "screen", "resolution": None, "quality": 65, "max_fps": 15}
    await hass.async_block_till_done()
    assert hass.states.get("camera.my_tablet") is not None


async def test_on_demand_snapshot_and_preview_views(hass, setup_entry, hass_ws_client, hass_client):
    tablet, admin = await adopted_tablet(hass, hass_ws_client)
    client = await hass_client()
    # Camera off: the views refuse.
    assert (await client.get(f"/api/kaptain/camera/{INSTALL_ID}/snapshot")).status == 404

    await _configure(hass, admin, tablet, {"enabled": True}, 2)
    # Frames are refused unless a stream is wanted.
    assert (await tablet.call({"type": "kaptain/frame", "image": JPEG_B64}))["error"]["code"] == "not_streaming"

    # Snapshot action, then the latest frame from the admin view.
    await admin.send_json({"id": 3, "type": "kaptain/tablet/action", "installation_ids": [INSTALL_ID], "action": "camera_snapshot"})
    await _answer(tablet, JPEG_B64)
    assert (await admin.receive_json())["result"]["results"][INSTALL_ID] == {"result": "ok"}
    resp = await client.get(f"/api/kaptain/camera/{INSTALL_ID}/snapshot")
    assert resp.status == 200
    assert await resp.read() == JPEG

    # Live preview: opening the stream asks the tablet to stream, and every frame
    # it sends reaches the viewer as it arrives.
    stream = hass.async_create_task(client.get(f"/api/kaptain/camera/{INSTALL_ID}/stream"))
    assert (await tablet.until("stream"))["preview_seconds"] == 10
    resp = await stream
    assert resp.status == 200
    assert "multipart/x-mixed-replace" in resp.headers["Content-Type"]
    body = b""
    for i in range(5):
        frame = JPEG[:-2] + bytes([i]) + b"\xff\xd9"
        assert (await tablet.call({"type": "kaptain/frame", "image": base64.b64encode(frame).decode()}))["success"]
        async with asyncio.timeout(2):
            while frame not in body:
                body += await resp.content.read(4096)
    resp.close()


async def test_camera_views_are_admin_only(hass, setup_entry, hass_ws_client, hass_client, hass_read_only_access_token):
    tablet, admin = await adopted_tablet(hass, hass_ws_client)
    await _configure(hass, admin, tablet, {"enabled": True}, 2)
    user = await hass_client(hass_read_only_access_token)
    assert (await user.get(f"/api/kaptain/camera/{INSTALL_ID}/stream")).status == 403
    assert (await user.get(f"/api/kaptain/camera/{INSTALL_ID}/snapshot")).status == 403


async def test_security_camera_entity_streams_frames(hass, setup_entry, hass_ws_client, hass_client):
    tablet, admin = await adopted_tablet(hass, hass_ws_client)
    await _configure(hass, admin, tablet, {"enabled": True, "security": True}, 2)
    client = await hass_client()
    stream = hass.async_create_task(client.get("/api/camera_proxy_stream/camera.my_tablet"))
    await asyncio.sleep(0.1)
    frame = JPEG[:-2] + b"\x07\xff\xd9"
    assert (await tablet.call({"type": "kaptain/frame", "image": base64.b64encode(frame).decode()}))["success"]
    resp = await stream
    assert resp.status == 200
    body = b""
    async with asyncio.timeout(2):
        while frame not in body:
            body += await resp.content.read(4096)
    resp.close()


async def test_fleet_view_streams_any_tablet_for_the_lease_only(hass, setup_entry, hass_ws_client, hass_client):
    tablet, _ = await adopted_tablet(hass, hass_ws_client)  # Camera Off.
    client = await hass_client()
    registry = hass.data[DOMAIN]
    # Without the fleet flag the camera view refuses a tablet whose camera is Off.
    assert (await client.get(f"/api/kaptain/camera/{INSTALL_ID}/stream")).status == 404
    stream = hass.async_create_task(client.get(f"/api/kaptain/camera/{INSTALL_ID}/stream?fleet=1"))
    lease = await tablet.until("stream")
    assert lease["preview_seconds"] == 10 and lease["override"] is True
    resp = await stream
    assert resp.status == 200
    assert registry.streaming(INSTALL_ID) is True
    frame = JPEG[:-2] + b"\x09\xff\xd9"
    assert (await tablet.call({"type": "kaptain/frame", "image": base64.b64encode(frame).decode()}))["success"]
    resp.close()
    # The settings never change, and once the lease runs out the tablet is no longer streaming.
    assert registry.tablets[INSTALL_ID].settings["camera"]["enabled"] is False
    registry.rt(INSTALL_ID).preview_until = registry.rt(INSTALL_ID).override_until = 0
    assert registry.streaming(INSTALL_ID) is False

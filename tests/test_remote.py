"""Remote control: the panel's live view of a tablet's screen, and input sent to it."""

import asyncio
import base64

from custom_components.kaptain.const import DOMAIN

from .helpers import INSTALL_ID, JPEG, JPEG_B64, adopted_tablet


async def test_live_screen_streams_while_watched_and_stops_when_closed(hass, setup_entry, hass_ws_client, hass_client):
    tablet, _ = await adopted_tablet(hass, hass_ws_client)
    client = await hass_client()
    registry = hass.data[DOMAIN]

    # Frames are refused while nobody watches.
    assert (await tablet.call({"type": "kaptain/screen/frame", "image": JPEG_B64}))["error"]["code"] == "not_streaming"

    stream = hass.async_create_task(client.get(f"/api/kaptain/screen/{INSTALL_ID}/stream"))
    assert (await tablet.until("remote"))["seconds"] == 10
    resp = await stream
    assert resp.status == 200
    assert "multipart/x-mixed-replace" in resp.headers["Content-Type"]
    assert registry.remote_active(INSTALL_ID)
    assert registry.as_dict(registry.tablets[INSTALL_ID])["remote"] is True

    body = b""
    for i in range(3):
        frame = JPEG[:-2] + bytes([i]) + b"\xff\xd9"
        assert (await tablet.call({"type": "kaptain/screen/frame", "image": base64.b64encode(frame).decode()}))["success"]
        async with asyncio.timeout(2):
            while frame not in body:
                body += await resp.content.read(4096)

    # Closing the view ends the session at once: the tablet is told to stop.
    resp.close()
    async with asyncio.timeout(5):
        assert (await tablet.until("remote"))["seconds"] == 0
    assert not registry.remote_active(INSTALL_ID)


async def test_input_reaches_the_tablet_only_during_remote_control(hass, setup_entry, hass_ws_client):
    tablet, admin = await adopted_tablet(hass, hass_ws_client)
    registry = hass.data[DOMAIN]

    await admin.send_json({"id": 2, "type": "kaptain/tablet/input", "installation_id": INSTALL_ID,
                           "event": {"input": "down", "x": 0.5, "y": 0.5}})
    assert (await admin.receive_json())["error"]["code"] == "not_controlling"

    assert registry.async_request_remote(INSTALL_ID)
    await tablet.until("remote")

    events = [
        {"input": "down", "x": 0.25, "y": 0.75},
        {"input": "move", "x": 0.3, "y": 0.7},
        {"input": "up", "x": 0.3, "y": 0.7},
        {"input": "scroll", "x": 0.5, "y": 0.5, "dy": 3},
        {"input": "key", "key": "back"},
        {"input": "text", "text": "kitchen"},
    ]
    for i, event in enumerate(events, start=3):
        await admin.send_json({"id": i, "type": "kaptain/tablet/input", "installation_id": INSTALL_ID, "event": event})
        assert (await admin.receive_json())["success"]
        got = await tablet.until("input")
        expected = {"kind": "input", **event}
        if event["input"] == "scroll":
            expected["dx"] = 0.0
        assert got == expected

    # Points must be on the screen; keys from a fixed list.
    for i, event in enumerate([{"input": "down", "x": 1.5, "y": 0}, {"input": "key", "key": "power"}], start=20):
        await admin.send_json({"id": i, "type": "kaptain/tablet/input", "installation_id": INSTALL_ID, "event": event})
        assert (await admin.receive_json())["error"]["code"] == "invalid_format"


async def test_reconnecting_tablet_resumes_an_open_session(hass, setup_entry, hass_ws_client):
    tablet, _ = await adopted_tablet(hass, hass_ws_client)
    registry = hass.data[DOMAIN]
    assert registry.async_request_remote(INSTALL_ID)
    await tablet.until("remote")
    await tablet.client.close()
    await hass.async_block_till_done()

    from .helpers import FakeTablet
    again = FakeTablet(await hass_ws_client(hass))
    await again.register()
    assert (await again.until("remote"))["seconds"] > 0


async def test_remote_control_is_admin_only(hass, setup_entry, hass_ws_client, hass_client, hass_read_only_access_token):
    await adopted_tablet(hass, hass_ws_client)
    user = await hass_client(hass_read_only_access_token)
    assert (await user.get(f"/api/kaptain/screen/{INSTALL_ID}/stream")).status == 403
    ws = await hass_ws_client(hass, hass_read_only_access_token)
    await ws.send_json({"id": 1, "type": "kaptain/tablet/input", "installation_id": INSTALL_ID,
                        "event": {"input": "key", "key": "back"}})
    assert (await ws.receive_json())["error"]["code"] == "unauthorized"


async def test_offline_tablet_has_no_live_screen(hass, setup_entry, hass_ws_client, hass_client):
    tablet, _ = await adopted_tablet(hass, hass_ws_client)
    await tablet.client.close()
    await hass.async_block_till_done()
    client = await hass_client()
    assert (await client.get(f"/api/kaptain/screen/{INSTALL_ID}/stream")).status == 404
    assert not hass.data[DOMAIN].async_request_remote(INSTALL_ID)

"""Desired state, reports, actions, captures, camera frames and actions API."""

import asyncio

from homeassistant.const import EVENT_HOMEASSISTANT_STARTED
from homeassistant.core import CoreState
from homeassistant.exceptions import HomeAssistantError
import pytest

from custom_components.kaptain.const import DOMAIN

from .helpers import INSTALL_ID, JPEG, JPEG_B64, FakeTablet, adopted_tablet


async def test_configure_pushes_new_revision(hass, setup_entry, hass_ws_client):
    tablet, admin = await adopted_tablet(hass, hass_ws_client)
    await admin.send_json({"id": 2, "type": "kaptain/tablet/configure", "installation_ids": [INSTALL_ID],
                           "patch": {"dashboard": {"path": "/lovelace/my_tablet", "return_after": 120}}})
    assert (await admin.receive_json())["result"] == {"revisions": {INSTALL_ID: 1}}
    event = await tablet.until("config")
    assert event["revision"] == 1
    assert event["config"]["dashboard"] == {"path": "/lovelace/my_tablet", "return_after": 120}

    # Invalid patches change nothing.
    await admin.send_json({"id": 3, "type": "kaptain/tablet/configure", "installation_ids": [INSTALL_ID],
                           "patch": {"dashboard": {"path": "no-slash"}}})
    assert (await admin.receive_json())["error"]["code"] == "invalid_format"
    assert hass.data[DOMAIN].tablets[INSTALL_ID].revision == 1


async def test_reconnect_gets_latest_settings(hass, setup_entry, hass_ws_client):
    tablet, admin = await adopted_tablet(hass, hass_ws_client)
    await tablet.client.close()
    await admin.send_json({"id": 2, "type": "kaptain/tablet/configure", "installation_ids": [INSTALL_ID],
                           "patch": {"dashboard": {"path": "/offline-change"}}})
    await admin.receive_json()
    again = FakeTablet(await hass_ws_client(hass))
    assert (await again.register())["result"]["status"] == "adopted"
    event = await again.until("config")
    assert event["revision"] == 1
    assert event["config"]["dashboard"]["path"] == "/offline-change"


async def test_report_drives_entities_and_sync(hass, setup_entry, hass_ws_client):
    tablet, admin = await adopted_tablet(hass, hass_ws_client)
    result = await tablet.call({"type": "kaptain/report", "state": {
        "applied_revision": 0, "page": "/lovelace/my_tablet",
        "screen": {"on": True, "level": 40, "step": 1}, "battery": {"level": 76, "charging": True},
        "camera": {"state": "running", "streaming": True, "stream_size": "640x360",
                   "capabilities": {"sizes": ["1616x1212", "640x480", "not a size"], "max_fps": 30}},
        "unknown": "dropped",
    }})
    assert result["success"]
    await hass.async_block_till_done()
    assert hass.states.get("sensor.my_tablet_battery").state == "76"
    assert hass.states.get("binary_sensor.my_tablet_charging").state == "on"
    assert hass.states.get("sensor.my_tablet_current_page").state == "/lovelace/my_tablet"
    assert hass.states.get("switch.my_tablet_screen").state == "on"
    assert hass.states.get("number.my_tablet_brightness").state == "40"
    assert not hass.states.async_entity_ids("light"), "the screen is not a light"

    await admin.send_json({"id": 2, "type": "kaptain/tablets"})
    listed = (await admin.receive_json())["result"]["tablets"][0]
    assert listed["in_sync"] is True
    assert "unknown" not in listed["state"]
    assert listed["state"]["camera"]["stream_size"] == "640x360"
    assert listed["state"]["camera"]["capabilities"] == {"sizes": ["1616x1212", "640x480"], "max_fps": 30}
    assert "pin_hash" not in listed["settings"]["kiosk"]


async def test_screen_switch_and_brightness_send_actions(hass, setup_entry, hass_ws_client):
    tablet, _ = await adopted_tablet(hass, hass_ws_client)
    await tablet.call({"type": "kaptain/report", "state": {"screen": {"on": True, "level": 40}}})
    await hass.async_block_till_done()

    off = hass.async_create_task(hass.services.async_call("switch", "turn_off", {"entity_id": "switch.my_tablet_screen"}, blocking=True))
    assert (await _answer(tablet))["action"] == "screen_off"
    await off
    level = hass.async_create_task(hass.services.async_call(
        "number", "set_value", {"entity_id": "number.my_tablet_brightness", "value": 25}, blocking=True))
    event = await _answer(tablet)
    assert event["action"] == "wake"
    assert event["params"] == {"level": 25}
    await level


async def test_retired_light_entity_is_removed(hass, hass_ws_client):
    from homeassistant.helpers import entity_registry as er
    from pytest_homeassistant_custom_component.common import MockConfigEntry

    entry = MockConfigEntry(domain=DOMAIN, title="Kiosk Kaptain", data={})
    entry.add_to_hass(hass)
    registry = er.async_get(hass)
    registry.async_get_or_create("light", DOMAIN, f"{INSTALL_ID}_screen", config_entry=entry)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    assert registry.async_get_entity_id("light", DOMAIN, f"{INSTALL_ID}_screen") is None


async def test_cleanup_only_removes_retired_entities(hass, hass_ws_client):
    from homeassistant.helpers import entity_registry as er
    from pytest_homeassistant_custom_component.common import MockConfigEntry

    entry = MockConfigEntry(domain=DOMAIN, title="Kiosk Kaptain", data={})
    entry.add_to_hass(hass)
    registry = er.async_get(hass)
    light = registry.async_get_or_create("light", DOMAIN, f"{INSTALL_ID}_screen", config_entry=entry)
    kept = [
        registry.async_get_or_create(platform, DOMAIN, unique_id, config_entry=entry)
        for platform, unique_id in (("switch", f"{INSTALL_ID}_screen"), ("sensor", f"{INSTALL_ID}_not_listed"))
    ]
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    assert registry.async_get(light.entity_id) is None
    for entity in kept:
        assert registry.async_get(entity.entity_id).id == entity.id


async def test_other_user_cannot_report(hass, setup_entry, hass_ws_client, hass_read_only_access_token):
    await adopted_tablet(hass, hass_ws_client)
    intruder = FakeTablet(await hass_ws_client(hass, hass_read_only_access_token))
    result = await intruder.call({"type": "kaptain/report", "state": {"page": "/x"}})
    assert result["error"]["code"] == "unauthorized"


async def _answer(tablet: FakeTablet, result: str = "ok", **extra) -> dict:
    event = await tablet.until("action")
    reply = {"type": "kaptain/action_result", "action_id": event["action_id"], "result": result,
             "action": event["action"], **extra}
    assert (await tablet.call(reply))["success"]
    return event


async def test_bulk_action_with_acknowledgements(hass, setup_entry, hass_ws_client):
    tablet, admin = await adopted_tablet(hass, hass_ws_client)
    await admin.send_json({"id": 2, "type": "kaptain/tablet/action", "installation_ids": [INSTALL_ID],
                           "action": "navigate", "params": {"path": "/lovelace/alarm"}})
    event = await _answer(tablet)
    assert event["params"] == {"path": "/lovelace/alarm"}
    assert event["expires_in"] == 30
    assert (await admin.receive_json())["result"] == {"results": {INSTALL_ID: {"result": "ok"}}}


async def test_offline_actions_are_not_queued(hass, setup_entry, hass_ws_client):
    tablet, admin = await adopted_tablet(hass, hass_ws_client)
    await tablet.client.close()
    await hass.async_block_till_done()
    await admin.send_json({"id": 2, "type": "kaptain/tablet/action", "installation_ids": [INSTALL_ID], "action": "reload"})
    assert (await admin.receive_json())["result"]["results"][INSTALL_ID] == {"result": "offline"}
    again = FakeTablet(await hass_ws_client(hass))
    await again.register()
    await again.until("config")
    await again.until("stream")
    await again.until("wake_words")
    # Nothing else is waiting for the reconnected tablet.
    with pytest.raises(asyncio.TimeoutError):
        async with asyncio.timeout(0.3):
            await again.client.receive_json()


async def test_action_timeout(hass, setup_entry, hass_ws_client):
    await adopted_tablet(hass, hass_ws_client)
    result = await hass.data[DOMAIN].async_action(INSTALL_ID, "reload", timeout=0.05)
    assert result == {"result": "timeout"}


async def test_screen_capture_updates_image(hass, setup_entry, hass_ws_client, hass_client):
    tablet, _ = await adopted_tablet(hass, hass_ws_client)
    press = hass.async_create_task(
        hass.services.async_call("button", "press", {"entity_id": "button.my_tablet_capture_screen"}, blocking=True)
    )
    await _answer(tablet, image=JPEG_B64)
    await press
    client = await hass_client()
    resp = await client.get("/api/image_proxy/image.my_tablet_screen_capture")
    assert resp.status == 200
    assert await resp.read() == JPEG


async def test_failed_action_raises(hass, setup_entry, hass_ws_client):
    tablet, _ = await adopted_tablet(hass, hass_ws_client)
    press = hass.async_create_task(
        hass.services.async_call("button", "press", {"entity_id": "button.my_tablet_reload_dashboard"}, blocking=True)
    )
    await _answer(tablet, result="failed", error="page_error")
    with pytest.raises(HomeAssistantError, match="page_error"):
        await press


async def test_bad_image_refused(hass, setup_entry, hass_ws_client):
    tablet, admin = await adopted_tablet(hass, hass_ws_client)
    await admin.send_json({"id": 2, "type": "kaptain/tablet/action", "installation_ids": [INSTALL_ID],
                           "action": "capture_screen"})
    event = await tablet.until("action")
    reply = await tablet.call({"type": "kaptain/action_result", "action_id": event["action_id"], "result": "ok",
                               "action": "capture_screen", "image": "bm90IGEganBlZw=="})
    assert reply["error"]["code"] == "invalid_format"


async def test_services_target_areas_and_return_results(hass, setup_entry, hass_ws_client):
    from homeassistant.helpers import area_registry as ar

    my_tablet = ar.async_get(hass).async_create("My tablet")
    tablet, admin = await adopted_tablet(hass, hass_ws_client)
    await admin.send_json({"id": 2, "type": "kaptain/tablet/update", "installation_id": INSTALL_ID, "area_id": my_tablet.id})
    await admin.receive_json()
    call = hass.async_create_task(hass.services.async_call(
        DOMAIN, "navigate", {"area_id": my_tablet.id, "path": "/lovelace/alarm"}, blocking=True, return_response=True))
    event = await _answer(tablet)
    assert event["action"] == "navigate"
    assert await call == {"results": {"My tablet": "ok"}}


async def test_events_fire_on_bus_and_set_motion(hass, setup_entry, hass_ws_client):
    tablet, admin = await adopted_tablet(hass, hass_ws_client)
    await admin.send_json({"id": 2, "type": "kaptain/tablet/configure", "installation_ids": [INSTALL_ID],
                           "patch": {"motion": {"enabled": True}}})
    await admin.receive_json()
    fired = []
    hass.bus.async_listen(f"{DOMAIN}_event", lambda e: fired.append(e.data["event"]))
    assert (await tablet.call({"type": "kaptain/event", "event": "motion_started"}))["success"]
    await hass.async_block_till_done()
    assert hass.states.get("binary_sensor.my_tablet_motion").state == "on"
    assert fired == ["motion_started"]


async def test_entity_settings_round_trip(hass, setup_entry, hass_ws_client):
    tablet, _ = await adopted_tablet(hass, hass_ws_client)
    await hass.services.async_call("text", "set_value", {"entity_id": "text.my_tablet_dashboard", "value": "/lovelace/x"},
                                   blocking=True)
    assert (await tablet.until("config"))["config"]["dashboard"]["path"] == "/lovelace/x"
    await hass.services.async_call("select", "select_option",
                                   {"entity_id": "select.my_tablet_kiosk_mode", "option": "locked"}, blocking=True)
    assert (await tablet.until("config"))["config"]["kiosk"]["mode"] == "locked"
    await hass.services.async_call("switch", "turn_on", {"entity_id": "switch.my_tablet_motion_detection"}, blocking=True)
    assert (await tablet.until("config"))["config"]["motion"]["enabled"] is True
    with pytest.raises(Exception):
        await hass.services.async_call("text", "set_value", {"entity_id": "text.my_tablet_dashboard", "value": "bad"},
                                       blocking=True)


async def test_readopt_brings_entities_back(hass, setup_entry, hass_ws_client):
    tablet, admin = await adopted_tablet(hass, hass_ws_client)
    await admin.send_json({"id": 2, "type": "kaptain/tablet/reject", "installation_id": INSTALL_ID})
    await admin.receive_json()
    await hass.async_block_till_done()
    assert hass.states.get("sensor.my_tablet_battery") is None or hass.states.get("sensor.my_tablet_battery").state == "unavailable"
    await admin.send_json({"id": 3, "type": "kaptain/tablet/adopt", "installation_id": INSTALL_ID, "name": "My tablet"})
    await admin.receive_json()
    await hass.async_block_till_done()
    assert hass.states.get("binary_sensor.my_tablet_online") is not None


async def test_no_reload_action(hass, setup_entry):
    """HA's "Reload all YAML" calls every <domain>.reload; Kaptain must not offer one."""
    assert not hass.services.has_service(DOMAIN, "reload")
    assert hass.services.has_service(DOMAIN, "reload_page")


async def test_tablets_hear_when_home_assistant_starts(hass, setup_entry, hass_ws_client):
    """A tablet that connects while HA starts is told so, and told again once HA runs."""
    hass.set_state(CoreState.starting)
    tablet = FakeTablet(await hass_ws_client(hass))
    result = (await tablet.register())["result"]
    assert result["ha"]["state"] == "starting"
    boot = result["ha"]["boot"]

    hass.set_state(CoreState.running)
    hass.bus.async_fire(EVENT_HOMEASSISTANT_STARTED)
    assert await tablet.until("ha") == {"kind": "ha", "state": "running", "boot": boot}


async def test_adb_switch_and_wifi_sensor(hass, setup_entry, hass_ws_client):
    tablet, _ = await adopted_tablet(hass, hass_ws_client)
    await hass.async_block_till_done()
    assert hass.states.get("switch.my_tablet_adb_debugging").state == "unknown"
    assert hass.states.get("binary_sensor.my_tablet_adb_over_wi_fi").state == "unavailable"

    await hass.services.async_call("switch", "turn_on", {"entity_id": "switch.my_tablet_adb_debugging"}, blocking=True)
    assert (await tablet.until("config"))["config"]["kiosk"]["adb"] is True
    await hass.async_block_till_done()
    assert hass.states.get("switch.my_tablet_adb_debugging").state == "on"

    await tablet.call({"type": "kaptain/report", "state": {"adb": {
        "managed": True, "can_manage": True, "enabled": True, "wifi_port": 5555, "wifi_listening": True, "error": None}}})
    await hass.async_block_till_done()
    sensor = hass.states.get("binary_sensor.my_tablet_adb_over_wi_fi")
    assert sensor.state == "on"
    assert sensor.attributes["port"] == 5555

    await hass.services.async_call("switch", "turn_off", {"entity_id": "switch.my_tablet_adb_debugging"}, blocking=True)
    assert (await tablet.until("config"))["config"]["kiosk"]["adb"] is False

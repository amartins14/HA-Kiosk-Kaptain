"""Fleet panel backend: live subscription, rename, areas, user names, panel registration."""

from homeassistant.components import frontend
from homeassistant.helpers import area_registry as ar

from custom_components.kaptain.const import DOMAIN, PANEL_URL
from custom_components.kaptain.registry import async_find_device

INSTALL_ID = "1b4e28ba-2fa1-11d2-883f-0016d3cca427"


def _register(msg_id: int, installation_id: str = INSTALL_ID):
    return {
        "id": msg_id,
        "type": "kaptain/register",
        "protocol": 1,
        "installation_id": installation_id,
        "app_version": "0.1.0",
        "device": {"manufacturer": "samsung", "model": "SM-T580", "android_version": "8.1.0", "sdk": 27},
    }


async def _next_tablets(client):
    msg = await client.receive_json()
    assert msg["type"] == "event"
    return msg["event"]["tablets"]


async def test_panel_registered_and_removed(hass, setup_entry):
    assert PANEL_URL in hass.data[frontend.DATA_PANELS]
    panel = hass.data[frontend.DATA_PANELS][PANEL_URL]
    assert panel.require_admin is True
    assert await hass.config_entries.async_unload(setup_entry.entry_id)
    assert PANEL_URL not in hass.data[frontend.DATA_PANELS]


async def test_panel_script_is_served(hass, setup_entry, hass_client):
    client = await hass_client()
    resp = await client.get("/kaptain_static/panel.js")
    assert resp.status == 200
    assert "customElements.define('kaptain-panel'" in await resp.text()


async def test_subscribe_fleet_streams_changes(hass, setup_entry, hass_ws_client, hass_admin_user):
    admin = await hass_ws_client(hass)
    await admin.send_json({"id": 1, "type": "kaptain/subscribe_fleet"})
    assert (await admin.receive_json())["success"]
    assert await _next_tablets(admin) == []

    tablet = await hass_ws_client(hass)
    await tablet.send_json(_register(1))
    await tablet.receive_json()
    listed = await _next_tablets(admin)
    assert len(listed) == 1
    assert listed[0]["status"] == "pending"
    assert listed[0]["online"] is True
    assert listed[0]["user_name"] == hass_admin_user.name

    await admin.send_json({"id": 2, "type": "kaptain/tablet/adopt", "installation_id": INSTALL_ID, "name": "My tablet"})
    assert (await admin.receive_json())["success"]
    listed = await _next_tablets(admin)
    assert listed[0]["status"] == "adopted"
    assert listed[0]["device_id"]
    assert listed[0]["online_entity_id"] == "binary_sensor.my_tablet_online"

    # Disconnecting the tablet is pushed too.
    await tablet.close()
    await hass.async_block_till_done()
    listed = await _next_tablets(admin)
    assert listed[0]["online"] is False


async def test_adopt_with_area_and_update(hass, setup_entry, hass_ws_client):
    example = ar.async_get(hass).async_create("My other")
    my_tablet = ar.async_get(hass).async_create("My tablet")
    tablet = await hass_ws_client(hass)
    await tablet.send_json(_register(1))
    await tablet.receive_json()

    admin = await hass_ws_client(hass)
    await admin.send_json({"id": 1, "type": "kaptain/tablet/adopt", "installation_id": INSTALL_ID,
                           "name": "Wall", "area_id": example.id})
    result = (await admin.receive_json())["result"]
    assert result["area_id"] == example.id
    assert async_find_device(hass, setup_entry.entry_id, INSTALL_ID).area_id == example.id

    await admin.send_json({"id": 2, "type": "kaptain/tablet/update", "installation_id": INSTALL_ID,
                           "name": "  My tablet ", "area_id": my_tablet.id})
    result = (await admin.receive_json())["result"]
    assert result["display_name"] == "My tablet"
    device = async_find_device(hass, setup_entry.entry_id, INSTALL_ID)
    assert device.name == "My tablet"
    assert device.area_id == my_tablet.id

    # None clears the area; leaving area_id out keeps it.
    await admin.send_json({"id": 3, "type": "kaptain/tablet/update", "installation_id": INSTALL_ID, "area_id": None})
    assert (await admin.receive_json())["result"]["area_id"] is None
    await admin.send_json({"id": 4, "type": "kaptain/tablet/update", "installation_id": INSTALL_ID, "name": "Den"})
    assert (await admin.receive_json())["result"]["area_id"] is None

    await admin.send_json({"id": 5, "type": "kaptain/tablet/update", "installation_id": INSTALL_ID, "area_id": "nope"})
    assert (await admin.receive_json())["error"]["code"] == "invalid_format"


async def test_fleet_commands_require_admin(hass, setup_entry, hass_ws_client, hass_read_only_access_token):
    user = await hass_ws_client(hass, hass_read_only_access_token)
    for msg_id, msg_type in enumerate(("kaptain/subscribe_fleet", "kaptain/tablet/update"), start=1):
        payload = {"id": msg_id, "type": msg_type}
        if msg_type.endswith("update"):
            payload["installation_id"] = INSTALL_ID
        await user.send_json(payload)
        assert (await user.receive_json())["error"]["code"] == "unauthorized"


async def test_device_name_follows_unless_user_renamed(hass, setup_entry, hass_ws_client):
    tablet = await hass_ws_client(hass)
    await tablet.send_json(_register(1))
    await tablet.receive_json()
    admin = await hass_ws_client(hass)
    await admin.send_json({"id": 1, "type": "kaptain/tablet/adopt", "installation_id": INSTALL_ID, "name": "One"})
    await admin.receive_json()

    from homeassistant.helpers import device_registry as dr

    device = async_find_device(hass, setup_entry.entry_id, INSTALL_ID)
    dr.async_get(hass).async_update_device(device.id, name_by_user="Mine")
    await admin.send_json({"id": 2, "type": "kaptain/tablet/update", "installation_id": INSTALL_ID, "name": "Two"})
    await admin.receive_json()
    device = async_find_device(hass, setup_entry.entry_id, INSTALL_ID)
    assert device.name == "Two"
    assert device.name_by_user == "Mine"
    assert DOMAIN

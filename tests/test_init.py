"""Config flow, auth callback page, registration and adoption."""

import json
from pathlib import Path

from homeassistant import config_entries

from custom_components.kaptain.const import DOMAIN, VERSION
from custom_components.kaptain.registry import async_find_device

INSTALL_ID = "1b4e28ba-2fa1-11d2-883f-0016d3cca427"


def test_readme_badge_matches_manifest():
    root = Path(__file__).parents[1]
    manifest = root / "custom_components/kaptain/manifest.json"
    version = json.loads(manifest.read_text(encoding="utf-8"))["version"]
    readme = (root / "README.md").read_text(encoding="utf-8")
    assert f"badge/version-{version}-" in readme, "README version badge must show manifest.json's version"
    assert f'alt="Version {version}"' in readme


def test_const_version_matches_manifest():
    manifest = Path(__file__).parent.parent / "custom_components" / "kaptain" / "manifest.json"
    assert json.loads(manifest.read_text(encoding="utf-8"))["version"] == VERSION


def _register(msg_id: int, installation_id: str = INSTALL_ID, **extra):
    return {
        "id": msg_id,
        "type": "kaptain/register",
        "protocol": 1,
        "installation_id": installation_id,
        "app_version": "0.1.0",
        "device": {"manufacturer": "samsung", "model": "SM-T580", "android_version": "8.1.0", "sdk": 27},
        **extra,
    }


async def test_config_flow_single_entry(hass):
    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": config_entries.SOURCE_USER})
    assert result["type"] == "form"
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {})
    assert result["type"] == "create_entry"

    again = await hass.config_entries.flow.async_init(DOMAIN, context={"source": config_entries.SOURCE_USER})
    assert again["type"] == "abort"
    assert again["reason"] == "single_instance_allowed"


async def test_auth_callback_page(hass, setup_entry, hass_client_no_auth):
    client = await hass_client_no_auth()
    resp = await client.get("/kaptain/auth-callback?code=secret&state=x")
    assert resp.status == 200
    text = await resp.text()
    assert "Signed in" in text
    assert "secret" not in text
    assert resp.headers["Cache-Control"] == "no-store"


async def test_register_pending_then_adopt(hass, setup_entry, hass_ws_client, hass_admin_user):
    tablet = await hass_ws_client(hass)
    await tablet.send_json(_register(1))
    msg = await tablet.receive_json()
    assert msg["success"]
    assert {k: v for k, v in msg["result"].items() if k != "ha"} == {"status": "pending", "name": "samsung SM-T580"}
    assert msg["result"]["ha"]["state"] == "running"

    admin = await hass_ws_client(hass)
    await admin.send_json({"id": 1, "type": "kaptain/tablets"})
    listed = (await admin.receive_json())["result"]["tablets"]
    assert [t["installation_id"] for t in listed] == [INSTALL_ID]
    assert listed[0]["online"] is True
    assert listed[0]["status"] == "pending"

    await admin.send_json({"id": 2, "type": "kaptain/tablet/adopt", "installation_id": INSTALL_ID, "name": "My other"})
    adopted = await admin.receive_json()
    assert adopted["success"]
    assert adopted["result"]["status"] == "adopted"

    event = await tablet.receive_json()
    assert event["type"] == "event"
    assert event["event"] == {"kind": "status", "status": "adopted", "name": "My other"}
    config = await tablet.receive_json()
    assert config["event"]["kind"] == "config"
    assert config["event"]["revision"] == 0
    assert config["event"]["config"]["dashboard"] == {"path": "/", "return_after": 0}

    await hass.async_block_till_done()
    device = async_find_device(hass, setup_entry.entry_id, INSTALL_ID)
    assert device is not None
    assert device.name == "My other"
    assert device.model == "SM-T580"

    state = hass.states.get("binary_sensor.my_other_online")
    assert state is not None
    assert state.state == "on"


async def test_online_follows_connection(hass, setup_entry, hass_ws_client):
    admin = await hass_ws_client(hass)
    tablet = await hass_ws_client(hass)
    await tablet.send_json(_register(1))
    await tablet.receive_json()
    await admin.send_json({"id": 1, "type": "kaptain/tablet/adopt", "installation_id": INSTALL_ID, "name": "My tablet"})
    await admin.receive_json()
    await tablet.receive_json()  # status: adopted
    await tablet.receive_json()  # config
    await tablet.receive_json()  # custom wake words
    await hass.async_block_till_done()
    assert hass.states.get("binary_sensor.my_tablet_online").state == "on"

    await tablet.send_json({"id": 2, "type": "unsubscribe_events", "subscription": 1})
    await tablet.receive_json()
    await hass.async_block_till_done()
    assert hass.states.get("binary_sensor.my_tablet_online").state == "off"


async def test_reject_and_remove(hass, setup_entry, hass_ws_client):
    tablet = await hass_ws_client(hass)
    await tablet.send_json(_register(1))
    await tablet.receive_json()

    admin = await hass_ws_client(hass)
    await admin.send_json({"id": 1, "type": "kaptain/tablet/reject", "installation_id": INSTALL_ID})
    assert (await admin.receive_json())["result"]["status"] == "rejected"
    event = await tablet.receive_json()
    assert event["event"]["status"] == "rejected"

    # A rejected tablet that reconnects is told so and gets no subscription.
    again = await hass_ws_client(hass)
    await again.send_json(_register(5))
    assert (await again.receive_json())["result"]["status"] == "rejected"

    await admin.send_json({"id": 2, "type": "kaptain/tablet/remove", "installation_id": INSTALL_ID})
    assert (await admin.receive_json())["success"]
    await admin.send_json({"id": 3, "type": "kaptain/tablets"})
    assert (await admin.receive_json())["result"]["tablets"] == []

    await admin.send_json({"id": 4, "type": "kaptain/tablet/adopt", "installation_id": INSTALL_ID})
    assert (await admin.receive_json())["error"]["code"] == "not_found"


async def test_admin_commands_require_admin(hass, setup_entry, hass_ws_client, hass_read_only_access_token):
    user = await hass_ws_client(hass, hass_read_only_access_token)
    await user.send_json({"id": 1, "type": "kaptain/tablets"})
    assert (await user.receive_json())["error"]["code"] == "unauthorized"
    await user.send_json({"id": 2, "type": "kaptain/tablet/adopt", "installation_id": INSTALL_ID})
    assert (await user.receive_json())["error"]["code"] == "unauthorized"


async def test_tablet_bound_to_first_user(hass, setup_entry, hass_ws_client, hass_read_only_access_token):
    first = await hass_ws_client(hass)
    await first.send_json(_register(1))
    assert (await first.receive_json())["success"]

    other = await hass_ws_client(hass, hass_read_only_access_token)
    await other.send_json(_register(1))
    assert (await other.receive_json())["error"]["code"] == "unauthorized"


async def test_register_validation(hass, setup_entry, hass_ws_client):
    client = await hass_ws_client(hass)
    await client.send_json(_register(1, installation_id="bad id!"))
    assert (await client.receive_json())["error"]["code"] == "invalid_format"
    await client.send_json(_register(2, protocol=99))
    assert (await client.receive_json())["error"]["code"] == "unsupported_protocol"


async def test_tablets_survive_restart(hass, setup_entry, hass_ws_client, hass_storage):
    tablet = await hass_ws_client(hass)
    await tablet.send_json(_register(1))
    await tablet.receive_json()
    admin = await hass_ws_client(hass)
    await admin.send_json({"id": 1, "type": "kaptain/tablet/adopt", "installation_id": INSTALL_ID, "name": "Den"})
    await admin.receive_json()

    assert await hass.config_entries.async_reload(setup_entry.entry_id)
    await hass.async_block_till_done()
    await admin.send_json({"id": 2, "type": "kaptain/tablets"})
    tablets = (await admin.receive_json())["result"]["tablets"]
    assert tablets[0]["name"] == "Den"
    assert tablets[0]["status"] == "adopted"

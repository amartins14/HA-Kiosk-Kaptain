"""App installs over Wi-Fi and the setup QR code."""

import base64
import hashlib
import io
import json
import struct
import time
import zipfile
from pathlib import Path
from types import SimpleNamespace

import pytest
from homeassistant.helpers import device_registry as dr

from custom_components.kaptain import apps as app_store
from custom_components.kaptain.apps import InvalidApk, parse_manifest
from custom_components.kaptain.const import APP_VERSION

from .helpers import INSTALL_ID, adopted_tablet

ANDROID = "http://schemas.android.com/apk/res/android"


def axml(package: str, version_code: int, version_name: str) -> bytes:
    """A compiled AndroidManifest.xml with just <manifest package versionCode versionName>."""
    strings = ["manifest", "package", "versionCode", "versionName", ANDROID, package, version_name]
    data = b""
    offsets = []
    for text in strings:
        offsets.append(len(data))
        data += struct.pack("<H", len(text)) + text.encode("utf-16-le") + b"\0\0"
    data += b"\0" * (-len(data) % 4)
    header = 28 + 4 * len(strings)
    pool = struct.pack("<HHIIIIII", 0x0001, 28, header + len(data), len(strings), 0, 0, header, 0)
    pool += struct.pack(f"<{len(strings)}I", *offsets) + data
    none = 0xFFFFFFFF
    attrs = struct.pack("<IIIHBBI", none, 1, 5, 8, 0, 0x03, 5)
    attrs += struct.pack("<IIIHBBI", 4, 2, none, 8, 0, 0x10, version_code)
    attrs += struct.pack("<IIIHBBI", 4, 3, 6, 8, 0, 0x03, 6)
    element = struct.pack("<IIIIHHHHHH", 1, none, none, 0, 20, 20, 3, 0, 0, 0) + attrs
    element = struct.pack("<HHI", 0x0102, 16, 8 + len(element)) + element
    body = pool + element
    return struct.pack("<HHI", 0x0003, 8, 8 + len(body)) + body


def apk(package: str = app_store.KAPTAIN_PACKAGE, version_code: int = 34, version_name: str = "0.23.0") -> bytes:
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w") as z:
        z.writestr(zipfile.ZipInfo("AndroidManifest.xml"), axml(package, version_code, version_name))
        z.writestr(zipfile.ZipInfo("classes.dex"), b"dex\n035\0" + b"\0" * 100)
    return out.getvalue()


@pytest.fixture
def apps_folder(hass, tmp_path):
    app_store.store(hass).folder = tmp_path / "kaptain_apps"
    return tmp_path / "kaptain_apps"


def test_apk_is_the_same_whenever_it_is_built(monkeypatch):
    now = [1_700_000_000.0]
    monkeypatch.setattr(zipfile, "time", SimpleNamespace(time=lambda: now[0], localtime=time.localtime))
    first = apk()
    now[0] += 10
    assert apk() == first


def test_manifest_is_read():
    assert parse_manifest(axml("com.example.app", 7, "1.2")) == {
        "package": "com.example.app", "version_code": 7, "version_name": "1.2"}
    with pytest.raises(InvalidApk):
        parse_manifest(b"<manifest/>")


async def _upload(client, data: bytes):
    return await client.post("/api/kaptain/apps", data=data, headers={"Content-Type": "application/octet-stream"})


async def test_upload_list_and_remove(hass, setup_entry, hass_ws_client, hass_client, apps_folder,
                                      hass_read_only_access_token):
    client = await hass_client()
    response = await _upload(client, apk())
    assert response.status == 200
    info = await response.json()
    data = apk()
    assert info["file"] == "io.github.amartins14.kaptain-0.23.0.apk"
    assert (info["package"], info["version_code"], info["version_name"]) == (app_store.KAPTAIN_PACKAGE, 34, "0.23.0")
    assert info["sha256"] == hashlib.sha256(data).hexdigest()
    assert info["checksum"] == base64.urlsafe_b64encode(hashlib.sha256(data).digest()).decode().rstrip("=")

    assert (await _upload(client, b"not an apk")).status == 400
    assert (await _upload(await hass_client(hass_read_only_access_token), apk())).status == 403

    admin = await hass_ws_client(hass)
    await admin.send_json({"id": 1, "type": "kaptain/apps"})
    assert [a["file"] for a in (await admin.receive_json())["result"]["apps"]] == [info["file"]]
    await admin.send_json({"id": 2, "type": "kaptain/apps/remove", "file": info["file"]})
    assert (await admin.receive_json())["result"]["apps"] == []
    await admin.send_json({"id": 3, "type": "kaptain/apps/remove", "file": info["file"]})
    assert (await admin.receive_json())["error"]["code"] == "not_found"


async def test_install_sends_a_download_link(hass, setup_entry, hass_ws_client, hass_client, hass_client_no_auth, apps_folder):
    tablet, admin = await adopted_tablet(hass, hass_ws_client)
    info = await (await _upload(await hass_client(), apk())).json()

    await admin.send_json({"id": 2, "type": "kaptain/apps/install", "file": info["file"], "installation_ids": [INSTALL_ID]})
    event = await tablet.until("action")
    assert event["action"] == "install_app"
    params = event["params"]
    assert params["path"].startswith("/api/kaptain/apps/file/")
    assert (params["sha256"], params["size"], params["package"], params["version_code"]) == (
        info["sha256"], info["size"], app_store.KAPTAIN_PACKAGE, 34)
    reply = {"type": "kaptain/action_result", "action_id": event["action_id"], "result": "ok", "action": "install_app"}
    assert (await tablet.call(reply))["success"]
    assert (await admin.receive_json())["result"] == {"results": {INSTALL_ID: {"result": "ok"}}}

    # The link needs no sign-in, and only it opens the file.
    anyone = await hass_client_no_auth()
    response = await anyone.get(params["path"])
    assert response.status == 200
    assert await response.read() == apk()
    assert (await anyone.get("/api/kaptain/apps/file/guess")).status == 404

    # The tablet reports how the install went.
    await tablet.call({"type": "kaptain/report", "state": {"install": {
        "state": "installed", "package": app_store.KAPTAIN_PACKAGE, "version_code": 34, "error": None}}})
    await admin.send_json({"id": 3, "type": "kaptain/tablets"})
    listed = (await admin.receive_json())["result"]["tablets"][0]
    assert listed["state"]["install"]["state"] == "installed"

    await admin.send_json({"id": 4, "type": "kaptain/apps/install", "file": "missing.apk", "installation_ids": [INSTALL_ID]})
    assert (await admin.receive_json())["error"]["code"] == "not_found"


async def test_install_app_action(hass, setup_entry, hass_ws_client, hass_client, apps_folder):
    tablet, _ = await adopted_tablet(hass, hass_ws_client)
    info = await (await _upload(await hass_client(), apk())).json()
    device = dr.async_get(hass).async_get_device(identifiers={("kaptain", INSTALL_ID)})
    task = hass.async_create_task(hass.services.async_call(
        "kaptain", "install_app", {"device_id": device.id, "file": info["file"]}, blocking=True, return_response=True))
    event = await tablet.until("action")
    assert event["action"] == "install_app"
    await tablet.call({"type": "kaptain/action_result", "action_id": event["action_id"], "result": "ok", "action": "install_app"})
    assert (await task) == {"results": {"My tablet": "ok"}}


async def test_setup_qr_code(hass, setup_entry, hass_ws_client, hass_client, apps_folder):
    kaptain = await (await _upload(await hass_client(), apk())).json()
    other = await (await _upload(await hass_client(), apk("com.example.other", 1, "1.0"))).json()
    admin = await hass_ws_client(hass)
    await admin.send_json({"id": 1, "type": "kaptain/apps/provisioning", "file": kaptain["file"],
                           "base_url": "http://ha.example.com:8123",
                           "wifi": {"ssid": "My network", "password": "secret-pass", "security": "WPA"}})
    result = (await admin.receive_json())["result"]
    payload = json.loads(result["payload"])
    assert payload["android.app.extra.PROVISIONING_DEVICE_ADMIN_COMPONENT_NAME"] == "io.github.amartins14.kaptain/.KaptainAdminReceiver"
    assert payload["android.app.extra.PROVISIONING_DEVICE_ADMIN_PACKAGE_DOWNLOAD_LOCATION"].startswith(
        "http://ha.example.com:8123/api/kaptain/apps/file/")
    assert payload["android.app.extra.PROVISIONING_DEVICE_ADMIN_PACKAGE_CHECKSUM"] == kaptain["checksum"]
    assert payload["android.app.extra.PROVISIONING_WIFI_SSID"] == "My network"
    assert payload["android.app.extra.PROVISIONING_WIFI_PASSWORD"] == "secret-pass"
    assert payload["android.app.extra.PROVISIONING_ADMIN_EXTRAS_BUNDLE"] == {"ha_url": "http://ha.example.com:8123"}

    # Without Wi-Fi the tablet must already be on the network (Ethernet, or chosen during setup).
    await admin.send_json({"id": 2, "type": "kaptain/apps/provisioning", "file": kaptain["file"],
                           "base_url": "http://ha.example.com:8123"})
    assert "android.app.extra.PROVISIONING_WIFI_SSID" not in json.loads((await admin.receive_json())["result"]["payload"])

    await admin.send_json({"id": 3, "type": "kaptain/apps/provisioning", "file": other["file"],
                           "base_url": "http://ha.example.com:8123"})
    assert (await admin.receive_json())["error"]["code"] == "not_found"


def test_app_version_matches_the_app():
    gradle = (Path(__file__).resolve().parent.parent / "android" / "app" / "build.gradle.kts").read_text()
    assert f'versionName = "{APP_VERSION}"' in gradle, "const.APP_VERSION must equal the app's versionName"


async def test_bundled_app_comes_from_its_github_release(hass, aioclient_mock, apps_folder, setup_entry, hass_ws_client):
    url = "https://github.com/amartins14/HA-Kiosk-Kaptain/releases/download/v1/" + app_store.bundled_asset()
    aioclient_mock.get(app_store.RELEASES_URL, json=[
        {"draft": False, "assets": [{"name": "other.zip", "browser_download_url": "https://example.com/x"}]},
        {"draft": False, "assets": [{"name": app_store.bundled_asset(), "browser_download_url": url}]},
    ])
    aioclient_mock.get(url, content=apk(version_name=APP_VERSION))
    admin = await hass_ws_client(hass)
    await admin.send_json({"id": 1, "type": "kaptain/apps/fetch"})
    result = (await admin.receive_json())["result"]
    assert result["bundled"]["state"] == "ready"
    assert result["bundled"]["file"] == f"io.github.amartins14.kaptain-{APP_VERSION}.apk"
    assert [a["version_name"] for a in result["apps"]] == [APP_VERSION]

    # Already there: GitHub is not asked again.
    calls = aioclient_mock.call_count
    await admin.send_json({"id": 2, "type": "kaptain/apps/fetch"})
    assert (await admin.receive_json())["result"]["bundled"]["state"] == "ready"
    assert aioclient_mock.call_count == calls


async def test_bundled_app_reports_why_it_is_missing(hass, aioclient_mock, apps_folder, setup_entry, hass_ws_client):
    aioclient_mock.get(app_store.RELEASES_URL, json=[{"draft": False, "assets": []}])
    admin = await hass_ws_client(hass)
    await admin.send_json({"id": 1, "type": "kaptain/apps/fetch"})
    bundled = (await admin.receive_json())["result"]["bundled"]
    assert bundled["state"] == "failed"
    assert app_store.bundled_asset() in bundled["error"]

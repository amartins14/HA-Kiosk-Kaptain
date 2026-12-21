"""App installs over Wi-Fi: APKs kept in Home Assistant that tablets install themselves.

An administrator uploads an APK (the panel's Apps card, or a POST to /api/kaptain/apps).
It is kept in /config/kaptain_apps/; an .apk copied there by hand is listed too. Installing
sends each tablet an `install_app` action with a short-lived download link; as Device
Owner the app installs it without asking (Kaptain can update itself this way). Without
Device Owner, Android asks the person at the tablet to confirm.

The same files serve new tablets: the QR code for Android's setup (`provisioning`) names
a download link valid for a day, so a factory-reset tablet can fetch Kaptain from Home
Assistant and make it Device Owner with no cable.
"""

from __future__ import annotations

import base64
import hashlib
import asyncio
import json
import logging
import re
import secrets
import struct
import time
import zipfile
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from aiohttp import ClientTimeout, web

from homeassistant.components.http import HomeAssistantView
from homeassistant.core import HomeAssistant
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.exceptions import HomeAssistantError

from .const import APP_VERSION, DOMAIN
from .registry import TabletRegistry

_LOGGER = logging.getLogger(__name__)

DATA_APPS = f"{DOMAIN}_apps"
RELEASES_URL = "https://api.github.com/repos/amartins14/HA-Kiosk-Kaptain/releases?per_page=30"
APPS_FOLDER = "kaptain_apps"
MAX_APK_BYTES = 300 * 1024 * 1024
INSTALL_LINK_SECONDS = 30 * 60
SETUP_LINK_SECONDS = 24 * 3600
KAPTAIN_PACKAGE = "io.github.amartins14.kaptain"
ADMIN_RECEIVER = f"{KAPTAIN_PACKAGE}/.KaptainAdminReceiver"
FILE_NAME = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,120}\.apk$")
WIFI_SECURITY = ("WPA", "WEP", "NONE")

ANDROID_NS = "http://schemas.android.com/apk/res/android"


class InvalidApk(ValueError):
    """Not an APK this integration can read (message says why)."""


# ---- Reading an APK's manifest ---------------------------------------------------------


def _string_pool(data: bytes, start: int) -> list[str]:
    _type, header_size, _size, count, _styles, flags, strings_start, _ = struct.unpack_from("<HHIIIIII", data, start)
    utf8 = bool(flags & 0x100)
    offsets = struct.unpack_from(f"<{count}I", data, start + header_size)
    base = start + strings_start
    strings = []
    for offset in offsets:
        p = base + offset
        if utf8:
            # Length in characters, then in bytes; each 1 or 2 bytes.
            p += 2 if data[p] & 0x80 else 1
            n = data[p]
            if n & 0x80:
                n = ((n & 0x7F) << 8) | data[p + 1]
                p += 2
            else:
                p += 1
            strings.append(data[p:p + n].decode("utf-8", "replace"))
        else:
            n = struct.unpack_from("<H", data, p)[0]
            p += 2
            if n & 0x8000:
                n = ((n & 0x7FFF) << 16) | struct.unpack_from("<H", data, p)[0]
                p += 2
            strings.append(data[p:p + 2 * n].decode("utf-16-le", "replace"))
    return strings


def parse_manifest(axml: bytes) -> dict[str, Any]:
    """Package, versionCode and versionName from a compiled AndroidManifest.xml."""
    try:
        if struct.unpack_from("<H", axml, 0)[0] != 0x0003:
            raise InvalidApk("The APK's manifest is not a compiled Android manifest.")
        strings: list[str] = []
        p = struct.unpack_from("<H", axml, 2)[0]
        while p + 8 <= len(axml):
            chunk_type, header_size, size = struct.unpack_from("<HHI", axml, p)
            if size < 8:
                break
            if chunk_type == 0x0001:
                strings = _string_pool(axml, p)
            elif chunk_type == 0x0102:
                name = struct.unpack_from("<I", axml, p + 20)[0]
                if strings and name < len(strings) and strings[name] == "manifest":
                    attr_start, attr_size, attr_count = struct.unpack_from("<HHH", axml, p + 24)
                    found: dict[str, Any] = {}
                    for i in range(attr_count):
                        a = p + header_size + attr_start + i * attr_size
                        _ns, aname, raw, _vsize, _res0, dtype, value = struct.unpack_from("<IIIHBBI", axml, a)
                        key = strings[aname] if aname < len(strings) else ""
                        text = strings[raw] if raw != 0xFFFFFFFF and raw < len(strings) else None
                        if key == "package":
                            found["package"] = text
                        elif key == "versionCode":
                            found["version_code"] = int(text) if text and text.isdigit() else (value if dtype in (0x10, 0x11) else None)
                        elif key == "versionName":
                            found["version_name"] = text
                    if not found.get("package"):
                        raise InvalidApk("The APK's manifest names no package.")
                    return {"package": found["package"], "version_code": found.get("version_code"),
                            "version_name": found.get("version_name")}
            p += size
    except (struct.error, IndexError) as err:
        raise InvalidApk("The APK's manifest could not be read.") from err
    raise InvalidApk("The APK's manifest has no <manifest> element.")


def read_apk(path: Path) -> dict[str, Any]:
    """What the panel shows about an APK file, and its SHA-256 (hex and Android's base64url)."""
    try:
        with zipfile.ZipFile(path) as apk:
            manifest = parse_manifest(apk.read("AndroidManifest.xml"))
    except (zipfile.BadZipFile, KeyError) as err:
        raise InvalidApk("This is not an Android app (.apk).") from err
    digest = hashlib.sha256()
    with path.open("rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            digest.update(block)
    stat = path.stat()
    return {**manifest, "file": path.name, "size": stat.st_size, "modified": int(stat.st_mtime),
            "sha256": digest.hexdigest(),
            "checksum": base64.urlsafe_b64encode(digest.digest()).decode().rstrip("=")}


def safe_name(info: dict[str, Any]) -> str:
    """The file an upload is kept as: package and version."""
    version = info.get("version_name") or info.get("version_code") or "unknown"
    name = re.sub(r"[^A-Za-z0-9._-]+", "_", f"{info['package']}-{version}")[:110]
    return f"{name}.apk"


# ---- The store -------------------------------------------------------------------------


@dataclass
class Link:
    file: str
    expires: float


class AppStore:
    """APK files in /config/kaptain_apps and the download links handed out for them."""

    def __init__(self, hass: HomeAssistant) -> None:
        self.hass = hass
        self.folder = Path(hass.config.path(APPS_FOLDER))
        self._links: dict[str, Link] = {}
        # The app this integration goes with (APP_VERSION), fetched from GitHub.
        self.bundled: dict[str, Any] = {"version": APP_VERSION, "state": "checking", "file": None, "error": None}
        self._fetching: asyncio.Task | None = None
        self._cache: dict[str, tuple[float, int, dict[str, Any]]] = {}

    def _list(self) -> list[dict[str, Any]]:
        if not self.folder.is_dir():
            return []
        apps = []
        for path in sorted(self.folder.glob("*.apk")):
            if not FILE_NAME.match(path.name):
                continue
            stat = path.stat()
            cached = self._cache.get(path.name)
            if cached and cached[0] == stat.st_mtime and cached[1] == stat.st_size:
                apps.append(cached[2])
                continue
            try:
                info = read_apk(path)
            except InvalidApk as err:
                info = {"file": path.name, "size": stat.st_size, "modified": int(stat.st_mtime), "error": str(err)}
            self._cache[path.name] = (stat.st_mtime, stat.st_size, info)
            apps.append(info)
        return apps

    async def async_list(self) -> list[dict[str, Any]]:
        apps = await self.hass.async_add_executor_job(self._list)
        # The bundled app follows what is in the folder (uploaded or removed by hand).
        current = next((a for a in apps if a.get("package") == KAPTAIN_PACKAGE and a.get("version_name") == APP_VERSION), None)
        if current:
            self.bundled.update(state="ready", file=current["file"], error=None)
        elif self.bundled["state"] == "ready":
            self.bundled.update(state="missing", file=None)
        return apps

    async def async_get(self, file: str) -> dict[str, Any] | None:
        return next((a for a in await self.async_list() if a["file"] == file and "error" not in a), None)

    def _remove(self, file: str) -> bool:
        if not FILE_NAME.match(file):
            return False
        path = self.folder / file
        if not path.is_file():
            return False
        path.unlink()
        self._cache.pop(file, None)
        return True

    async def async_remove(self, file: str) -> bool:
        for token in [t for t, link in self._links.items() if link.file == file]:
            del self._links[token]
        return await self.hass.async_add_executor_job(self._remove, file)

    async def async_save(self, request: web.Request) -> dict[str, Any]:
        """Store an uploaded APK (the request body), named after its package and version."""
        await self.hass.async_add_executor_job(lambda: self.folder.mkdir(exist_ok=True))
        part = self.folder / f".upload-{secrets.token_hex(8)}"
        size = 0
        try:
            with part.open("wb") as f:
                async for block in request.content.iter_chunked(1 << 16):
                    size += len(block)
                    if size > MAX_APK_BYTES:
                        raise InvalidApk("The file is larger than 300 MB.")
                    await self.hass.async_add_executor_job(f.write, block)
            info = await self.hass.async_add_executor_job(read_apk, part)
            target = self.folder / safe_name(info)
            await self.hass.async_add_executor_job(part.replace, target)
        finally:
            await self.hass.async_add_executor_job(lambda: part.unlink(missing_ok=True))
        return next(a for a in await self.async_list() if a["file"] == target.name)

    def link(self, file: str, seconds: float) -> str:
        """A download path for one file, valid for some seconds, needing no sign-in."""
        now = time.monotonic()
        for token in [t for t, link in self._links.items() if link.expires < now]:
            del self._links[token]
        token = secrets.token_urlsafe(24)
        self._links[token] = Link(file, now + seconds)
        return f"/api/kaptain/apps/file/{token}"

    def resolve(self, token: str) -> Path | None:
        link = self._links.get(token)
        if link is None or link.expires < time.monotonic():
            return None
        path = self.folder / link.file
        return path if path.is_file() else None


def bundled_asset(version: str = APP_VERSION) -> str:
    return f"kaptain-{version}.apk"


async def _async_fetch(apps: AppStore) -> None:
    hass = apps.hass
    current = next((a for a in await apps.async_list()
                    if a.get("package") == KAPTAIN_PACKAGE and a.get("version_name") == APP_VERSION), None)
    if current:
        apps.bundled.update(state="ready", file=current["file"], error=None)
        return
    apps.bundled.update(state="downloading", file=None, error=None)
    session = async_get_clientsession(hass)
    response = await session.get(RELEASES_URL, headers={"Accept": "application/vnd.github+json"},
                                 timeout=ClientTimeout(total=30))
    try:
        response.raise_for_status()
        releases = await response.json()
    finally:
        response.release()
    url = next((asset["browser_download_url"] for release in releases if not release.get("draft")
                for asset in release.get("assets", []) if asset.get("name") == bundled_asset()), None)
    if url is None:
        raise InvalidApk(f"No GitHub release carries {bundled_asset()} yet.")
    await hass.async_add_executor_job(lambda: apps.folder.mkdir(exist_ok=True))
    part = apps.folder / f".download-{secrets.token_hex(8)}"
    try:
        size = 0
        response = await session.get(url, timeout=ClientTimeout(total=600))
        try:
            response.raise_for_status()
            with part.open("wb") as f:
                async for block in response.content.iter_chunked(1 << 16):
                    size += len(block)
                    if size > MAX_APK_BYTES:
                        raise InvalidApk("The release's APK is larger than 300 MB.")
                    await hass.async_add_executor_job(f.write, block)
        finally:
            response.release()
        info = await hass.async_add_executor_job(read_apk, part)
        if info["package"] != KAPTAIN_PACKAGE or info.get("version_name") != APP_VERSION:
            raise InvalidApk(f"The release's APK is {info['package']} {info.get('version_name')}, not Kiosk Kaptain {APP_VERSION}.")
        target = apps.folder / safe_name(info)
        await hass.async_add_executor_job(part.replace, target)
    finally:
        await hass.async_add_executor_job(lambda: part.unlink(missing_ok=True))
    apps.bundled.update(state="ready", file=target.name, error=None)
    _LOGGER.info("Downloaded Kiosk Kaptain app %s for wireless installs", APP_VERSION)


async def async_fetch_bundled(hass: HomeAssistant) -> dict[str, Any]:
    """Make sure the Kiosk Kaptain APK this integration goes with is in Apps: download it
    from its GitHub release when it isn't. Never raises; the result says how it went."""
    apps = store(hass)
    if apps._fetching is None or apps._fetching.done():
        apps._fetching = hass.async_create_task(_async_fetch(apps), "kaptain fetch app", eager_start=False)
    try:
        await asyncio.shield(apps._fetching)
    except Exception as err:  # noqa: BLE001 - network, GitHub or file errors all end up in the panel.
        message = str(err) if isinstance(err, InvalidApk) else f"Could not download it from GitHub ({err.__class__.__name__})."
        apps.bundled.update(state="failed", file=None, error=message)
        _LOGGER.warning("Kiosk Kaptain app %s: %s", APP_VERSION, message)
    return dict(apps.bundled)


def store(hass: HomeAssistant) -> AppStore:
    if (apps := hass.data.get(DATA_APPS)) is None:
        apps = hass.data[DATA_APPS] = AppStore(hass)
    return apps


def install_params(apps: AppStore, info: dict[str, Any]) -> dict[str, Any]:
    """The `install_app` action's parameters: where to download it and what to expect."""
    return {"path": apps.link(info["file"], INSTALL_LINK_SECONDS), "sha256": info["sha256"], "size": info["size"],
            "package": info["package"], "version_code": info.get("version_code")}


async def async_install(hass: HomeAssistant, registry: TabletRegistry, ids: list[str], file: str) -> dict[str, Any]:
    """Send `install_app` to tablets; each answers once its download has started."""
    apps = store(hass)
    info = await apps.async_get(file)
    if info is None:
        raise HomeAssistantError(f"No app {file}")
    results = await asyncio.gather(*(registry.async_action(i, "install_app", install_params(apps, info)) for i in ids))
    return dict(zip(ids, results))


def provisioning(apps: AppStore, info: dict[str, Any], base_url: str, wifi: dict[str, Any] | None,
                 ha_url: str | None = None) -> str:
    """The JSON a factory-reset tablet reads from Android's setup QR code.

    Android downloads the app from the link, checks its SHA-256, installs it and makes it
    Device Owner. Wi-Fi (optional) is joined first, so the tablet can reach this address.
    """
    payload: dict[str, Any] = {
        "android.app.extra.PROVISIONING_DEVICE_ADMIN_COMPONENT_NAME": ADMIN_RECEIVER,
        "android.app.extra.PROVISIONING_DEVICE_ADMIN_PACKAGE_DOWNLOAD_LOCATION":
            base_url.rstrip("/") + apps.link(info["file"], SETUP_LINK_SECONDS),
        "android.app.extra.PROVISIONING_DEVICE_ADMIN_PACKAGE_CHECKSUM": info["checksum"],
        "android.app.extra.PROVISIONING_LEAVE_ALL_SYSTEM_APPS_ENABLED": True,
        "android.app.extra.PROVISIONING_SKIP_ENCRYPTION": True,
        # Read by the app once it is Device Owner: the address it signs in to.
        "android.app.extra.PROVISIONING_ADMIN_EXTRAS_BUNDLE": {"ha_url": ha_url or base_url.rstrip("/")},
    }
    if wifi and wifi.get("ssid"):
        payload["android.app.extra.PROVISIONING_WIFI_SSID"] = wifi["ssid"]
        payload["android.app.extra.PROVISIONING_WIFI_SECURITY_TYPE"] = wifi.get("security") or "WPA"
        if wifi.get("password") and wifi.get("security") != "NONE":
            payload["android.app.extra.PROVISIONING_WIFI_PASSWORD"] = wifi["password"]
        if wifi.get("hidden"):
            payload["android.app.extra.PROVISIONING_WIFI_HIDDEN"] = True
    return json.dumps(payload, separators=(",", ":"), ensure_ascii=False)


# ---- HTTP ------------------------------------------------------------------------------


class AppUploadView(HomeAssistantView):
    """POST an APK as the request body (administrators only)."""

    url = "/api/kaptain/apps"
    name = "api:kaptain:apps"
    requires_auth = True

    async def post(self, request: web.Request) -> web.Response:
        user = request.get("hass_user")
        if user is None or not user.is_admin:
            raise web.HTTPForbidden
        hass: HomeAssistant = request.app["hass"]
        try:
            info = await store(hass).async_save(request)
        except InvalidApk as err:
            return self.json_message(str(err), status_code=400)
        return self.json(info)


class AppFileView(HomeAssistantView):
    """Download an APK by a link from `install_app` or the setup QR code. The link is the
    credential: it is random, names one file and expires."""

    url = "/api/kaptain/apps/file/{token}"
    name = "api:kaptain:apps_file"
    requires_auth = False

    async def get(self, request: web.Request, token: str) -> web.StreamResponse:
        path = store(request.app["hass"]).resolve(token)
        if path is None:
            raise web.HTTPNotFound
        return web.FileResponse(path, headers={"Content-Type": "application/vnd.android.package-archive",
                                               "Cache-Control": "no-store"})

"""Build the Android app and install it on the tablets through Home Assistant (standard library only).

No ADB: the APK is uploaded to Kiosk Kaptain in Home Assistant (POST /api/kaptain/apps)
and the ``kaptain.install_app`` action has each tablet that runs another version
download and install it over Wi-Fi (silently where Kiosk Kaptain is Device Owner).
The tablets' app versions are read from Home Assistant's device registry.

Settings come from environment variables or the git-ignored deploy.local.json at the
repository root, or the file KAPTAIN_DEPLOY_LOCAL_FILE names (environment variables win). They are the same ones scripts/kaptain_ha.py
uses for Home Assistant:

    ha_url      KAPTAIN_HA_URL     Home Assistant's address, e.g. http://<address>:8123
    token       KAPTAIN_HA_TOKEN   an administrator's long-lived access token
    verify_tls  KAPTAIN_VERIFY_TLS false to accept a self-signed certificate
    java_home   JAVA_HOME          JDK 17 for Gradle (building only)
    local_properties  KAPTAIN_LOCAL_PROPERTIES  an android/local.properties (SDK and NDK
                                   paths) copied into a checkout that has none, such as
                                   Relay's deploy checkout (building only)

    python scripts/kaptain_apk.py install   build, upload and install where needed
    python scripts/kaptain_apk.py verify    fail unless every tablet runs this checkout's app

Nothing secret is printed.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import ssl
import subprocess
import sys
import time
import urllib.error
import urllib.request
from dataclasses import dataclass, field
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
ANDROID = ROOT / "android"
GRADLE = ANDROID / "app" / "build.gradle.kts"
APK_DIR = ANDROID / "app" / "build" / "outputs" / "apk" / "debug"
SETTINGS_FILE = ROOT / "deploy.local.json"
SETTINGS_FILE_ENV = "KAPTAIN_DEPLOY_LOCAL_FILE"  # another path for that file, e.g. outside the repository


def settings_file(env=None) -> Path:
    env = os.environ if env is None else env
    return Path(env[SETTINGS_FILE_ENV]) if env.get(SETTINGS_FILE_ENV) else SETTINGS_FILE


ENV_NAMES = {
    "ha_url": "KAPTAIN_HA_URL",
    "token": "KAPTAIN_HA_TOKEN",
    "verify_tls": "KAPTAIN_VERIFY_TLS",
    "java_home": "JAVA_HOME",
    "local_properties": "KAPTAIN_LOCAL_PROPERTIES",
}

# Every Kiosk Kaptain device is a tablet; its sw_version is the app version it reported.
TABLETS_TEMPLATE = (
    "{% set ids = integration_entities('kaptain') | map('device_id') | reject('none') | unique | list %}"
    "{{ dict(zip(ids, ids | map('device_attr', 'sw_version') | list)) | tojson }}"
)


class ApkError(Exception):
    """A failure with a message that is safe to show."""


@dataclass
class Settings:
    ha_url: str = ""
    token: str = field(default="", repr=False)
    verify_tls: bool = True
    java_home: str = ""
    local_properties: str = ""  # an android/local.properties to use when the checkout has none


def load_settings(env=None, file: Path | None = None, need_ha: bool = True) -> Settings:
    env = os.environ if env is None else env
    file = settings_file(env) if file is None else file
    raw: dict = {}
    if file.is_file():
        try:
            raw = json.loads(file.read_text(encoding="utf-8"))
        except (OSError, ValueError) as err:
            raise ApkError(f"Cannot read {file.name}: {err.__class__.__name__}") from None
    settings = Settings()
    for key, env_name in ENV_NAMES.items():
        value = env.get(env_name) or raw.get(key)
        if value in (None, ""):
            continue
        if key == "verify_tls":
            settings.verify_tls = str(value).strip().lower() not in ("0", "false", "no", "off")
        else:
            setattr(settings, key, str(value))
    if need_ha:
        missing = [f"{k} ({ENV_NAMES[k]})" for k in ("ha_url", "token") if not getattr(settings, k)]
        if missing:
            raise ApkError(f"Missing settings: {', '.join(missing)}. Set them or add them to {file.name}.")
        settings.ha_url = settings.ha_url.rstrip("/")
    return settings


def local_version(gradle: Path = GRADLE) -> str:
    match = re.search(r'versionName\s*=\s*"([^"]+)"', gradle.read_text(encoding="utf-8"))
    if not match:
        raise ApkError(f"No versionName in {gradle.name}")
    return match.group(1)


def run(args: list[str], cwd: Path = ROOT, env=None, timeout: float = 120) -> str:
    try:
        result = subprocess.run(
            args,
            check=False,
            cwd=cwd,
            env=env,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout,
        )
    except FileNotFoundError as err:
        raise ApkError(f"{Path(args[0]).name} was not found") from err
    except subprocess.TimeoutExpired as err:
        raise ApkError(f"{Path(args[0]).name} {args[1] if len(args) > 1 else ''} timed out") from err
    if result.returncode:
        tail = (result.stderr or result.stdout).strip().splitlines()[-3:]
        raise ApkError(f"{Path(args[0]).name} {' '.join(args[1:3])} failed: {' | '.join(tail) or 'no output'}")
    return result.stdout


def build(settings: Settings) -> Path:
    env = dict(os.environ)
    if settings.java_home:
        env["JAVA_HOME"] = settings.java_home
    local = ANDROID / "local.properties"
    if not local.is_file() and settings.local_properties:
        source = Path(settings.local_properties)
        if not source.is_file():
            raise ApkError(f"local_properties points to a missing file ({source.name})")
        local.write_bytes(source.read_bytes())
    gradlew = ANDROID / ("gradlew.bat" if os.name == "nt" else "gradlew")
    print("Building the app (gradlew assembleDebug)...", flush=True)
    run([str(gradlew), "--no-daemon", "assembleDebug"], cwd=ANDROID, env=env, timeout=45 * 60)
    apks = sorted(APK_DIR.glob("*.apk"), key=lambda p: p.stat().st_mtime, reverse=True)
    if not apks:
        raise ApkError("The build produced no APK")
    return apks[0]


class HomeAssistant:
    """The few REST calls the app step needs."""

    def __init__(self, settings: Settings, timeout: float = 60):
        self.settings = settings
        self.timeout = timeout
        self.context = None
        if settings.ha_url.startswith("https://") and not settings.verify_tls:
            self.context = ssl.create_default_context()
            self.context.check_hostname = False
            self.context.verify_mode = ssl.CERT_NONE

    def request(self, path: str, body: bytes, content_type: str, timeout: float | None = None) -> bytes:
        request = urllib.request.Request(
            self.settings.ha_url + path,
            data=body,
            method="POST",
            headers={"Authorization": f"Bearer {self.settings.token}", "Content-Type": content_type},
        )
        try:
            with urllib.request.urlopen(request, timeout=timeout or self.timeout, context=self.context) as response:
                return response.read()
        except urllib.error.HTTPError as err:
            if err.code in (401, 403):
                raise ApkError("Home Assistant refused the token (it must belong to an administrator)") from None
            detail = err.read()[:300].decode("utf-8", "replace")
            raise ApkError(f"Home Assistant answered {err.code} to {path.split('?')[0]}: {detail}") from None
        except (urllib.error.URLError, OSError) as err:
            raise ApkError(f"Can't reach Home Assistant ({err.__class__.__name__})") from None

    def post_json(self, path: str, data: dict) -> bytes:
        return self.request(path, json.dumps(data).encode(), "application/json")

    def tablets(self) -> dict[str, str]:
        """Each Kiosk Kaptain tablet's device id and the app version it reports."""
        text = self.post_json("/api/template", {"template": TABLETS_TEMPLATE}).decode()
        try:
            found = json.loads(text)
        except ValueError:
            raise ApkError("Home Assistant's tablet list isn't JSON") from None
        return {str(k): str(v or "") for k, v in found.items()}

    def upload(self, apk: Path) -> str:
        """Upload the APK to Kiosk Kaptain's app store; returns the file name it is kept as."""
        info = json.loads(self.request("/api/kaptain/apps", apk.read_bytes(), "application/octet-stream", 600))
        return info["file"]

    def install(self, devices: list[str], file: str) -> dict:
        body = self.post_json("/api/services/kaptain/install_app?return_response", {"device_id": devices, "file": file})
        return json.loads(body or b"{}").get("service_response", {})


def outdated(tablets: dict[str, str], wanted: str) -> list[str]:
    return sorted(device for device, version in tablets.items() if version != wanted)


def install(settings: Settings, apk: Path | None = None, ha: HomeAssistant | None = None, wait: float = 600) -> str:
    """Install this checkout's app on every tablet that runs another version. [apk]: one already built."""
    wanted = local_version()
    ha = ha or HomeAssistant(settings)
    tablets = ha.tablets()
    if not tablets:
        print("Home Assistant has no Kiosk Kaptain tablets; nothing to install.")
        return wanted
    targets = outdated(tablets, wanted)
    if not targets:
        print(f"All {len(tablets)} tablet(s) run app {wanted}; nothing to install.")
        return wanted
    apk = apk or build(settings)
    file = ha.upload(apk)
    print(f"Uploaded {file} to Home Assistant; installing on {len(targets)} tablet(s)...", flush=True)
    for name, result in ha.install(targets, file).get("results", {}).items():
        print(f"  {name}: {result}")
    return verify(settings, ha, wait=wait, devices=targets)


def verify(
    settings: Settings, ha: HomeAssistant | None = None, wait: float = 30, devices: list[str] | None = None
) -> str:
    """Wait until every tablet (or [devices]) reports this checkout's app version."""
    wanted = local_version()
    ha = ha or HomeAssistant(settings)
    deadline = time.monotonic() + wait
    while True:
        tablets = ha.tablets()
        if devices is not None:
            tablets = {d: v for d, v in tablets.items() if d in devices}
        behind = outdated(tablets, wanted)
        if not behind:
            print(f"{len(tablets)} tablet(s) run app {wanted}.")
            return wanted
        if time.monotonic() > deadline:
            versions = ", ".join(sorted({tablets[d] or "unknown" for d in behind}))
            raise ApkError(f"{len(behind)} tablet(s) still run app {versions}, expected {wanted}")
        time.sleep(10)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("mode", choices=("install", "verify"))
    args = parser.parse_args(argv)
    try:
        settings = load_settings()
        (install if args.mode == "install" else verify)(settings)
    except ApkError as err:
        print(f"App {args.mode} failed: {err}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())

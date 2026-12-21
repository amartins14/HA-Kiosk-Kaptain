"""Install this checkout's integration in Home Assistant and restart it (standard library only).

No SSH or Samba: the files are copied through the File Explorer app (the
hassio-addons "File Explorer", FileBrowser Quantum) over Home Assistant's ingress,
using the same administrator token as the rest of the deploy.

    python scripts/kaptain_ha.py deploy   copy, check the configuration, restart, verify
    python scripts/kaptain_ha.py verify   fail unless HA runs this checkout's integration

deploy:

1. uploads custom_components/kaptain to /config/kaptain_install/staging-<version>-<time>;
2. moves the installed /config/custom_components/kaptain to
   /config/kaptain_install/backups/kaptain-<old version>-<time>-relay and the staged copy
   into its place;
3. runs Home Assistant's configuration check, then restarts Home Assistant and waits
   until it loads the new version (``manifest/get``).

If the check or the version after the restart fails, the backup is moved back (and HA
restarted again when it had been restarted). Only the two newest backups this script
made are kept. Nothing is done when HA already runs this version.

Settings (deploy.local.json or environment variables, see scripts/kaptain_apk.py):
``ha_url``, ``token``, ``verify_tls``, and ``file_explorer`` (KAPTAIN_FILE_EXPLORER), the
File Explorer app's slug, default ``a0d7b954_file-explorer``.
"""

from __future__ import annotations

import argparse
import base64
import json
import os
import socket
import ssl
import struct
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from kaptain_apk import ApkError, Settings, load_settings, settings_file

ROOT = Path(__file__).resolve().parent.parent
COMPONENT = ROOT / "custom_components" / "kaptain"
INSTALLED = "/custom_components/kaptain"
WORK = "/kaptain_install"
BACKUP_SUFFIX = "-relay"
KEEP_BACKUPS = 2
DEFAULT_FILE_EXPLORER = "a0d7b954_file-explorer"


class HaError(Exception):
    """A failure with a message that is safe to show."""


def local_version() -> str:
    return str(json.loads((COMPONENT / "manifest.json").read_text(encoding="utf-8"))["version"])


def component_files(root: Path = COMPONENT) -> list[Path]:
    """The integration's files, without Python caches."""
    return sorted(
        p for p in root.rglob("*") if p.is_file() and "__pycache__" not in p.parts and p.suffix not in (".pyc", ".pyo")
    )


# ---- WebSocket (just enough for Home Assistant's API) -------------------------------------


def encode_frame(payload: bytes, opcode: int = 1, mask: bytes | None = None) -> bytes:
    """A final, masked client frame."""
    mask = os.urandom(4) if mask is None else mask
    head = bytes([0x80 | opcode])
    n = len(payload)
    if n < 126:
        head += bytes([0x80 | n])
    elif n < 1 << 16:
        head += bytes([0x80 | 126]) + struct.pack("!H", n)
    else:
        head += bytes([0x80 | 127]) + struct.pack("!Q", n)
    return head + mask + bytes(b ^ mask[i % 4] for i, b in enumerate(payload))


class WebSocket:
    def __init__(self, url: str, verify_tls: bool = True, timeout: float = 30):
        parts = urllib.parse.urlsplit(url)
        secure = parts.scheme == "https"
        host, port = parts.hostname or "", parts.port or (443 if secure else 80)
        sock = socket.create_connection((host, port), timeout=timeout)
        if secure:
            context = ssl.create_default_context()
            if not verify_tls:
                context.check_hostname = False
                context.verify_mode = ssl.CERT_NONE
            sock = context.wrap_socket(sock, server_hostname=host)
        self.sock = sock
        self.buffer = b""
        key = base64.b64encode(os.urandom(16)).decode()
        sock.sendall(
            (
                f"GET /api/websocket HTTP/1.1\r\nHost: {parts.netloc}\r\nUpgrade: websocket\r\n"
                f"Connection: Upgrade\r\nSec-WebSocket-Key: {key}\r\nSec-WebSocket-Version: 13\r\n\r\n"
            ).encode()
        )
        while b"\r\n\r\n" not in self.buffer:
            self._fill()
        head, self.buffer = self.buffer.split(b"\r\n\r\n", 1)
        if b" 101 " not in head.split(b"\r\n", 1)[0]:
            raise HaError("Home Assistant refused the WebSocket connection")
        self.next_id = 1

    def _fill(self) -> None:
        chunk = self.sock.recv(65536)
        if not chunk:
            raise HaError("Home Assistant closed the WebSocket connection")
        self.buffer += chunk

    def _take(self, n: int) -> bytes:
        while len(self.buffer) < n:
            self._fill()
        out, self.buffer = self.buffer[:n], self.buffer[n:]
        return out

    def send(self, message: dict) -> None:
        self.sock.sendall(encode_frame(json.dumps(message).encode()))

    def receive(self) -> dict:
        data = b""
        while True:
            b0, b1 = self._take(2)
            n = b1 & 0x7F
            if n == 126:
                n = struct.unpack("!H", self._take(2))[0]
            elif n == 127:
                n = struct.unpack("!Q", self._take(8))[0]
            payload = self._take(n)
            opcode = b0 & 0x0F
            if opcode == 8:
                raise HaError("Home Assistant closed the WebSocket connection")
            if opcode == 9:  # ping
                self.sock.sendall(encode_frame(payload, opcode=10))
                continue
            if opcode in (0, 1, 2):
                data += payload
                if b0 & 0x80:
                    return json.loads(data)

    def authenticate(self, token: str) -> None:
        if self.receive().get("type") != "auth_required":
            raise HaError("Unexpected first WebSocket message from Home Assistant")
        self.send({"type": "auth", "access_token": token})
        if self.receive().get("type") != "auth_ok":
            raise HaError("Home Assistant refused the token")

    def call(self, message: dict):
        message = {**message, "id": self.next_id}
        self.next_id += 1
        self.send(message)
        while True:
            reply = self.receive()
            if reply.get("id") == message["id"] and reply.get("type") == "result":
                if not reply.get("success"):
                    error = reply.get("error") or {}
                    raise HaError(f"{message['type']} failed: {error.get('message', 'unknown error')}")
                return reply.get("result")

    def close(self) -> None:
        try:
            self.sock.close()
        except OSError:
            pass


# ---- Home Assistant ---------------------------------------------------------------------------


class HomeAssistant:
    def __init__(self, settings: Settings, file_explorer: str = DEFAULT_FILE_EXPLORER):
        self.settings = settings
        self.file_explorer = file_explorer
        self.context = None
        if settings.ha_url.startswith("https://") and not settings.verify_tls:
            self.context = ssl.create_default_context()
            self.context.check_hostname = False
            self.context.verify_mode = ssl.CERT_NONE
        self._ingress = ""
        self._session = ""

    # REST
    def http(self, method: str, path: str, body: bytes | None = None, headers: dict | None = None, timeout=60):
        request = urllib.request.Request(self.settings.ha_url + path, data=body, method=method, headers=headers or {})
        try:
            with urllib.request.urlopen(request, timeout=timeout, context=self.context) as response:
                return response.status, response.read()
        except urllib.error.HTTPError as err:
            return err.code, err.read()
        except (urllib.error.URLError, OSError) as err:
            raise HaError(f"Can't reach Home Assistant ({err.__class__.__name__})") from None

    def api(self, method: str, path: str, data: dict | None = None, timeout=60):
        headers = {"Authorization": f"Bearer {self.settings.token}", "Content-Type": "application/json"}
        status, body = self.http(
            method, path, json.dumps(data).encode() if data is not None else None, headers, timeout
        )
        if status in (401, 403):
            raise HaError("Home Assistant refused the token (it must belong to an administrator)")
        if status >= 400:
            raise HaError(f"Home Assistant answered {status} to {path}")
        return json.loads(body or b"null")

    def ws(self, message: dict):
        url = self.settings.ha_url
        socket_ = WebSocket(url, self.settings.verify_tls)
        try:
            socket_.authenticate(self.settings.token)
            return socket_.call(message)
        finally:
            socket_.close()

    def running_version(self) -> str:
        try:
            return str(self.ws({"type": "manifest/get", "integration": "kaptain"}).get("version", ""))
        except HaError:
            return ""

    def check_config(self) -> None:
        result = self.api("POST", "/api/config/core/check_config")
        if result.get("result") != "valid":
            raise HaError(f"Home Assistant's configuration check failed: {str(result.get('errors'))[:300]}")

    def up(self) -> bool:
        try:
            status, _ = self.http(
                "GET", "/api/", headers={"Authorization": f"Bearer {self.settings.token}"}, timeout=10
            )
        except HaError:
            return False
        return status == 200

    def restart(self, timeout: float = 600) -> None:
        print("Restarting Home Assistant...", flush=True)
        try:
            self.api("POST", "/api/services/homeassistant/restart", {}, timeout=30)
        except HaError:
            pass  # the connection may drop as it restarts
        deadline = time.monotonic() + timeout
        went_down = False
        while time.monotonic() < deadline:
            if not self.up():
                went_down = True
            elif went_down:
                return
            time.sleep(5)
        if not went_down:
            raise HaError("Home Assistant didn't restart")
        raise HaError("Home Assistant didn't come back after the restart")

    # File Explorer over ingress
    def files(self, method: str, query: dict, body: bytes | None = None, json_body: dict | None = None):
        if not self._ingress:
            info = self.ws(
                {"type": "supervisor/api", "endpoint": f"/addons/{self.file_explorer}/info", "method": "get"}
            )
            if not info or not info.get("ingress_url"):
                raise HaError(f"The File Explorer app ({self.file_explorer}) isn't installed or has no web UI")
            if info.get("state") != "started":
                raise HaError("The File Explorer app isn't running")
            self._ingress = info["ingress_url"].rstrip("/")
            session = self.api("POST", "/api/hassio/ingress/session")
            self._session = (session.get("data") or session).get("session", "")
            if not self._session:
                raise HaError("Home Assistant gave no ingress session")
        headers = {"Cookie": f"ingress_session={self._session}"}
        if json_body is not None:
            body = json.dumps(json_body).encode()
            headers["Content-Type"] = "application/json"
        path = f"{self._ingress}/api/resources?" + urllib.parse.urlencode({"source": "config", **query})
        status, data = self.http(method, path, body, headers, timeout=120)
        return status, data

    def upload(self, path: str, data: bytes) -> None:
        status, body = self.files("POST", {"path": path, "override": "true"}, body=data)
        if status != 200:
            raise HaError(f"Uploading {path} failed ({status}): {body[:200].decode('utf-8', 'replace')}")

    def move(self, source: str, target: str) -> None:
        item = {"fromSource": "config", "fromPath": source, "toSource": "config", "toPath": target}
        status, body = self.files("PATCH", {}, json_body={"action": "rename", "items": [item]})
        result = json.loads(body or b"{}") if status == 200 else {}
        if status != 200 or result.get("failed"):
            raise HaError(f"Moving {source} to {target} failed ({status})")

    def read(self, path: str) -> bytes:
        query = urllib.parse.urlencode({"source": "config", "file": path})
        status, data = self.http(
            "GET",
            f"{self._ingress}/api/raw?{query}",
            headers={"Cookie": f"ingress_session={self._session}"},
            timeout=120,
        )
        if status != 200:
            raise HaError(f"Reading {path} back failed ({status})")
        return data

    def exists(self, path: str) -> bool:
        return self.files("GET", {"path": path})[0] == 200

    def listing(self, path: str) -> list[str]:
        status, body = self.files("GET", {"path": path})
        if status != 200:
            return []
        return [f["name"] for f in json.loads(body).get("folders", [])]

    def delete(self, path: str) -> None:
        self.files("DELETE", {"path": path})


# ---- Steps ------------------------------------------------------------------------------------


def load(env=None) -> tuple[Settings, str]:
    env = os.environ if env is None else env
    try:
        settings = load_settings(env)
    except ApkError as err:
        raise HaError(str(err)) from None
    raw = {}
    file = settings_file(env)
    if file.is_file():
        raw = json.loads(file.read_text(encoding="utf-8"))
    return settings, env.get("KAPTAIN_FILE_EXPLORER") or raw.get("file_explorer") or DEFAULT_FILE_EXPLORER


def wait_for_version(ha: HomeAssistant, wanted: str, timeout: float = 180) -> str:
    deadline = time.monotonic() + timeout
    while True:
        current = ha.running_version()
        if current == wanted or time.monotonic() > deadline:
            return current
        time.sleep(5)


def prune_backups(ha: HomeAssistant) -> None:
    ours = sorted(n for n in ha.listing(f"{WORK}/backups") if n.startswith("kaptain-") and n.endswith(BACKUP_SUFFIX))
    for name in ours[:-KEEP_BACKUPS]:
        ha.delete(f"{WORK}/backups/{name}")


def deploy(ha: HomeAssistant, files: list[Path] | None = None, stamp: str | None = None) -> str:
    wanted = local_version()
    current = ha.running_version()
    if current == wanted:
        print(f"Home Assistant already runs Kiosk Kaptain {wanted}; nothing to copy.")
        return wanted
    stamp = stamp or time.strftime("%Y%m%d-%H%M%S", time.gmtime())
    staging = f"{WORK}/staging-{wanted}-{stamp}"
    backup = f"{WORK}/backups/kaptain-{current or 'unknown'}-{stamp}{BACKUP_SUFFIX}"
    files = component_files() if files is None else files
    print(f"Uploading {len(files)} files for Kiosk Kaptain {wanted}...", flush=True)
    for file in files:
        ha.upload(f"{staging}/{file.relative_to(COMPONENT).as_posix()}", file.read_bytes())
    for file in files:  # read every file back before anything installed is touched
        if ha.read(f"{staging}/{file.relative_to(COMPONENT).as_posix()}") != file.read_bytes():
            raise HaError(f"{file.name} arrived changed in Home Assistant; nothing was installed")

    had_install = ha.exists(INSTALLED)
    if had_install:
        ha.move(INSTALLED, backup)
    ha.move(staging, INSTALLED)

    def roll_back(restart: bool) -> None:
        print("Rolling back to the previous version...", flush=True)
        ha.move(INSTALLED, f"{WORK}/failed-{wanted}-{stamp}")
        if had_install:
            ha.move(backup, INSTALLED)
        if restart:
            ha.restart()

    try:
        ha.check_config()
    except HaError:
        roll_back(restart=False)
        raise
    ha.restart()
    running = wait_for_version(ha, wanted)
    if running != wanted:
        roll_back(restart=True)
        raise HaError(f"After the restart Home Assistant runs Kiosk Kaptain {running or '(not loaded)'}; rolled back")
    print(f"Home Assistant runs Kiosk Kaptain {wanted} (was {current or 'not installed'}).")
    prune_backups(ha)
    return wanted


def verify(ha: HomeAssistant) -> str:
    wanted = local_version()
    running = ha.running_version()
    if running != wanted:
        raise HaError(f"Home Assistant runs Kiosk Kaptain {running or '(not loaded)'}, expected {wanted}")
    print(f"Home Assistant runs Kiosk Kaptain {wanted}.")
    return wanted


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("mode", choices=("deploy", "verify"))
    args = parser.parse_args(argv)
    try:
        settings, file_explorer = load()
        ha = HomeAssistant(settings, file_explorer)
        (deploy if args.mode == "deploy" else verify)(ha)
    except HaError as err:
        print(f"Home Assistant {args.mode} failed: {err}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())

"""Tests for scripts/kaptain_ha.py (the deploy's Home Assistant step)."""

import json
import struct
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))

import kaptain_ha

WANTED = kaptain_ha.local_version()


class FakeHA:
    """Files live in a dict; versions[i] is what manifest/get answers on the i-th ask (last repeats)."""

    def __init__(self, versions, installed=True, config_ok=True, corrupt=False):
        self.versions = list(versions)
        self.fs = {kaptain_ha.INSTALLED + "/manifest.json": b"old"} if installed else {}
        self.config_ok = config_ok
        self.corrupt = corrupt
        self.log = []
        self.backups = []

    def running_version(self):
        return self.versions.pop(0) if len(self.versions) > 1 else self.versions[0]

    def upload(self, path, data):
        self.fs[path] = b"x" if self.corrupt else data

    def read(self, path):
        return self.fs[path]

    def exists(self, path):
        return any(k.startswith(path + "/") for k in self.fs)

    def move(self, source, target):
        self.log.append(("move", source, target))
        self.fs = {(target + k[len(source) :] if k.startswith(source + "/") else k): v for k, v in self.fs.items()}

    def check_config(self):
        self.log.append(("check",))
        if not self.config_ok:
            raise kaptain_ha.HaError("bad config")

    def restart(self):
        self.log.append(("restart",))

    def listing(self, path):
        return self.backups

    def delete(self, path):
        self.log.append(("delete", path))


FILES = [kaptain_ha.COMPONENT / "manifest.json", kaptain_ha.COMPONENT / "const.py"]


@pytest.fixture(autouse=True)
def no_sleep(monkeypatch):
    monkeypatch.setattr(kaptain_ha.time, "sleep", lambda s: None)


def installed(ha):
    return {k for k in ha.fs if k.startswith(kaptain_ha.INSTALLED + "/")}


def test_component_files_skip_caches():
    files = kaptain_ha.component_files()
    assert kaptain_ha.COMPONENT / "manifest.json" in files
    assert not [f for f in files if "__pycache__" in f.parts or f.suffix == ".pyc"]


def test_deploy_installs_restarts_and_keeps_a_backup():
    ha = FakeHA(["0.1.0", WANTED])
    assert kaptain_ha.deploy(ha, FILES, stamp="T") == WANTED
    assert ha.fs[kaptain_ha.INSTALLED + "/manifest.json"] == FILES[0].read_bytes()
    assert ha.fs["/kaptain_install/backups/kaptain-0.1.0-T-relay/manifest.json"] == b"old"
    assert [e[0] for e in ha.log] == ["move", "move", "check", "restart"]


def test_deploy_skips_when_ha_runs_this_version():
    ha = FakeHA([WANTED])
    kaptain_ha.deploy(ha, FILES, stamp="T")
    assert ha.log == []


def test_failed_config_check_restores_the_old_files_without_restarting():
    ha = FakeHA(["0.1.0"], config_ok=False)
    with pytest.raises(kaptain_ha.HaError, match="bad config"):
        kaptain_ha.deploy(ha, FILES, stamp="T")
    assert ha.fs[kaptain_ha.INSTALLED + "/manifest.json"] == b"old"
    assert ("restart",) not in ha.log


def test_wrong_version_after_restart_rolls_back_and_restarts(monkeypatch):
    monkeypatch.setattr(kaptain_ha, "wait_for_version", lambda ha, wanted: "0.1.0")
    ha = FakeHA(["0.1.0"])
    with pytest.raises(kaptain_ha.HaError, match="rolled back"):
        kaptain_ha.deploy(ha, FILES, stamp="T")
    assert ha.fs[kaptain_ha.INSTALLED + "/manifest.json"] == b"old"
    assert [e[0] for e in ha.log].count("restart") == 2


def test_changed_upload_installs_nothing():
    ha = FakeHA(["0.1.0"], corrupt=True)
    with pytest.raises(kaptain_ha.HaError, match="nothing was installed"):
        kaptain_ha.deploy(ha, FILES, stamp="T")
    assert ha.fs[kaptain_ha.INSTALLED + "/manifest.json"] == b"old"
    assert ha.log == []


def test_first_install_has_no_backup():
    ha = FakeHA(["", WANTED], installed=False)
    kaptain_ha.deploy(ha, FILES, stamp="T")
    assert installed(ha) and not [k for k in ha.fs if "/backups/" in k]


def test_only_the_newest_backups_are_kept():
    ha = FakeHA([WANTED])
    ha.backups = ["kaptain-0.1.0-1-relay", "kaptain-0.2.0-2-relay", "kaptain-0.3.0-3-relay", "kaptain-0.17.1"]
    kaptain_ha.prune_backups(ha)
    assert ha.log == [("delete", "/kaptain_install/backups/kaptain-0.1.0-1-relay")]


def test_verify():
    kaptain_ha.verify(FakeHA([WANTED]))
    with pytest.raises(kaptain_ha.HaError, match="expected"):
        kaptain_ha.verify(FakeHA(["0.1.0"]))


class FakeSocket:
    def __init__(self, incoming):
        self.incoming = incoming
        self.sent = b""

    def recv(self, n):
        out, self.incoming = self.incoming[:n], self.incoming[n:]
        return out

    def sendall(self, data):
        self.sent += data


def server_frame(payload: bytes, opcode=1, final=True):
    n = len(payload)
    head = bytes([(0x80 if final else 0) | opcode])
    head += bytes([n]) if n < 126 else bytes([126]) + struct.pack("!H", n)
    return head + payload


def unmask(frame: bytes) -> bytes:
    n = frame[1] & 0x7F
    offset = 2 if n < 126 else 4
    mask = frame[offset : offset + 4]
    return bytes(b ^ mask[i % 4] for i, b in enumerate(frame[offset + 4 :]))


def test_websocket_frames_round_trip():
    big = json.dumps({"x": "y" * 300}).encode()
    frame = kaptain_ha.encode_frame(big, mask=b"abcd")
    assert frame[1] == 0x80 | 126 and unmask(frame) == big

    ws = kaptain_ha.WebSocket.__new__(kaptain_ha.WebSocket)
    ws.buffer = b""
    ws.next_id = 1
    ws.sock = FakeSocket(
        server_frame(b"", opcode=9)
        + server_frame(b'{"id": 1, "type": "res', final=False)
        + server_frame(b'ult", "success": true, "result": {"version": "1.0"}}', opcode=0)
    )
    assert ws.call({"type": "manifest/get"}) == {"version": "1.0"}
    assert json.loads(unmask(ws.sock.sent[: len(ws.sock.sent) - 6]))["type"] == "manifest/get"

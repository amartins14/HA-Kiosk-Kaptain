"""Tests for the release and app-install steps of scripts/relay_deploy.py."""

import argparse
import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))

import kaptain_apk
import kaptain_release
import relay_deploy

CHANGELOG = """# Changelog

## 0.29.0 / app 0.22.0 (2026-12-17)

### Added
- Something new.

## 0.27.0 (2026-12-17)

- Older.
"""


def test_release_with_app():
    release = kaptain_release.plan(CHANGELOG, "0.29.0", "0.22.0")
    assert release.tag == "v0.29.0"
    assert release.name == "v0.29.0 / app 0.22.0"
    assert release.notes == "### Added\n- Something new."


def test_release_skips_an_unreleased_section():
    release = kaptain_release.plan(
        "## Unreleased\n\n- Tooling.\n\n" + CHANGELOG.split("\n\n", 1)[1], "0.29.0", "0.22.0"
    )
    assert release.tag == "v0.29.0"
    assert "Tooling" not in release.notes


def test_release_integration_only():
    release = kaptain_release.plan("## 0.27.0 (2026-12-17)\n\n- Fix.\n", "0.27.0", "0.21.0")
    assert (release.tag, release.name, release.app) == ("v0.27.0", "v0.27.0", None)


def test_release_app_only():
    release = kaptain_release.plan("## app 0.18.1 (2026-12-10)\n\n- Fix.\n", "0.22.0", "0.18.1")
    assert (release.tag, release.name, release.integration) == ("app-v0.18.1", "app 0.18.1", None)


@pytest.mark.parametrize(
    ("integration", "app", "message"),
    [("0.30.0", "0.22.0", "manifest.json says 0.30.0"), ("0.29.0", "0.23.0", "versionName is 0.23.0")],
)
def test_release_refuses_mismatched_versions(integration, app, message):
    with pytest.raises(kaptain_release.ReleaseError, match=message):
        kaptain_release.plan(CHANGELOG, integration, app)


def test_release_refuses_empty_or_unreadable_section():
    with pytest.raises(kaptain_release.ReleaseError, match="empty"):
        kaptain_release.plan("## 0.29.0 (date)\n\n## 0.28.0\n- x\n", "0.29.0", "0.22.0")
    with pytest.raises(kaptain_release.ReleaseError, match="Can't read"):
        kaptain_release.plan("## Next\n- x\n", "0.29.0", "0.22.0")
    with pytest.raises(kaptain_release.ReleaseError, match="no version section"):
        kaptain_release.plan("# Changelog\n", "0.29.0", "0.22.0")


def test_repository_changelog_matches_versions():
    """The real CHANGELOG's top section names the versions in the source."""
    kaptain_release.plan(
        kaptain_release.CHANGELOG.read_text(encoding="utf-8"),
        kaptain_release.integration_version(),
        kaptain_release.app_version(),
    )


def test_publish_skips_an_existing_tag(monkeypatch, capsys):
    monkeypatch.setattr(kaptain_release, "remote_tag", lambda tag: "abc1234def")
    monkeypatch.setenv("RELAY_REVISION", "abc1234def")
    calls = []
    monkeypatch.setattr(kaptain_release, "run", lambda *a, **k: calls.append(a))
    kaptain_release.publish()
    assert not calls
    assert "already released" in capsys.readouterr().out


def test_publish_refuses_a_revision_not_on_github(monkeypatch):
    monkeypatch.setattr(kaptain_release, "remote_tag", lambda tag: "")
    monkeypatch.setattr(kaptain_release, "on_github", lambda rev: False)
    monkeypatch.setenv("RELAY_REVISION", "abc1234def")
    with pytest.raises(kaptain_release.ReleaseError, match="not on GitHub"):
        kaptain_release.publish()


def test_apk_settings_from_file_and_env(tmp_path):
    file = tmp_path / "deploy.local.json"
    file.write_text(json.dumps({"ha_url": "http://ha.example:8123/", "token": "secret", "verify_tls": "false"}))
    settings = kaptain_apk.load_settings(env={}, file=file)
    assert (settings.ha_url, settings.token, settings.verify_tls) == ("http://ha.example:8123", "secret", False)
    assert "secret" not in repr(settings)
    settings = kaptain_apk.load_settings(env={"KAPTAIN_HA_URL": "http://other:8123"}, file=file)
    assert settings.ha_url == "http://other:8123"


def test_apk_settings_need_home_assistant(tmp_path):
    with pytest.raises(kaptain_apk.ApkError, match="ha_url .*token"):
        kaptain_apk.load_settings(env={}, file=tmp_path / "missing.json")
    assert kaptain_apk.load_settings(env={}, file=tmp_path / "missing.json", need_ha=False).ha_url == ""


class FakeHA:
    """Tablets report versions[i] on the i-th look (the last one repeats)."""

    def __init__(self, *looks):
        self.looks = list(looks)
        self.uploaded = []
        self.installed = []

    def tablets(self):
        return dict(self.looks.pop(0) if len(self.looks) > 1 else self.looks[0])

    def upload(self, apk):
        self.uploaded.append(apk)
        return "io.github.amartins14.kaptain-x.apk"

    def install(self, devices, file):
        self.installed.append((devices, file))
        return {"results": {d: "installing" for d in devices}}


def test_install_skips_when_every_tablet_is_current(monkeypatch):
    ha = FakeHA({"t1": kaptain_apk.local_version()})
    monkeypatch.setattr(kaptain_apk, "build", lambda settings: pytest.fail("built"))
    kaptain_apk.install(kaptain_apk.Settings(), ha=ha)
    assert not ha.uploaded and not ha.installed


def test_install_with_no_tablets_does_nothing(monkeypatch):
    ha = FakeHA({})
    monkeypatch.setattr(kaptain_apk, "build", lambda settings: pytest.fail("built"))
    kaptain_apk.install(kaptain_apk.Settings(), ha=ha)
    assert not ha.installed


def test_install_uploads_and_installs_only_where_needed(monkeypatch):
    wanted = kaptain_apk.local_version()
    ha = FakeHA({"t1": "0.0.1", "t2": wanted, "t3": ""}, {"t1": wanted, "t2": wanted, "t3": wanted})
    monkeypatch.setattr(kaptain_apk, "build", lambda settings: Path("app-debug.apk"))
    kaptain_apk.install(kaptain_apk.Settings(), ha=ha, wait=0)
    assert ha.uploaded == [Path("app-debug.apk")]
    assert ha.installed == [(["t1", "t3"], "io.github.amartins14.kaptain-x.apk")]


def test_install_reuses_a_built_apk(monkeypatch):
    wanted = kaptain_apk.local_version()
    ha = FakeHA({"t1": "0.0.1"}, {"t1": wanted})
    monkeypatch.setattr(kaptain_apk, "build", lambda settings: pytest.fail("built twice"))
    kaptain_apk.install(kaptain_apk.Settings(), Path("built.apk"), ha=ha, wait=0)
    assert ha.uploaded == [Path("built.apk")]


def test_verify_fails_on_the_wrong_version():
    with pytest.raises(kaptain_apk.ApkError, match="1 tablet.* 0.0.1, expected"):
        kaptain_apk.verify(kaptain_apk.Settings(), FakeHA({"t1": "0.0.1"}), wait=0)


def test_tablets_template_reads_home_assistant(monkeypatch):
    sent = []

    def fake_request(self, path, body, content_type, timeout=None):
        sent.append((path, json.loads(body)))
        return b'{"dev1": "0.23.0", "dev2": null}'

    monkeypatch.setattr(kaptain_apk.HomeAssistant, "request", fake_request)
    ha = kaptain_apk.HomeAssistant(kaptain_apk.Settings(ha_url="http://ha", token="t"))
    assert ha.tablets() == {"dev1": "0.23.0", "dev2": ""}
    assert sent[0][0] == "/api/template" and "integration_entities('kaptain')" in sent[0][1]["template"]


def test_deploy_runs_steps_in_order(monkeypatch):
    order = []
    release = kaptain_release.plan(CHANGELOG, "0.29.0", "0.22.0")
    monkeypatch.setattr(relay_deploy.kaptain_release, "publish", lambda: order.append("release") or release)
    monkeypatch.setattr(relay_deploy.kaptain_release, "assets", lambda tag: [])
    monkeypatch.setattr(relay_deploy.kaptain_release, "app_version", lambda: "0.22.0")
    monkeypatch.setattr(
        relay_deploy.kaptain_release, "attach_apk", lambda r, apk, app: order.append(f"attach {apk} {app}")
    )
    monkeypatch.setattr(relay_deploy, "home_assistant", lambda mode: order.append(f"ha {mode}"))
    monkeypatch.setattr(relay_deploy.kaptain_apk, "load_settings", lambda need_ha=True: None)
    monkeypatch.setattr(relay_deploy.kaptain_apk, "build", lambda settings: order.append("build") or "app.apk")
    monkeypatch.setattr(relay_deploy.kaptain_apk, "install", lambda settings, apk=None: order.append(f"app {apk}"))
    assert relay_deploy.main(["deploy"]) == 0
    assert order == ["release", "build", "attach app.apk 0.22.0", "ha deploy", "app app.apk"]


def test_deploy_builds_once_when_the_release_has_its_apk(monkeypatch):
    order = []
    release = kaptain_release.plan(CHANGELOG, "0.29.0", "0.22.0")
    monkeypatch.setattr(relay_deploy.kaptain_release, "publish", lambda: release)
    monkeypatch.setattr(relay_deploy.kaptain_release, "assets", lambda tag: ["kaptain-0.22.0.apk"])
    monkeypatch.setattr(relay_deploy.kaptain_release, "app_version", lambda: "0.22.0")
    monkeypatch.setattr(relay_deploy.kaptain_apk, "build", lambda settings: pytest.fail("built for the release"))
    monkeypatch.setattr(relay_deploy.kaptain_apk, "load_settings", lambda need_ha=True: None)
    monkeypatch.setattr(relay_deploy.kaptain_apk, "install", lambda settings, apk=None: order.append(apk))
    assert relay_deploy.main(["deploy", "--steps", "release,app"]) == 0
    assert order == [None]


def test_attach_apk_uploads_once(monkeypatch, tmp_path):
    release = kaptain_release.plan(CHANGELOG, "0.29.0", "0.22.0")
    apk = tmp_path / "app-debug.apk"
    apk.write_bytes(b"apk")
    calls = []
    monkeypatch.setattr(kaptain_release, "assets", lambda tag: [])
    monkeypatch.setattr(kaptain_release, "run", lambda *args, check=True: calls.append(args))
    assert kaptain_release.attach_apk(release, apk, "0.22.0")
    assert calls[0][:4] == ("gh", "release", "upload", "v0.29.0") and calls[0][4].endswith("kaptain-0.22.0.apk")
    monkeypatch.setattr(kaptain_release, "assets", lambda tag: ["kaptain-0.22.0.apk"])
    assert not kaptain_release.attach_apk(release, apk, "0.22.0")


def test_deploy_stops_at_the_first_failure(monkeypatch):
    def fail():
        raise kaptain_release.ReleaseError("boom")

    monkeypatch.setattr(relay_deploy.kaptain_release, "publish", fail)
    monkeypatch.setattr(relay_deploy, "home_assistant", lambda mode: pytest.fail("ran HA after a failure"))
    assert relay_deploy.main(["deploy"]) == 1


def test_steps_are_validated():
    assert relay_deploy.parse_steps("app, release") == ["app", "release"]
    with pytest.raises(argparse.ArgumentTypeError):
        relay_deploy.parse_steps("ha,nope")


async def test_tablets_template_lists_adopted_tablets(hass, hass_ws_client, setup_entry):
    """The template the app step sends lists each tablet with the app version it reported."""
    from homeassistant.helpers.template import Template

    from .helpers import adopted_tablet

    await adopted_tablet(hass, hass_ws_client)
    await hass.async_block_till_done()
    found = json.loads(Template(kaptain_apk.TABLETS_TEMPLATE, hass).async_render(parse_result=False))
    assert list(found.values()) == ["0.1.0"]


def test_settings_file_can_live_outside_the_repository(tmp_path):
    file = tmp_path / "elsewhere.json"
    file.write_text(json.dumps({"ha_url": "http://ha", "token": "t"}))
    settings = kaptain_apk.load_settings(env={"KAPTAIN_DEPLOY_LOCAL_FILE": str(file)})
    assert (settings.ha_url, settings.token) == ("http://ha", "t")

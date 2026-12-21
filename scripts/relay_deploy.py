"""Kaptain's deploy and verify commands for Relay (or anyone deploying by hand).

    python scripts/relay_deploy.py deploy [--steps release,ha,app]
    python scripts/relay_deploy.py verify [--steps release,ha,app]

deploy runs, in order:

1. release: publish the GitHub release for this revision (scripts/kaptain_release.py).
   Nothing happens when the tag already exists. The app (this checkout's versionName) is
   built and attached to the release as kaptain-<app>.apk if it isn't yet: Home
   Assistant downloads it from there for the panel's wireless installs.
2. ha: copy the integration to Home Assistant through its File Explorer app, check the
   configuration and restart it, rolling back if HA doesn't load it (scripts/kaptain_ha.py).
3. app: install this checkout's app through Home Assistant on every tablet that runs another
   version (upload to Kiosk Kaptain, then kaptain.install_app; no ADB)
   (scripts/kaptain_apk.py).

verify fails unless GitHub has the release, Home Assistant runs this checkout's
integration, and the tablet runs this checkout's app.

Settings and credentials come from environment variables or the git-ignored
deploy.local.json; see docs/DEVELOPMENT.md. Relay sets RELAY_REVISION to the revision
it deploys.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import kaptain_apk
import kaptain_ha
import kaptain_release

ROOT = Path(__file__).resolve().parent.parent
STEPS = ("release", "ha", "app")


class StepError(Exception):
    pass


def home_assistant(mode: str) -> None:
    settings, file_explorer = kaptain_ha.load()
    ha_ = kaptain_ha.HomeAssistant(settings, file_explorer)
    (kaptain_ha.deploy if mode == "deploy" else kaptain_ha.verify)(ha_)


def deploy(steps: list[str]) -> None:
    apk = None
    if "release" in steps:
        print("== GitHub release", flush=True)
        release = kaptain_release.publish()
        app = kaptain_release.app_version()
        if kaptain_release.apk_asset(app) not in kaptain_release.assets(release.tag):
            apk = kaptain_apk.build(kaptain_apk.load_settings(need_ha=False))
            kaptain_release.attach_apk(release, apk, app)
    if "ha" in steps:
        print("== Home Assistant", flush=True)
        home_assistant("deploy")
    if "app" in steps:
        print("== Tablet app", flush=True)
        kaptain_apk.install(kaptain_apk.load_settings(), apk)


def verify(steps: list[str]) -> None:
    if "release" in steps:
        release = kaptain_release.plan(
            kaptain_release.CHANGELOG.read_text(encoding="utf-8"),
            kaptain_release.integration_version(),
            kaptain_release.app_version(),
        )
        if not kaptain_release.released(release.tag):
            raise StepError(f"GitHub has no published release {release.tag}")
        asset = kaptain_release.apk_asset(kaptain_release.app_version())
        if asset not in kaptain_release.assets(release.tag):
            raise StepError(f"{release.tag} doesn't carry {asset}")
        print(f"GitHub has release {release.name}.")
    if "ha" in steps:
        home_assistant("verify")
    if "app" in steps:
        kaptain_apk.verify(kaptain_apk.load_settings())


def parse_steps(value: str) -> list[str]:
    steps = [s.strip() for s in value.split(",") if s.strip()]
    unknown = [s for s in steps if s not in STEPS]
    if unknown or not steps:
        raise argparse.ArgumentTypeError(f"steps are a comma-separated list of {', '.join(STEPS)}")
    return steps


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("mode", choices=("deploy", "verify"))
    parser.add_argument("--steps", type=parse_steps, default=list(STEPS), help="default: release,ha,app")
    args = parser.parse_args(argv)
    try:
        (deploy if args.mode == "deploy" else verify)(args.steps)
    except (StepError, kaptain_release.ReleaseError, kaptain_apk.ApkError, kaptain_ha.HaError) as err:
        print(f"{args.mode.capitalize()} failed: {err}", file=sys.stderr)
        return 1
    print(f"{args.mode.capitalize()} finished.")
    return 0


if __name__ == "__main__":
    sys.exit(main())

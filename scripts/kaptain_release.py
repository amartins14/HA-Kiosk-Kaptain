"""Publish the GitHub release for the checked-out revision (standard library + gh CLI).

The release follows the top section of CHANGELOG.md:

- ``## 0.29.0 / app 0.22.0 (date)`` -> tag ``v0.29.0``, name ``v0.29.0 / app 0.22.0``
- ``## 0.27.0 (date)``              -> tag ``v0.27.0``, name ``v0.27.0``
- ``## app 0.18.1 (date)``          -> tag ``app-v0.18.1``, name ``app 0.18.1``

The body is that section's text. The versions in the heading must match
custom_components/kaptain/manifest.json and the app's versionName.

Running it again is safe: when the tag already exists on GitHub nothing is published.

Every release also carries the app it goes with (the checkout's versionName) as
``kaptain-<app>.apk`` (``attach_apk``), integration-only releases included. Home Assistant's integration downloads it from there, so the panel can
install and update the app on tablets over Wi-Fi.
The revision (RELAY_REVISION, else HEAD) must already be on GitHub, because the tag is
created there by ``gh release create --target``.

    python scripts/kaptain_release.py [--dry-run]
"""

from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
import tempfile
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
MANIFEST = ROOT / "custom_components" / "kaptain" / "manifest.json"
GRADLE = ROOT / "android" / "app" / "build.gradle.kts"
CHANGELOG = ROOT / "CHANGELOG.md"

_VERSION = r"\d+\.\d+\.\d+"
_HEADING = re.compile(
    rf"^##\s+(?:(?P<integration>{_VERSION})(?:\s*/\s*app\s+(?P<app_with>{_VERSION}))?"
    rf"|app\s+(?P<app_only>{_VERSION}))\b"
)


_UNRELEASED = re.compile(r"^##\s+unreleased\b", re.IGNORECASE)


class ReleaseError(Exception):
    """A failure with a message that is safe to show."""


@dataclass(frozen=True)
class Release:
    tag: str
    name: str
    notes: str
    integration: str | None
    app: str | None


def integration_version(manifest: Path = MANIFEST) -> str:
    return str(json.loads(manifest.read_text(encoding="utf-8"))["version"])


def app_version(gradle: Path = GRADLE) -> str:
    match = re.search(r'versionName\s*=\s*"([^"]+)"', gradle.read_text(encoding="utf-8"))
    if not match:
        raise ReleaseError(f"No versionName in {gradle.name}")
    return match.group(1)


def top_section(changelog: str) -> tuple[str, str]:
    """The first released ``## `` heading of the changelog and the text under it.

    An ``## Unreleased`` section (notes for the next version) is skipped.
    """
    lines = changelog.splitlines()
    start = next((i for i, line in enumerate(lines) if line.startswith("## ") and not _UNRELEASED.match(line)), None)
    if start is None:
        raise ReleaseError("CHANGELOG.md has no version section")
    end = next((i for i in range(start + 1, len(lines)) if lines[i].startswith("## ")), len(lines))
    return lines[start], "\n".join(lines[start + 1 : end]).strip()


def plan(changelog: str, integration: str, app: str) -> Release:
    """Work out the release from the changelog's top section and the source versions."""
    heading, notes = top_section(changelog)
    match = _HEADING.match(heading)
    if not match:
        raise ReleaseError(f"Can't read the version from the CHANGELOG heading: {heading!r}")
    released_integration = match.group("integration")
    released_app = match.group("app_with") or match.group("app_only")
    if released_integration and released_integration != integration:
        raise ReleaseError(f"CHANGELOG's top section is {released_integration} but manifest.json says {integration}")
    if released_app and released_app != app:
        raise ReleaseError(f"CHANGELOG's top section is app {released_app} but versionName is {app}")
    if not notes:
        raise ReleaseError(f"CHANGELOG section {heading!r} is empty")
    if released_integration:
        tag = "v" + released_integration
        name = tag + (f" / app {released_app}" if released_app else "")
    else:
        tag = "app-v" + released_app
        name = "app " + released_app
    return Release(tag, name, notes, released_integration, released_app)


def run(*args: str, check: bool = True) -> subprocess.CompletedProcess:
    try:
        result = subprocess.run(args, check=False, cwd=ROOT, capture_output=True, text=True, encoding="utf-8")
    except OSError as err:
        raise ReleaseError(f"{args[0]} is not installed or not on PATH") from err
    if check and result.returncode:
        detail = (result.stderr or result.stdout).strip().splitlines()[-1:] or ["no output"]
        raise ReleaseError(f"{' '.join(args[:3])} failed: {detail[0]}")
    return result


def remote_tag(tag: str) -> str:
    """The commit the tag points to on GitHub, or "" when it doesn't exist."""
    out = run("git", "ls-remote", "origin", f"refs/tags/{tag}", f"refs/tags/{tag}^{{}}").stdout
    lines = [line.split() for line in out.splitlines() if line.strip()]
    peeled = [sha for sha, ref in lines if ref.endswith("^{}")]
    return (peeled or [sha for sha, _ in lines] or [""])[0]


def on_github(revision: str) -> bool:
    branch = run("git", "ls-remote", "--symref", "origin", "HEAD").stdout
    match = re.search(r"ref: refs/heads/(\S+)\s+HEAD", branch)
    default = match.group(1) if match else "main"
    run("git", "fetch", "-q", "origin", default)
    return run("git", "merge-base", "--is-ancestor", revision, "FETCH_HEAD", check=False).returncode == 0


def publish(dry_run: bool = False) -> Release:
    release = plan(CHANGELOG.read_text(encoding="utf-8"), integration_version(), app_version())
    revision = os.environ.get("RELAY_REVISION") or run("git", "rev-parse", "HEAD").stdout.strip()
    existing = remote_tag(release.tag)
    if existing:
        note = "" if existing.startswith(revision[:7]) else f" (at {existing[:7]}, deploying {revision[:7]})"
        print(f"{release.tag} is already released{note}; nothing to publish.")
        return release
    if not on_github(revision):
        raise ReleaseError(f"{revision[:7]} is not on GitHub's default branch yet; merge it first")
    if dry_run:
        print(f"Would publish {release.name!r} as {release.tag} at {revision[:7]}.")
        return release
    with tempfile.NamedTemporaryFile("w", suffix=".md", delete=False, encoding="utf-8") as notes:
        notes.write(release.notes + "\n")
    try:
        run(
            "gh",
            "release",
            "create",
            release.tag,
            "--target",
            revision,
            "--title",
            release.name,
            "--notes-file",
            notes.name,
        )
    finally:
        os.unlink(notes.name)
    print(f"Published {release.name} as {release.tag} at {revision[:7]}.")
    return release


def apk_asset(app: str) -> str:
    """The release asset's name for an app version (the integration looks for it)."""
    return f"kaptain-{app}.apk"


def assets(tag: str) -> list[str]:
    result = run("gh", "release", "view", tag, "--json", "assets", check=False)
    if result.returncode:
        return []
    return [a.get("name", "") for a in json.loads(result.stdout or "{}").get("assets", [])]


def attach_apk(release: Release, apk: Path, app: str, dry_run: bool = False) -> bool:
    """Upload the built app (version [app]) to the release, unless it is there already."""
    name = apk_asset(app)
    if name in assets(release.tag):
        print(f"{release.tag} already carries {name}.")
        return False
    if dry_run:
        print(f"Would attach {apk.name} to {release.tag} as {name}.")
        return True
    with tempfile.TemporaryDirectory() as folder:
        named = Path(folder) / name
        named.write_bytes(apk.read_bytes())
        run("gh", "release", "upload", release.tag, str(named))
    print(f"Attached {name} to {release.tag}.")
    return True


def released(tag: str) -> bool:
    """True when GitHub has a published (not draft) release for the tag."""
    result = run("gh", "release", "view", tag, "--json", "isDraft", check=False)
    return result.returncode == 0 and not json.loads(result.stdout or "{}").get("isDraft", True)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--dry-run", action="store_true", help="show what would be published")
    args = parser.parse_args(argv)
    try:
        publish(args.dry_run)
    except ReleaseError as err:
        print(f"Release failed: {err}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())

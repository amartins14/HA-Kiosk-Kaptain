"""Per-tablet desired state: defaults, validation, merging and the PIN hash.

HA owns one settings document per tablet. Admins change it with partial patches; every
change bumps the tablet's revision and is pushed to the tablet, which applies the whole
document and reports which revision it applied.
"""

from __future__ import annotations

import copy
import hashlib
import secrets
from typing import Any

import voluptuous as vol

PATH = vol.All(str, vol.Length(min=1, max=256), vol.Match(r"^/[^\s]*$"))
TIME = vol.All(str, vol.Match(r"^([01]\d|2[0-3]):[0-5]\d$"))
LEVEL = vol.All(int, vol.Range(min=0, max=100))
PACKAGE = vol.All(str, vol.Match(r"^[A-Za-z][A-Za-z0-9_]*(\.[A-Za-z][A-Za-z0-9_]*)+$"), vol.Length(max=128))
PIN = vol.All(str, vol.Match(r"^\d{4,8}$"))

KIOSK_MODES = ("off", "launcher", "locked")

DEFAULTS: dict[str, Any] = {
    # Which page the tablet shows, and whether it goes back there after someone taps away.
    # return_after: seconds without a touch before returning; 0 = stay where they left it.
    "dashboard": {"path": "/", "return_after": 0},
    # Brightness timeline: each step holds a level (percent) for some seconds, showing the
    # dashboard or the screensaver (HA's clock card, and a weather card, over it until the
    # next touch or motion); after the last step the screen turns off (off_after) or stays
    # at the last step.
    "screen": {
        "schedule": [
            {"level": 100, "seconds": 60, "screensaver": False},
            {"level": 40, "seconds": 120, "screensaver": False},
            {"level": 10, "seconds": 300, "screensaver": False},
        ],
        "off_after": False,
        "wake_on_touch": True,
        "wake_on_motion": True,
        "night": {"enabled": False, "start": "23:00", "end": "06:30", "max_level": 5},
        # The screensaver's weather card. None: the first weather entity, if any.
        "screensaver": {"weather_entity": None},
    },
    # off: normal app; launcher: Kaptain is the Home app; locked: Lock Task (pinning
    # without Device Owner). allow_packages may appear over the lock (e.g. an assistant).
    # hide_sidebar / hide_toolbar: hide HA's sidebar (with its menu button) and the
    # dashboard's toolbar inside the app only (0.22.0; before, one hide_navigation for both).
    # adb: keep Android debugging (ADB) on (True) or off (False), for installing apps over
    # USB or Wi-Fi; None leaves it as it is. Needs Kaptain as Device Owner (app 0.22.0+).
    "kiosk": {
        "mode": "off",
        "hide_sidebar": False,
        "hide_toolbar": False,
        "allow_packages": [],
        "adb": None,
        "pin_hash": None,
        "pin_salt": None,
    },
    "motion": {"enabled": False, "sensitivity": 50, "cooldown": 10},
    # Camera mode: Off (enabled False: the camera is not used at all, so no motion
    # either), Motion only (enabled, not security: motion detection, plus the panel's
    # preview and snapshots for checking it) or Security (enabled and security: streams
    # continuously into the HA camera entity). Frames are pushed to viewers as they come.
    # Stream: resolution "WxH" from the sizes the tablet reports (None: longest side 640),
    # JPEG quality, and the most frames per second sent. Orientation: "screen" (frames turn
    # with the screen) or a fixed "landscape" / "portrait" shape. Rotation corrects how
    # the camera is mounted, on top of that.
    "camera": {"enabled": False, "security": False, "rotation": 0, "orientation": "screen", "resolution": None, "quality": 65,
               "max_fps": 15},
    # Voice: the tablet is a Home Assistant voice satellite (an Assist satellite entity).
    # Off: the microphone is never used. Wake word: one the app reports (None: only the
    # Talk button and the on-screen microphone start a conversation). Button: show a
    # microphone button on the screen.
    # Volume: the loudness of answers and announcements in percent (None: leave the
    # tablet's own volume as it is). Sounds: a short tone when the tablet starts listening
    # and another when it has heard you and is working on the answer (app 0.10.0+).
    # Stop word: while an answer or announcement plays, listen on the device for "stop"
    # (app 0.13.0+). Off by default: it opens the microphone during announcements too.
    # Wake sensitivity: how readily the wake word wakes the tablet (app 0.20.0+). "normal"
    # uses the model's own threshold (or a custom word's chosen one); "low" and "lowest"
    # make the tablet more sure before it wakes, for fewer wakes from TV, music or
    # conversation, at the cost of sometimes needing to repeat the word.
    # Noise reduction: 0 (off) to 4, how strongly steady background noise is removed from
    # what speech to text hears (done in Home Assistant; any app version).
    "voice": {"enabled": False, "wake_word": None, "button": True, "volume": None, "sounds": True, "stop_word": False, "follow_up": False,
              "wake_sensitivity": "normal", "noise_reduction": 0},
}

WAKE_SENSITIVITIES = ("normal", "low", "lowest")

STEP = vol.Schema(
    {
        vol.Required("level"): LEVEL,
        vol.Required("seconds"): vol.All(int, vol.Range(min=1, max=86400)),
        vol.Optional("screensaver", default=False): bool,
    }
)

CONFIG_SCHEMA = vol.Schema(
    {
        vol.Required("dashboard"): {
            vol.Required("path"): PATH,
            vol.Required("return_after"): vol.All(int, vol.Range(min=0, max=86400)),
        },
        vol.Required("screen"): {
            vol.Required("schedule"): vol.All([STEP], vol.Length(min=1, max=6)),
            vol.Required("off_after"): bool,
            vol.Required("wake_on_touch"): bool,
            vol.Required("wake_on_motion"): bool,
            vol.Required("night"): {
                vol.Required("enabled"): bool,
                vol.Required("start"): TIME,
                vol.Required("end"): TIME,
                vol.Required("max_level"): LEVEL,
            },
            vol.Required("screensaver"): {
                vol.Required("weather_entity"): vol.Any(None, vol.Match(r"^weather\.[a-z0-9_]+$")),
            },
        },
        vol.Required("kiosk"): {
            vol.Required("mode"): vol.In(KIOSK_MODES),
            vol.Required("hide_sidebar"): bool,
            vol.Required("hide_toolbar"): bool,
            vol.Required("allow_packages"): vol.All([PACKAGE], vol.Length(max=10)),
            vol.Required("adb"): vol.Any(None, bool),
            vol.Required("pin_hash"): vol.Any(None, vol.Match(r"^[0-9a-f]{64}$")),
            vol.Required("pin_salt"): vol.Any(None, vol.Match(r"^[0-9a-f]{32}$")),
        },
        vol.Required("motion"): {
            vol.Required("enabled"): bool,
            vol.Required("sensitivity"): vol.All(int, vol.Range(min=1, max=100)),
            vol.Required("cooldown"): vol.All(int, vol.Range(min=2, max=600)),
        },
        vol.Required("camera"): {
            vol.Required("enabled"): bool,
            vol.Required("security"): bool,
            vol.Required("rotation"): vol.In((0, 90, 180, 270)),
            vol.Required("orientation"): vol.In(("screen", "landscape", "portrait")),
            vol.Required("resolution"): vol.Any(None, vol.Match(r"^[1-9][0-9]{1,4}x[1-9][0-9]{1,4}$")),
            vol.Required("quality"): vol.All(int, vol.Range(min=10, max=100)),
            vol.Required("max_fps"): vol.All(int, vol.Range(min=1, max=60)),
        },
        vol.Required("voice"): {
            vol.Required("enabled"): bool,
            vol.Required("wake_word"): vol.Any(None, vol.Match(r"^[a-z0-9_]{1,40}$")),
            vol.Required("button"): bool,
            vol.Required("volume"): vol.Any(None, vol.All(int, vol.Range(min=0, max=100))),
            vol.Required("sounds"): bool,
            vol.Required("stop_word"): bool,
            vol.Required("follow_up"): bool,
            vol.Required("wake_sensitivity"): vol.In(WAKE_SENSITIVITIES),
            vol.Required("noise_reduction"): vol.All(int, vol.Range(min=0, max=4)),
        },
    }
)

# What admins may send in a patch: any subset of the sections above, plus a plain "pin"
# in kiosk (hashed here, never stored or pushed as text; None removes it).
PATCH_SCHEMA = vol.Schema(
    {
        vol.Optional("dashboard"): dict,
        vol.Optional("screen"): dict,
        vol.Optional("kiosk"): dict,
        vol.Optional("motion"): dict,
        vol.Optional("camera"): dict,
        vol.Optional("voice"): dict,
    }
)


class InvalidSettings(vol.Invalid):
    """A patch that would produce an invalid settings document."""


# Settings that existed in earlier versions and are now dropped when read ("a.b": nested).
RETIRED: dict[str, tuple[str, ...]] = {
    "camera": ("fps",),
    "screen.screensaver": ("enabled", "after"),
    "kiosk": ("hide_navigation",),
}


def drop_retired(stored: dict[str, Any] | None) -> dict[str, Any]:
    """A copy of stored settings without retired keys."""
    cleaned = copy.deepcopy(stored or {})
    for path, keys in RETIRED.items():
        section: Any = cleaned
        for part in path.split("."):
            section = section.get(part) if isinstance(section, dict) else None
        if isinstance(section, dict):
            for key in keys:
                section.pop(key, None)
    return cleaned


def migrate(stored: dict[str, Any] | None) -> dict[str, Any]:
    """Stored settings made consistent with the camera modes.

    Motion detection uses the camera, so it needs the camera on: settings from earlier
    versions with the camera off but motion on become Motion only (what they did). A
    screensaver from 0.5.0 (on after a delay) becomes the last schedule step's screensaver.
    Hide navigation from before 0.22.0 becomes hide sidebar and hide toolbar.
    """
    old_saver = ((stored or {}).get("screen") or {}).get("screensaver") or {}
    old_kiosk = (stored or {}).get("kiosk") or {}
    cleaned = drop_retired(stored)
    if isinstance(old_kiosk.get("hide_navigation"), bool):
        kiosk = cleaned.setdefault("kiosk", {})
        kiosk.setdefault("hide_sidebar", old_kiosk["hide_navigation"])
        kiosk.setdefault("hide_toolbar", old_kiosk["hide_navigation"])
    if old_saver.get("enabled") is True:
        steps = copy.deepcopy(effective(cleaned)["screen"]["schedule"])
        if not any(step.get("screensaver") for step in steps):
            steps[-1]["screensaver"] = True
            cleaned.setdefault("screen", {})["schedule"] = steps
    current = effective(cleaned)
    if current["motion"]["enabled"] and not current["camera"]["enabled"]:
        cleaned.setdefault("camera", {})["enabled"] = True
    return cleaned


def effective(stored: dict[str, Any] | None) -> dict[str, Any]:
    """Defaults with the tablet's stored settings on top (stored values always win)."""
    return deep_merge(copy.deepcopy(DEFAULTS), drop_retired(stored))


def deep_merge(base: dict[str, Any], patch: dict[str, Any]) -> dict[str, Any]:
    """Merge patch into base. Dicts merge recursively; lists and values replace."""
    for key, value in patch.items():
        if isinstance(value, dict) and isinstance(base.get(key), dict):
            deep_merge(base[key], value)
        else:
            base[key] = copy.deepcopy(value)
    return base


def apply_patch(stored: dict[str, Any] | None, patch: dict[str, Any]) -> dict[str, Any]:
    """Return the new stored settings after a patch, validated as a whole."""
    patch = copy.deepcopy(PATCH_SCHEMA(patch))
    kiosk = patch.get("kiosk")
    if kiosk is not None:
        if {"pin_hash", "pin_salt"} & set(kiosk):
            raise InvalidSettings("Set the PIN with 'pin', not its hash")
        if "pin" in kiosk:
            pin = kiosk.pop("pin")
            if pin is None:
                kiosk["pin_hash"] = kiosk["pin_salt"] = None
            else:
                try:
                    PIN(pin)
                except vol.Invalid as err:
                    raise InvalidSettings("The PIN must be 4 to 8 digits") from err
                kiosk["pin_salt"] = secrets.token_hex(16)
                kiosk["pin_hash"] = pin_hash(pin, kiosk["pin_salt"])
    merged = drop_retired(deep_merge(drop_retired(stored), patch))
    if patch.get("camera", {}).get("enabled") is False:
        # Turning the camera off turns motion detection off with it.
        merged.setdefault("motion", {})["enabled"] = False
    merged = migrate(merged)
    try:
        CONFIG_SCHEMA(effective(merged))
    except vol.Invalid as err:
        raise InvalidSettings(str(err), path=err.path) from err
    return merged


def pin_hash(pin: str, salt: str) -> str:
    """SHA-256 of salt + PIN. The tablet checks a typed PIN the same way, offline."""
    return hashlib.sha256((salt + pin).encode()).hexdigest()


def for_admin(config: dict[str, Any]) -> dict[str, Any]:
    """Settings as shown in the panel: the PIN hash is replaced by has_pin."""
    shown = copy.deepcopy(config)
    kiosk = shown["kiosk"]
    kiosk["has_pin"] = bool(kiosk.pop("pin_hash"))
    kiosk.pop("pin_salt")
    return shown

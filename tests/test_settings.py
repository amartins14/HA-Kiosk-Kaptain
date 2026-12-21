"""Settings documents: defaults, patches, validation and the PIN."""

import pytest

from custom_components.kaptain.settings import (
    DEFAULTS,
    InvalidSettings,
    apply_patch,
    effective,
    for_admin,
    migrate,
    pin_hash,
)


def test_defaults_are_valid_and_patches_merge():
    assert effective({}) == DEFAULTS
    stored = apply_patch({}, {"dashboard": {"path": "/lovelace/example"}})
    assert stored == {"dashboard": {"path": "/lovelace/example"}}
    stored = apply_patch(stored, {"dashboard": {"return_after": 300}, "motion": {"enabled": True}})
    settings = effective(stored)
    assert settings["dashboard"] == {"path": "/lovelace/example", "return_after": 300}
    assert settings["motion"]["enabled"] is True
    assert settings["screen"] == DEFAULTS["screen"]


def test_lists_replace_and_are_validated():
    stored = apply_patch({}, {"screen": {"schedule": [{"level": 50, "seconds": 30}]}})
    assert effective(stored)["screen"]["schedule"] == [{"level": 50, "seconds": 30}]
    with pytest.raises(InvalidSettings):
        apply_patch({}, {"screen": {"schedule": []}})
    with pytest.raises(InvalidSettings):
        apply_patch({}, {"screen": {"schedule": [{"level": 150, "seconds": 30}]}})


@pytest.mark.parametrize(
    "patch",
    [
        {"dashboard": {"path": "lovelace"}},
        {"dashboard": {"path": "/a b"}},
        {"kiosk": {"mode": "fortress"}},
        {"kiosk": {"allow_packages": ["not a package"]}},
        {"kiosk": {"adb": "yes"}},
        {"screen": {"night": {"start": "25:00"}}},
        {"screen": {"schedule": [{"level": 10, "seconds": 60, "screensaver": "yes"}]}},
        {"screen": {"screensaver": {"weather_entity": "sensor.my_temperature"}}},
        {"camera": {"security": "yes"}},
        {"camera": {"rotation": 45}},
        {"camera": {"resolution": "big"}},
        {"camera": {"orientation": "sideways"}},
        {"camera": {"quality": 5}},
        {"camera": {"max_fps": 0}},
        {"motion": {"unknown": 1}},
        {"unknown": {}},
    ],
)
def test_invalid_patches_are_refused(patch):
    with pytest.raises((InvalidSettings, Exception)):
        apply_patch({}, patch)


def test_screensaver_is_a_schedule_step():
    steps = [{"level": 40, "seconds": 60}, {"level": 10, "seconds": 300, "screensaver": True}]
    stored = apply_patch({}, {"screen": {"schedule": steps, "screensaver": {"weather_entity": "weather.my_home"}}})
    screen = effective(stored)["screen"]
    assert screen["schedule"] == steps
    assert screen["screensaver"] == {"weather_entity": "weather.my_home"}


def test_screensaver_from_0_5_0_becomes_the_last_step():
    old = {"screen": {"screensaver": {"enabled": True, "after": 300, "weather_entity": None}}}
    migrated = migrate(old)
    schedule = effective(migrated)["screen"]["schedule"]
    assert [step.get("screensaver", False) for step in schedule] == [False, False, True]
    assert migrated["screen"]["screensaver"] == {"weather_entity": None}
    # Turned off, it just goes away.
    off = migrate({"screen": {"screensaver": {"enabled": False, "after": 60, "weather_entity": None}}})
    assert off == {"screen": {"screensaver": {"weather_entity": None}}}
    assert migrate(migrated) == migrated


def test_stream_settings_default_to_the_old_fixed_stream_and_can_be_set():
    camera = effective({})["camera"]
    assert (camera["resolution"], camera["quality"], camera["max_fps"]) == (None, 65, 15)
    stored = apply_patch({}, {"camera": {"resolution": "1616x1212", "quality": 95, "max_fps": 30}})
    camera = effective(stored)["camera"]
    assert (camera["resolution"], camera["quality"], camera["max_fps"]) == ("1616x1212", 95, 30)
    assert effective({})["camera"]["orientation"] == "screen"
    assert effective(apply_patch({}, {"camera": {"orientation": "landscape"}}))["camera"]["orientation"] == "landscape"
    # Back to the default size.
    assert effective(apply_patch(stored, {"camera": {"resolution": None}}))["camera"]["resolution"] is None


def test_retired_fps_setting_is_dropped():
    stored = {"camera": {"enabled": True, "fps": 3}}
    assert "fps" not in effective(stored)["camera"]
    assert effective(stored)["camera"]["enabled"] is True
    assert apply_patch(stored, {"camera": {"security": True}}) == {"camera": {"enabled": True, "security": True}}
    # An older panel that still sends fps is accepted; the value is not kept.
    assert apply_patch({}, {"camera": {"fps": 30}}) == {"camera": {}}


def test_pin_hash_matches_tablet_reference():
    # Same vector as the Android PinTest: both sides must agree.
    assert pin_hash("2468", "00112233445566778899aabbccddeeff") == (
        "accbc08e9277700880cd444acb5e0ba92279bd9d2696120b1b5ee8913c13a3f5"
    )


def test_pin_is_hashed_and_hidden():
    stored = apply_patch({}, {"kiosk": {"pin": "2468"}})
    kiosk = effective(stored)["kiosk"]
    assert "pin" not in kiosk
    assert kiosk["pin_hash"] == pin_hash("2468", kiosk["pin_salt"])
    shown = for_admin(effective(stored))["kiosk"]
    assert shown["has_pin"] is True
    assert "pin_hash" not in shown and "pin_salt" not in shown

    cleared = apply_patch(stored, {"kiosk": {"pin": None}})
    assert for_admin(effective(cleared))["kiosk"]["has_pin"] is False

    with pytest.raises(InvalidSettings):
        apply_patch({}, {"kiosk": {"pin": "12"}})
    with pytest.raises(InvalidSettings):
        apply_patch({}, {"kiosk": {"pin_hash": "0" * 64, "pin_salt": "0" * 32}})


def test_motion_needs_the_camera():
    # Turning motion on also turns the camera on (Motion only).
    stored = apply_patch({}, {"motion": {"enabled": True}})
    assert effective(stored)["camera"]["enabled"] is True
    assert effective(stored)["camera"]["security"] is False
    # Turning the camera off turns motion off with it: Off is fully off.
    stored = apply_patch(stored, {"camera": {"enabled": False}})
    assert effective(stored)["motion"]["enabled"] is False
    assert effective(stored)["camera"]["enabled"] is False
    # Even when the same patch asks for motion.
    stored = apply_patch(stored, {"camera": {"enabled": False}, "motion": {"enabled": True}})
    assert effective(stored)["motion"]["enabled"] is False


def test_old_camera_off_with_motion_migrates_to_motion_only():
    old = {"motion": {"enabled": True}, "camera": {"enabled": False, "fps": 5}}
    assert migrate(old) == {"motion": {"enabled": True}, "camera": {"enabled": True}}
    # Already consistent settings are left as they are.
    assert migrate({"camera": {"enabled": True, "security": True}}) == {"camera": {"enabled": True, "security": True}}
    assert migrate({}) == {}


def test_old_hide_navigation_becomes_hide_sidebar_and_toolbar():
    migrated = migrate({"kiosk": {"mode": "locked", "hide_navigation": True}})
    assert migrated == {"kiosk": {"mode": "locked", "hide_sidebar": True, "hide_toolbar": True}}
    assert migrate({"kiosk": {"hide_navigation": False}}) == {"kiosk": {"hide_sidebar": False, "hide_toolbar": False}}
    kiosk = effective(apply_patch({}, {"kiosk": {"hide_sidebar": True}}))["kiosk"]
    assert (kiosk["hide_sidebar"], kiosk["hide_toolbar"]) == (True, False)
    assert "hide_navigation" not in kiosk


def test_adb_is_left_alone_until_chosen():
    assert effective({})["kiosk"]["adb"] is None
    assert effective(apply_patch({}, {"kiosk": {"adb": True}}))["kiosk"]["adb"] is True
    stored = apply_patch({"kiosk": {"adb": True}}, {"kiosk": {"adb": None}})
    assert effective(stored)["kiosk"]["adb"] is None

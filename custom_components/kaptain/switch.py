"""Switches: screen on/off, motion detection, security camera and ADB."""

from __future__ import annotations

from typing import Any

from homeassistant.components.switch import SwitchEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .entity import KaptainEntity, async_setup_tablet_entities


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddEntitiesCallback) -> None:
    await async_setup_tablet_entities(
        hass, entry, async_add_entities,
        lambda reg, iid: (ScreenSwitch(reg, iid), MotionDetectionSwitch(reg, iid), SecurityCameraSwitch(reg, iid), AdbSwitch(reg, iid)),
    )


class ScreenSwitch(KaptainEntity, SwitchEntity):
    """The tablet's screen. On wakes it and restarts the brightness schedule; off turns it
    off until the next touch, motion or wake."""

    key = "screen"

    @property
    def is_on(self) -> bool | None:
        return self.state_data.get("screen", {}).get("on")

    async def async_turn_on(self, **kwargs: Any) -> None:
        await self.run_action("wake")

    async def async_turn_off(self, **kwargs: Any) -> None:
        await self.run_action("screen_off")


class MotionDetectionSwitch(KaptainEntity, SwitchEntity):
    key = "motion_detection"
    needs_online = False
    _attr_entity_category = EntityCategory.CONFIG

    @property
    def is_on(self) -> bool | None:
        return self.tablet.settings["motion"]["enabled"] if self.tablet else None

    async def async_turn_on(self, **kwargs: Any) -> None:
        self.registry.async_configure(self.installation_id, {"motion": {"enabled": True}})

    async def async_turn_off(self, **kwargs: Any) -> None:
        self.registry.async_configure(self.installation_id, {"motion": {"enabled": False}})


class SecurityCameraSwitch(KaptainEntity, SwitchEntity):
    """Camera mode Security: stream continuously into the HA camera entity. Turning it
    off sets the camera to Motion only."""

    key = "security_camera"
    needs_online = False
    _attr_entity_category = EntityCategory.CONFIG

    @property
    def is_on(self) -> bool | None:
        if not self.tablet:
            return None
        camera = self.tablet.settings["camera"]
        return camera["enabled"] and camera["security"]

    async def async_turn_on(self, **kwargs: Any) -> None:
        self.registry.async_configure(self.installation_id, {"camera": {"enabled": True, "security": True}})

    async def async_turn_off(self, **kwargs: Any) -> None:
        self.registry.async_configure(self.installation_id, {"camera": {"security": False}, "motion": {"enabled": True}})


class AdbSwitch(KaptainEntity, SwitchEntity):
    """Keep Android debugging (ADB) on, for installing apps; off keeps it off. Unknown
    until chosen: the tablet's own setting is left alone. Needs Device Owner."""

    key = "adb"
    needs_online = False
    _attr_entity_category = EntityCategory.CONFIG

    @property
    def is_on(self) -> bool | None:
        return self.tablet.settings["kiosk"]["adb"] if self.tablet else None

    async def async_turn_on(self, **kwargs: Any) -> None:
        self.registry.async_configure(self.installation_id, {"kiosk": {"adb": True}})

    async def async_turn_off(self, **kwargs: Any) -> None:
        self.registry.async_configure(self.installation_id, {"kiosk": {"adb": False}})

"""Buttons: reload the dashboard, capture the screen; with Voice on, Talk."""

from __future__ import annotations

from homeassistant.components.button import ButtonDeviceClass, ButtonEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import EntityCategory, Platform
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .entity import KaptainEntity, async_setup_tablet_entities, async_setup_voice_entities


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddEntitiesCallback) -> None:
    await async_setup_tablet_entities(
        hass, entry, async_add_entities, lambda reg, iid: (ReloadButton(reg, iid), CaptureButton(reg, iid))
    )
    await async_setup_voice_entities(hass, entry, async_add_entities, Platform.BUTTON, lambda reg, iid: [TalkButton(reg, iid)])


class ReloadButton(KaptainEntity, ButtonEntity):
    key = "reload"
    _attr_device_class = ButtonDeviceClass.RESTART

    async def async_press(self) -> None:
        await self.run_action("reload")


class CaptureButton(KaptainEntity, ButtonEntity):
    """Capture what the screen shows into the Screen capture image."""

    key = "capture"
    _attr_entity_category = EntityCategory.DIAGNOSTIC

    async def async_press(self) -> None:
        await self.run_action("capture_screen")


class TalkButton(KaptainEntity, ButtonEntity):
    """Start a conversation on the tablet, as if someone said its wake word."""

    key = "talk"

    async def async_press(self) -> None:
        satellite = self.runtime.satellite
        if satellite is None or not satellite.async_listen():
            raise HomeAssistantError(f"{self.tablet.display_name if self.tablet else 'Tablet'} is not listening for voice")

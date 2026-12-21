"""Image: the latest capture of what the tablet's screen shows."""

from __future__ import annotations

from datetime import datetime

from homeassistant.components.image import ImageEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .entity import KaptainEntity, async_setup_tablet_entities


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddEntitiesCallback) -> None:
    await async_setup_tablet_entities(
        hass, entry, async_add_entities, lambda reg, iid: (ScreenCaptureImage(hass, reg, iid),)
    )


class ScreenCaptureImage(KaptainEntity, ImageEntity):
    """Updated by the Capture screen button, the panel or the kaptain.capture_screen action.
    Kept in memory only (lost on restart)."""

    key = "screen_capture"
    needs_online = False
    _attr_content_type = "image/jpeg"

    def __init__(self, hass: HomeAssistant, registry, installation_id: str) -> None:
        KaptainEntity.__init__(self, registry, installation_id)
        ImageEntity.__init__(self, hass)
        self._attr_unique_id = f"{installation_id}_{self.key}"

    @property
    def image_last_updated(self) -> datetime | None:
        return self.runtime.screen_captured_at

    async def async_image(self) -> bytes | None:
        return self.runtime.screen_capture

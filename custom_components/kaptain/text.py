"""Text: the dashboard path a tablet shows."""

from __future__ import annotations

from homeassistant.components.text import TextEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .entity import KaptainEntity, async_setup_tablet_entities
from .settings import InvalidSettings


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddEntitiesCallback) -> None:
    await async_setup_tablet_entities(hass, entry, async_add_entities, lambda reg, iid: (DashboardText(reg, iid),))


class DashboardText(KaptainEntity, TextEntity):
    """Assigned dashboard path, e.g. /lovelace/my-dashboard. Works while the tablet is offline:
    it moves there when it reconnects."""

    key = "dashboard"
    needs_online = False
    _attr_native_max = 256
    _attr_pattern = r"^/\S*$"

    @property
    def native_value(self) -> str | None:
        return self.tablet.settings["dashboard"]["path"] if self.tablet else None

    async def async_set_value(self, value: str) -> None:
        try:
            self.registry.async_configure(self.installation_id, {"dashboard": {"path": value}})
        except InvalidSettings as err:
            raise HomeAssistantError(f"Not a valid dashboard path: {value}") from err

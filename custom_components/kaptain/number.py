"""Number: screen brightness (held until the next touch or motion restarts the schedule)."""

from __future__ import annotations

from homeassistant.components.number import NumberEntity, NumberMode
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import PERCENTAGE
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .entity import KaptainEntity, async_setup_tablet_entities


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddEntitiesCallback) -> None:
    await async_setup_tablet_entities(hass, entry, async_add_entities, lambda reg, iid: (BrightnessNumber(reg, iid),))


class BrightnessNumber(KaptainEntity, NumberEntity):
    """Current screen brightness. Setting it wakes the screen at that level; the brightness
    schedule takes over again at the next touch or motion."""

    key = "brightness"
    _attr_native_min_value = 1
    _attr_native_max_value = 100
    _attr_native_step = 1
    _attr_native_unit_of_measurement = PERCENTAGE
    _attr_mode = NumberMode.SLIDER

    @property
    def native_value(self) -> int | None:
        screen = self.state_data.get("screen", {})
        if not screen:
            return None
        return screen.get("level") if screen.get("on") else 0

    async def async_set_native_value(self, value: float) -> None:
        await self.run_action("wake", {"level": max(1, min(100, round(value)))})

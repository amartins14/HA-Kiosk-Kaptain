"""Sensors: battery and the page the tablet shows."""

from __future__ import annotations

from homeassistant.components.sensor import SensorDeviceClass, SensorEntity, SensorStateClass
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import PERCENTAGE, EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .entity import KaptainEntity, async_setup_tablet_entities


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddEntitiesCallback) -> None:
    await async_setup_tablet_entities(
        hass, entry, async_add_entities, lambda reg, iid: (BatterySensor(reg, iid), PageSensor(reg, iid))
    )


class BatterySensor(KaptainEntity, SensorEntity):
    key = "battery"
    _attr_device_class = SensorDeviceClass.BATTERY
    _attr_state_class = SensorStateClass.MEASUREMENT
    _attr_native_unit_of_measurement = PERCENTAGE

    @property
    def native_value(self) -> int | None:
        return self.state_data.get("battery", {}).get("level")


class PageSensor(KaptainEntity, SensorEntity):
    """The page currently shown (path within HA)."""

    key = "page"
    _attr_entity_category = EntityCategory.DIAGNOSTIC

    @property
    def native_value(self) -> str | None:
        return self.state_data.get("page")

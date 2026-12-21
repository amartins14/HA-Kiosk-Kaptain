"""Binary sensors: online, motion, charging, ADB over Wi-Fi."""

from __future__ import annotations

from typing import Any

from homeassistant.components.binary_sensor import BinarySensorDeviceClass, BinarySensorEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .entity import KaptainEntity, async_setup_tablet_entities


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddEntitiesCallback) -> None:
    await async_setup_tablet_entities(
        hass, entry, async_add_entities,
        lambda reg, iid: (OnlineSensor(reg, iid), MotionSensor(reg, iid), ChargingSensor(reg, iid), AdbWifiSensor(reg, iid)),
    )


class OnlineSensor(KaptainEntity, BinarySensorEntity):
    """On while the tablet holds an open control connection."""

    key = "online"
    needs_online = False
    _attr_device_class = BinarySensorDeviceClass.CONNECTIVITY

    @property
    def is_on(self) -> bool:
        return self.registry.is_online(self.installation_id)


class MotionSensor(KaptainEntity, BinarySensorEntity):
    """Motion seen by the tablet's front camera (feature: motion detection)."""

    key = "motion"
    _attr_device_class = BinarySensorDeviceClass.MOTION

    @property
    def available(self) -> bool:
        return super().available and bool(self.tablet and self.tablet.settings["motion"]["enabled"])

    @property
    def is_on(self) -> bool:
        return self.runtime.motion


class ChargingSensor(KaptainEntity, BinarySensorEntity):
    """Whether the tablet is on its charger."""

    key = "charging"
    _attr_device_class = BinarySensorDeviceClass.BATTERY_CHARGING
    _attr_entity_category = EntityCategory.DIAGNOSTIC

    @property
    def is_on(self) -> bool | None:
        return self.state_data.get("battery", {}).get("charging")


class AdbWifiSensor(KaptainEntity, BinarySensorEntity):
    """Whether ADB answers on its network port (app 0.22.0+). Off after a restart until
    `adb tcpip` is run once over USB."""

    key = "adb_wifi"
    _attr_device_class = BinarySensorDeviceClass.CONNECTIVITY
    _attr_entity_category = EntityCategory.DIAGNOSTIC

    @property
    def available(self) -> bool:
        return super().available and "adb" in self.state_data

    @property
    def is_on(self) -> bool | None:
        return self.state_data.get("adb", {}).get("wifi_listening")

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        adb = self.state_data.get("adb", {})
        return {"port": adb.get("wifi_port"), "debugging": adb.get("enabled")}

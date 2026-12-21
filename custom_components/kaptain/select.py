"""Selects: kiosk mode (off, Home app, locked); with Voice on, the Assist pipeline and how
long a pause ends the speech (HA's standard voice satellite selectors)."""

from __future__ import annotations

from homeassistant.components.assist_pipeline.select import AssistPipelineSelect, VadSensitivitySelect
from homeassistant.components.select import SelectEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import EntityCategory, Platform
from homeassistant.core import HomeAssistant
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .const import DOMAIN
from .entity import KaptainEntity, async_setup_tablet_entities, async_setup_voice_entities
from .settings import KIOSK_MODES


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddEntitiesCallback) -> None:
    await async_setup_tablet_entities(hass, entry, async_add_entities, lambda reg, iid: (KioskModeSelect(reg, iid),))
    await async_setup_voice_entities(
        hass, entry, async_add_entities, Platform.SELECT,
        lambda reg, iid: [TabletPipelineSelect(hass, iid), TabletVadSelect(hass, iid)],
    )


class TabletPipelineSelect(AssistPipelineSelect):
    """Which Assist pipeline the tablet uses (Preferred: HA's preferred one)."""

    _attr_has_entity_name = True

    def __init__(self, hass: HomeAssistant, installation_id: str) -> None:
        super().__init__(hass, DOMAIN, installation_id)
        self._attr_device_info = DeviceInfo(identifiers={(DOMAIN, installation_id)})


class TabletVadSelect(VadSensitivitySelect):
    """How long a pause ends what the user says."""

    _attr_has_entity_name = True

    def __init__(self, hass: HomeAssistant, installation_id: str) -> None:
        super().__init__(hass, installation_id)
        self._attr_device_info = DeviceInfo(identifiers={(DOMAIN, installation_id)})


class KioskModeSelect(KaptainEntity, SelectEntity):
    key = "kiosk_mode"
    needs_online = False
    _attr_options = list(KIOSK_MODES)
    _attr_entity_category = EntityCategory.CONFIG

    @property
    def current_option(self) -> str | None:
        return self.tablet.settings["kiosk"]["mode"] if self.tablet else None

    async def async_select_option(self, option: str) -> None:
        self.registry.async_configure(self.installation_id, {"kiosk": {"mode": option}})

"""Actions (services) that target tablets by device or area and return each result."""

from __future__ import annotations

import asyncio
from typing import Any

import voluptuous as vol

from homeassistant.core import HomeAssistant, ServiceCall, ServiceResponse, SupportsResponse
from homeassistant.exceptions import HomeAssistantError, ServiceValidationError
from homeassistant.helpers import config_validation as cv, device_registry as dr, entity_registry as er

from .apps import FILE_NAME, async_install
from .const import DOMAIN, STATUS_ADOPTED
from .registry import TabletRegistry
from .settings import PATH

TARGET = {
    vol.Optional("device_id"): vol.All(cv.ensure_list, [cv.string]),
    vol.Optional("area_id"): vol.All(cv.ensure_list, [cv.string]),
    vol.Optional("entity_id"): cv.comp_entity_ids,
    vol.Optional("floor_id"): vol.All(cv.ensure_list, [cv.string]),
    vol.Optional("label_id"): vol.All(cv.ensure_list, [cv.string]),
}

SERVICES: dict[str, tuple[str, vol.Schema]] = {
    "navigate": ("navigate", vol.Schema({**TARGET, vol.Required("path"): PATH})),
    "reload_page": ("reload", vol.Schema(TARGET)),
    "wake": ("wake", vol.Schema({**TARGET, vol.Optional("level"): vol.All(int, vol.Range(min=1, max=100))})),
    "screen_off": ("screen_off", vol.Schema(TARGET)),
    "capture_screen": ("capture_screen", vol.Schema(TARGET)),
    "camera_snapshot": ("camera_snapshot", vol.Schema(TARGET)),
}


def _tablets_for(hass: HomeAssistant, registry: TabletRegistry, call: ServiceCall) -> list[str]:
    """Installation IDs of the adopted tablets a call targets (devices and areas)."""
    devices = dr.async_get(hass)
    wanted_devices = set(call.data.get("device_id", []))
    wanted_areas = set(call.data.get("area_id", []))
    entities = er.async_get(hass)
    for entity_id in call.data.get("entity_id", []):
        if (entry := entities.async_get(entity_id)) and entry.device_id:
            wanted_devices.add(entry.device_id)
    ids = []
    for device in dr.async_entries_for_config_entry(devices, registry.entry_id):
        if device.id not in wanted_devices and device.area_id not in wanted_areas:
            continue
        for domain, installation_id in device.identifiers:
            tablet = registry.tablets.get(installation_id) if domain == DOMAIN else None
            if tablet and tablet.status == STATUS_ADOPTED:
                ids.append(installation_id)
    return ids


def async_register_services(hass: HomeAssistant) -> None:
    """Register kaptain.* actions."""

    def _make(action: str):
        async def _handle(call: ServiceCall) -> ServiceResponse:
            registry: TabletRegistry | None = hass.data.get(DOMAIN)
            if registry is None:
                raise ServiceValidationError("Kiosk Kaptain is not set up")
            ids = _tablets_for(hass, registry, call)
            if not ids:
                raise ServiceValidationError("No Kiosk Kaptain tablets in the target")
            params: dict[str, Any] = {k: call.data[k] for k in ("path", "level") if k in call.data}
            results = await asyncio.gather(*(registry.async_action(i, action, params) for i in ids))
            return {
                "results": {
                    registry.tablets[i].display_name: r.get("error") or r.get("result") for i, r in zip(ids, results)
                }
            }

        return _handle

    async def _install(call: ServiceCall) -> ServiceResponse:
        registry: TabletRegistry | None = hass.data.get(DOMAIN)
        if registry is None:
            raise ServiceValidationError("Kiosk Kaptain is not set up")
        ids = _tablets_for(hass, registry, call)
        if not ids:
            raise ServiceValidationError("No Kiosk Kaptain tablets in the target")
        try:
            results = await async_install(hass, registry, ids, call.data["file"])
        except HomeAssistantError as err:
            raise ServiceValidationError(str(err)) from err
        return {"results": {registry.tablets[i].display_name: r.get("error") or r.get("result") for i, r in results.items()}}

    hass.services.async_register(
        DOMAIN, "install_app", _install,
        schema=vol.Schema({**TARGET, vol.Required("file"): vol.All(str, vol.Match(FILE_NAME.pattern))}),
        supports_response=SupportsResponse.OPTIONAL,
    )

    for name, (action, schema) in SERVICES.items():
        hass.services.async_register(
            DOMAIN, name, _make(action), schema=schema, supports_response=SupportsResponse.OPTIONAL
        )

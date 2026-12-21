"""Shared entity base and the per-tablet platform setup helper."""

from __future__ import annotations

from collections.abc import Callable, Iterable
from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, callback
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.dispatcher import async_dispatcher_connect
from homeassistant.helpers.entity import Entity
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .const import DOMAIN, SIGNAL_TABLET_ADOPTED, SIGNAL_TABLET_REMOVED, SIGNAL_TABLET_UPDATED, STATUS_ADOPTED
from .registry import Runtime, Tablet, TabletRegistry


async def async_setup_tablet_entities(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
    factory: Callable[[TabletRegistry, str], Iterable[Entity]],
) -> None:
    """Add the factory's entities for every adopted tablet, now and when one is adopted.

    A tablet that is rejected or removed loses its device (and so its entities); adopting
    it again adds them back.
    """
    registry: TabletRegistry = hass.data[DOMAIN]
    added: set[str] = set()

    @callback
    def _add(installation_id: str) -> None:
        tablet = registry.tablets.get(installation_id)
        if tablet is None or tablet.status != STATUS_ADOPTED or installation_id in added:
            return
        added.add(installation_id)
        async_add_entities(list(factory(registry, installation_id)))

    @callback
    def _removed(installation_id: str) -> None:
        added.discard(installation_id)

    for installation_id in list(registry.tablets):
        _add(installation_id)
    entry.async_on_unload(async_dispatcher_connect(hass, SIGNAL_TABLET_ADOPTED, _add))
    entry.async_on_unload(async_dispatcher_connect(hass, SIGNAL_TABLET_REMOVED, _removed))


def voice_wanted(registry: TabletRegistry, installation_id: str) -> bool:
    """Voice entities exist only for adopted tablets with Voice on."""
    tablet = registry.tablets.get(installation_id)
    return bool(tablet and tablet.status == STATUS_ADOPTED and tablet.settings["voice"]["enabled"])


async def async_setup_voice_entities(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
    platform: str,
    factory: Callable[[TabletRegistry, str], list[Entity]],
) -> None:
    """Add a platform's voice entities for tablets with Voice on; remove them when it is
    turned off (their unique ids come from the factory's entities)."""
    registry: TabletRegistry = hass.data[DOMAIN]
    entities = er.async_get(hass)
    added: dict[str, list[str]] = {}

    @callback
    def _sync() -> None:
        for installation_id in list(registry.tablets):
            wanted = voice_wanted(registry, installation_id)
            if wanted and installation_id not in added:
                new = factory(registry, installation_id)
                added[installation_id] = [entity.unique_id for entity in new if entity.unique_id]
                async_add_entities(new)
            elif not wanted and installation_id in added:
                for unique_id in added.pop(installation_id):
                    if entity_id := entities.async_get_entity_id(platform, DOMAIN, unique_id):
                        entities.async_remove(entity_id)
        for installation_id in list(added):
            if installation_id not in registry.tablets:
                added.pop(installation_id, None)

    _sync()
    entry.async_on_unload(registry.async_listen_changes(_sync))


class KaptainEntity(Entity):
    """One value of one tablet; follows that tablet's updates."""

    _attr_has_entity_name = True
    _attr_should_poll = False
    key: str = ""
    needs_online = True  # Unavailable while the tablet is disconnected.

    def __init__(self, registry: TabletRegistry, installation_id: str) -> None:
        self.registry = registry
        self.installation_id = installation_id
        self._attr_unique_id = f"{installation_id}_{self.key}"
        self._attr_translation_key = self.key
        self._attr_device_info = DeviceInfo(identifiers={(DOMAIN, installation_id)})

    @property
    def tablet(self) -> Tablet | None:
        return self.registry.tablets.get(self.installation_id)

    @property
    def runtime(self) -> Runtime:
        return self.registry.rt(self.installation_id)

    @property
    def state_data(self) -> dict[str, Any]:
        """The tablet's last reported state."""
        return self.runtime.state

    @property
    def available(self) -> bool:
        tablet = self.tablet
        if tablet is None or tablet.status != STATUS_ADOPTED:
            return False
        return not self.needs_online or self.registry.is_online(self.installation_id)

    async def async_added_to_hass(self) -> None:
        self.async_on_remove(
            async_dispatcher_connect(
                self.hass, SIGNAL_TABLET_UPDATED.format(self.installation_id), self.async_write_ha_state
            )
        )

    async def run_action(self, action: str, params: dict[str, Any] | None = None) -> None:
        """Run an action on this tablet; raise a readable error if it did not succeed."""
        result = await self.registry.async_action(self.installation_id, action, params)
        if result.get("result") != "ok":
            reason = result.get("error") or result.get("result")
            raise HomeAssistantError(f"{self.tablet.display_name if self.tablet else 'Tablet'}: {action} {reason}")

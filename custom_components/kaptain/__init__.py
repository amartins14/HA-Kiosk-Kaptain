"""Kiosk Kaptain: kiosk fleet manager for Home Assistant."""

from __future__ import annotations

from pathlib import Path

from aiohttp import web

from homeassistant.components import frontend, panel_custom
from homeassistant.components.http import HomeAssistantView, StaticPathConfig
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import EVENT_HOMEASSISTANT_STARTED, EVENT_HOMEASSISTANT_STOP, Platform
from homeassistant.core import Event, HomeAssistant, callback
from homeassistant.helpers import config_validation as cv, entity_registry as er
from homeassistant.helpers.start import async_at_started
from homeassistant.helpers.typing import ConfigType

from .const import AUTH_CALLBACK_PATH, DOMAIN, PANEL_URL, RETIRED_ENTITY_KEYS, STATIC_URL, VERSION
from .apps import AppFileView, AppUploadView, async_fetch_bundled
from .camera import CameraSnapshotView, CameraStreamView
from .registry import TabletRegistry, ha_status
from .remote import ScreenStreamView
from .services import async_register_services
from .websocket import async_register_commands

PLATFORMS = [
    Platform.ASSIST_SATELLITE,
    Platform.BINARY_SENSOR,
    Platform.BUTTON,
    Platform.CAMERA,
    Platform.IMAGE,
    Platform.NUMBER,
    Platform.SELECT,
    Platform.SENSOR,
    Platform.SWITCH,
    Platform.TEXT,
]
CONFIG_SCHEMA = cv.config_entry_only_config_schema(DOMAIN)

_CALLBACK_PAGE = """<!doctype html>
<html><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Kiosk Kaptain</title>
<style>body{font-family:system-ui,sans-serif;background:#111418;color:#e8eaed;display:grid;place-items:center;height:100vh;margin:0}</style>
</head><body><p>Signed in. You can return to the Kiosk Kaptain app.</p></body></html>"""


class AuthCallbackView(HomeAssistantView):
    """Login redirect target.

    The tablet app intercepts this URL before it loads; this page is only a fallback
    so the redirect never shows an HA error. It never reads or echoes the code.
    """

    url = AUTH_CALLBACK_PATH
    name = "kaptain:auth_callback"
    requires_auth = False

    async def get(self, request: web.Request) -> web.Response:
        """Show a short confirmation."""
        return web.Response(
            text=_CALLBACK_PAGE,
            content_type="text/html",
            headers={"Cache-Control": "no-store", "Referrer-Policy": "no-referrer"},
        )


async def async_setup(hass: HomeAssistant, config: ConfigType) -> bool:
    """Register the HTTP view, panel files and WebSocket commands once per HA run."""
    hass.http.register_view(AuthCallbackView())
    hass.http.register_view(CameraStreamView())
    hass.http.register_view(CameraSnapshotView())
    hass.http.register_view(ScreenStreamView())
    hass.http.register_view(AppUploadView())
    hass.http.register_view(AppFileView())
    await hass.http.async_register_static_paths(
        [StaticPathConfig(STATIC_URL, str(Path(__file__).parent / "frontend"), False)]
    )
    async_register_commands(hass)
    async_register_services(hass)

    @callback
    def _tell_tablets(event: Event) -> None:
        # Tablets cover the dashboard while HA restarts and reload it once HA is running,
        # so it never shows cards whose integrations had not loaded yet.
        if (registry := hass.data.get(DOMAIN)) is not None:
            registry.async_broadcast(ha_status(hass))

    hass.bus.async_listen(EVENT_HOMEASSISTANT_STARTED, _tell_tablets)
    hass.bus.async_listen(EVENT_HOMEASSISTANT_STOP, _tell_tablets)
    return True


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Load the tablet registry, entity platforms and the admin fleet panel."""
    registry = TabletRegistry(hass, entry.entry_id)
    await registry.async_load()
    hass.data[DOMAIN] = registry

    @callback
    def _fetch_app(_hass: HomeAssistant) -> None:
        # The Kiosk Kaptain APK for this version, for wireless installs (from GitHub).
        entry.async_create_background_task(hass, async_fetch_bundled(hass), "kaptain fetch app")

    entry.async_on_unload(async_at_started(hass, _fetch_app))
    _async_remove_retired_entities(hass, entry)
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    await panel_custom.async_register_panel(
        hass,
        webcomponent_name="kaptain-panel",
        frontend_url_path=PANEL_URL,
        sidebar_title="Kiosk Kaptain",
        sidebar_icon="mdi:tablet-dashboard",
        module_url=f"{STATIC_URL}/panel.js?v={VERSION}",
        require_admin=True,
        config={"version": VERSION},
    )
    return True


def _async_remove_retired_entities(hass: HomeAssistant, entry: ConfigEntry) -> None:
    """Remove entities from earlier versions that no longer exist (RETIRED_ENTITY_KEYS).

    Anything else stays: deleting a registry entry loses its entity ID and the user's changes.
    """
    entities = er.async_get(hass)
    for entity in er.async_entries_for_config_entry(entities, entry.entry_id):
        key = entity.unique_id.partition("_")[2]
        if (entity.domain, key) in RETIRED_ENTITY_KEYS:
            entities.async_remove(entity.entity_id)


async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Unload. Commands stay registered but answer `not_loaded`."""
    frontend.async_remove_panel(hass, PANEL_URL)
    unloaded = await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
    if unloaded and (registry := hass.data.pop(DOMAIN, None)):
        await registry.async_flush()
    return unloaded

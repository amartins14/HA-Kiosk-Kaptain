"""Tablet registry: the integration's record of every tablet, its desired settings and its
live state, plus the one control channel to each connected tablet."""

from __future__ import annotations

import asyncio
import time
import uuid
from collections.abc import Callable
from dataclasses import asdict, dataclass, field
from datetime import datetime
from typing import Any

from homeassistant.core import CoreState, HomeAssistant, callback
from homeassistant.helpers import device_registry as dr, entity_registry as er
from homeassistant.helpers.dispatcher import async_dispatcher_send
from homeassistant.helpers.storage import Store
from homeassistant.util import dt as dt_util

from . import settings as tablet_settings
from .voice_log import VoiceLog
from .wake_words import WakeWords
from .const import (
    ACTION_TIMEOUT,
    DOMAIN,
    ENTITY_KEYS,
    PREVIEW_LEASE,
    REMOTE_LEASE,
    SIGNAL_FRAME,
    SIGNAL_SCREEN_FRAME,
    SIGNAL_TABLET_ADOPTED,
    SIGNAL_TABLET_REMOVED,
    SIGNAL_TABLET_UPDATED,
    STATUS_ADOPTED,
    STATUS_PENDING,
    STATUS_REJECTED,
    STORAGE_KEY,
    STORAGE_VERSION,
)

UNSET: Any = object()
"""Marker for 'leave unchanged' where None is a meaningful value (no area)."""

BOOT_ID = uuid.uuid4().hex
"""Changes when Home Assistant restarts (not when the integration reloads), so a tablet
that reconnects can tell that its dashboard was loaded from a previous HA run."""


def ha_status(hass: HomeAssistant) -> dict[str, str]:
    """Home Assistant's own state for the tablets: starting, running or stopping."""
    if hass.state is CoreState.running:
        state = "running"
    elif hass.state in (CoreState.not_running, CoreState.starting):
        state = "starting"
    else:
        state = "stopping"
    return {"kind": "ha", "state": state, "boot": BOOT_ID}



class TabletBoundToOtherUser(Exception):
    """An installation ID tried to register under a different HA user."""


@dataclass
class Tablet:
    """One tablet installation (persisted)."""

    installation_id: str
    user_id: str
    status: str = STATUS_PENDING
    name: str | None = None
    manufacturer: str | None = None
    model: str | None = None
    android_version: str | None = None
    sdk: int | None = None
    app_version: str | None = None
    first_seen: str = field(default_factory=lambda: dt_util.utcnow().isoformat())
    last_seen: str | None = None
    config: dict[str, Any] = field(default_factory=dict)  # Stored settings (patches merged).
    revision: int = 0  # Bumped on every settings change.

    @property
    def display_name(self) -> str:
        """Name shown in HA."""
        return self.name or " ".join(p for p in (self.manufacturer, self.model) if p) or "Tablet"

    @property
    def settings(self) -> dict[str, Any]:
        """Effective settings: defaults plus stored values."""
        return tablet_settings.effective(self.config)


@dataclass
class Runtime:
    """What HA knows about a tablet right now (memory only)."""

    channel: Callable[[dict[str, Any]], None] | None = None
    connections: int = 0
    state: dict[str, Any] = field(default_factory=dict)
    reported_at: datetime | None = None
    motion: bool = False
    pending: dict[str, asyncio.Future] = field(default_factory=dict)
    screen_capture: bytes | None = None
    screen_captured_at: datetime | None = None
    camera_frame: bytes | None = None
    camera_frame_at: datetime | None = None
    preview_until: float = 0.0
    # Fleet camera view: stream for the lease even if the camera mode is Off or Motion
    # only. Never stored; it ends by itself when the viewer stops renewing it.
    override_until: float = 0.0
    # The tablet's Assist satellite entity while its Voice setting is on.
    satellite: Any = None
    # Remote control: the tablet streams its screen while the lease lasts (renewed while
    # an administrator watches) and takes taps, swipes and keys from the panel.
    remote_until: float = 0.0
    remote_viewers: int = 0
    screen_frame: bytes | None = None
    screen_frame_at: datetime | None = None


class TabletRegistry:
    """Persists tablets, pushes their settings and carries actions to them."""

    def __init__(self, hass: HomeAssistant, entry_id: str) -> None:
        self.hass = hass
        self.entry_id = entry_id
        self._store: Store[dict[str, Any]] = Store(hass, STORAGE_VERSION, STORAGE_KEY)
        self.tablets: dict[str, Tablet] = {}
        self.runtime: dict[str, Runtime] = {}
        self._change_listeners: set[Callable[[], None]] = set()
        self.voice_log = VoiceLog(hass)
        self.wake_words = WakeWords(hass)
        self.wake_words.async_listen(self._async_push_wake_words_all)

    async def async_load(self) -> None:
        """Load tablets from storage."""
        await self.voice_log.async_load()
        await self.wake_words.async_load()
        data = await self._store.async_load() or {}
        known = Tablet.__dataclass_fields__
        for raw in data.get("tablets", []):
            tablet = Tablet(**{k: v for k, v in raw.items() if k in known})
            migrated = tablet_settings.migrate(tablet.config)
            if migrated != (tablet.config or {}):
                tablet.config = migrated
                tablet.revision += 1
                self._async_save()
            self.tablets[tablet.installation_id] = tablet

    def _data(self) -> dict[str, Any]:
        return {"tablets": [asdict(t) for t in self.tablets.values()]}

    @callback
    def _async_save(self) -> None:
        self._store.async_delay_save(self._data, 1)

    async def async_flush(self) -> None:
        """Write pending changes now (on unload)."""
        await self._store.async_save(self._data())
        await self.voice_log.async_flush()
        await self.wake_words.async_flush()

    def rt(self, installation_id: str) -> Runtime:
        """Runtime state for a tablet (created on first use)."""
        return self.runtime.setdefault(installation_id, Runtime())

    # ---- Tablet side ---------------------------------------------------------

    @callback
    def async_register(self, installation_id: str, user_id: str, info: dict[str, Any]) -> Tablet:
        """Create or update a tablet from its register message."""
        tablet = self.tablets.get(installation_id)
        if tablet is None:
            tablet = Tablet(installation_id=installation_id, user_id=user_id)
            self.tablets[installation_id] = tablet
        elif tablet.user_id != user_id:
            raise TabletBoundToOtherUser
        for key in ("manufacturer", "model", "android_version", "sdk", "app_version"):
            if key in info:
                setattr(tablet, key, info[key])
        tablet.last_seen = dt_util.utcnow().isoformat()
        self._async_save()
        if tablet.status == STATUS_ADOPTED:
            self._async_update_device(tablet)
        self._async_notify(installation_id)
        return tablet

    @callback
    def async_attach(self, installation_id: str, send: Callable[[dict[str, Any]], None]) -> Callable[[], None]:
        """Make `send` the control channel to this tablet while its connection lasts.

        The newest connection wins. Status, settings, stream and action messages all go
        through it. Returns the detach callback for when the connection closes.
        """
        runtime = self.rt(installation_id)
        runtime.channel = send
        runtime.connections += 1
        tablet = self.tablets.get(installation_id)
        if tablet and tablet.status == STATUS_ADOPTED:
            self._async_push_settings(tablet)
            self._async_push_stream(installation_id)
            self._async_push_wake_words(tablet)
            if self.remote_active(installation_id):
                self._async_push_remote(installation_id)
        self._async_notify(installation_id)

        @callback
        def _detach() -> None:
            runtime.connections = max(0, runtime.connections - 1)
            if runtime.channel is send:
                runtime.channel = None
            if runtime.connections == 0:
                runtime.motion = False
                for future in runtime.pending.values():
                    if not future.done():
                        future.set_result({"result": "offline"})
                runtime.pending.clear()
            if tablet := self.tablets.get(installation_id):
                tablet.last_seen = dt_util.utcnow().isoformat()
                self._async_save()
            self._async_notify(installation_id)

        return _detach

    def is_online(self, installation_id: str) -> bool:
        """Return True while the tablet has an open control connection."""
        runtime = self.runtime.get(installation_id)
        return bool(runtime and runtime.connections)

    @callback
    def async_report(self, installation_id: str, state: dict[str, Any]) -> None:
        """The tablet's current state (applied revision, page, screen, battery, ...)."""
        runtime = self.rt(installation_id)
        runtime.state = state
        runtime.reported_at = dt_util.utcnow()
        if "motion" in state and isinstance(state["motion"], dict):
            runtime.motion = bool(state["motion"].get("active"))
        self._async_notify(installation_id)

    @callback
    def async_event(self, installation_id: str, event: str) -> None:
        """A discrete event from the tablet."""
        runtime = self.rt(installation_id)
        if event == "motion_started":
            runtime.motion = True
        elif event == "motion_stopped":
            runtime.motion = False
        self._async_notify(installation_id)

    @callback
    def async_action_result(self, installation_id: str, action_id: str, result: dict[str, Any]) -> bool:
        """Resolve a pending action. Returns False for unknown or expired actions."""
        future = self.rt(installation_id).pending.pop(action_id, None)
        if future is None or future.done():
            return False
        future.set_result(result)
        return True

    @callback
    def async_screen_capture(self, installation_id: str, jpeg: bytes) -> None:
        """Store the latest capture of what the tablet's screen shows."""
        runtime = self.rt(installation_id)
        runtime.screen_capture = jpeg
        runtime.screen_captured_at = dt_util.utcnow()
        self._async_notify(installation_id)

    @callback
    def async_camera_frame(self, installation_id: str, jpeg: bytes) -> None:
        """Store the latest camera frame (security stream, preview or snapshot)."""
        runtime = self.rt(installation_id)
        runtime.camera_frame = jpeg
        runtime.camera_frame_at = dt_util.utcnow()
        async_dispatcher_send(self.hass, SIGNAL_FRAME.format(installation_id))

    @callback
    def async_screen_frame(self, installation_id: str, jpeg: bytes) -> None:
        """Store the latest frame of a remote control stream of the tablet's screen."""
        runtime = self.rt(installation_id)
        runtime.screen_frame = jpeg
        runtime.screen_frame_at = dt_util.utcnow()
        async_dispatcher_send(self.hass, SIGNAL_SCREEN_FRAME.format(installation_id))

    # ---- Admin side ----------------------------------------------------------

    @callback
    def async_adopt(self, installation_id: str, name: str | None, area_id: str | None = UNSET) -> Tablet:
        """Adopt a pending (or previously rejected) tablet."""
        tablet = self.tablets[installation_id]
        if name:
            tablet.name = name
        tablet.status = STATUS_ADOPTED
        self._async_save()
        self._async_update_device(tablet, area_id)
        async_dispatcher_send(self.hass, SIGNAL_TABLET_ADOPTED, installation_id)
        self._async_send(installation_id, self._status_message(tablet))
        self._async_push_settings(tablet)
        self._async_push_wake_words(tablet)
        self._async_notify(installation_id)
        return tablet

    @callback
    def async_update(self, installation_id: str, name: str | None = None, area_id: str | None = UNSET) -> Tablet:
        """Rename an adopted tablet or move it to another area (None clears the area)."""
        tablet = self.tablets[installation_id]
        if name:
            tablet.name = name
            self._async_save()
        if tablet.status == STATUS_ADOPTED:
            self._async_update_device(tablet, area_id)
        self._async_notify(installation_id)
        return tablet

    @callback
    def async_configure(self, installation_id: str, patch: dict[str, Any]) -> Tablet:
        """Apply a settings patch (validated as a whole) and push it to the tablet."""
        tablet = self.tablets[installation_id]
        tablet.config = tablet_settings.apply_patch(tablet.config, patch)
        tablet.revision += 1
        self._async_save()
        self._async_push_settings(tablet)
        self._async_push_stream(installation_id)
        self._async_notify(installation_id)
        return tablet

    async def async_action(
        self, installation_id: str, action: str, params: dict[str, Any] | None = None, timeout: float = ACTION_TIMEOUT
    ) -> dict[str, Any]:
        """Send a one-shot action and wait for the tablet's acknowledgement.

        Offline tablets answer "offline" at once; nothing is queued for later.
        """
        tablet = self.tablets.get(installation_id)
        runtime = self.rt(installation_id)
        if tablet is None or tablet.status != STATUS_ADOPTED:
            return {"result": "not_adopted"}
        if runtime.channel is None:
            return {"result": "offline"}
        action_id = uuid.uuid4().hex
        future: asyncio.Future = self.hass.loop.create_future()
        runtime.pending[action_id] = future
        runtime.channel({
            "kind": "action", "action_id": action_id, "action": action,
            "params": params or {}, "expires_in": int(timeout),
        })
        try:
            async with asyncio.timeout(timeout):
                return await future
        except TimeoutError:
            return {"result": "timeout"}
        finally:
            runtime.pending.pop(action_id, None)

    @callback
    def async_request_preview(self, installation_id: str, seconds: float = PREVIEW_LEASE, override: bool = False) -> bool:
        """Start or renew a preview lease. False when the camera is not allowed.

        With override (the panel's fleet camera view) the tablet streams for the lease
        whatever its camera mode; its settings do not change.
        """
        tablet = self.tablets.get(installation_id)
        if tablet is None or tablet.status != STATUS_ADOPTED:
            return False
        if not override and not tablet.settings["camera"]["enabled"]:
            return False
        # Start or renewal: the tablet streams for the lease and stops by itself when it
        # runs out, even if HA or the viewer goes away.
        until = time.monotonic() + seconds
        runtime = self.rt(installation_id)
        runtime.preview_until = max(runtime.preview_until, until)
        if override:
            runtime.override_until = until
        self._async_push_stream(installation_id)
        return True

    def streaming(self, installation_id: str) -> bool:
        """Whether the tablet should be streaming camera frames right now."""
        tablet = self.tablets.get(installation_id)
        if tablet is None or tablet.status != STATUS_ADOPTED:
            return False
        camera = tablet.settings["camera"]
        runtime = self.rt(installation_id)
        now = time.monotonic()
        preview = runtime.preview_until > now
        return (camera["enabled"] and (camera["security"] or preview)) or (preview and runtime.override_until > now)

    # ---- Remote control ------------------------------------------------------

    def remote_active(self, installation_id: str) -> bool:
        """Whether the tablet should be streaming its screen for remote control now."""
        tablet = self.tablets.get(installation_id)
        runtime = self.runtime.get(installation_id)
        return bool(tablet and tablet.status == STATUS_ADOPTED and runtime and runtime.remote_until > time.monotonic())

    @callback
    def async_request_remote(self, installation_id: str, seconds: float = REMOTE_LEASE) -> bool:
        """Start or renew a remote control lease. False when the tablet is not adopted or offline.

        The tablet streams its screen until the lease runs out, so it stops by itself
        when the viewer or HA goes away.
        """
        tablet = self.tablets.get(installation_id)
        if tablet is None or tablet.status != STATUS_ADOPTED or not self.is_online(installation_id):
            return False
        started = not self.remote_active(installation_id)
        runtime = self.rt(installation_id)
        runtime.remote_until = max(runtime.remote_until, time.monotonic() + seconds)
        self._async_push_remote(installation_id)
        if started:
            self._async_notify(installation_id)
        return True

    @callback
    def async_end_remote(self, installation_id: str) -> None:
        """End the remote control lease now (the last viewer left)."""
        runtime = self.rt(installation_id)
        if runtime.remote_until == 0.0:
            return
        runtime.remote_until = 0.0
        runtime.screen_frame = None
        self._async_push_remote(installation_id)
        self._async_notify(installation_id)

    @callback
    def async_remote_input(self, installation_id: str, event: dict[str, Any]) -> bool:
        """Pass a tap, swipe step, scroll, key or text to the tablet during remote control.

        Fire and forget: pointer moves must not wait for a round trip. False when no
        remote control session is open for this tablet.
        """
        runtime = self.runtime.get(installation_id)
        if not self.remote_active(installation_id) or runtime is None or runtime.channel is None:
            return False
        runtime.channel({"kind": "input", **event})
        return True

    @callback
    def async_reject(self, installation_id: str) -> Tablet:
        """Block a tablet; it stays listed so it is not re-added silently."""
        tablet = self.tablets[installation_id]
        tablet.status = STATUS_REJECTED
        self._async_save()
        self._async_remove_device(installation_id)
        self._async_send(installation_id, self._status_message(tablet))
        self._async_notify(installation_id)
        return tablet

    @callback
    def async_remove(self, installation_id: str) -> None:
        """Forget a tablet entirely. If it connects again it is pending again."""
        tablet = self.tablets.pop(installation_id)
        tablet.status = STATUS_PENDING
        self.voice_log.async_clear(installation_id)
        self._async_save()
        self._async_remove_device(installation_id)
        self._async_send(installation_id, self._status_message(tablet))
        self._async_notify(installation_id)

    @callback
    def async_listen_changes(self, listener: Callable[[], None]) -> Callable[[], None]:
        """Call listener whenever any tablet changes (for the fleet panel)."""
        self._change_listeners.add(listener)

        @callback
        def _remove() -> None:
            self._change_listeners.discard(listener)

        return _remove

    def entity_ids(self, installation_id: str) -> dict[str, str]:
        """This tablet's entity IDs by key (only those that exist)."""
        registry = er.async_get(self.hass)
        found = {}
        for key, platform in ENTITY_KEYS.items():
            if entity_id := registry.async_get_entity_id(platform, DOMAIN, f"{installation_id}_{key}"):
                found[key] = entity_id
        return found

    def as_dict(self, tablet: Tablet) -> dict[str, Any]:
        """Serialise for the admin API."""
        device = async_find_device(self.hass, self.entry_id, tablet.installation_id)
        runtime = self.runtime.get(tablet.installation_id) or Runtime()
        applied = runtime.state.get("applied_revision")
        entities = self.entity_ids(tablet.installation_id)
        public = {k: v for k, v in asdict(tablet).items() if k != "config"}
        return {
            **public,
            "display_name": tablet.display_name,
            "online": self.is_online(tablet.installation_id),
            "device_id": device.id if device else None,
            "area_id": device.area_id if device else None,
            "online_entity_id": entities.get("online"),
            "entities": entities,
            "settings": tablet_settings.for_admin(tablet.settings),
            "state": runtime.state,
            "reported_at": runtime.reported_at.isoformat() if runtime.reported_at else None,
            "applied_revision": applied,
            "in_sync": applied == tablet.revision if applied is not None else None,
            "motion": runtime.motion,
            "streaming": self.streaming(tablet.installation_id),
            "screen_captured_at": runtime.screen_captured_at.isoformat() if runtime.screen_captured_at else None,
            "camera_frame_at": runtime.camera_frame_at.isoformat() if runtime.camera_frame_at else None,
            "remote": self.remote_active(tablet.installation_id),
        }

    async def async_describe(self, tablet: Tablet) -> dict[str, Any]:
        """as_dict plus the name of the HA user the tablet signs in as."""
        user = await self.hass.auth.async_get_user(tablet.user_id)
        return {**self.as_dict(tablet), "user_name": user.name if user else None}

    async def async_describe_all(self) -> list[dict[str, Any]]:
        """Every tablet, for the fleet panel."""
        return [await self.async_describe(t) for t in self.tablets.values()]

    @callback
    def async_broadcast(self, message: dict[str, Any]) -> None:
        """Send a message to every connected tablet, whatever its status."""
        for runtime in self.runtime.values():
            if runtime.channel:
                runtime.channel(message)

    # ---- Internals -----------------------------------------------------------

    @staticmethod
    def _status_message(tablet: Tablet) -> dict[str, Any]:
        return {"kind": "status", "status": tablet.status, "name": tablet.display_name}

    @callback
    def _async_send(self, installation_id: str, message: dict[str, Any]) -> None:
        runtime = self.runtime.get(installation_id)
        if runtime and runtime.channel:
            runtime.channel(message)

    @callback
    def _async_push_settings(self, tablet: Tablet) -> None:
        if tablet.status != STATUS_ADOPTED:
            return
        self._async_send(tablet.installation_id, {
            "kind": "config", "revision": tablet.revision, "config": tablet.settings,
        })

    @callback
    def _async_push_wake_words(self, tablet: Tablet) -> None:
        """The custom wake word models (without their files): the tablet downloads what it lacks."""
        if tablet.status != STATUS_ADOPTED:
            return
        self._async_send(tablet.installation_id, {"kind": "wake_words", "models": self.wake_words.catalog()})

    @callback
    def _async_push_wake_words_all(self) -> None:
        for tablet in self.tablets.values():
            self._async_push_wake_words(tablet)

    @callback
    def _async_push_stream(self, installation_id: str) -> None:
        runtime = self.rt(installation_id)
        now = time.monotonic()
        lease = max(0.0, runtime.preview_until - now)
        self._async_send(installation_id, {"kind": "stream", "preview_seconds": round(lease),
                                           "override": runtime.override_until > now})

    @callback
    def _async_push_remote(self, installation_id: str) -> None:
        runtime = self.rt(installation_id)
        lease = max(0.0, runtime.remote_until - time.monotonic())
        self._async_send(installation_id, {"kind": "remote", "seconds": round(lease)})

    @callback
    def _async_notify(self, installation_id: str) -> None:
        async_dispatcher_send(self.hass, SIGNAL_TABLET_UPDATED.format(installation_id))
        for listener in list(self._change_listeners):
            listener()

    @callback
    def _async_update_device(self, tablet: Tablet, area_id: str | None = UNSET) -> None:
        registry = dr.async_get(self.hass)
        device = registry.async_get_or_create(
            config_entry_id=self.entry_id,
            identifiers={(DOMAIN, tablet.installation_id)},
            name=tablet.display_name,
            manufacturer=tablet.manufacturer,
            model=tablet.model,
            sw_version=tablet.app_version,
            hw_version=f"Android {tablet.android_version}" if tablet.android_version else None,
        )
        updates: dict[str, Any] = {}
        # Keep the device name in step with the tablet name, unless the user renamed the
        # device in HA itself (name_by_user wins and is left alone).
        if device.name != tablet.display_name:
            updates["name"] = tablet.display_name
        if area_id is not UNSET and area_id != device.area_id:
            updates["area_id"] = area_id
        if updates:
            registry.async_update_device(device.id, **updates)

    @callback
    def _async_remove_device(self, installation_id: str) -> None:
        registry = dr.async_get(self.hass)
        if device := async_find_device(self.hass, self.entry_id, installation_id):
            registry.async_remove_device(device.id)
        async_dispatcher_send(self.hass, SIGNAL_TABLET_REMOVED, installation_id)


@callback
def async_find_device(hass: HomeAssistant, entry_id: str, installation_id: str) -> dr.DeviceEntry | None:
    """Find a tablet's device among this entry's devices.

    Avoids `async_get_device`, deprecated in HA 2026.11, and works on older releases.
    """
    for device in dr.async_entries_for_config_entry(dr.async_get(hass), entry_id):
        if (DOMAIN, installation_id) in device.identifiers:
            return device
    return None

"""The tablet's front camera.

Camera access per tablet (settings `camera`):
- off: the camera is not used at all (no motion detection either);
- motion only (`enabled`): motion detection on the tablet; snapshots when asked and live video while someone watches,
  only through the Kiosk Kaptain panel (admin-only views below) and the
  `kaptain.camera_snapshot` action. No camera entity in Home Assistant;
- security (`enabled` + `security`): the tablet streams continuously and
  is a Home Assistant camera entity, for recording, NVRs and dashboards.

Live video pushes each frame to the viewer as it arrives (HA's default MJPEG stream
polls at a fixed interval). Watching holds a preview lease so the tablet streams.
Frames live in memory only; nothing is stored by this integration.
"""

from __future__ import annotations

import asyncio
from collections.abc import Callable
from datetime import timedelta

from aiohttp import web

from homeassistant.components.camera import Camera, CameraEntityFeature
from homeassistant.components.http import HomeAssistantView
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.dispatcher import async_dispatcher_connect
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.util import dt as dt_util

from .const import DOMAIN, PREVIEW_LEASE, SIGNAL_FRAME, STATUS_ADOPTED
from .entity import KaptainEntity
from .registry import TabletRegistry

FRESH = timedelta(seconds=3)
BOUNDARY = "kaptainframe"
STREAM_IDLE_SECONDS = 10  # Re-check availability this often when no frame arrives.


def _camera_wanted(registry: TabletRegistry, installation_id: str) -> bool:
    """A camera entity exists only for adopted tablets set to Security."""
    tablet = registry.tablets.get(installation_id)
    if tablet is None or tablet.status != STATUS_ADOPTED:
        return False
    camera = tablet.settings["camera"]
    return camera["enabled"] and camera["security"]


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddEntitiesCallback) -> None:
    """Add or remove each tablet's camera entity as its camera setting changes."""
    registry: TabletRegistry = hass.data[DOMAIN]
    entities = er.async_get(hass)
    added: set[str] = set()

    @callback
    def _sync() -> None:
        for installation_id in list(registry.tablets):
            wanted = _camera_wanted(registry, installation_id)
            if wanted and installation_id not in added:
                added.add(installation_id)
                async_add_entities([TabletCamera(registry, installation_id)])
            elif not wanted:
                added.discard(installation_id)
                if entity_id := entities.async_get_entity_id("camera", DOMAIN, f"{installation_id}_camera"):
                    entities.async_remove(entity_id)
        for installation_id in list(added):
            if installation_id not in registry.tablets:
                added.discard(installation_id)

    _sync()
    entry.async_on_unload(registry.async_listen_changes(_sync))


async def async_stream_frames(
    hass: HomeAssistant, registry: TabletRegistry, installation_id: str, request: web.Request, keep_going,
    override: bool = False,
) -> web.StreamResponse:
    """MJPEG response that writes every new camera frame as it arrives, holding a preview
    lease while the viewer stays connected. Ends when `keep_going()` turns false."""
    return await async_mjpeg(
        hass, request, SIGNAL_FRAME.format(installation_id),
        lambda: registry.rt(installation_id).camera_frame, keep_going,
        lambda: registry.async_request_preview(installation_id, override=override), PREVIEW_LEASE / 2,
        f"kaptain preview {installation_id}",
    )


async def async_mjpeg(
    hass: HomeAssistant, request: web.Request, signal: str, frame: Callable[[], bytes | None],
    keep_going: Callable[[], bool], renew: Callable[[], object], renew_every: float, name: str,
) -> web.StreamResponse:
    """MJPEG response that writes every new frame the moment `signal` says one arrived,
    calling `renew()` every `renew_every` seconds while the viewer stays connected (so the
    tablet keeps streaming). Ends when `keep_going()` turns false or the viewer leaves."""
    stop = asyncio.Event()
    arrived = asyncio.Event()

    async def _renew() -> None:
        while not stop.is_set():
            renew()
            try:
                async with asyncio.timeout(renew_every):
                    await stop.wait()
            except TimeoutError:
                pass

    @callback
    def _frame() -> None:
        arrived.set()

    unsub = async_dispatcher_connect(hass, signal, _frame)
    renewing = hass.async_create_background_task(_renew(), name)
    response = web.StreamResponse()
    response.content_type = f"multipart/x-mixed-replace;boundary={BOUNDARY}"
    response.headers["Cache-Control"] = "no-store"
    try:
        await response.prepare(request)
        sent: bytes | None = None
        while keep_going():
            current = frame()
            if current is not None and current is not sent:
                await response.write(
                    b"--" + BOUNDARY.encode() + b"\r\nContent-Type: image/jpeg\r\n"
                    + f"Content-Length: {len(current)}\r\n\r\n".encode() + current + b"\r\n"
                )
                sent = current
            arrived.clear()
            try:
                async with asyncio.timeout(STREAM_IDLE_SECONDS):
                    await arrived.wait()
            except TimeoutError:
                continue
    except (ConnectionResetError, ConnectionError):
        pass  # The viewer went away.
    finally:
        unsub()
        stop.set()
        await asyncio.gather(renewing, return_exceptions=True)
    return response


def _camera_allowed(registry: TabletRegistry, installation_id: str, override: bool = False) -> bool:
    tablet = registry.tablets.get(installation_id)
    return bool(tablet and tablet.status == STATUS_ADOPTED and (override or tablet.settings["camera"]["enabled"])
                and registry.is_online(installation_id))


class _AdminCameraView(HomeAssistantView):
    requires_auth = True

    def _registry(self, request: web.Request, installation_id: str, override: bool = False) -> TabletRegistry:
        user = request.get("hass_user")
        if user is None or not user.is_admin:
            raise web.HTTPForbidden
        registry: TabletRegistry | None = request.app["hass"].data.get(DOMAIN)
        if registry is None or not _camera_allowed(registry, installation_id, override):
            raise web.HTTPNotFound
        return registry


class CameraStreamView(_AdminCameraView):
    """Live video for the panel (camera Motion only or Security). Admin only; the
    panel opens it with a signed URL. With `?fleet=1` (the fleet camera view) it streams
    whatever the camera mode, only while the viewer stays connected."""

    url = "/api/kaptain/camera/{installation_id}/stream"
    name = "api:kaptain:camera_stream"

    async def get(self, request: web.Request, installation_id: str) -> web.StreamResponse:
        override = request.query.get("fleet") == "1"
        registry = self._registry(request, installation_id, override)
        return await async_stream_frames(
            request.app["hass"], registry, installation_id, request,
            lambda: _camera_allowed(registry, installation_id, override), override,
        )


class CameraSnapshotView(_AdminCameraView):
    """The latest camera frame (after a snapshot or while streaming). Admin only."""

    url = "/api/kaptain/camera/{installation_id}/snapshot"
    name = "api:kaptain:camera_snapshot"

    async def get(self, request: web.Request, installation_id: str) -> web.Response:
        registry = self._registry(request, installation_id)
        frame = registry.rt(installation_id).camera_frame
        if frame is None:
            raise web.HTTPNotFound
        return web.Response(body=frame, content_type="image/jpeg", headers={"Cache-Control": "no-store"})


class TabletCamera(KaptainEntity, Camera):
    """Exists only while the tablet's camera is set to Security."""

    key = "camera"
    _attr_name = None  # The device name, for example "My tablet".
    _attr_supported_features = CameraEntityFeature(0)

    def __init__(self, registry, installation_id: str) -> None:
        KaptainEntity.__init__(self, registry, installation_id)
        Camera.__init__(self)
        self._attr_unique_id = f"{installation_id}_{self.key}"
        self._attr_translation_key = self.key

    @property
    def available(self) -> bool:
        return super().available and _camera_wanted(self.registry, self.installation_id)

    @property
    def is_streaming(self) -> bool:
        return self.registry.streaming(self.installation_id)

    @property
    def frame_interval(self) -> float:
        # Only used by HA's fallbacks: the live stream pushes frames as they arrive.
        return 1 / 15

    async def async_camera_image(self, width: int | None = None, height: int | None = None) -> bytes | None:
        runtime = self.runtime
        fresh = runtime.camera_frame_at and dt_util.utcnow() - runtime.camera_frame_at < FRESH
        if fresh or not self.available:
            return runtime.camera_frame
        # The stream paused (for example while reconnecting): ask for one frame.
        await self.registry.async_action(self.installation_id, "camera_snapshot", timeout=10)
        return runtime.camera_frame

    async def handle_async_mjpeg_stream(self, request: web.Request) -> web.StreamResponse | None:
        """Live MJPEG: push every frame to the viewer the moment the tablet sends it."""
        if not self.available:
            return None
        return await async_stream_frames(self.hass, self.registry, self.installation_id, request, lambda: self.available)

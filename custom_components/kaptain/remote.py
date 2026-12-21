"""Remote control: watch a tablet's screen live and use it from the panel.

Only administrators, only through the panel. While the panel's live view is open the
tablet streams what its Kiosk Kaptain screen shows (the app's own window: the
dashboard, the screensaver and the app's own screens) and shows a "Remote control"
chip, so people at the tablet can see it is being used. Taps, swipes, scrolling, keys
and text go to the same window. Frames live in memory only.
"""

from __future__ import annotations

from aiohttp import web

from homeassistant.components.http import HomeAssistantView

from .camera import async_mjpeg
from .const import DOMAIN, REMOTE_LEASE, SIGNAL_SCREEN_FRAME
from .registry import TabletRegistry


class ScreenStreamView(HomeAssistantView):
    """Live MJPEG of the tablet's screen. Holds the remote control lease while open; when
    the last viewer leaves the tablet stops streaming at once. Admin only; the panel
    opens it with a signed URL."""

    url = "/api/kaptain/screen/{installation_id}/stream"
    name = "api:kaptain:screen_stream"
    requires_auth = True

    async def get(self, request: web.Request, installation_id: str) -> web.StreamResponse:
        user = request.get("hass_user")
        if user is None or not user.is_admin:
            raise web.HTTPForbidden
        hass = request.app["hass"]
        registry: TabletRegistry | None = hass.data.get(DOMAIN)
        if registry is None or not registry.async_request_remote(installation_id):
            raise web.HTTPNotFound
        runtime = registry.rt(installation_id)
        runtime.remote_viewers += 1
        try:
            return await async_mjpeg(
                hass, request, SIGNAL_SCREEN_FRAME.format(installation_id),
                lambda: runtime.screen_frame,
                lambda: registry.remote_active(installation_id) and registry.is_online(installation_id),
                lambda: registry.async_request_remote(installation_id), REMOTE_LEASE / 2,
                f"kaptain remote {installation_id}",
            )
        finally:
            runtime.remote_viewers = max(0, runtime.remote_viewers - 1)
            if runtime.remote_viewers == 0:
                registry.async_end_remote(installation_id)

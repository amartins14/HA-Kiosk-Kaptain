"""WebSocket commands.

Tablet commands are open to any authenticated user (each tablet signs in with its own
HA user); every tablet command names its installation ID and is refused unless that
tablet is registered to the same user. Fleet management commands require an admin.

`kaptain/register` is the tablet's control channel: its subscription carries status,
settings ("config"), camera stream leases and one-shot actions to the tablet.
"""

from __future__ import annotations

import asyncio
import base64
import binascii
from typing import Any

import voluptuous as vol

from homeassistant.components import websocket_api
from homeassistant.core import HomeAssistant, callback
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import area_registry as ar

from .const import ACTIONS, DOMAIN, MAX_IMAGE_BYTES, PROTOCOL, STATUS_ADOPTED, STATUS_REJECTED
from .registry import UNSET, Tablet, TabletBoundToOtherUser, TabletRegistry, ha_status
from .settings import InvalidSettings, apply_patch
from . import apps as app_store
from . import voice_names
from .wake_words import MAX_MODEL_BYTES, InvalidWakeWord

INSTALLATION_ID = vol.All(str, vol.Match(r"^[A-Za-z0-9-]{8,64}$"))
INSTALLATION_IDS = vol.All([INSTALLATION_ID], vol.Length(min=1, max=200))
SHORT_TEXT = vol.All(str, vol.Length(max=64))
AREA_ID = vol.Any(None, vol.All(str, vol.Length(min=1, max=64)))
NAME = vol.All(str, vol.Strip, vol.Length(min=1, max=64))
IMAGE_B64 = vol.All(str, vol.Length(max=MAX_IMAGE_BYTES * 4 // 3 + 8))

DEVICE_SCHEMA = vol.Schema(
    {
        vol.Optional("manufacturer"): SHORT_TEXT,
        vol.Optional("model"): SHORT_TEXT,
        vol.Optional("android_version"): SHORT_TEXT,
        vol.Optional("sdk"): vol.All(int, vol.Range(min=1, max=1000)),
    }
)

# A frame size as "WxH".
SIZE = vol.All(str, vol.Match(r"^[1-9][0-9]{1,4}x[1-9][0-9]{1,4}$"))

def _sizes(value: Any) -> list[str]:
    """The valid "WxH" sizes of a list, at most 64; anything else is left out."""
    if not isinstance(value, list):
        raise vol.Invalid("expected a list")
    valid = []
    for item in value:
        try:
            valid.append(SIZE(item))
        except vol.Invalid:
            continue
    return valid[:64]


# What a tablet may report. Unknown keys are dropped; values are small and typed.
STATE_SCHEMA = vol.Schema(
    {
        vol.Optional("applied_revision"): vol.All(int, vol.Range(min=0)),
        vol.Optional("page"): vol.All(str, vol.Length(max=512)),
        vol.Optional("screen"): vol.Schema({
            vol.Optional("on"): bool,
            vol.Optional("level"): vol.All(int, vol.Range(min=0, max=100)),
            vol.Optional("step"): vol.All(int, vol.Range(min=-1, max=10)),
            vol.Optional("night"): bool,
            vol.Optional("method"): SHORT_TEXT,
            vol.Optional("screensaver"): bool,
        }, extra=vol.REMOVE_EXTRA),
        vol.Optional("battery"): vol.Schema({
            vol.Optional("level"): vol.All(int, vol.Range(min=0, max=100)),
            vol.Optional("charging"): bool,
        }, extra=vol.REMOVE_EXTRA),
        vol.Optional("kiosk"): vol.Schema({
            vol.Optional("state"): SHORT_TEXT,
            vol.Optional("device_owner"): bool,
            vol.Optional("home_app"): bool,
            vol.Optional("navigation_hidden"): bool,
        }, extra=vol.REMOVE_EXTRA),
        # Android debugging (app 0.22.0 or later): what HA asked for (managed, None: left
        # alone), whether the app may change it (Device Owner), whether it is on, and the
        # network port ADB uses and whether it answers there.
        vol.Optional("adb"): vol.Schema({
            vol.Optional("managed"): vol.Any(None, bool),
            vol.Optional("can_manage"): bool,
            vol.Optional("enabled"): bool,
            vol.Optional("wifi_port"): vol.Any(None, vol.All(int, vol.Range(min=1, max=65535))),
            vol.Optional("wifi_listening"): bool,
            vol.Optional("error"): vol.Any(None, SHORT_TEXT),
        }, extra=vol.REMOVE_EXTRA),
        vol.Optional("motion"): vol.Schema({
            vol.Optional("active"): bool,
            vol.Optional("camera"): SHORT_TEXT,
            vol.Optional("score"): vol.Coerce(float),
            vol.Optional("threshold"): vol.Any(None, vol.Coerce(float)),
            vol.Optional("frames"): vol.All(int, vol.Range(min=0)),
            vol.Optional("light"): vol.Any(None, vol.All(int, vol.Range(min=0, max=255))),
        }, extra=vol.REMOVE_EXTRA),
        vol.Optional("camera"): vol.Schema({
            vol.Optional("state"): SHORT_TEXT,
            vol.Optional("streaming"): bool,
            vol.Optional("fps"): vol.Coerce(float),
            vol.Optional("input_fps"): vol.Coerce(float),
            vol.Optional("stream_size"): vol.Any(None, SIZE),
            # What the camera supports, for the panel's stream choices.
            vol.Optional("capabilities"): vol.Any(None, vol.Schema({
                vol.Optional("sizes"): _sizes,
                vol.Optional("max_fps"): vol.Any(None, vol.All(int, vol.Range(min=1, max=240))),
            }, extra=vol.REMOVE_EXTRA)),
        }, extra=vol.REMOVE_EXTRA),
        vol.Optional("voice"): vol.Schema({
            vol.Optional("state"): SHORT_TEXT,
            # "busy" while another app holds the microphone.
            vol.Optional("microphone"): SHORT_TEXT,
            # The volume answers play at now, in percent.
            vol.Optional("volume"): vol.All(int, vol.Range(min=0, max=100)),
            # Wake word models the app can listen for, for the satellite's configuration.
            vol.Optional("wake_words"): vol.All([vol.Schema({
                vol.Required("id"): vol.Match(r"^[a-z0-9_]{1,40}$"),
                vol.Required("wake_word"): SHORT_TEXT,
                vol.Optional("trained_languages", default=[]): vol.All([SHORT_TEXT], vol.Length(max=20)),
            }, extra=vol.REMOVE_EXTRA)], vol.Length(max=20)),
            # Custom wake words the tablet could not download or load, with the reason.
            vol.Optional("wake_word_errors"): vol.All([vol.Schema({
                vol.Required("id"): vol.Match(r"^[a-z0-9_]{1,40}$"),
                vol.Required("error"): SHORT_TEXT,
            }, extra=vol.REMOVE_EXTRA)], vol.Length(max=20)),
        }, extra=vol.REMOVE_EXTRA),
        # Remote control (app 0.17.0 or later): whether the app supports it and is streaming.
        vol.Optional("remote"): vol.Schema({
            vol.Optional("supported"): bool,
            vol.Optional("active"): bool,
            vol.Optional("fps"): vol.Coerce(float),
        }, extra=vol.REMOVE_EXTRA),
        # The last app install (app 0.23.0 or later): downloading, installing, installed,
        # waiting (for the person at the tablet to confirm) or failed.
        vol.Optional("install"): vol.Schema({
            vol.Optional("state"): SHORT_TEXT,
            vol.Optional("package"): vol.Any(None, vol.All(str, vol.Length(max=128))),
            vol.Optional("version_code"): vol.Any(None, vol.All(int, vol.Range(min=0))),
            vol.Optional("error"): vol.Any(None, vol.All(str, vol.Length(max=200))),
        }, extra=vol.REMOVE_EXTRA),
        vol.Optional("errors"): vol.All([SHORT_TEXT], vol.Length(max=20)),
    },
    extra=vol.REMOVE_EXTRA,
)


@callback
def async_register_commands(hass: HomeAssistant) -> None:
    """Register all kaptain/... commands. Safe to call once per HA run."""
    for command in (
        ws_register, ws_report, ws_event, ws_action_result, ws_frame, ws_screen_frame, ws_input,
        ws_voice_start, ws_voice_audio, ws_voice_played, ws_voice_playing,
        ws_tablets, ws_subscribe_fleet, ws_adopt, ws_update, ws_reject, ws_remove,
        ws_configure, ws_action, ws_preview, ws_voice_test, ws_voice_log, ws_voice_log_clear,
        ws_voice_names, ws_voice_names_set, ws_voice_assistant, ws_voice_prefer_local, ws_voice_prompt,
        ws_wake_word_model, ws_wake_words, ws_wake_words_add, ws_wake_words_cutoff, ws_wake_words_remove,
        ws_apps, ws_apps_fetch, ws_apps_remove, ws_apps_install, ws_apps_provisioning,
    ):
        websocket_api.async_register_command(hass, command)


def _registry(hass: HomeAssistant) -> TabletRegistry | None:
    return hass.data.get(DOMAIN)


def _area_error(hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]) -> bool:
    """Reject an area that does not exist. Returns True when an error was sent."""
    area_id = msg.get("area_id")
    if area_id and ar.async_get(hass).async_get_area(area_id) is None:
        connection.send_error(msg["id"], websocket_api.ERR_INVALID_FORMAT, "Unknown area")
        return True
    return False


def _own_tablet(
    hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any], adopted: bool = True
) -> tuple[TabletRegistry, Tablet] | None:
    """The tablet a tablet command names, if it belongs to this user (else sends an error)."""
    registry = _registry(hass)
    if registry is None:
        connection.send_error(msg["id"], "not_loaded", "Kiosk Kaptain is not set up")
        return None
    tablet = registry.tablets.get(msg["installation_id"])
    if tablet is None or connection.user is None or tablet.user_id != connection.user.id:
        connection.send_error(msg["id"], websocket_api.ERR_UNAUTHORIZED, "Not this user's tablet")
        return None
    if adopted and tablet.status != STATUS_ADOPTED:
        connection.send_error(msg["id"], "not_adopted", "Tablet is not adopted")
        return None
    return registry, tablet


# ---- Tablet commands ---------------------------------------------------------------------

@websocket_api.websocket_command(
    {
        vol.Required("type"): "kaptain/register",
        vol.Required("protocol"): int,
        vol.Required("installation_id"): INSTALLATION_ID,
        vol.Optional("app_version"): SHORT_TEXT,
        vol.Optional("device", default={}): DEVICE_SCHEMA,
    }
)
@callback
def ws_register(hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]) -> None:
    """Register a tablet and open its control channel for as long as it stays connected."""
    registry = _registry(hass)
    if registry is None:
        connection.send_error(msg["id"], "not_loaded", "Kiosk Kaptain is not set up")
        return
    if msg["protocol"] != PROTOCOL:
        connection.send_error(msg["id"], "unsupported_protocol", f"Server speaks protocol {PROTOCOL}")
        return
    if connection.user is None:
        connection.send_error(msg["id"], websocket_api.ERR_UNAUTHORIZED, "No user")
        return

    installation_id = msg["installation_id"]
    info = {**msg["device"], "app_version": msg.get("app_version")}
    try:
        tablet = registry.async_register(installation_id, connection.user.id, info)
    except TabletBoundToOtherUser:
        connection.send_error(msg["id"], websocket_api.ERR_UNAUTHORIZED, "Tablet belongs to another user")
        return

    connection.send_result(msg["id"], {"status": tablet.status, "name": tablet.display_name, "ha": ha_status(hass)})
    if tablet.status == STATUS_REJECTED:
        return

    @callback
    def _send(message: dict[str, Any]) -> None:
        connection.send_message(websocket_api.event_message(msg["id"], message))

    connection.subscriptions[msg["id"]] = registry.async_attach(installation_id, _send)


@websocket_api.websocket_command(
    {
        vol.Required("type"): "kaptain/report",
        vol.Required("installation_id"): INSTALLATION_ID,
        vol.Required("state"): STATE_SCHEMA,
    }
)
@callback
def ws_report(hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]) -> None:
    """The tablet's current state."""
    if found := _own_tablet(hass, connection, msg):
        registry, tablet = found
        registry.async_report(tablet.installation_id, msg["state"])
        connection.send_result(msg["id"])


@websocket_api.websocket_command(
    {
        vol.Required("type"): "kaptain/event",
        vol.Required("installation_id"): INSTALLATION_ID,
        vol.Required("event"): vol.In(("motion_started", "motion_stopped", "touched")),
    }
)
@callback
def ws_event(hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]) -> None:
    """A discrete event from the tablet; also fired on HA's event bus for automations."""
    if found := _own_tablet(hass, connection, msg):
        registry, tablet = found
        registry.async_event(tablet.installation_id, msg["event"])
        hass.bus.async_fire(f"{DOMAIN}_event", {
            "installation_id": tablet.installation_id, "name": tablet.display_name, "event": msg["event"],
        })
        connection.send_result(msg["id"])


def _decode_jpeg(data: str | None) -> bytes | None:
    if not data:
        return None
    try:
        raw = base64.b64decode(data, validate=True)
    except (binascii.Error, ValueError):
        return None
    if len(raw) > MAX_IMAGE_BYTES or not raw.startswith(b"\xff\xd8"):
        return None
    return raw


@websocket_api.websocket_command(
    {
        vol.Required("type"): "kaptain/action_result",
        vol.Required("installation_id"): INSTALLATION_ID,
        vol.Required("action_id"): vol.All(str, vol.Length(min=1, max=64)),
        vol.Required("result"): vol.In(("ok", "failed", "unsupported")),
        vol.Optional("error"): SHORT_TEXT,
        vol.Optional("image"): IMAGE_B64,
        vol.Optional("action"): vol.In((*ACTIONS, "install_app")),
    }
)
@callback
def ws_action_result(hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]) -> None:
    """The tablet's acknowledgement of an action (with the image for capture actions)."""
    if not (found := _own_tablet(hass, connection, msg)):
        return
    registry, tablet = found
    image = _decode_jpeg(msg.get("image"))
    if msg.get("image") and image is None:
        connection.send_error(msg["id"], websocket_api.ERR_INVALID_FORMAT, "Image must be a JPEG under 2 MB")
        return
    if image is not None and msg.get("action") == "capture_screen":
        registry.async_screen_capture(tablet.installation_id, image)
    elif image is not None and msg.get("action") == "camera_snapshot":
        registry.async_camera_frame(tablet.installation_id, image)
    result = {"result": msg["result"]}
    if "error" in msg:
        result["error"] = msg["error"]
    registry.async_action_result(tablet.installation_id, msg["action_id"], result)
    connection.send_result(msg["id"])


@websocket_api.websocket_command(
    {
        vol.Required("type"): "kaptain/frame",
        vol.Required("installation_id"): INSTALLATION_ID,
        vol.Required("image"): IMAGE_B64,
    }
)
@callback
def ws_frame(hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]) -> None:
    """One camera frame while streaming. The reply paces the tablet (one frame in flight)."""
    if not (found := _own_tablet(hass, connection, msg)):
        return
    registry, tablet = found
    if not registry.streaming(tablet.installation_id):
        connection.send_error(msg["id"], "not_streaming", "Camera stream not requested")
        return
    image = _decode_jpeg(msg["image"])
    if image is None:
        connection.send_error(msg["id"], websocket_api.ERR_INVALID_FORMAT, "Image must be a JPEG under 2 MB")
        return
    registry.async_camera_frame(tablet.installation_id, image)
    connection.send_result(msg["id"])


@websocket_api.websocket_command(
    {
        vol.Required("type"): "kaptain/screen/frame",
        vol.Required("installation_id"): INSTALLATION_ID,
        vol.Required("image"): IMAGE_B64,
    }
)
@callback
def ws_screen_frame(hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]) -> None:
    """One frame of the tablet's screen during remote control. The reply paces the tablet."""
    if not (found := _own_tablet(hass, connection, msg)):
        return
    registry, tablet = found
    if not registry.remote_active(tablet.installation_id):
        connection.send_error(msg["id"], "not_streaming", "Remote control not open")
        return
    image = _decode_jpeg(msg["image"])
    if image is None:
        connection.send_error(msg["id"], websocket_api.ERR_INVALID_FORMAT, "Image must be a JPEG under 2 MB")
        return
    registry.async_screen_frame(tablet.installation_id, image)
    connection.send_result(msg["id"])


# ---- Voice (tablet commands) -------------------------------------------------------------
# A conversation: kaptain/voice/start, then 16 kHz 16-bit mono audio in chunks until HA
# says stop; after playing the answer or an announcement, kaptain/voice/played.

MAX_AUDIO_CHUNK = 64 * 1024  # About 2 seconds of audio per message, at most.


def _satellite(hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]):
    if not (found := _own_tablet(hass, connection, msg)):
        return None
    registry, tablet = found
    satellite = registry.rt(tablet.installation_id).satellite
    if satellite is None:
        connection.send_error(msg["id"], "voice_off", "Voice is off for this tablet")
        return None
    return satellite


@websocket_api.websocket_command(
    {
        vol.Required("type"): "kaptain/voice/start",
        vol.Required("installation_id"): INSTALLATION_ID,
        vol.Optional("wake_word"): vol.Any(None, SHORT_TEXT),
        # A follow-up the tablet listens for after an answer: it ends quietly, and is
        # not kept in the voice log, when nobody starts speaking soon.
        vol.Optional("follow_up", default=False): bool,
    }
)
@callback
def ws_voice_start(hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]) -> None:
    """The tablet started recording a conversation.

    The result carries a binary handler id: the tablet (app 0.11.0+) then sends audio as
    binary WebSocket messages, that id as the first byte and raw PCM after it, with no
    reply per chunk. An empty one (the id alone) ends the audio. Older apps keep using
    kaptain/voice/audio.
    """
    if (satellite := _satellite(hass, connection, msg)) is None:
        return

    @callback
    def _on_binary(_hass: HomeAssistant, _connection: websocket_api.ActiveConnection, data: bytes) -> None:
        if not data:
            satellite.async_end_audio()
        elif not satellite.async_audio(bytes(data)):
            unregister()

    handler_id, unregister_handler = connection.async_register_binary_handler(_on_binary)
    registered = True

    @callback
    def unregister() -> None:
        # Once only: HA reuses the slot for the next handler.
        nonlocal registered
        if registered:
            registered = False
            unregister_handler()

    satellite.async_start_from_tablet(msg.get("wake_word"), on_end=unregister, follow_up=msg["follow_up"])
    connection.send_result(msg["id"], {"binary_handler_id": handler_id})


@websocket_api.websocket_command(
    {
        vol.Required("type"): "kaptain/voice/audio",
        vol.Required("installation_id"): INSTALLATION_ID,
        vol.Required("audio"): vol.All(str, vol.Length(max=MAX_AUDIO_CHUNK * 4 // 3 + 4)),
    }
)
@callback
def ws_voice_audio(hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]) -> None:
    """One chunk of recorded audio (base64 PCM). An error tells the tablet to stop."""
    if (satellite := _satellite(hass, connection, msg)) is None:
        return
    try:
        chunk = base64.b64decode(msg["audio"], validate=True)
    except (binascii.Error, ValueError):
        connection.send_error(msg["id"], websocket_api.ERR_INVALID_FORMAT, "Audio must be base64")
        return
    if not satellite.async_audio(chunk):
        connection.send_error(msg["id"], "not_listening", "No conversation is listening")
        return
    connection.send_result(msg["id"])


@websocket_api.websocket_command(
    {
        vol.Required("type"): "kaptain/voice/played",
        vol.Required("installation_id"): INSTALLATION_ID,
    }
)
@callback
def ws_voice_played(hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]) -> None:
    """The tablet finished playing an answer or an announcement."""
    if (satellite := _satellite(hass, connection, msg)) is None:
        return
    satellite.async_played()
    connection.send_result(msg["id"])


@websocket_api.websocket_command(
    {
        vol.Required("type"): "kaptain/voice/playing",
        vol.Required("installation_id"): INSTALLATION_ID,
    }
)
@callback
def ws_voice_playing(hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]) -> None:
    """The answer's sound started on the tablet (for the voice log's timings)."""
    if (satellite := _satellite(hass, connection, msg)) is None:
        return
    satellite.async_playing()
    connection.send_result(msg["id"])


@websocket_api.websocket_command(
    {
        vol.Required("type"): "kaptain/voice/test",
        vol.Required("installation_id"): INSTALLATION_ID,
        vol.Required("volume"): vol.All(int, vol.Range(min=0, max=100)),
    }
)
@websocket_api.require_admin
@websocket_api.async_response
async def ws_voice_test(hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]) -> None:
    """Speak a test sentence on the tablet at this volume (not saved). Returns once played."""
    if not (registry := _admin_action(hass, connection, msg)):
        return
    satellite = registry.rt(msg["installation_id"]).satellite
    if satellite is None:
        connection.send_error(msg["id"], "voice_off", "Voice is off for this tablet")
        return
    try:
        await satellite.async_test_volume(msg["volume"])
    except HomeAssistantError as err:
        connection.send_error(msg["id"], "test_failed", str(err))
        return
    connection.send_result(msg["id"])


@websocket_api.websocket_command(
    {vol.Required("type"): "kaptain/voice/log", vol.Required("installation_id"): INSTALLATION_ID}
)
@websocket_api.require_admin
@callback
def ws_voice_log(hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]) -> None:
    """The tablet's recent conversations, newest first (the Voice tab)."""
    if registry := _admin_action(hass, connection, msg):
        connection.send_result(msg["id"], {"conversations": registry.voice_log.entries(msg["installation_id"])})


@websocket_api.websocket_command(
    {vol.Required("type"): "kaptain/voice/log/clear", vol.Required("installation_id"): INSTALLATION_ID}
)
@websocket_api.require_admin
@callback
def ws_voice_log_clear(hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]) -> None:
    """Forget the tablet's recent conversations."""
    if registry := _admin_action(hass, connection, msg):
        registry.voice_log.async_clear(msg["installation_id"])
        connection.send_result(msg["id"])


@websocket_api.websocket_command({vol.Required("type"): "kaptain/voice/names"})
@websocket_api.require_admin
@callback
def ws_voice_names(hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]) -> None:
    """Rooms and Assist devices with their other names, and words that look misheard."""
    registry = _registry(hass)
    if registry is None:
        connection.send_error(msg["id"], "not_loaded", "Kiosk Kaptain is not set up")
        return
    names = voice_names.async_names(hass)
    names["suggestions"] = voice_names.suggestions(registry.voice_log, names, list(registry.tablets))
    connection.send_result(msg["id"], names)


@websocket_api.websocket_command(
    {
        vol.Required("type"): "kaptain/voice/names/set",
        vol.Exclusive("area_id", "target"): str,
        vol.Exclusive("entity_id", "target"): str,
        vol.Required("aliases"): vol.All([vol.All(str, vol.Length(max=100))], vol.Length(max=50)),
    }
)
@websocket_api.require_admin
@callback
def ws_voice_names_set(hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]) -> None:
    """Replace the other names of one room (area_id) or device (entity_id)."""
    if "area_id" not in msg and "entity_id" not in msg:
        connection.send_error(msg["id"], websocket_api.ERR_INVALID_FORMAT, "Give area_id or entity_id")
        return
    try:
        voice_names.async_set_aliases(hass, area_id=msg.get("area_id"), entity_id=msg.get("entity_id"), aliases=msg["aliases"])
    except KeyError:
        connection.send_error(msg["id"], websocket_api.ERR_NOT_FOUND, "Unknown room or device")
        return
    connection.send_result(msg["id"], voice_names.async_names(hass))


def _voice_satellite(hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]):
    if not (registry := _admin_action(hass, connection, msg)):
        return None
    satellite = registry.rt(msg["installation_id"]).satellite
    if satellite is None:
        connection.send_error(msg["id"], "voice_off", "Voice is off for this tablet")
    return satellite


@websocket_api.websocket_command(
    {vol.Required("type"): "kaptain/voice/assistant", vol.Required("installation_id"): INSTALLATION_ID}
)
@websocket_api.require_admin
@callback
def ws_voice_assistant(hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]) -> None:
    """The assistant the tablet uses: its agent, and whether it answers locally first."""
    if satellite := _voice_satellite(hass, connection, msg):
        try:
            connection.send_result(msg["id"], satellite.async_assistant())
        except HomeAssistantError as err:
            connection.send_error(msg["id"], "no_assistant", str(err))


@websocket_api.websocket_command(
    {vol.Required("type"): "kaptain/voice/assistant/prefer_local", vol.Required("installation_id"): INSTALLATION_ID}
)
@websocket_api.require_admin
@websocket_api.async_response
async def ws_voice_prefer_local(hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]) -> None:
    """Turn on "prefer handling commands locally" for the tablet's assistant."""
    if satellite := _voice_satellite(hass, connection, msg):
        try:
            connection.send_result(msg["id"], await satellite.async_prefer_local())
        except HomeAssistantError as err:
            connection.send_error(msg["id"], "no_assistant", str(err))


@websocket_api.websocket_command(
    {
        vol.Required("type"): "kaptain/voice/assistant/prompt",
        vol.Required("installation_id"): INSTALLATION_ID,
        vol.Required("prompt"): vol.All(str, vol.Length(max=20000)),
    }
)
@websocket_api.require_admin
@callback
def ws_voice_prompt(hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]) -> None:
    """Save the instructions of the tablet's assistant's agent (for every device using it)."""
    if satellite := _voice_satellite(hass, connection, msg):
        try:
            connection.send_result(msg["id"], satellite.async_set_prompt(msg["prompt"]))
        except HomeAssistantError as err:
            connection.send_error(msg["id"], "no_prompt", str(err))


# ---- Custom wake words ---------------------------------------------------------------------

WAKE_WORD_ID = vol.All(str, vol.Match(r"^[a-z0-9_]{1,40}$"))


@websocket_api.websocket_command(
    {
        vol.Required("type"): "kaptain/wake_words/model",
        vol.Required("installation_id"): INSTALLATION_ID,
        vol.Required("wake_word_id"): WAKE_WORD_ID,
    }
)
@callback
def ws_wake_word_model(hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]) -> None:
    """A custom wake word model for the tablet to download (base64, with its checksum)."""
    if (found := _own_tablet(hass, connection, msg)) is None:
        return
    registry, _tablet = found
    model = registry.wake_words.model(msg["wake_word_id"])
    entry = next((e for e in registry.wake_words.catalog() if e["id"] == msg["wake_word_id"]), None)
    if model is None or entry is None:
        connection.send_error(msg["id"], websocket_api.ERR_NOT_FOUND, "Unknown wake word")
        return
    connection.send_result(msg["id"], {"id": entry["id"], "sha256": entry["sha256"], "model": model})


def _wake_words(hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]):
    registry = _registry(hass)
    if registry is None:
        connection.send_error(msg["id"], "not_loaded", "Kiosk Kaptain is not set up")
        return None
    return registry.wake_words


@websocket_api.websocket_command({vol.Required("type"): "kaptain/wake_words"})
@websocket_api.require_admin
@callback
def ws_wake_words(hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]) -> None:
    """The custom wake words (the panel's Voice tab)."""
    if (words := _wake_words(hass, connection, msg)) is not None:
        connection.send_result(msg["id"], {"wake_words": words.catalog()})


@websocket_api.websocket_command(
    {
        vol.Required("type"): "kaptain/wake_words/add",
        vol.Required("manifest"): dict,
        vol.Required("model"): vol.All(str, vol.Length(max=MAX_MODEL_BYTES * 4 // 3 + 8)),
    }
)
@websocket_api.require_admin
@callback
def ws_wake_words_add(hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]) -> None:
    """Add a microWakeWord model (base64 .tflite and its .json description) for every tablet."""
    if (words := _wake_words(hass, connection, msg)) is None:
        return
    try:
        model = base64.b64decode(msg["model"], validate=True)
    except (binascii.Error, ValueError):
        connection.send_error(msg["id"], websocket_api.ERR_INVALID_FORMAT, "The model must be base64")
        return
    try:
        entry = words.async_add(msg["manifest"], model)
    except InvalidWakeWord as err:
        connection.send_error(msg["id"], websocket_api.ERR_INVALID_FORMAT, str(err))
        return
    connection.send_result(msg["id"], {"wake_word": entry, "wake_words": words.catalog()})


@websocket_api.websocket_command(
    {
        vol.Required("type"): "kaptain/wake_words/cutoff",
        vol.Required("wake_word_id"): WAKE_WORD_ID,
        vol.Required("probability_cutoff"): vol.Any(None, vol.All(vol.Coerce(float), vol.Range(min=0.05, max=0.999))),
    }
)
@websocket_api.require_admin
@callback
def ws_wake_words_cutoff(hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]) -> None:
    """How sure a custom model must be before it wakes the tablet (null: the model's own)."""
    if (words := _wake_words(hass, connection, msg)) is None:
        return
    if words.async_set_cutoff(msg["wake_word_id"], msg["probability_cutoff"]) is None:
        connection.send_error(msg["id"], websocket_api.ERR_NOT_FOUND, "Unknown wake word")
        return
    connection.send_result(msg["id"], {"wake_words": words.catalog()})


@websocket_api.websocket_command(
    {vol.Required("type"): "kaptain/wake_words/remove", vol.Required("wake_word_id"): WAKE_WORD_ID}
)
@websocket_api.require_admin
@callback
def ws_wake_words_remove(hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]) -> None:
    """Remove a custom wake word from every tablet. A tablet listening for it stops."""
    if (words := _wake_words(hass, connection, msg)) is None:
        return
    if not words.async_remove(msg["wake_word_id"]):
        connection.send_error(msg["id"], websocket_api.ERR_NOT_FOUND, "Unknown wake word")
        return
    registry = _registry(hass)
    for tablet in list(registry.tablets.values()):
        if (tablet.settings.get("voice") or {}).get("wake_word") == msg["wake_word_id"]:
            registry.async_configure(tablet.installation_id, {"voice": {"wake_word": None}})
    connection.send_result(msg["id"], {"wake_words": words.catalog()})


# ---- Fleet (admin) commands --------------------------------------------------------------

@websocket_api.websocket_command({vol.Required("type"): "kaptain/tablets"})
@websocket_api.require_admin
@websocket_api.async_response
async def ws_tablets(hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]) -> None:
    """List every known tablet."""
    registry = _registry(hass)
    tablets = [] if registry is None else await registry.async_describe_all()
    connection.send_result(msg["id"], {"tablets": tablets})


@websocket_api.websocket_command({vol.Required("type"): "kaptain/subscribe_fleet"})
@websocket_api.require_admin
@websocket_api.async_response
async def ws_subscribe_fleet(
    hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]
) -> None:
    """Stream the whole tablet list: once now, then after every change (fleet panel)."""
    registry = _registry(hass)
    if registry is None:
        connection.send_error(msg["id"], "not_loaded", "Kiosk Kaptain is not set up")
        return

    pending: asyncio.Task | None = None
    dirty = False

    async def _send() -> None:
        # Coalesce bursts (connect + register + report) into one message; a change that
        # lands while sending triggers one more round, so the panel never misses the last.
        nonlocal dirty
        while dirty:
            dirty = False
            await asyncio.sleep(0.25)
            if msg["id"] not in connection.subscriptions:
                return
            connection.send_message(
                websocket_api.event_message(msg["id"], {"tablets": await registry.async_describe_all()})
            )

    @callback
    def _changed() -> None:
        nonlocal pending, dirty
        dirty = True
        if pending is None or pending.done():
            pending = hass.async_create_task(_send())

    remove = registry.async_listen_changes(_changed)

    @callback
    def _unsubscribe() -> None:
        remove()
        if pending is not None and not pending.done():
            pending.cancel()

    connection.subscriptions[msg["id"]] = _unsubscribe
    connection.send_result(msg["id"])
    connection.send_message(websocket_api.event_message(msg["id"], {"tablets": await registry.async_describe_all()}))


def _admin_action(hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]) -> TabletRegistry | None:
    registry = _registry(hass)
    if registry is None:
        connection.send_error(msg["id"], "not_loaded", "Kiosk Kaptain is not set up")
        return None
    ids = msg.get("installation_ids") or [msg["installation_id"]]
    if any(i not in registry.tablets for i in ids):
        connection.send_error(msg["id"], websocket_api.ERR_NOT_FOUND, "Unknown tablet")
        return None
    return registry


@websocket_api.websocket_command(
    {
        vol.Required("type"): "kaptain/tablet/adopt",
        vol.Required("installation_id"): INSTALLATION_ID,
        vol.Optional("name"): NAME,
        vol.Optional("area_id"): AREA_ID,
    }
)
@websocket_api.require_admin
@callback
def ws_adopt(hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]) -> None:
    """Adopt a tablet: it becomes an HA device."""
    if _area_error(hass, connection, msg):
        return
    if registry := _admin_action(hass, connection, msg):
        tablet = registry.async_adopt(msg["installation_id"], msg.get("name"), msg.get("area_id", UNSET))
        connection.send_result(msg["id"], registry.as_dict(tablet))


@websocket_api.websocket_command(
    {
        vol.Required("type"): "kaptain/tablet/update",
        vol.Required("installation_id"): INSTALLATION_ID,
        vol.Optional("name"): NAME,
        vol.Optional("area_id"): AREA_ID,
    }
)
@websocket_api.require_admin
@callback
def ws_update(hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]) -> None:
    """Rename a tablet or change its area."""
    if _area_error(hass, connection, msg):
        return
    if registry := _admin_action(hass, connection, msg):
        tablet = registry.async_update(msg["installation_id"], msg.get("name"), msg.get("area_id", UNSET))
        connection.send_result(msg["id"], registry.as_dict(tablet))


@websocket_api.websocket_command(
    {
        vol.Required("type"): "kaptain/tablet/configure",
        vol.Required("installation_ids"): INSTALLATION_IDS,
        vol.Required("patch"): dict,
    }
)
@websocket_api.require_admin
@callback
def ws_configure(hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]) -> None:
    """Change settings on one or many tablets. All-or-nothing: validated for every tablet first."""
    if not (registry := _admin_action(hass, connection, msg)):
        return
    try:
        for installation_id in msg["installation_ids"]:
            apply_patch(registry.tablets[installation_id].config, msg["patch"])
    except (InvalidSettings, vol.Invalid) as err:
        connection.send_error(msg["id"], websocket_api.ERR_INVALID_FORMAT, str(err))
        return
    revisions = {}
    for installation_id in msg["installation_ids"]:
        revisions[installation_id] = registry.async_configure(installation_id, msg["patch"]).revision
    connection.send_result(msg["id"], {"revisions": revisions})


@websocket_api.websocket_command(
    {
        vol.Required("type"): "kaptain/tablet/action",
        vol.Required("installation_ids"): INSTALLATION_IDS,
        vol.Required("action"): vol.In(ACTIONS),
        vol.Optional("params", default={}): vol.Schema({vol.Optional("path"): vol.All(str, vol.Length(max=256))}),
    }
)
@websocket_api.require_admin
@websocket_api.async_response
async def ws_action(hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]) -> None:
    """Run an action on one or many tablets; returns each tablet's acknowledgement."""
    if not (registry := _admin_action(hass, connection, msg)):
        return
    ids = msg["installation_ids"]
    results = await asyncio.gather(*(registry.async_action(i, msg["action"], msg["params"]) for i in ids))
    connection.send_result(msg["id"], {"results": dict(zip(ids, results))})


@websocket_api.websocket_command(
    {vol.Required("type"): "kaptain/tablet/preview", vol.Required("installation_id"): INSTALLATION_ID}
)
@websocket_api.require_admin
@callback
def ws_preview(hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]) -> None:
    """Start or renew the debug camera preview lease (call every few seconds while watching)."""
    if registry := _admin_action(hass, connection, msg):
        if registry.async_request_preview(msg["installation_id"]):
            connection.send_result(msg["id"])
        else:
            connection.send_error(msg["id"], "camera_disabled", "The camera is off for this tablet")


# A point on the tablet's screen, as a fraction of its width and height (0 to 1).
FRACTION = vol.All(vol.Coerce(float), vol.Range(min=0, max=1))
REMOTE_KEYS = ("back", "enter", "backspace", "delete", "tab", "escape", "left", "right", "up", "down", "home", "end")
INPUT_SCHEMA = vol.Any(
    # One step of a touch: down, then moves, then up (or cancel).
    vol.Schema({vol.Required("input"): vol.In(("down", "move", "up", "cancel")),
                vol.Required("x"): FRACTION, vol.Required("y"): FRACTION}),
    # Mouse wheel over a point: positive dy scrolls down, in wheel steps.
    vol.Schema({vol.Required("input"): "scroll", vol.Required("x"): FRACTION, vol.Required("y"): FRACTION,
                vol.Required("dy"): vol.All(vol.Coerce(float), vol.Range(min=-20, max=20)),
                vol.Optional("dx", default=0.0): vol.All(vol.Coerce(float), vol.Range(min=-20, max=20))}),
    vol.Schema({vol.Required("input"): "key", vol.Required("key"): vol.In(REMOTE_KEYS)}),
    vol.Schema({vol.Required("input"): "text", vol.Required("text"): vol.All(str, vol.Length(min=1, max=500))}),
)


@websocket_api.websocket_command(
    {
        vol.Required("type"): "kaptain/tablet/input",
        vol.Required("installation_id"): INSTALLATION_ID,
        vol.Required("event"): INPUT_SCHEMA,
    }
)
@websocket_api.require_admin
@callback
def ws_input(hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]) -> None:
    """Remote control: a touch step, scroll, key or text for a tablet whose screen is being
    watched in the panel. Refused with `not_controlling` when no live view is open."""
    if not (registry := _admin_action(hass, connection, msg)):
        return
    if registry.async_remote_input(msg["installation_id"], msg["event"]):
        connection.send_result(msg["id"])
    else:
        connection.send_error(msg["id"], "not_controlling", "Open the tablet's live screen first")


@websocket_api.websocket_command(
    {vol.Required("type"): "kaptain/tablet/reject", vol.Required("installation_id"): INSTALLATION_ID}
)
@websocket_api.require_admin
@callback
def ws_reject(hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]) -> None:
    """Block a tablet."""
    if registry := _admin_action(hass, connection, msg):
        tablet = registry.async_reject(msg["installation_id"])
        connection.send_result(msg["id"], registry.as_dict(tablet))


@websocket_api.websocket_command(
    {vol.Required("type"): "kaptain/tablet/remove", vol.Required("installation_id"): INSTALLATION_ID}
)
@websocket_api.require_admin
@callback
def ws_remove(hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]) -> None:
    """Forget a tablet and remove its device."""
    if registry := _admin_action(hass, connection, msg):
        registry.async_remove(msg["installation_id"])
        connection.send_result(msg["id"])


# ---- Apps (administrators only) ----------------------------------------------------------

APP_FILE = vol.All(str, vol.Match(app_store.FILE_NAME.pattern))


@websocket_api.websocket_command({vol.Required("type"): "kaptain/apps"})
@websocket_api.require_admin
@websocket_api.async_response
async def ws_apps(hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]) -> None:
    """The APKs kept in Home Assistant, for installing on tablets and setting up new ones."""
    apps = app_store.store(hass)
    connection.send_result(msg["id"], {"apps": await apps.async_list(), "bundled": apps.bundled})


@websocket_api.websocket_command({vol.Required("type"): "kaptain/apps/fetch"})
@websocket_api.require_admin
@websocket_api.async_response
async def ws_apps_fetch(hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]) -> None:
    """Download the Kiosk Kaptain APK this integration goes with from GitHub, if missing."""
    apps = app_store.store(hass)
    bundled = await app_store.async_fetch_bundled(hass)
    connection.send_result(msg["id"], {"apps": await apps.async_list(), "bundled": bundled})


@websocket_api.websocket_command({vol.Required("type"): "kaptain/apps/remove", vol.Required("file"): APP_FILE})
@websocket_api.require_admin
@websocket_api.async_response
async def ws_apps_remove(hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]) -> None:
    apps = app_store.store(hass)
    if not await apps.async_remove(msg["file"]):
        connection.send_error(msg["id"], websocket_api.ERR_NOT_FOUND, "No such app")
        return
    connection.send_result(msg["id"], {"apps": await apps.async_list(), "bundled": apps.bundled})


@websocket_api.websocket_command(
    {
        vol.Required("type"): "kaptain/apps/install",
        vol.Required("file"): APP_FILE,
        vol.Required("installation_ids"): INSTALLATION_IDS,
    }
)
@websocket_api.require_admin
@websocket_api.async_response
async def ws_apps_install(hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]) -> None:
    """Install an APK on tablets over Wi-Fi (silently where Kaptain is Device Owner)."""
    if not (registry := _admin_action(hass, connection, msg)):
        return
    try:
        results = await app_store.async_install(hass, registry, msg["installation_ids"], msg["file"])
    except HomeAssistantError as err:
        connection.send_error(msg["id"], websocket_api.ERR_NOT_FOUND, str(err))
        return
    connection.send_result(msg["id"], {"results": results})


@websocket_api.websocket_command(
    {
        vol.Required("type"): "kaptain/apps/provisioning",
        vol.Required("file"): APP_FILE,
        vol.Required("base_url"): vol.All(str, vol.Match(r"^https?://[^\s/]+$")),
        vol.Optional("wifi"): vol.Schema({
            vol.Required("ssid"): vol.All(str, vol.Length(min=1, max=32)),
            vol.Optional("password"): vol.All(str, vol.Length(max=63)),
            vol.Optional("security", default="WPA"): vol.In(app_store.WIFI_SECURITY),
            vol.Optional("hidden", default=False): bool,
        }),
    }
)
@websocket_api.require_admin
@websocket_api.async_response
async def ws_apps_provisioning(hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]) -> None:
    """The setup QR code's text for a factory-reset tablet: Wi-Fi, where to download
    Kaptain (a link valid for a day) and its checksum. The Wi-Fi password is not kept."""
    apps = app_store.store(hass)
    info = await apps.async_get(msg["file"])
    if info is None or info.get("package") != app_store.KAPTAIN_PACKAGE:
        connection.send_error(msg["id"], websocket_api.ERR_NOT_FOUND, "Choose an uploaded Kiosk Kaptain app")
        return
    connection.send_result(msg["id"], {
        "payload": app_store.provisioning(apps, info, msg["base_url"], msg.get("wifi")),
        "expires_in": app_store.SETUP_LINK_SECONDS,
    })

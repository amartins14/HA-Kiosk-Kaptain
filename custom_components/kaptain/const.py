"""Constants for Kiosk Kaptain."""

DOMAIN = "kaptain"
PROTOCOL = 1
VERSION = "0.31.4"
# The app version this integration goes with: its APK is fetched from the GitHub release
# that carries kaptain-<APP_VERSION>.apk, for installing and updating tablets over Wi-Fi.
# Kept equal to the app's versionName (a test checks it).
APP_VERSION = "0.23.2"

PANEL_URL = "kiosk-kaptain"
STATIC_URL = "/kaptain_static"

STORAGE_KEY = f"{DOMAIN}.tablets"
STORAGE_VERSION = 1

AUTH_CALLBACK_PATH = "/kaptain/auth-callback"

STATUS_PENDING = "pending"
STATUS_ADOPTED = "adopted"
STATUS_REJECTED = "rejected"

ACTION_TIMEOUT = 30  # Seconds a one-shot action may take; expired actions are dropped.
PREVIEW_LEASE = 10  # Seconds a debug preview streams without renewal.
REMOTE_LEASE = 10  # Seconds a remote control session streams the screen without renewal.
MAX_IMAGE_BYTES = 2_000_000  # Largest screen capture or camera frame accepted.

ACTIONS = ("reload", "navigate", "wake", "screen_off", "capture_screen", "camera_snapshot")

SIGNAL_TABLET_ADOPTED = f"{DOMAIN}_tablet_adopted"
SIGNAL_TABLET_REMOVED = f"{DOMAIN}_tablet_removed"
SIGNAL_TABLET_UPDATED = f"{DOMAIN}_tablet_updated_{{}}"
SIGNAL_FRAME = f"{DOMAIN}_frame_{{}}"
SIGNAL_SCREEN_FRAME = f"{DOMAIN}_screen_frame_{{}}"

# Entity keys (unique ID suffix) and their platforms, for the panel's entity links.
ENTITY_KEYS = {
    "online": "binary_sensor",
    "motion": "binary_sensor",
    "charging": "binary_sensor",
    "battery": "sensor",
    "page": "sensor",
    "dashboard": "text",
    "reload": "button",
    "capture": "button",
    "screen": "switch",
    "brightness": "number",
    "kiosk_mode": "select",
    "motion_detection": "switch",
    "security_camera": "switch",
    "screen_capture": "image",
    "camera": "camera",
}

# Entities earlier versions had, as (platform, unique ID suffix); startup removes these and
# nothing else. Add one here when you remove or rename an entity or move it to another platform.
RETIRED_ENTITY_KEYS = (
    ("light", "screen"),  # Now a switch plus a brightness number.
)

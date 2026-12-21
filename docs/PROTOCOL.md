# Protocol

The app and the integration talk over Home Assistant's own WebSocket API
(`/api/websocket`), authenticated with the access token of the HA user the tablet
signed in as. The integration registers `kaptain/...` commands. Protocol version: 1.

The dashboard itself is HA's normal frontend in the app's WebView, signed in through
HA's external-auth bridge (`window.externalApp.getExternalAuth`), so the tablet never
signs in twice. See [External auth bridge](#external-auth-bridge) for who may use it.

## Sign-in

OAuth2 with HA's built-in provider:

- `client_id`: the HA base URL with a trailing slash, for example `https://ha.example.com/`.
- `redirect_uri`: `<base>/kaptain/auth-callback`, on the same host as the client, so HA
  accepts it without fetching a client page. The app intercepts this URL before it
  loads; the integration serves it as a plain "Signed in" fallback page.
- The refresh token is stored encrypted with an Android Keystore key.

### External auth bridge

`window.externalApp` follows HA's external-app contract: `getExternalAuth` and
`revokeExternalAuth` take a JSON string naming a global callback (and `force` for a new
token), and `externalBus` takes a JSON message. The app adds it with
`assets/external-app.js`, which talks to `ExternalAuthBridge.kt` over a `WebViewCompat`
web message listener.

**Who is answered.** All of these must hold, for all three methods:

- the message comes from the top document, as reported by the WebView, not by the page;
- its origin (scheme, host and port) is the configured HA address;
- the app is showing the dashboard, not setup or HA's login page.

Anything else, including calls from frames on HA's own origin, is ignored: no token, no
log out and no error reply. Child frames don't get `window.externalApp` at all.

**Where the reply goes.**

- Only to the document that asked. If it was reloaded, replaced or left meanwhile, the
  reply is dropped; the next document has to ask again.
- To the callback function as it was when the request was made. Replacing the global
  afterwards does not redirect the reply, and a function made in another frame is refused.
- The callback gets `(true, {"access_token", "expires_in"})` for a token, `(true)` for a
  log out and `(false)` on failure. When the session has ended, or after a log out, the
  app also returns to setup.

**Limit.** A browser lets frames of the same origin script the top page. A page served
from HA's own address (for example from `/local/`) and embedded in a dashboard can
therefore still run code as the dashboard. The bridge can't tell the two apart, so embed
only trusted pages from that address. Pages from other origins have no such access.

**Compatibility.** The bridge needs a WebView with the `WEB_MESSAGE_LISTENER` and
`DOCUMENT_START_SCRIPT` features, whatever the Android version. Without them the app
shows setup and asks for a WebView update instead of loading the dashboard. It never
falls back to `addJavascriptInterface`, which can't tell frames apart or tie a reply to a
document. This applies from app 0.23.1 and does not change the `kaptain/...` protocol
version.

## Tablet commands

Every tablet command except `register` includes `installation_id` and is refused
unless that tablet is registered to the same HA user. Commands other than `register`
also need the tablet to be adopted.

### `kaptain/register` (subscription: the control channel)

```json
{"type": "kaptain/register", "protocol": 1, "installation_id": "<uuid>",
 "app_version": "0.2.0",
 "device": {"manufacturer": "samsung", "model": "SM-T580", "android_version": "8.1.0", "sdk": 27}}
```

Errors, and what the app does (`unauthorized` and `unsupported_protocol` handling from
app 0.23.3):

| Code | Meaning | App |
| --- | --- | --- |
| `unauthorized` | The `installation_id` is registered to another HA user. | Says so, closes the connection and stops. Recover by signing in as that user, or have an administrator remove the tablet and then sign in again. |
| `unsupported_protocol` | The integration speaks another `protocol`. | Says "Update the app or integration", closes the connection and stops. Recover by updating whichever is behind, then restart the app or tap *Reconnect*. |
| `unknown_command` | The integration is not loaded. | Says it is not installed and tries again after 10 s. |
| anything else (`invalid_format`, `not_loaded`, …) | | Shows offline and retries, waiting 2 s and doubling up to 60 s. |

After a refusal, the app makes no further attempt until someone signs in again or the app
restarts. *Reconnect* in the local settings makes one attempt.

Result: `{"status": "pending" | "adopted" | "rejected", "name": "...", "ha": {...}}`, where
`ha` is the `ha` event below (from 0.11.0). A rejected
tablet gets no subscription. Otherwise the subscription stays open while the tablet is
connected (this is what *Online* means) and carries events with a `kind`:

| kind | Body | Tablet does |
| --- | --- | --- |
| `status` | `status`, `name` | Shows or hides "waiting for adoption". |
| `config` | `revision`, `config` (the whole settings document) | Applies it in full, stores it for offline restarts, reports `applied_revision`. |
| `stream` | `preview_seconds`, `override` | Streams camera frames for that long (a preview lease, renewed while someone watches); 0 ends it. `override` (fleet camera view) streams even when the camera mode is Off, for this lease only. |
| `action` | `action_id`, `action`, `params`, `expires_in` | Runs the action and answers with `kaptain/action_result` before it expires. |
| `voice` | `event` and its fields (see [Voice](#voice)) | Starts or stops recording, shows what was heard and answered, plays audio. |
| `remote` | `seconds` | Remote control (integration 0.21.0 / app 0.17.0): streams its screen with `kaptain/screen/frame` for that long (a lease, renewed while an administrator watches) and shows that it is being controlled; 0 ends it now. |
| `input` | `input` and its fields (see [Remote control](#remote-control)) | Replays it in the app's window. Only sent while a `remote` lease is open. |
| `ha` | `state` (`starting`, `running` or `stopping`), `boot` (changes when Home Assistant restarts) | Covers the dashboard with "Home Assistant is starting" (or restarting) while it is not `running`. When it becomes `running`, or `boot` changed since the dashboard loaded, reloads the dashboard so every card is there, then uncovers it. Sent to every connected tablet when Home Assistant has started and when it begins to stop. |

On connect, an adopted tablet immediately receives the current `config` and `stream`.
Nothing else is queued: actions sent while a tablet is offline are answered `offline`
by HA and never delivered later.

### `kaptain/report`

```json
{"type": "kaptain/report", "installation_id": "...", "state": {
  "applied_revision": 12, "page": "/lovelace/my-dashboard",
  "screen": {"on": true, "level": 40, "step": 1, "night": false, "method": "dim", "screensaver": false},
  "battery": {"level": 76, "charging": true},
  "kiosk": {"state": "locked", "device_owner": true, "home_app": false, "navigation_hidden": true},
  "adb": {"managed": true, "can_manage": true, "enabled": true, "wifi_port": 5555, "wifi_listening": true, "error": null},
  "motion": {"active": false, "camera": "running", "score": 0.4, "threshold": 10.3, "light": 23, "frames": 120},
  "camera": {"state": "running", "streaming": false, "fps": 0, "input_fps": 16.2, "stream_size": null,
             "capabilities": {"sizes": ["1616x1212", "1280x720", "640x480"], "max_fps": 30}},
  "voice": {"state": "idle", "wake_words": []}
}}
```

Sent after changes (debounced) and every 60 seconds. Unknown keys are dropped.

`adb` (app 0.22.0 or later): `managed` is the settings' `kiosk.adb` (null: left alone),
`can_manage` whether the app is Device Owner, `enabled` Android's debugging switch,
`wifi_port` the port adbd uses on the network (null: USB only) and `wifi_listening`
whether it answers there now. `error` names an exception when the setting could not be
applied (`not_device_owner` without Device Owner).

`voice.state` is `idle`, `listening`, `processing`, `responding` or `error`.
`voice.wake_words` lists the wake word models the app can listen for on the device, as
`{"id": "okay_tablet", "wake_word": "Okay Tablet", "trained_languages": ["en"]}` (`id`
matches `^[a-z0-9_]{1,40}$`, at most 20); the Assist satellite offers them in its
configuration and the panel in its Voice tab. Apps before 0.7.0 report an empty list.
Custom wake words appear here once downloaded and loaded (app 0.14.0 or later);
`voice.wake_word_errors` lists those that could not be, as `{"id": "kaptain", "error": "could not be loaded"}`.
`voice.volume` is the volume answers play at now, in percent (app 0.8.0 or later).

### `kaptain/event`

`{"event": "motion_started" | "motion_stopped" | "touched"}`. Also fired on HA's bus as
`kaptain_event`.

### `kaptain/action_result`

`{"action_id": "...", "action": "capture_screen", "result": "ok" | "failed" | "unsupported", "error": "code", "image": "<base64 JPEG>"}`.
`image` is used by `capture_screen` and `camera_snapshot` (JPEG, at most 2 MB).

### `kaptain/frame`

`{"image": "<base64 JPEG>"}`: one camera frame while streaming. Refused with
`not_streaming` when no stream is wanted. The tablet keeps a few frames in flight and
sends the next one when one is acknowledged, so a slow link lowers the frame rate
rather than building a backlog. Frames go over the WebSocket because it is the one
path every remote-access setup that supports the HA app already allows.

### Remote control

`kaptain/screen/frame` `{"image": "<base64 JPEG>"}`: one frame of what the app's window
shows, while a `remote` lease is open (otherwise refused with `not_streaming`). One frame
in flight: the next is captured when HA acknowledges the last, at most about 12 a second,
longest side 1024 pixels. An unchanged screen is sent again only every 2 seconds.

`input` events, with points as fractions (0–1) of the window's width and height:

| `input` | Fields | Tablet does |
| --- | --- | --- |
| `down`, `move`, `up`, `cancel` | `x`, `y` | One step of a finger touch. A touch with no step for 5 seconds is cancelled. |
| `scroll` | `x`, `y`, `dy`, `dx` (wheel steps, positive is down / right) | A mouse-wheel scroll over that point. |
| `key` | `key`: `back`, `enter`, `backspace`, `delete`, `tab`, `escape`, `left`, `right`, `up`, `down`, `home`, `end` | Presses that key. |
| `text` | `text` (at most 500 characters) | Types it into the focused field. |

The app reports `remote: {"supported": true, "active": bool, "fps": float}` in its state
(app 0.17.0 or later).

### Voice

Only while the tablet's `voice.enabled` setting is on, which is also when its Assist
satellite entity exists; otherwise these commands are refused with `voice_off`.

| Command | Fields | Meaning |
| --- | --- | --- |
| `kaptain/voice/start` | optional `wake_word` (the phrase heard, such as "Okay Tablet", or none); optional `follow_up` (integration 0.19.0+: the tablet listens again after an answer. If HA hears no speech start within 6 seconds it ends the conversation quietly with `end` and `heard: false`, runs no speech to text and keeps no log entry) | The tablet started recording a conversation (microphone button, wake word, or a `listen` event). HA starts the Assist pipeline at speech to text. The result has `binary_handler_id` (integration 0.16.0+): see *Audio as binary messages* below. |
| `kaptain/voice/audio` | `audio`: base64 16 kHz 16-bit mono PCM, at most 64 KB per chunk | One chunk of the recording. Refused with `not_listening` when no conversation is listening: the tablet then stops recording. |
| `kaptain/voice/played` | | The tablet finished playing an answer or an announcement. |

Voice events on the control channel (`kind: "voice"`):

| `event` | Fields | Tablet does |
| --- | --- | --- |
| `listen` | | Starts recording and sends `kaptain/voice/start` (a conversation started from HA: the Talk button or `assist_satellite.start_conversation`). |
| `stop` | | Stops recording: HA heard the end of speech. |
| `speech` | | HA heard speech start (integration 0.19.0+). |
| `stt` | `text` | What was heard. |
| `response` | `text`, `continue_conversation`, `local` (integration 0.20.0+: true when Home Assistant answered by itself, false when its agent did, null when unknown) | The answer as text. With `follow_up` on, the tablet listens again after an agent's answer only when `continue_conversation` is true, and after a local answer always. |
| `play` | `url` | Plays the spoken answer, then sends `kaptain/voice/played`. Sent once per conversation, when the agent has finished writing (just before `response`); for a long answer the sound may still be rendering. Text the agent writes before a tool call is never in it. |
| `announce` | `url`, `preannounce` (a chime URL or none), `text` | Plays the chime (if any) and the announcement, then sends `kaptain/voice/played`. HA waits up to 2 minutes for it. |
| `volume` | `volume` (percent) | Sets the volume for the next answer or announcement only: the Voice tab's test, followed by an `announce`. |
| `end` | `heard` (false: a follow-up where nobody spoke) | The conversation is over. |
| `error` | `message` | The conversation failed; an `end` follows. |

### Custom wake words

microWakeWord models added on the panel's Voice tab (integration 0.18.0 / app 0.14.0).
HA keeps them in its storage (`kaptain.wake_words`) and sends every adopted tablet the
list on the control channel, when it connects and after every change:

```json
{"kind": "wake_words", "models": [{"id": "kaptain", "wake_word": "Kaptain", "trained_languages": ["en"],
  "probability_cutoff": 0.9, "default_cutoff": 0.9, "feature_step_size": 10, "sliding_window_size": 5,
  "tensor_arena_size": 30000, "sha256": "…", "size": 61440, "added": "…"}]}
```

The tablet deletes models no longer listed, downloads each model it does not have (or
whose checksum changed), checks the SHA-256, test-loads it and then reports it in
`voice.wake_words`.

| Command | Who | Fields | Result |
| --- | --- | --- | --- |
| `kaptain/wake_words/model` | tablet | `installation_id`, `wake_word_id` | `{"id", "sha256", "model"}` (base64 .tflite) |
| `kaptain/wake_words` | admin | | `{"wake_words": [...]}` (the list above) |
| `kaptain/wake_words/add` | admin | `manifest` (ESPHome microWakeWord v2 .json), `model` (base64 .tflite, at most 1 MB) | `{"wake_word", "wake_words"}`; replaces a model with the same id. The id is the model file name without `.tflite`; built-in ids are refused. At most 10. |
| `kaptain/wake_words/cutoff` | admin | `wake_word_id`, `probability_cutoff` (0.05–0.999, or `null` for the model's own) | `{"wake_words"}` |
| `kaptain/wake_words/remove` | admin | `wake_word_id` | `{"wake_words"}`; tablets listening for it are set to no wake word. |

The microphone is open only between starting to record and `stop` (or `end`, `error`
or a refused chunk). HA ends a recording that sends no audio for 30 seconds.

**Audio as binary messages** (integration 0.16.0 / app 0.11.0). When the result of
`kaptain/voice/start` has `binary_handler_id`, the tablet sends the recording as binary
WebSocket messages: that id as the first byte, then raw 16 kHz 16-bit mono PCM, in 40 ms
chunks. They get no reply, so the tablet does not wait for HA between chunks; HA's `stop`
event ends the recording. A message with the id alone tells HA the tablet stopped
recording by itself. The handler is removed when the conversation ends. Without the id
(an older integration) the app sends `kaptain/voice/audio` as before.

## Actions

| Action | Params | Notes |
| --- | --- | --- |
| `reload` | | Reloads the page shown. |
| `navigate` | `path` | Must start with `/`. |
| `wake` | `level` (1–100, optional) | Restarts the schedule; `level` is held until the next touch or motion. |
| `screen_off` | | |
| `capture_screen` | | Returns `image`. |
| `camera_snapshot` | | Returns `image`; needs camera Motion only or Security (`camera.enabled`). | <!-- scan:allow: settings field, not an entity -->
| `install_app` | `path`, `sha256`, `size`, `package`, `version_code` | App 0.23.0+. Answers `ok` once the download starts; `path` is a link on HA (`/api/kaptain/apps/file/<token>`, no sign-in, 30 minutes). The app checks size and SHA-256, installs with PackageInstaller (silent as Device Owner) and reports progress as `install` in its state: `state` (`downloading`, `installing`, `waiting` for the person at the tablet, `installed`, `failed`), `package`, `version_code`, `error`. |

Result codes from HA include `offline`, `timeout` (30 seconds) and `not_adopted`.

## Fleet commands (administrators only)

| Command | Purpose |
| --- | --- |
| `kaptain/tablets` | List every tablet with settings (PIN shown only as `has_pin`), state, sync and entity IDs. |
| `kaptain/subscribe_fleet` | The same list now and after every change (bursts merged). |
| `kaptain/tablet/adopt` | `installation_id`, optional `name`, `area_id`. |
| `kaptain/tablet/update` | `installation_id`, `name` and/or `area_id` (`null` clears the area). |
| `kaptain/tablet/configure` | `installation_ids` (one or many), `patch`: partial settings, validated for every tablet before any is changed. `kiosk.pin` sets the PIN (hashed by HA), `null` removes it. |
| `kaptain/tablet/action` | `installation_ids`, `action`, `params`; returns each tablet's result. |
| `kaptain/tablet/input` | `installation_id`, `event` (an `input` event as in [Remote control](#remote-control)); refused with `not_controlling` unless the tablet's live screen is open. |
| `kaptain/tablet/preview` | Starts or renews a 10-second preview lease (needs the camera Motion only or Security). |
| `kaptain/voice/test` | Speaks a test sentence on the tablet at `volume` (0–100) without saving it; answers once played. Needs Voice on. |
| `kaptain/voice/log` | `installation_id`; the tablet's last 50 conversations, newest first: `started`, `source` (`wake_word` or `tablet`), `wake_word`, `heard`, `answer`, `agent`, `local` (answered by HA's own sentence matching), `error`, and `timings` in ms (`speaking`, `stt`, `agent`, `tts`, `wait`: end of speech until the answer starts playing, `total`). Kept across restarts. |
| `kaptain/voice/log/clear` | `installation_id`; forgets them. |
| `kaptain/voice/names` | Rooms (`areas`: `area_id`, `name`, `aliases`) and the entities exposed to Assist (`entities`: `entity_id`, `name`, `aliases`, `area_id`), plus `suggestions`: words from every tablet's voice log that look misheard (`word`, `count`, `example`). |
| `kaptain/voice/names/set` | `area_id` or `entity_id`, and `aliases`: replaces that room's or entity's other names in Home Assistant's registry. Returns the same as `kaptain/voice/names` without suggestions. |
| `kaptain/voice/assistant` | `installation_id`; the assistant (Assist pipeline) the tablet uses: `id`, `name`, `agent`, `agent_name`, `agent_is_local` (Home Assistant's own agent), `prefer_local` (Home Assistant answers what it understands before asking the agent), `stt`, `tts`. Needs Voice on. |
| `kaptain/voice/assistant/prefer_local` | `installation_id`; turns on *Prefer handling commands locally* for that assistant and returns it as above. |
| `kaptain/voice/assistant/prompt` | `installation_id`, `prompt` (at most 20,000 characters); saves the instructions of that assistant's AI agent (its config subentry, or its options in older integrations) and returns the assistant as above. Refused with `no_prompt` when the agent has none (`prompt` is `null` in `kaptain/voice/assistant`). Integration 0.26.0+. |
| `kaptain/apps` | The APKs in `/config/kaptain_apps`: `file`, `package`, `version_code`, `version_name`, `size`, `sha256`, `checksum` (SHA-256 as Android's base64url), or `error` for a file that is not an APK. Also `bundled`: the app this integration goes with (`version`, `state`: `checking`, `downloading`, `ready`, `missing` or `failed`, `file`, `error`), fetched from GitHub after Home Assistant starts. |
| `kaptain/apps/fetch` | Downloads the Kiosk Kaptain APK this integration goes with (`APP_VERSION`) from the GitHub release carrying `kaptain-<version>.apk`, unless it is already in Apps. Returns `apps` and `bundled`. |
| `kaptain/apps/remove` | `file`; deletes it. |
| `kaptain/apps/install` | `file`, `installation_ids`; sends `install_app` to each and returns their answers. |
| `kaptain/apps/provisioning` | `file` (a Kiosk Kaptain APK), `base_url` (the HA address a new tablet reaches), optional `wifi` (`ssid`, `password`, `security`: `WPA`, `WEP` or `NONE`, `hidden`). Returns `payload`, the JSON for Android's setup QR code (Device Owner provisioning: download link valid 24 hours, package checksum, Wi-Fi, and `ha_url` in the admin extras), and `expires_in`. The password is not stored. |
| `kaptain/tablet/reject` | Stop managing; the device is removed. |
| `kaptain/tablet/remove` | Forget the tablet; it waits for adoption if it connects again. |

## Settings document

See `custom_components/kaptain/settings.py` for the schema and defaults:

```json
{
  "dashboard": {"path": "/", "return_after": 0},
  "screen": {"schedule": [{"level": 100, "seconds": 60, "screensaver": false}, {"level": 40, "seconds": 120, "screensaver": false},
                          {"level": 10, "seconds": 300, "screensaver": false}],
             "off_after": false, "wake_on_touch": true, "wake_on_motion": true,
             "night": {"enabled": false, "start": "23:00", "end": "06:30", "max_level": 5},
             "screensaver": {"weather_entity": null}},
  "kiosk": {"mode": "off", "hide_sidebar": false, "hide_toolbar": false, "allow_packages": [], "adb": null, "pin_hash": null, "pin_salt": null},
  "motion": {"enabled": false, "sensitivity": 50, "cooldown": 10},
  "camera": {"enabled": false, "security": false, "rotation": 0, "orientation": "screen", "resolution": null, "quality": 65,
             "max_fps": 15},
  "voice": {"enabled": false, "wake_word": null, "button": true, "volume": null, "sounds": true, "stop_word": false,
            "follow_up": false}
}
```

`voice`: `enabled` makes the tablet an Assist satellite (off: the microphone is never
used); `wake_word` is `null` or the `id` of a wake word the tablet reports
(`^[a-z0-9_]{1,40}$`); `button` shows the microphone button on the tablet's screen;
`volume` (0–100, or `null` to leave the tablet's own) is how loud answers and announcements play;
`sounds` plays a short tone when listening starts and a softer one once speech has ended
(app 0.10.0 or later; the first moments of audio after the tone are sent as silence);
`stop_word` listens on the device for "stop" while an answer or announcement plays, and
stops it (app 0.13.0 or later; nothing is sent to HA for it);
`follow_up` listens again after every answer, so a follow-up needs no wake word (app 0.15.0
or later; from app 0.16.0 the wake word also interrupts an answer while it plays; see `kaptain/voice/start`'s `follow_up`). Without it the tablet listens again only
when the answer asks something (`continue_conversation`).
The assistant pipeline and finished-speaking detection are not settings: they are HA's
own select entities on the tablet's device.

The PIN hash is `sha256(salt + pin)` in hex; the tablet checks typed PINs the same way
without contacting HA.

## HTTP views (administrators only)

| Path | Returns |
| --- | --- |
| `/api/kaptain/camera/<installation_id>/stream` | Live MJPEG while the tablet's camera is Motion only or Security; holds a preview lease while open. With `?fleet=1` (the panel's fleet camera view) any camera mode streams: the lease carries `override` and ends when the viewer disconnects. |
| `/api/kaptain/screen/<installation_id>/stream` | Live MJPEG of the tablet's screen (remote control). Holds the `remote` lease while open and ends it when the last viewer leaves. 404 when the tablet is offline. |
| `/api/kaptain/camera/<installation_id>/snapshot` | The latest camera frame as JPEG. |
| `POST /api/kaptain/apps` | Uploads an APK (the request body, up to 300 MB); stored as `<package>-<versionName>.apk`. Returns its entry as in `kaptain/apps`; 400 when it is not an APK. |
| `/api/kaptain/apps/file/<token>` | **No sign-in:** the APK a link from `install_app` or the setup QR code names, while the link lasts. |

The panel opens them with signed URLs (`auth/sign_path`). Non-admin users get 403.
A `camera` entity exists only while the camera is set to *Security*.

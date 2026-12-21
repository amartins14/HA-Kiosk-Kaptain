# Kiosk Kaptain — v2 design

Status: M0–M5 and most of M6 implemented and tested on hardware (2026-11-29); see
§8 for what remains. Where the build differs from the original plan, the sections
below describe what was built. A from-scratch rewrite of an earlier, single-tablet
kiosk setup (an HA integration plus a companion Android controller app). For usage
see the [user guide](USER_GUIDE.md); for the wire format see [PROTOCOL.md](PROTOCOL.md).

## 1. What it is

An open-source **kiosk fleet manager for Home Assistant**: one Android app on each
wall tablet, one HA integration (installable through HACS) that manages any number
of them. Built for anyone running HA, not for one specific tablet.

### Goals

- **Reliable by design.** Tablets converge to a desired state that HA owns; there
  are no fire-and-forget commands and no "sent but unconfirmed" states.
- **One app on the tablet.** It shows the dashboard, locks the device, controls
  the screen and detects motion. Companion is not required.
- **Any Android tablet, Android 8.0+.** Features scale with what the device allows,
  and the UI shows the tier honestly instead of pretending a control works.
- **Native HA citizen.** Each tablet is an HA device with entities, so automations,
  dashboards and areas work without the custom panel.
- **Easy setup.** Install the APK, scan a QR code or pick the discovered HA
  instance, log in, adopt in HA. Minutes, not an afternoon.
- **Voice, optional.** Kaptain can be a Home Assistant voice satellite (an Assist
  satellite entity per tablet): HA runs the pipeline, the tablet records and plays.
  The microphone is opened only while a conversation runs, or to listen for an
  on-device wake word (which sends nothing until it hears the word). With Voice off the microphone is never used, and users can keep
  another assistant app instead, allowed through the kiosk lock.

### Non-goals

- Our own speech recognition, assistant or cloud voice service: HA's Assist does that.
- Person detection or recognition, recording, cloud services.
- Building our own dashboards. Kaptain displays HA's own dashboards.

### Why not Fully Kiosk Browser

Fully plus HA's Fully Kiosk integration covers device control well, but it is
closed source, its useful features need a paid licence per device, and it has
no fleet model: no desired state, profiles or bulk management. We are building our own.

## 2. Lessons from v1

| v1 problem | v2 answer |
| --- | --- |
| Three cooperating apps (integration, controller APK, Companion) | One app on the tablet that owns the WebView, lock, screen and camera |
| Commands sent as Companion notifications; delivery unconfirmed | Persistent WebSocket; desired state with revisions; tablet reports what it applied |
| JPEG every second uploaded to HA; HA does motion analysis | Motion detected on the tablet; only events are sent; video only on demand |
| Config polled every 5 seconds; retry state machines on both ends | Push over one connection; one reconnect loop on the tablet |
| Back escapes into HA; sidebar hidden through HA's internal page structure | The app owns the WebView: Back is ours, and the HA-internal adapter is isolated to one module |
| `_kiosk` usernames, manual Companion linking, pairing codes | Standard HA login and adoption in the HA UI |
| Voice coupled to kiosk lifecycle (Reconnect, Assist workarounds) | Optional built-in Assist satellite over the same connection, microphone open only during a conversation; or another assistant app allowed through the lock |
| One tablet, Android 8.1 only, Device Owner mandatory | Capability tiers; Device Owner optional |
| Heavy per-release ceremony | CI (tests, hassfest, HACS validation, APK build) plus a short device checklist |

## 3. Architecture

```
┌──────────────── Android tablet ────────────────┐        ┌──────────── Home Assistant ────────────┐
│ Kaptain app                                    │        │ kaptain integration                    │
│  ├─ Dashboard WebView ── external_auth bridge ─┼─HTTPS──┼─▶ HA frontend (dashboards)            │
│  ├─ Connection service ─── /api/websocket ─────┼─WSS────┼─▶ kaptain/* WS commands               │
│  │    (desired state ⇄ reported state, events) │        │    ├─ tablet registry (store)          │
│  ├─ Kiosk controller (launcher / Device Owner) │        │    ├─ devices + entities               │
│  ├─ Screen controller (brightness, on/off)     │        │    ├─ profiles, areas, bulk actions    │
│  ├─ Motion detector (CameraX, on device)       │        │    └─ fleet panel (sidebar)            │
│  └─ Telemetry (battery, storage, uptime, …)    │        │                                        │
└────────────────────────────────────────────────┘        └────────────────────────────────────────┘
        Voice (optional): Assist satellite audio over the same connection;
        or another assistant app allowed through the lock
```

### 3.1 Authentication and connection

Same method as the official Companion app, so it works anywhere Companion works,
including behind reverse proxies and tunnels that already allow native
(Companion-style) clients on `/api/websocket`.

1. **Find HA.** Discover it on the local network (zeroconf `_home-assistant._tcp`),
   scan a QR code shown in the fleet panel, or type the URL.
2. **Log in** on HA's normal login page, shown in the app's own WebView, using
   HA's OAuth2 flow (`/auth/authorize` → `/auth/token`). The `client_id` is the
   HA base URL (e.g. `https://ha.example.com/`) and the `redirect_uri` is on the
   same host (`https://ha.example.com/kaptain/auth-callback`). HA accepts a
   redirect on the same host as the `client_id` without fetching anything, so
   no external page or hosting is needed. The WebView intercepts the redirect
   before it loads and takes the authorization code from it; the integration
   also serves that path with a short "Signed in" page as a fallback.
   This gives an access token plus a refresh token, stored encrypted in the app
   (Android Keystore). A dedicated non-admin HA user per tablet, or one shared
   kiosk user, is recommended and documented. A long-lived access token can be
   pasted as an advanced fallback.
3. **Dashboard login without a second sign-in.** The WebView loads HA with
   `external_auth=1`. HA's frontend then asks the app for tokens through the
   `window.externalApp` bridge, the same way Companion does. The bridge is a
   `WebViewCompat` web message listener for the HA origin only, with
   `assets/external-app.js` providing `window.externalApp` on top. It answers only
   the dashboard's top document: the WebView names the frame each message comes from,
   and a reply goes to the document that asked or nowhere. Android's
   `addJavascriptInterface` can do neither, so there is no fallback to it; a WebView
   without these features gets a message to update. Limit: a frame on HA's own origin
   may script the top page (the browser's same-origin rule), so code there that sets
   out to act as the dashboard still can. The exact rules are in
   [PROTOCOL.md](PROTOCOL.md#external-auth-bridge).
4. **Control channel.** The app opens `/api/websocket`, authenticates, and calls
   the `kaptain/*` commands that the integration registers (§4).

Cosmetic trade-off: HA's login page names the HA address as the client rather
than "Kiosk Kaptain". To be confirmed against HA's redirect check in M1.

### 3.2 Adoption

A tablet that connects sends `kaptain/register` with a stable installation ID,
model, Android version, app version and capabilities. Unknown tablets appear in
the fleet panel as **Pending**. An HA administrator **adopts** a tablet: names it,
picks an area and profile, and it becomes an HA device. **Reject** blocks that
installation ID. A QR code made in the panel can pre-approve the next tablet that
scans it (single use, 10 minutes), which skips the manual adopt step.

Only administrators can adopt, edit or remove tablets. A tablet's own session can
only read its own desired state and report its own state.

## 4. Protocol

All messages travel over HA's WebSocket API as custom commands owned by the
integration. JSON throughout; every schema carries `protocol: 1`.

### 4.1 Desired state (HA → tablet)

The integration stores one **desired-state document** per tablet, built from its
profile plus per-tablet overrides, with an increasing `revision`:

```json
{
  "revision": 42,
  "dashboard": { "url": "/lovelace/my-dashboard", "hide_ha_navigation": true, "zoom": 100 },
  "kiosk":     { "mode": "locked", "allow_packages": ["io.homeassistant.companion.android"] },
  "screen":    { "schedule": [ { "level": 100, "seconds": 60 }, { "level": 40, "seconds": 120 },
                               { "level": 10, "seconds": 300 } ], "off_after_schedule": true,
                 "wake_on_motion": true, "wake_on_touch": true },
  "motion":    { "enabled": true, "sensitivity": 50, "cooldown_seconds": 5 },
  "night":     { "enabled": false, "from": "23:00", "to": "06:30", "max_level": 5 }
}
```

`kaptain/subscribe` streams the current document immediately, then every change.
The tablet applies it in full, idempotently, and reports `applied_revision`. After
a reconnect it simply receives the latest document. Nothing is queued, so nothing
stale is replayed.

### 4.2 Reported state (tablet → HA)

`kaptain/report` sends the full current state (debounced, and at least every 60
seconds as a heartbeat): `applied_revision`, kiosk status, screen on/off and
level, current URL, battery level and charging, storage, Wi-Fi signal, app and
Android versions, capability tier, and any errors as **codes** (never free text).
`kaptain/event` sends discrete events: `motion_started`, `motion_stopped`,
`touched`, `page_error`.

HA shows the difference between desired and applied state for each tablet, for
example "Pending: revision 42, tablet on 41". Online means the WebSocket session
is open; offline is detected when it closes or the heartbeat lapses.

### 4.3 Actions (one-shot)

Things that are not state (`reload`, `wake`, `snapshot`, `restart_app`,
`clear_cache`, `speak_test_tone`) are **actions** with an ID and a deadline
(default 30 seconds). The tablet acknowledges each with `ok`, `failed:<code>` or
`unsupported`. Expired actions are dropped and never run late. HA services return
the acknowledgement, so automations get a real success or failure.

### 4.4 Snapshots, preview and security camera

`camera_snapshot` returns one JPEG (at most 1280 px on the long side) as base64 in
the action result. The camera mode per tablet is Off, Motion only or Security:

- **Off:** the camera is not used at all. Motion detection needs the camera, so the
  settings enforce it: turning the camera off turns motion off, and turning motion on
  sets the camera to Motion only. Stored settings from earlier versions with the
  camera off but motion on are migrated to Motion only at startup.
- **Motion only:** motion detection on the tablet. For checking the camera, the panel's live preview and snapshot use admin-only HTTP views
  (signed URLs). Watching holds a 10-second lease that the viewer renews; the tablet
  streams frames (by default 640 px at up to 15 fps; size, JPEG quality and frame
  rate are per-tablet settings) only while a lease is active. No camera
  entity exists.
- **Security:** the tablet streams continuously and is an
  HA `camera` entity, created and removed as the setting changes.
- Frames go over the control WebSocket (`kaptain/frame`), with up to four in flight.
  HA pushes each frame to MJPEG viewers as it arrives; HA's default MJPEG stream
  polls at a fixed interval and would show far fewer frames.

Only the latest frame and screen capture per tablet are kept, in HA's memory.
Nothing is written to disk or kept on the tablet.

## 5. Android app

- **Stack:** Kotlin, Jetpack, CameraX, OkHttp WebSocket, Coroutines. minSdk 26
  (Samsung SM-T580, Android 8.1), targetSdk current. Package
  `io.github.amartins14.kaptain` (placeholder; see open items).
- **Activity:** one full-screen activity with the dashboard WebView, plus a local
  settings screen protected by a PIN set from HA.
- **Foreground service:** connection, motion and telemetry, so they keep running
  with the screen off. The notification is required by Android and is minimal.
- **Microphone:** requested only when Voice is turned on, and opened only while a
  conversation runs, or to listen for a chosen on-device wake word. With Voice off it is
  never used, and other assistant apps can be allowed through the lock instead.

### 5.1 Capability tiers

| Capability | Basic (any install) | Launcher (set as Home app) | Device Owner |
| --- | --- | --- | --- |
| Dashboard, external auth, Back handled in-app | ✓ | ✓ | ✓ |
| Brightness while app is in front (window brightness, no permission) | ✓ | ✓ | ✓ |
| Wake screen on motion or action | ✓ | ✓ | ✓ |
| Screen off | dim to 0 | dim to 0 | `lockNow()` |
| Survives Home press | — | ✓ | ✓ |
| Lock Task (Home, Recents, notifications blocked) | — | screen pinning (user can exit) | ✓ |
| Power menu blocked | — | — | Android 9+ |
| Silent permission grants, keep screen on while plugged in, reboot | — | — | ✓ |
| Auto-start at boot | ✓ | ✓ | ✓ |

The app reports its kiosk state (`off`, `launcher`, `launcher_not_default`,
`pinned`, `pin_requested`, `locked`, `temporarily_unlocked`, `lock_failed`), whether
it is Device Owner and whether it is the Home app; the panel explains each state.
Brightness uses only the app's window brightness, so no system setting is changed and
nothing needs restoring.

**Assistant compatibility:** `kiosk.allow_packages` is added to the Lock Task
allowlist, so the Companion Assist dialog (or another assistant) can appear over
the kiosk. Volume keys are never blocked by default, so spoken replies stay audible.

### 5.2 Screen controller

Owns the brightness timeline: schedule steps → optional off. Touch, motion or a
`wake` action restarts it from the first step. The optional night window caps the
maximum level. All timers run on the tablet, so the timeline keeps working while
HA is unreachable. In HA the screen is a switch plus a brightness number (not a
light, so "all lights" actions leave it alone).

### 5.3 Motion detector

CameraX image analysis on the front camera; the luminance plane is reduced to a
32×24 grid about three times a second. A cell changes when its difference from the
previous frame, minus the frame's average difference (so lights switching on don't
count), exceeds a threshold that scales with scene brightness (12 levels in daylight,
down to 3 in a dark room). Motion needs enough changed cells, set by the sensitivity,
in two consecutive frames, and clears after the cooldown. Only `motion_started` and
`motion_stopped` are sent, plus a diagnostic score, threshold and light level in
reports. The camera runs only while motion, a preview, a snapshot or the security
camera needs it.

### 5.4 Older WebViews

HA's dialogs size themselves with `dvh`/`svh`, which Chrome supports from version 108.
On older WebViews (Chrome 101 on Android 8) a tall dialog then has no maximum height
and cannot scroll. `WebCompat` rewrites those units to `vh` inside the page's
stylesheets (they appear in CSS variables and `var()` fallbacks, which keep their
text), once per stylesheet, and only where the units are unsupported.

Cards that colour parts with `color-mix()` (Chrome 111+) lose those colours on such
WebViews. `assets/webcompat-colormix.js` (also run by `WebCompat`, only where
`color-mix()` is unsupported) points each affected declaration in a stylesheet that
uses `color-mix()` at a per-element custom property, `var(--kaptain-cm-N, <original>)`,
and sets that property on each matching element to the colour worked out in
JavaScript from the element's own custom properties (sRGB, linear sRGB or Oklab mixing,
premultiplied alpha). Rewriting the rule rather than setting inline styles keeps the
cascade intact. A re-check every second follows state changes. Values written as a bare
`color-mix()` without `var()` are dropped by the old parser and can't be recovered.

### 5.5 Hiding HA navigation

Optional, per tablet, with separate switches for the sidebar and the dashboard toolbar.
A small script injected into the app's WebView only (never into HA itself for other
users) hides them; hiding the sidebar alone also hides the toolbar's menu button, which
would otherwise open an empty drawer. It is the one part
that depends on HA's internal page structure, so it lives in a single class
(`NavigationHider`), covers both the 2026.x layout (`.sidebar-shell`, `.app-content`)
and the older `mdc-drawer` one, re-applies every second as HA re-renders, and fails
open: if it doesn't find the parts, navigation stays visible and the tablet reports
`navigation_hidden: false`.

## 6. HA integration (`kaptain`)

- **Distribution:** HACS custom repository; `custom_components/kaptain/` at the
  repository root. Passes hassfest and HACS validation in CI.
- **Config entry:** one per HA instance (fleet-wide settings). Tablets are
  devices under it, stored in the integration's own store, not as separate config entries.
- **Entities per tablet:**
  - `binary_sensor`: online, motion, charging
  - `sensor`: battery, current page (diagnostic)
  - `switch`: screen, motion detection, security camera
  - `number`: brightness
  - `select`: kiosk mode
  - `text`: dashboard
  - `button`: reload dashboard, capture screen, talk (with Voice)
  - `image`: screen capture
  - `camera`: the front camera
  - `assist_satellite` and the `select`s Assistant and Finished speaking detection:
    only while Voice is on
- **Actions:** `kaptain.navigate`, `reload_page`, `wake`, `screen_off`, `capture_screen`,
  `camera_snapshot`: each targets devices, areas or entities and returns per-tablet
  results. Motion also fires `kaptain_event` on the bus.
- **Fleet panel (sidebar, admin only):** tablets grouped by HA area with online,
  battery, screen, motion and sync chips; pending tablets to adopt; per-tablet tabs
  (overview, dashboard, screen, kiosk, camera, voice); bulk actions including copying all
  settings from one tablet to others; screen captures and live preview; online and
  motion history in HA's own history-graph card (loaded through HA's card helpers; simple bars as a fallback). A plain web component with no build step,
  styled with HA's theme variables.
- **Removal:** rejecting or removing a tablet deletes its device and entities and
  tells the tablet. Entities from earlier versions that no longer exist are removed
  from the entity registry at startup.

## 7. Repository layout

```
android/                    Kotlin app (Gradle)
custom_components/kaptain/  HA integration (Python) and the panel (frontend/panel.js)
docs/                       Design, protocol, user guide, development
tests/                      Integration tests (pytest-homeassistant-custom-component)
                            and panel and app script tests (node --test)
.github/workflows/          CI: Android tests, lint and build, integration and panel
                            tests, hassfest, HACS validation
hacs.json
```

## 8. Build order

Each milestone ends running on the reference device, a Samsung SM-T580
(Android 8.1), the oldest Android version supported.

1. **M0 — Skeleton.** Done.
2. **M1 — Connect.** Done: URL entry, OAuth login, WebView with external auth,
   register / pending / adopt, Online sensor. Not done: zeroconf discovery and QR
   pre-approval.
3. **M2 — Desired state.** Done: settings with revisions (pushed on the `register`
   subscription rather than a separate `subscribe`), reports, applied-vs-latest view,
   actions with acknowledgements, return to dashboard after inactivity.
4. **M3 — Screen.** Done.
5. **M4 — Kiosk.** Done: Home app, Lock Task with allowlist (screen pinning without
   Device Owner), Back handling, hiding HA navigation, PIN local settings. The Device
   Owner path is implemented but not yet tested on hardware.
6. **M5 — Motion and camera.** Done: on-device motion, wake on motion, snapshots,
   live preview and security camera.
7. **M6 — Fleet.** Done: areas, bulk actions (with copy settings), history bars,
   screen captures. Not done: named profiles; phone-width check of the panel.
8. **M7 — Release.** Not started: HACS release, signed APK, licence.

## 9. Moving from another kiosk app

A tablet can have only one Device Owner. If another kiosk or MDM app already
owns the device, it must release ownership first (from its own settings or
admin console). Android 9+ can transfer ownership between apps that support it;
on Android 8.x the only alternative is a factory reset. Then provision Kaptain
via ADB (`dpm set-device-owner`), which requires no accounts on the device, so
Google or vendor accounts may need to be removed temporarily. Launcher and
Basic tiers need no provisioning and can be tried alongside the existing app.

## 10. Open items

Resolved: the same-host login redirect works on HA 2026.11; hiding navigation in the
WebView works on HA 2026.11; motion works in a dark room after brightness-scaled
thresholds.

1. Final package ID and app name before the first public release (package IDs can't
   be changed later).
2. Licence for open-sourcing (MIT or Apache-2.0).
3. Test the Device Owner path (full lock, real screen off) on hardware.
4. Named profiles, discovery and QR pre-approval (§3.2).
5. Release signing and distribution of the APK.

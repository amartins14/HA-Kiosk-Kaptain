# Kiosk Kaptain

Manage your Home Assistant wall tablets from Home Assistant.

Kiosk Kaptain is two parts that work together:

- **An Android app** for each tablet. It shows your Home Assistant dashboard full
  screen, controls the screen brightness, can lock the tablet into kiosk mode, and can
  use the front camera for motion detection and as a camera in Home Assistant.
- **A Home Assistant integration** (installable with HACS) with a **Kiosk Kaptain**
  panel in the sidebar to adopt, configure and watch every tablet, plus entities and
  actions for your automations.

HA keeps the settings for each tablet. A tablet applies them as soon as it is
connected, reports what it applied, and catches up by itself after it was offline.
Nothing is queued or replayed late.

> Status: early. It works end to end on real hardware (Android 8.1 and Home Assistant
> 2026.11) but has no published release yet. Build it from source for now.

## Features

| | |
| --- | --- |
| **Sign-in** | Home Assistant's normal login page in the app, with your own users. No tokens to copy. |
| **Fleet panel** | Waiting-for-adoption list, tablets grouped by area, live online status, battery, screen and sync state. |
| **Dashboard** | Pick the page each tablet shows. Optionally go back to it after someone taps away, after a few minutes without a touch. |
| **Screen** | Brightness schedule in steps, screen off after the last step, wake on touch or motion, night limit. |
| **Kiosk** | Off, Home app, or Locked (Android Lock Task; full lock with Device Owner). Hide HA's sidebar and/or the dashboard toolbar in the app. PIN for the tablet's local settings. |
| **Motion** | Detected on the tablet itself; only motion start and stop are sent. Works in dark rooms. Can wake the screen. |
| **Camera** | Three modes: Off (not used at all), Motion only (with a live preview and snapshot in the panel for checking it), or Security, an always-on camera entity in Home Assistant. |
| **Voice** | Optional: the tablet becomes a Home Assistant voice device (Assist satellite) with an on-device wake word (*Kaptain*, *Okay Nabu*, *Hey Jarvis*, *Hey Mycroft* or your own microWakeWord model, see [Custom wake words](docs/CUSTOM_WAKE_WORDS.md)), a microphone button on the screen, listening sounds, "stop" to interrupt, follow-up questions without the wake word, and its own answer volume. The panel shows recent conversations with what was heard and how long each step took, suggests other names for misheard rooms and devices, and checks that simple commands are answered by Home Assistant itself. |
| **Screen capture** | See what a tablet shows right now. |
| **Remote control** | Control mode on a tablet's page: its screen live in the panel; click, drag, scroll and type to use it from Home Assistant. The tablet shows that it is being controlled. |
| **Bulk actions** | Reload, wake, screen off, capture, show a page, set the dashboard, kiosk mode, or copy all settings from one tablet to others. |
| **History** | Online and motion for the last 24 hours in Home Assistant's own history timeline: hover a segment for its state, start, end and duration. |
| **Automations** | Entities for every tablet, `kaptain.*` actions that return each tablet's result, and `kaptain_event` events. |

Voice is off until you turn on *Use voice* for a tablet; until then the app never uses
the microphone. The wake word is heard on the tablet itself, and audio goes only to
your Home Assistant while a conversation runs. You can keep another assistant app
instead and allow it over the kiosk lock.

## Requirements

- Home Assistant 2025.1 or newer (tested on 2026.12).
- Android 8.0 or newer on the tablet (tested on Android 8.1).
- The tablet must reach Home Assistant on your network or through your usual remote
  address (anything that works for the official Home Assistant app works here).

## Install

### Home Assistant integration

With HACS: add this repository as a custom repository (category *Integration*),
install **Kiosk Kaptain**, and restart Home Assistant.

Manually: copy `custom_components/kaptain` into your Home Assistant
`config/custom_components/` folder and restart.

Then go to **Settings → Devices & services → Add integration → Kiosk Kaptain**.
**Kiosk Kaptain** appears in the sidebar for administrators.

### Tablet app

Until there is a release, build the debug APK (see [docs/DEVELOPMENT.md](docs/DEVELOPMENT.md))
and install it:

```sh
adb install -r android/app/build/outputs/apk/debug/app-debug.apk
```

### Add a tablet

1. Open **Kiosk Kaptain** on the tablet.
2. Enter your Home Assistant address, for example `http://homeassistant.local:8123`.
3. Sign in. A separate non-admin Home Assistant user per tablet is recommended.
4. In Home Assistant, open the **Kiosk Kaptain** panel and **Adopt** the tablet.

## Documentation

- [User guide](docs/USER_GUIDE.md): the panel, every setting, kiosk modes and Device
  Owner, camera and privacy, entities, actions and events, troubleshooting.
- [Custom wake words](docs/CUSTOM_WAKE_WORDS.md): finding, training and adding your own wake word.
- [Protocol](docs/PROTOCOL.md): how the app and the integration talk.
- [Design](docs/DESIGN.md): architecture and decisions.
- [Development](docs/DEVELOPMENT.md): building, testing and trying changes.
- [Changelog](CHANGELOG.md)

## Privacy

- The camera is off until you set it to Motion only or Security for a tablet, and the app asks for
  camera permission only then.
- Motion is detected on the tablet; no images leave it for motion detection.
- Snapshots, the live preview and screen captures are held in Home Assistant's memory
  only (the latest one per tablet) and are never written to disk by Kiosk Kaptain.
- The security camera streams continuously only when you turn it on for that tablet.
- The microphone is used only when *Use voice* is on: while a conversation runs, to
  listen for a wake word on the tablet if you chose one, and to listen for "stop" while
  an answer plays if you turned that on. Wake word and "stop" are heard on the tablet;
  audio goes to Home Assistant only during a conversation. With *Keep listening after an
  answer* on, a conversation includes a few seconds after each answer, and the tablet
  also listens for the wake word (on the device) while it talks, so you can interrupt.
- Home Assistant keeps the text of each tablet's last 50 conversations (what was heard
  and answered) for the Voice tab, never audio. *Clear* forgets them.
- The app talks only to your Home Assistant.

<p align="center">
  <img src="docs/images/logo.svg" alt="" width="120" height="120">
</p>

<h1 align="center">Kiosk Kaptain</h1>

<p align="center">
  <b>Manage your Home Assistant wall tablets from Home Assistant.</b><br>
  An Android kiosk app for each tablet and a <b>Kiosk Kaptain</b> panel in the sidebar:<br>
  adopt, configure and watch every tablet from one place.
</p>

<p align="center">
  <a href="#install"><img src="https://img.shields.io/badge/Marketplace-Custom%20repository-41BDF5?style=for-the-badge&logo=homeassistant&logoColor=white" alt="Install from the Home Assistant Marketplace as a custom repository"></a>
  <img src="https://img.shields.io/badge/Home%20Assistant-2025.1.0%2B-41BDF5?style=for-the-badge&logo=homeassistant&logoColor=white" alt="Home Assistant 2025.1.0 or newer">
  <img src="https://img.shields.io/badge/version-0.31.5-18BCF2?style=for-the-badge" alt="Version 0.31.5">
  <a href="https://github.com/amartins14/HA-Kiosk-Kaptain/actions/workflows/ci.yml"><img src="https://img.shields.io/badge/CI-GitHub%20Actions-2088FF?style=for-the-badge&logo=githubactions&logoColor=white" alt="CI"></a>
  <a href="LICENSE"><img src="https://img.shields.io/badge/License-MIT-blue?style=for-the-badge" alt="MIT licence"></a>
</p>

<p align="center">
  <a href="https://my.home-assistant.io/redirect/hacs_repository/?owner=amartins14&repository=HA-Kiosk-Kaptain&category=integration"><img src="https://my.home-assistant.io/badges/hacs_repository.svg" alt="Open this repository in the Home Assistant Marketplace"></a>
  <a href="https://my.home-assistant.io/redirect/config_flow_start/?domain=kaptain"><img src="https://my.home-assistant.io/badges/config_flow_start.svg" alt="Add the Kiosk Kaptain integration"></a>
</p>

<p align="center">
  <img src="docs/images/fleet.png" alt="Fleet panel: a tablet waiting for adoption, three online tablets with their latest screen captures and battery, the Apps card and Add a tablet" width="90%">
</p>

<sub>Screenshots use made-up sample data and HA's dark theme; the panel follows whatever theme you use.</sub>

---

## Contents

- [Why](#why) · [Features](#features) · [Install](#install) · [Using it](#using-it)
- [How it works](#how-it-works) · [Home Assistant versions](#home-assistant-versions)
- [Limits](#limits) · [Lifecycle](#lifecycle) · [Files and data](#files-and-data) · [Development](#development) · [Support](#support) · [License](#license)

## Why

A wall tablet is easy to set up once and tedious to look after: the page it shows, how
bright it is at night, keeping people out of Android, and noticing when it has dropped
offline all get set on the tablet itself, one tablet at a time.

Kiosk Kaptain moves that into Home Assistant. HA keeps the settings for each tablet. A
tablet applies them as soon as it is connected, reports what it applied, and catches up by
itself after it was offline. Nothing is queued or replayed late.

It is two parts that work together:

- **An Android app** for each tablet. It shows your Home Assistant dashboard full screen,
  controls the screen brightness, can lock the tablet into kiosk mode, and can use the
  front camera for motion detection and as a camera in Home Assistant.
- **A Home Assistant integration** with a **Kiosk Kaptain** panel to adopt, configure and
  watch every tablet, plus entities and actions for your automations.

The project is young: it works end to end on real hardware, and you may still find rough
edges.

## Features

| | |
|---|---|
| 🔑 **Sign-in** | Home Assistant's normal login page in the app, with your own users. No tokens to copy. |
| 🗂️ **Fleet panel** | Waiting-for-adoption list, tablets grouped by area, live online status, battery, screen and sync state. |
| 🧭 **Dashboard** | Pick the page each tablet shows. Optionally go back to it after someone taps away and leaves the tablet untouched. |
| 🔆 **Screen** | Brightness schedule in steps, screensaver, screen off after the last step, wake on touch or motion, night limit. |
| 🔒 **Kiosk** | Off, Home app, or Locked (Android Lock Task; full lock with Device Owner). Hide HA's sidebar and dashboard toolbar in the app. PIN for the tablet's local settings. |
| 🚶 **Motion** | Detected on the tablet itself; only motion start and stop are sent. Works in dark rooms. |
| 📷 **Camera** | Off, Motion only (with a live preview and snapshot in the panel for checking it), or Security, an always-on camera entity in Home Assistant. |
| 🎙️ **Voice** | Optional: the tablet becomes an Assist satellite with an on-device wake word (*Kaptain*, *Okay Nabu*, *Hey Jarvis*, *Hey Mycroft* or [your own](docs/CUSTOM_WAKE_WORDS.md)), a microphone button, follow-up questions and a log of recent conversations. |
| 🖥️ **Screen capture** | See what a tablet shows right now. |
| 🖱️ **Remote control** | A tablet's screen live in the panel: click, drag, scroll and type. The tablet shows that it is being controlled. |
| 📦 **Apps** | Install or update the tablet app, and other APKs, over Wi-Fi. Set up a factory-reset tablet with a QR code. |
| ✅ **Bulk actions** | Reload, wake, screen off, capture, show a page, set the dashboard or kiosk mode, or copy one tablet's settings to others. |
| 📜 **History** | Online and motion for the last 24 hours in Home Assistant's own history timeline. |
| ⚙️ **Automations** | Entities for every tablet, `kaptain.*` actions that return each tablet's result, and `kaptain_event` events. |

## Install

You need Home Assistant and a tablet with **Android 8.0 or newer** on a 32-bit or 64-bit
ARM processor. The tablet must reach Home Assistant on your network or through your usual
remote address. Install the integration first, then the app.

**Marketplace** (recommended)

Home Assistant 2026.11 and newer have a built-in **Marketplace** for community integrations.

1. Use the **Open this repository** button above, or in the Marketplace open ⋮ →
   **Custom repositories** and add `https://github.com/amartins14/HA-Kiosk-Kaptain` as type
   *Integration*.
2. Open **Kiosk Kaptain**, select **Download**, and restart Home Assistant.
3. Use the **Add integration** button above, or go to Settings → Devices & services →
   Add integration → **Kiosk Kaptain**.

**Kiosk Kaptain** then appears in the sidebar for administrators.

**HACS**

On Home Assistant older than 2026.11, the same steps work in [HACS](https://hacs.xyz); the
button above opens HACS there.

**Manual**

Download the source code of a
[release](https://github.com/amartins14/HA-Kiosk-Kaptain/releases), copy its
`custom_components/kaptain` folder into `/config/custom_components/`, restart Home
Assistant, then add the integration as in step 3.

**Tablet app**

Each release on the [Releases page](https://github.com/amartins14/HA-Kiosk-Kaptain/releases)
carries the app it goes with, `kaptain-<app version>.apk`. The app has its own version
number, different from the integration's.

> The published APK is a **debug build, signed with a debug key**, not a signed release
> build. See [Limits](#limits) for what that means.

Download the APK on the tablet and open it (Android asks you to allow installing from
that source), or install it from a computer with USB debugging on:

```sh
adb install kaptain-<app version>.apk
```

A factory-reset tablet can instead be set up with a
[QR code from the panel](docs/USER_GUIDE.md#kiosk-modes-and-device-owner), with no cable.

**Add and adopt a tablet**

1. Open **Kiosk Kaptain** on the tablet.
2. Enter your Home Assistant address, for example `http://homeassistant.local:8123`.
3. Sign in. A separate non-admin Home Assistant user per tablet is recommended.
4. In Home Assistant, open the **Kiosk Kaptain** panel and choose **Adopt** under
   *Waiting for adoption*. Give the tablet a name and an area.

## Using it

The [user guide](docs/USER_GUIDE.md) covers every setting, entity, action and event.

### The fleet

Each tablet is a card, grouped by area. Tick several to run something on all of them or to
change their settings together. Open one for its tabs: Overview, Control, Dashboard,
Screen, Kiosk, Camera and Voice. Changes are saved with **Save**.

<p align="center">
  <img src="docs/images/tablet-screen.png" alt="A tablet's Screen tab: the brightness schedule in three steps, motion and the night limit" width="90%">
</p>

### Kiosk mode

*Home app* makes Kiosk Kaptain the tablet's Home screen. *Locked* uses Android screen
pinning, which the person at the tablet can undo, or a full lock when the app is
[Device Owner](docs/USER_GUIDE.md#kiosk-modes-and-device-owner). On the tablet, tap the
top-left corner five times within three seconds for the local settings (behind the PIN,
when you set one).

### Voice

<p align="center">
  <img src="docs/images/voice.png" alt="A tablet's Voice tab: voice settings, wake word, the assistant and recent conversations with the time each step took" width="70%">
</p>

Voice is off until you turn on *Use voice* for a tablet. To keep another assistant app
instead, leave it off and allow that app over the kiosk lock.

## How it works

- The app signs in on Home Assistant's own login page and shows your dashboard in Android's
  WebView. A tablet stays linked to the user it first signed in with, and sees what that
  user may see.
- The app and the integration talk over Home Assistant's own WebSocket API, on the same
  address as the dashboard. See the [protocol](docs/PROTOCOL.md).
- A tablet does nothing managed until an administrator adopts it. Each adopted tablet is a
  Home Assistant device with its entities.
- Settings live in Home Assistant. Each change increases a revision number, and the panel
  shows whether the tablet has applied it. The tablet keeps the last settings it received,
  so the brightness schedule and kiosk mode carry on while Home Assistant is away.
- Actions are never queued: an offline tablet answers `offline` at once.
- Motion detection and wake words run on the tablet.
- After Home Assistant starts, the integration downloads the matching app from this
  repository's GitHub releases, so that the panel can install it on tablets over Wi-Fi.

The [design document](docs/DESIGN.md) has the architecture and the decisions behind it.

## Home Assistant versions

- **Declared minimum:** 2025.1.0 (`hacs.json`). No test runs against it, so treat
  versions older than the tested ones as untried.
- **Tested in CI:** 2026.2.3 and 2026.12.0.

The panel and a few features build on parts of Home Assistant's frontend that are not a
public interface, so a new Home Assistant release can change how they look or behave.

## Limits

- **The published APK is a debug build.** Android marks it debuggable, so anyone with ADB
  access to the tablet can read the app's data and inspect the dashboard it shows. Leave
  ADB off on tablets others can reach. An update must be signed with the same key as the
  installed app, so an APK you build yourself can't update a published one (or the other
  way round) without uninstalling first.
- The panel is for administrators only, and Home Assistant holds one Kiosk Kaptain entry.
- A tablet belongs to the Home Assistant user it first signed in with. To move it, remove
  it in the panel, then sign out on the tablet and sign in as the new user.
- Without Device Owner, *Locked* can be undone at the tablet, *screen off* is the lowest
  backlight behind a black cover, and Android asks someone to confirm each app install.
  Device Owner normally needs a factory-reset tablet with no accounts.
- An `http://` address is not encrypted: sign-in and everything the tablet sends cross
  your network in the clear. Use `https://` outside a network you trust.
- The app needs an up to date Android System WebView or Chrome (from about 2021 or later).
- Screen capture, the camera and voice depend on the tablet's hardware and permissions.
  The security camera uses roughly 200 KB/s per tablet at the default settings.
- A brightness schedule has up to six steps; a PIN is 4 to 8 digits; up to 10 other apps
  can be allowed over the lock; up to 10 custom wake words of at most 1 MB each; an
  uploaded APK is at most 300 MB.
- Actions reach only tablets that are online.

## Lifecycle

- **Install:** see [Install](#install). The integration needs access to GitHub to fetch
  the app; without it everything else works, and you can upload the APK on the panel's
  *Apps* card.
- **Update:** update the integration from Settings → Updates (Marketplace or HACS) and
  restart. Then use **Update all** on the *Apps* card for the tablets. Without Device
  Owner, someone confirms on each tablet.
- **Roll back:** pick an older version in the Marketplace or HACS. Android does not
  install an older app over a newer one, so going back on a tablet means uninstalling the
  app and signing in again.
- **Disable:** disabling the integration removes the panel. Tablets keep the last settings
  they received, **including kiosk mode**.
- **Remove:** first set *Kiosk mode* to **Off** on every tablet and wait until none shows
  *Settings pending*. Then delete the integration under Settings → Devices & services,
  remove it in the Marketplace or HACS (or delete `custom_components/kaptain`) and restart.
  On each tablet, sign out and uninstall the app; a Device Owner tablet needs a factory
  reset to release it.
- **What stays behind:** deleting the integration leaves its files in
  `/config/.storage/kaptain.*` (tablets and settings, conversation text, wake words) and
  the APKs in `/config/kaptain_apps/`. Delete them by hand if you don't want them. History
  that Home Assistant's recorder kept stays until the recorder purges it. The Home
  Assistant users you made for tablets stay too.
- **Changes to revert by hand:** removing Kiosk Kaptain does not undo what the Voice tab
  [changed in Home Assistant's own settings](#changes-to-home-assistants-own-settings):
  the agent's instructions, other names for areas and entities, and *Prefer handling
  commands locally* on the assistant.
- **Sign-ins stay listed:** signing out on a tablet, or uninstalling the app, only clears
  the tablet's copy of the sign-in. Its refresh token stays on that Home Assistant user
  until you delete it in the user's profile (**Security** → **Refresh tokens**) or Home
  Assistant expires it. Check this if a tablet signed in as a real person rather than a
  dedicated user.
- **Forget one tablet:** **Remove** on its Overview tab deletes its settings,
  conversations and device. **Reject** removes the device but keeps the record, so it
  stays blocked. Neither clears the settings kept on the tablet, so turn kiosk mode off
  first.

## Files and data

| What | Where |
|---|---|
| Tablets: identifier, user, name, model, Android and app versions, settings (the PIN as a salted hash) | `/config/.storage/kaptain.tablets` |
| Each tablet's last 50 conversations, as text | `/config/.storage/kaptain.voice_log` |
| Custom wake word models | `/config/.storage/kaptain.wake_words` |
| The tablet app downloaded from GitHub, and APKs you upload | `/config/kaptain_apps/` |
| Screen captures, camera frames, remote control frames | Home Assistant's memory only |
| Home Assistant address, installation id, last settings (with the PIN hash) | The app's private storage on the tablet |
| The Home Assistant sign-in token | On the tablet, encrypted with an Android Keystore key |
| Downloaded custom wake words, and the dashboard's own web data | The app's private storage on the tablet |

The integration connects to GitHub (`api.github.com` and the release download) to fetch
the app when it does not already have the matching version. It sends no data about your
home or your tablets.

### Changes to Home Assistant's own settings

The Voice tab can also change settings that belong to Home Assistant or to another
integration. It does so only when you use these controls, and they apply beyond Kiosk
Kaptain:

- **Agent instructions:** saving them overwrites the conversation agent's prompt, kept in
  that agent integration's own settings. Kiosk Kaptain keeps no copy of the old text.
- **Other names:** adding or removing one edits the aliases of an area or entity in Home
  Assistant's registries, which changes what Assist understands everywhere.
- **Answer simple commands locally:** this turns on *Prefer handling commands locally* for
  the tablet's assistant, which other voice devices may share. Turn it off again under
  Settings → Voice assistants.

### Privacy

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

What happens to speech and text inside Home Assistant depends on the assistant you pick:
its speech-to-text, conversation agent and text-to-speech may be cloud services.

## Development

```sh
cd android && ./gradlew testDebugUnitTest lintDebug assembleDebug    # the app
node --check custom_components/kaptain/frontend/panel.js              # panel syntax
node --test tests/test_panel.mjs tests/test_external_app.mjs          # panel and sign-in script
node --test tests/test_screensaver.mjs                                # screensaver script (needs Chrome)
pytest -q tests                                                       # integration (Linux or WSL)
```

[docs/DEVELOPMENT.md](docs/DEVELOPMENT.md) covers the setup, signing, testing against a
specific Home Assistant release and how releases are made. Changes in each version are in
[CHANGELOG.md](CHANGELOG.md).

## Support

Kiosk Kaptain is free and open source. Bugs and ideas go in
[issues](https://github.com/amartins14/HA-Kiosk-Kaptain/issues). Start with the user
guide's [troubleshooting](docs/USER_GUIDE.md#troubleshooting), and leave addresses, tokens
and other personal details out of what you post.

## License

[MIT](LICENSE). Code and wake-word models copied from other projects stay under Apache-2.0.
[NOTICE.md](android/app/src/main/cpp/NOTICE.md) lists them and the libraries fetched at build
time, which have their own licences. The libraries bundled with the panel carry theirs in
[its folder](custom_components/kaptain/frontend).

# User guide

- [Adding and adopting tablets](#adding-and-adopting-tablets)
- [The Kiosk Kaptain panel](#the-kiosk-kaptain-panel)
- [Settings](#settings)
- [Kiosk modes and Device Owner](#kiosk-modes-and-device-owner)
- [Local settings and PIN](#local-settings-and-pin)
- [Camera, motion and captures](#camera-motion-and-captures)
- [Remote control](#remote-control)
- [Voice conversations](#voice-conversations)
- [Entities](#entities)
- [Actions](#actions)
- [Events](#events)
- [Automation examples](#automation-examples)
- [Troubleshooting](#troubleshooting)

## Adding and adopting tablets

1. Install the app on the tablet and open it.
2. Enter your Home Assistant address. Use the address the tablet can reach: on your
   network, for example `http://homeassistant.local:8123` or `http://192.0.2.10:8123`;
   from anywhere, your usual `https://` address. Include the port when it isn't the
   default.
3. Sign in on Home Assistant's own login page. Use a separate non-admin user per
   tablet when you can: what that user may see in Home Assistant is what the tablet
   shows.
4. The tablet now waits for adoption. In Home Assistant, open **Kiosk Kaptain**,
   find it under **Waiting for adoption**, choose **Adopt**, and give it a name and an
   area. It becomes a Home Assistant device with its entities.

**Reject** stops managing a tablet and keeps it out until you choose **Allow again**.
**Remove** forgets it; if its app connects again, it waits for adoption again.

A tablet stays bound to the Home Assistant user it first signed in with. Another user
cannot take over its record.

The app signs in only the dashboard itself, never a page embedded in it. A page embedded
from Home Assistant's own address (for example from `/local/`) can still act as the
dashboard, because browsers trust pages from the same address, so embed only pages you
trust there.

## The Kiosk Kaptain panel

Only administrators see the panel. Explanations sit behind the small **?** next to a
setting or section: point at it to read it, or tap it on a touch screen (the next tap
or a scroll closes it). On wide screens the Overview, Screen and Camera tabs use two
columns.

**Fleet.** Each tablet is a card, grouped by area, with its latest screen capture and
the time it was taken, plus chips for online state, battery, screen, motion and camera
streaming. **Capture all** takes a screen capture of every online tablet at once; the
capture button on a card does it for that tablet. A tablet that was offline or did
not answer shows that on its card (with the previous capture dimmed behind it, if
there is one).

**Screen or Camera.** The switch on the *Tablets* header changes what the cards
show. *Camera* asks whether to stream from every tablet for this view only, or show
only tablets already set to Security. Streaming for the view does not change any
tablet's camera mode: it is a lease Home Assistant renews only while the page shows
the cameras, so the tablets stop within about 10 seconds after you switch back to
Screen, open a tablet or leave the page, even if the browser closes.

**Settings pending** means the tablet has not applied the latest
settings yet (for example because it is offline); it catches up when it connects.

**Bulk actions.** Tick tablets (or the box next to *Tablets* to tick all) and a bar
appears listing the selected tablets, with two groups:

- **Do now** runs once on the selected tablets that are online and saves nothing:
  Reload, Wake screen, Screen off, Capture screen, Show a page.
- **Change settings** saves settings for the selected tablets (offline ones catch up
  when they reconnect), after a confirmation that names the tablets: Dashboard, Kiosk
  mode, and **Copy from tablet**, which copies dashboard, screen, motion, kiosk (without
  the PIN), camera and voice settings from one tablet to the others.

Hover a button for what it does. Results are shown per tablet: for example *2 done, 1
not (offline)*.

**Tablet page.** Open a tablet for its tabs:

- **Overview**: status, Reload, Wake screen, Screen off, Capture screen, Remote control, the latest
  screen capture, the last 24 hours of online and motion in Home Assistant's history timeline (hover for times and durations), details, Reject and Remove.
- **Control**: *Control mode* shows the tablet's screen live and lets you use it from
  the panel (see [Remote control](#remote-control)).
- **Dashboard**: name, area, the page it shows, and *go back* after a touch-free
  delay.
- **Screen**: brightness schedule, screen off, wake on touch, motion detection and
  wake on motion, night limit; any step can show the screensaver.
- **Kiosk**: mode, hide navigation, allowed apps, PIN.
- **Camera**: camera mode (Off, Motion only, Security), rotation, orientation (follow
  the screen, or keep frames landscape or portrait whatever the screen does), the stream's
  resolution, JPEG quality and frame rate (from what that tablet's camera supports;
  if the camera can't stream the chosen size, the tab says which size it sends
  instead), and *Check the camera* with a live preview and snapshot.
- **Voice**: use the tablet as a Home Assistant voice device, the microphone button on
  its screen, the wake word, and what the voice device is doing now.

Changes are saved with **Save** at the top; **Discard** drops them. Changes made
elsewhere while you have the page open (an automation, another administrator) appear
by themselves unless you were editing the same section.

## Settings

Every tablet has one settings document in Home Assistant. Each change increases its
revision; the panel shows whether the tablet has applied it.

### Dashboard

| Setting | Meaning |
| --- | --- |
| Show | The page the tablet shows: the default (`/`), any dashboard, or any path inside Home Assistant. |
| Go back | When someone taps to another page: stay there, or return to the assigned page after 1, 2, 5, 10 or 30 minutes or 1 hour without a touch. |

### Screen

| Setting | Meaning |
| --- | --- |
| Brightness schedule | Up to six steps, each a brightness (0–100 %) held for a time. The first step starts again at every touch or motion (when enabled). |
| Turn the screen off after the last step | Otherwise the screen stays at the last step's brightness. |
| Wake on touch | A touch restarts the schedule. When the screen is off, that touch only wakes it and does not press anything. |
| Wake on motion | Motion restarts the schedule. Needs motion detection. |
| Night limit | Between two times (may cross midnight), no step is brighter than the night maximum. |
| Screensaver | A switch on each brightness step. During a step that shows it, Home Assistant's clock card (time and date) and weather forecast card cover the dashboard, drawn by Home Assistant in the dashboard's theme. A touch or motion restarts the schedule and brings the dashboard back; that touch does not press anything. *Screensaver weather* picks the weather entity; empty uses the first one, and without any only the clock shows. |

The schedule runs on the tablet, so it keeps working while Home Assistant is away.
Without Device Owner, *off* is the lowest backlight behind a black cover; with Device
Owner it is a real screen-off.

### Kiosk

See [Kiosk modes and Device Owner](#kiosk-modes-and-device-owner).

| Setting | Meaning |
| --- | --- |
| Mode | Off, Home app or Locked. |
| Hide Home Assistant's sidebar and toolbar | In the app's own view only; other Home Assistant users are not affected. If a Home Assistant update changes its layout, they simply stay visible. |
| Apps allowed over the lock | Android package names that may appear over a full lock, for example an assistant app. |
| PIN | 4 to 8 digits for the tablet's local settings. Home Assistant stores only a salted hash. |
| ADB debugging | Leave as it is, Always on or Always off. See [ADB debugging](#adb-debugging). Needs Device Owner. |

### Motion (Screen tab)

Motion is with the screen settings because its main use is waking the screen. It
uses the front camera, but on the tablet only: no pictures leave it. It needs the
camera set to *Motion only* or *Security*; with the camera *Off* these settings are
greyed out.

| Setting | Meaning |
| --- | --- |
| Detect motion | Runs motion detection and adds a *Motion* sensor. |
| Wake on motion | Motion restarts the brightness schedule, like a touch. |
| Sensitivity | 1–100. Higher reacts to smaller movement. The card shows the live score and the score needed, for tuning. |
| Clear after | Seconds without motion before *Motion* turns off. |

### Camera

| Camera | Meaning |
| --- | --- |
| Off | The camera is not used at all: no motion detection, pictures or video. The motion settings are greyed out. |
| Motion only | The camera is used on the tablet for motion detection. No pictures leave the tablet, except a live preview and snapshot in the panel when an administrator checks the camera. No camera appears in Home Assistant. |
| Security | Also adds a *Camera* entity to Home Assistant that streams all the time, for recording, dashboards and other camera uses. About 200 KB/s. Motion detection keeps working. |

Choosing *Motion only* turns motion detection on; choosing *Off* turns it off. Turning
motion detection on (for example with its switch) while the camera is Off sets the
camera to Motion only.

**Rotate** (0, 90, 180 or 270 degrees) is for tablets mounted another way round.

### Voice

| Setting | Meaning |
| --- | --- |
| Use voice | The tablet becomes a Home Assistant voice device (an *Assist* satellite), like a voice assistant speaker. Off: the microphone is never used. |
| Microphone button on the screen | A button in the bottom-right corner of the tablet's screen that starts a conversation. With a wake word chosen you can turn it off. |
| Wake word | A word the tablet listens for, on the device, to start a conversation: *Okay Nabu*, *Hey Jarvis* or *Hey Mycroft* (app 0.7.0 or later), *Kaptain* (app 0.14.0 or later; one word, so it wakes by mistake a little more easily than a longer phrase), a custom wake word (below), or none. Also chosen on the tablet's device page in Home Assistant, like other voice devices. |
| Wake word sensitivity | How readily the wake word wakes the tablet (integration 0.24.0 / app 0.20.0). *Normal* uses the model's own threshold (for a custom wake word, the number chosen beside it). If the tablet wakes when nobody said the word (TV, music, people talking), choose *Lower* or *Lowest*: the tablet then needs to be surer, for a little longer, before it wakes, which removes most false wakes but means you sometimes say the word again. While an answer plays the tablet is always one step less sensitive, because the microphone hears the tablet's own voice. Conversations that started by mistake show as *No speech heard* under *Recent conversations*. |
| Reduce background noise | Off, Low, Medium, High or Highest (integration 0.25.0, any app version). Lowers steady background noise (a fan, an air conditioner, traffic hum) in what speech to text hears, with the same noise reduction Home Assistant uses for other voice devices. It does not remove voices, so a TV talking is still heard: for wakes from a TV, lower the wake word sensitivity instead. Higher levels can make quiet speech harder to understand. Off by default. |
| (no setting) Staying quiet | An answer that is only *(silêncio)* (or *silêncio*, *silence*, *ignorar*, *ignore*, or nothing) is not spoken: the tablet goes back to waiting quietly, and *Recent conversations* marks it *Ignored* (integration 0.26.0). A conversation agent can't answer with nothing at all, so to make it ignore the TV or background talk, tell it in its instructions to answer only *(silêncio)* then. |
| (no setting) Thinking quietly | Text the agent writes before it uses a tool ("I'll check the lights…") is its thinking: the tablet speaks and shows only the final answer, and *Recent conversations* keeps the thinking (integration 0.31.1). |
| Sounds | A short tone when the tablet starts listening, and a softer one when it has heard you and is working on the answer, so you know you were heard while you wait (app 0.10.0 or later). On by default. |
| Say “stop” to interrupt | While an answer or announcement plays, the tablet listens on the device for “stop” and stops talking (app 0.13.0 or later). Nothing is sent to Home Assistant for it. Off by default, because it opens the microphone while announcements play too. Tapping the conversation card on the screen always stops an answer. |
| Keep listening after an answer | After an answer the tablet listens for about six more seconds, so you can ask a follow-up ("and in the bedroom?") without the wake word (integration 0.19.0 / app 0.15.0). The assistant keeps the conversation for a few minutes, so it knows what "it" or "there" means. The assistant decides: after an answer from its conversation agent (an AI) it keeps listening only when the agent expects a reply, which Home Assistant takes from an answer that ends with a question, so after "thank you" it stops (integration 0.20.0 / app 0.16.0). To steer it, tell the agent in its instructions to end with a short question when a follow-up is likely. After a command Home Assistant carried out by itself it always listens briefly. If nobody speaks it stops quietly: nothing is sent for speech to text and the Voice tab keeps no entry. To interrupt an answer with a new question, say the wake word while the tablet talks: it stops and listens right away (app 0.16.0 or later; needs a wake word chosen). Not after an answer you stopped. Off by default; off, the tablet listens again only when the assistant asks you something. |
| Volume | How loud answers and announcements play (app 0.8.0 or later). Until you choose one the tablet keeps its own volume. *Test* speaks a sentence on the tablet at the chosen volume without saving it. |

The *Assistant* card shows which assistant the tablet uses and, for an AI conversation
agent with instructions (a prompt), lets you edit and save them there (integration
0.26.0). They are saved to the agent, so every device that uses it gets them.

The assistant and how quickly it decides you finished speaking are chosen on the
tablet's device page, with its *Assistant* and *Finished speaking detection* entities.
See [Voice conversations](#voice-conversations) for how conversations work.

**Custom wake words** (integration 0.18.0 / app 0.14.0). Add your own microWakeWord
model under *Custom wake words* on the Voice tab: *Add wake word*, then choose the model
(`.tflite`) and its description (`.json`) together, as made by the microWakeWord training
tools or shared for ESPHome voice devices (version 2 models). It is added for every
tablet: each downloads it and then offers it under *Wake word*; the list says whether it
is ready on the tablet you are looking at. The number beside it is how sure the model
must be before the tablet wakes: raise it if the tablet wakes by itself, lower it if it
often misses you. Removing a wake word deletes it from every tablet.
Where to find a model, how to train one and how to tune it:
[Custom wake words](CUSTOM_WAKE_WORDS.md).

**Assistant.** With voice on, the Voice tab says which assistant the tablet uses and
who answers: Home Assistant by itself, Home Assistant first and then an agent (such as
an AI), or the agent for everything. Home Assistant answers a command it understands in a
few hundredths of a second; an agent takes seconds. When every command goes to the agent,
*Answer simple commands locally* turns on the assistant's *Prefer handling commands
locally* option (for every device that uses that assistant).

**Recent conversations.** Below the settings, the Voice tab lists the tablet's last 50
conversations: what Home Assistant heard, its answer, whether Home Assistant answered by
itself or asked the conversation agent, and how long each step took. *Answer after* is
how long the person waited, from the end of speaking until the answer started to play.
The top line shows the median wait and how many commands Home Assistant answered by
itself, which is usually much faster than an agent. A word heard wrong again and again
(a room name heard as a similar-sounding word, say) can be added as another name for that
room or device in Home Assistant. Only text is kept, never audio; *Clear* forgets them.

**Names Assist understands.** The last card on the Voice tab lists your rooms with their
other names (*aliases* in Home Assistant), and the devices exposed to Assist that have
other names. Type a name and *Add* it, or tap × on a name to remove it. Under *Heard but
not understood* it suggests words from recent conversations that Home Assistant did not
answer by itself, that are not part of any room or device name, and that never appeared
in a command it did understand: usually a room or device name written the way it sounds.
Pick the room or device it meant and *Add*. Names apply to every voice device in Home
Assistant, and a command that matches a name is usually answered by Home Assistant
itself, without the slower conversation agent.

## Kiosk modes and Device Owner

| Mode | What happens | Needs |
| --- | --- | --- |
| Off | A normal app. | Nothing. |
| Home app | Kaptain is the tablet's Home screen, so Home always returns to it. The tablet asks the person there to choose Kaptain as the Home app once. | Nothing. |
| Locked, without Device Owner | Android screen pinning. The person at the tablet confirms it once, and can undo it with a key combination (usually holding Back and Recents). | Nothing. |
| Locked, with Device Owner | Full lock: Home, Recents and notifications are blocked. Allowed apps can still appear. The screen can really turn off. | Device Owner. |

**Making Kaptain Device Owner.** Android allows this only on a tablet without
accounts (usually right after a factory reset, before adding a Google account), and
only one app can be Device Owner. With USB debugging enabled:

```sh
adb shell dpm set-device-owner io.github.amartins14.kaptain/.KaptainAdminReceiver
```

If another kiosk or device-management app is already Device Owner, release it from
that app first, or factory reset. To undo Device Owner later, factory reset the tablet
(or use an app that can release it).

**Or with a QR code, no cable (app 0.23.0+).** Upload the Kiosk Kaptain APK under
**Apps** in the panel, then choose **Set up with a QR code** under *Add a tablet*. Enter
the Home Assistant address the tablet can reach and, optionally, the Wi-Fi network and
password. On a factory-reset tablet, tap the same spot of the first setup screen six
times; Android opens a QR reader (Android 7 and 8 download it first, so they need Wi-Fi
for that). Scan the code: the tablet joins the Wi-Fi, downloads Kiosk Kaptain from Home
Assistant, checks its checksum, installs it and makes it Device Owner. Kiosk Kaptain
then opens with the address filled in; sign in and adopt it as usual. The code works
for 24 hours and contains the Wi-Fi password, so don't share it. Some manufacturers'
setup screens differ; try it once on a spare tablet before relying on it.

## Installing apps over Wi-Fi

The panel's **Apps** card keeps Android apps (.apk) in Home Assistant, in
`/config/kaptain_apps` (an APK copied there by hand is listed too). **Install…** sends
one to the selected tablets (or all of them); the bulk bar has **Install app** too.
Each online tablet downloads it from Home Assistant over a link that works for 30
minutes, checks its SHA-256, and installs it:

- **With Device Owner** Android installs it without asking anyone. This includes
  Kiosk Kaptain itself: an update restarts the app, which reconnects on its own. No
  ADB, no USB, and it keeps working after the tablet restarts.
- **Without Device Owner** the tablet shows Android's install prompt, and the person
  there confirms (the tablet must allow Kiosk Kaptain to install apps).

**Kiosk Kaptain itself comes with the integration (0.31.0+).** Each release on GitHub
carries the app it goes with (`kaptain-<version>.apk`). After Home Assistant starts,
the integration downloads that app into Apps by itself, so the Apps card shows
*Kiosk Kaptain 0.23.0* (for example) ready to install. Tablets on an older app show
*Update available*, and **Update all** updates them in one go. If the download fails
(no internet, or a release without the file), the card says why and offers
**Download** to try again. Android only accepts an update signed with the same key
as the app on the tablet.

The tablet's card shows *Downloading app*, *Installing app*, *Confirm the install on
the tablet* or *App install failed* (hover for the reason). An update must be signed
with the same key as the installed app; Android refuses it otherwise. The
`kaptain.install_app` action does the same from automations or scripts, and
`POST /api/kaptain/apps` (an admin's token, the APK as the body) uploads one.

### ADB debugging

With Kaptain as Device Owner, the Kiosk tab can keep Android's debugging connection
(ADB) **Always on**, so apps can be installed and updated from a computer, or
**Always off**. *Leave as it is* (the default) changes nothing.

- **Always on** turns USB debugging on, turns it straight back on if someone switches
  it off on the tablet, and keeps Wi-Fi connected while the screen is off.
- **ADB over Wi-Fi** is opened by a computer, not by an app: Android 8 lets no app open
  that port, and forgets it on every restart. After a restart, connect a USB cable once
  and run `adb tcpip 5555`. Until the next restart, Kaptain keeps it reachable (turning
  debugging back on reopens the same port).
- The panel and the *ADB over Wi-Fi* sensor show whether ADB answers over the network
  now, so an automation can tell you when it needs that USB step.

Needs app 0.22.0 or later. The *ADB debugging* switch entity does the same as the panel.

## Local settings and PIN

On the tablet, tap the top-left corner five times within three seconds. With a PIN
set in Home Assistant, the PIN is asked first; five wrong PINs lock it for a minute.

The local settings show the server, connection, applied revision, kiosk state and app
version, and offer: Back to dashboard, Reconnect, Exit kiosk for 5 minutes (when
locked), Android settings and App info (when not locked), and Sign out.

## Camera, motion and captures

**Permission.** The app asks for camera permission the first time the camera is set
to Motion only or Security for that tablet; someone at the tablet taps *Allow*. With
Device Owner it can be granted without asking.

**Motion** runs on the tablet at a few frames per second and adapts to the light, so a
hand is noticed in a dark room. Only *motion started* and *motion stopped* are sent.

**Checking the camera.** In Motion only or Security, the panel's Camera tab shows
live video while the preview is open; in Motion only the tablet streams only while
someone watches and stops by itself shortly after.
It is served by Kiosk Kaptain to administrators only. Frames are shown as they
arrive, at the camera's own rate (about 15 frames per second on typical tablets).

**Security.** The tablet streams continuously and appears in Home Assistant as a
*Camera* entity, for recording, dashboards and other camera uses. At the default
640 × 360, quality 65 and 15 fps this is roughly 200 KB/s per tablet; a larger size,
higher quality or faster frame rate costs more Wi-Fi and Home Assistant CPU. Switching back to *Motion only* or *Off* removes the
camera entity again.

**Where captures go.** Screen captures and camera snapshots are kept in Home
Assistant's memory only, one per tablet, replacing the previous one:

- the latest screen capture is the tablet's *Screen capture* image entity (and on the
  panel's Overview tab);
- the latest camera snapshot is shown on the panel's Camera tab, and with *Security*
  it is also the *Camera* entity's picture.

They are not saved to disk by Kiosk Kaptain, are not kept on the tablet, and are gone
after a Home Assistant restart. To keep them, use Home Assistant's own actions, for
example `camera.snapshot` with a filename on the camera entity, or record it.

## Remote control

The tablet page's **Control** tab (or **Remote control** on the Overview) shows the
tablet's screen live and lets you use it from Home Assistant, for example to sign in to
something on the dashboard, check a card or close a dialog without walking to the
tablet.

- Turn on **Control mode**. The screen appears within a second; the tablet's screen
  wakes up if it was dimmed or off.
- **Click** to tap, **drag** to swipe or scroll, use the **mouse wheel** to scroll. On a
  phone or touch screen, tap and drag on the picture.
- **Type** while the picture has focus (click it first): letters go to the field that
  has focus on the tablet; Enter, Backspace, Delete, Tab and the arrow keys work, and
  **Escape is Back**. Pasting sends the pasted text. The box under the picture types
  longer text in one go, for phones without a keyboard.
- **Back**, **Reload** and **Dashboard** above the picture go back, reload the page, or
  return to the tablet's dashboard.

While Control mode is on, the tablet shows **Remote control from Home Assistant** at the
top of its screen, so people in the room know. It ends as soon as you turn Control mode
off, switch tabs or close the page, and by itself within about 10 seconds if your browser
loses the connection.

What you see and control is the Kiosk Kaptain app: the dashboard, the screensaver and
the app's own screens (including the local settings). Other apps and Android's own
dialogs and permission prompts are not shown or controlled. Only administrators can use
it, and only from the panel. Frames go through Home Assistant's own connection (the same
one the tablet already uses) and are kept in memory only; an unchanged screen sends
almost nothing. Needs app 0.17.0 or later.

## Voice conversations

With **Use voice** on, the tablet is a voice device in Home Assistant, the same kind
as a voice assistant speaker: it has an *Assist* entity and appears under Settings >
Voice assistants. Home Assistant runs the conversation with the assistant you choose
(speech to text, the conversation agent, text to speech); the tablet records what is
said and plays the answer.

**Starting a conversation:**

- tap the microphone button on the tablet's screen (when *Microphone button on the
  screen* is on);
- press the tablet's *Talk* button entity, from a dashboard or an automation;
- from Home Assistant, with `assist_satellite.start_conversation` (it says something
  first, then listens) or `assist_satellite.announce` (it only says something);
- say the wake word, when one is chosen. It is detected on the tablet itself; nothing
  leaves the tablet until it is heard.

**Privacy.** The microphone is opened only while a conversation runs, and it stops as
soon as Home Assistant hears the end of what was said. Audio goes
only to your Home Assistant, over the app's own connection. With *Use voice* off the
microphone is never used. The app asks for microphone permission the first time voice
is turned on for that tablet; someone at the tablet taps *Allow* (with Device Owner it
can be granted without asking).

**Another assistant app.** You don't have to use Kaptain's voice. To keep another
assistant app instead, leave *Use voice* off and add that app to *Apps allowed over the
lock* on the Kiosk tab.

## Entities

Each adopted tablet is a device with these entities (names follow the device name):

| Entity | Type | Notes |
| --- | --- | --- |
| Online | binary sensor | Connected to Home Assistant now. |
| Motion | binary sensor | Available when motion detection is on. |
| Charging | binary sensor | Diagnostic. |
| Battery | sensor | Percent. |
| Current page | sensor | Diagnostic: the page shown now. |
| Dashboard | text | The assigned page; set it to change the page. Works while the tablet is offline. |
| Screen | switch | On wakes the screen and restarts the schedule; off turns it off. |
| Brightness | number | 1–100 %. Setting it wakes the screen at that level until the next touch or motion. |
| Kiosk mode | select | Off, Home app, Locked. |
| Motion detection | switch | Configuration. On also sets the camera to Motion only if it was Off. |
| Security camera | switch | Configuration: on sets the camera to *Security* (adds the Camera entity); off sets it to *Motion only*. |
| ADB debugging | switch | Configuration: keep ADB on or off (Device Owner). Unknown while Kaptain leaves it alone. |
| ADB over Wi-Fi | binary sensor | Diagnostic: ADB answers on its network port now. Attributes: `port`, `debugging`. App 0.22.0+. |
| Reload dashboard | button | |
| Capture screen | button | Updates *Screen capture*. |
| Screen capture | image | The latest screen capture (memory only). |
| Camera | camera | Only while the camera is set to *Security*; streams continuously. |
| Assist | assist satellite | Only while *Use voice* is on. The tablet as a voice device; its state shows whether it is listening, thinking or answering. |
| Talk | button | Only while *Use voice* is on. Starts a conversation on the tablet. |
| Assistant | select | Configuration, only while *Use voice* is on: which assistant (Assist pipeline) the tablet uses. *Preferred* follows Home Assistant's preferred assistant. |
| Finished speaking detection | select | Configuration, only while *Use voice* is on: how long a pause ends what was said. |

## Actions

All actions target tablets by device, area or any of their entities, and return each
tablet's result (`ok`, `offline`, `timeout`, `failed`, `unsupported`, or an error
code) when called with a response. Offline tablets are not queued: they answer
`offline` at once.

| Action | Fields | Does |
| --- | --- | --- |
| `kaptain.navigate` | `path` | Show a page now. The assigned dashboard stays the same. |
| `kaptain.reload_page` | | Reload the page shown. |
| `kaptain.wake` | `level` (optional, %) | Turn the screen on and restart the schedule, optionally holding a brightness. |
| `kaptain.screen_off` | | Turn the screen off until touch, motion or wake. |
| `kaptain.capture_screen` | | Update *Screen capture*. |
| `kaptain.camera_snapshot` | | Take a camera picture (camera Motion only or Security). |
| `kaptain.install_app` | `file` | Install an APK from the panel's Apps card over Wi-Fi (see [Installing apps over Wi-Fi](#installing-apps-over-wi-fi)). `ok` means the download started. |

## Events

`kaptain_event` fires on the event bus with `installation_id`, `name` and `event`:
`motion_started` or `motion_stopped`.

## Automation examples

Show the security view on every tablet in an area when the alarm triggers:

```yaml
triggers:
  - trigger: state
    entity_id: alarm_control_panel.my_alarm
    to: triggered
actions:
  - action: kaptain.navigate
    target:
      area_id: my_area
    data:
      path: /lovelace/security
```

Dim all tablets at bedtime and wake them in the morning:

```yaml
triggers:
  - trigger: time
    at: "23:00:00"
actions:
  - action: number.set_value
    target:
      entity_id: number.my_tablet_brightness
    data:
      value: 5
```

Turn a light on when a tablet sees motion:

```yaml
triggers:
  - trigger: state
    entity_id: binary_sensor.my_tablet_motion
    to: "on"
actions:
  - action: light.turn_on
    target:
      entity_id: light.my_light
```

## Troubleshooting

**The tablet shows a blank page or "Could not reach Home Assistant".** Check the
address and port. The app goes back to its setup screen when the login page cannot be
reached, and retries the dashboard by itself when Home Assistant is down.

**"Kiosk Kaptain integration is not installed in Home Assistant".** Add the
integration. Right after a Home Assistant restart this can show for a few seconds
while Home Assistant starts.

**"This tablet's WebView is too old to sign in safely".** Update *Android System WebView*
(on some tablets, *Chrome*) from the Play Store, then sign in again (app 0.23.1 or later).

**"This tablet is linked to another Home Assistant user".** A tablet stays linked to the
user it first signed in with. Tap the message to open the local settings (enter the PIN if
one is set), choose *Sign out* and sign in as that user. To move the tablet to a different
user instead, an administrator removes it in the Kiosk Kaptain panel; then sign out and
sign in again on the tablet, and adopt it.

**"Update the app or integration".** The app and the integration are too far apart to talk
to each other. Update the one that is behind (the integration through HACS; the app from the
panel's *Apps* card or by installing the newer APK), then restart the app, or tap
*Reconnect* in the local settings (tap the top-left corner five times).

In both cases the tablet stops trying by itself until you sign in again or the app restarts.
*Reconnect* makes one new attempt.

**Settings pending.** The tablet is offline or has not reconnected yet. It applies the
latest settings as soon as it connects.

**"Home Assistant is starting" covers the screen.** Home Assistant is starting or
restarting. The tablet waits until every integration has loaded, then reloads the
dashboard, so cards from integrations that load late are not missing. It shows the
dashboard anyway after five minutes. "Waiting for Home Assistant" means the tablet has not
reached it for 15 seconds or more; it keeps retrying.

**Locked mode shows "Waiting for pinning to be confirmed".** Without Device Owner,
someone at the tablet confirms screen pinning once.

**Camera shows "Camera permission needed".** Someone at the tablet allows the camera
when asked, or grant it in Android's app settings (tablet local settings → App info).

**Motion never triggers.** Check the Camera tab: the camera must be *Motion only* or
*Security*, and *Running*. The
tablet reports a motion score; raise the sensitivity if it stays below the threshold
when someone moves.

**Voice commands are misunderstood.** Open the tablet's Voice tab and look at *Recent
conversations*: it shows exactly what Home Assistant heard. Speech to text writes what
a word sounds like, so a room name that sounds like an ordinary word, or is in another
language, often comes out as that word. *Names Assist understands* suggests such words
under *Heard but not understood*; add each as another name for the room or device it
meant. If the words were right but the answer was wrong, the assistant's agent is at
fault, not the tablet: adjust its instructions in Home Assistant.

**Voice answers are slow.** *Answer after* in *Recent conversations* is the wait from
the end of speaking until the answer starts, and the step times show where it goes.
*Agent* in seconds while *Home Assistant* takes hundredths: if the *Assistant* card says
every command goes to the agent, use *Answer simple commands locally*, and add other
names for rooms and devices so more commands match without the agent. Slow *Speech to
text* usually means a large speech model on slow hardware. App 0.11.0 or later sends
audio faster, and app 0.12.0 or later starts playing answers sooner.

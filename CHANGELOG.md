# Changelog

Versions: integration `kaptain` / Android app.

## Unreleased

### Fixed
- **The screensaver now covers open popups.** With a popup open in Home Assistant, such as
  a light's, the screensaver started behind it, so the popup stayed on the screen. The
  screensaver now covers the whole screen, also when a popup opens while it is showing.
  The popup stays open underneath, and the touch that ends the screensaver doesn't press
  anything in it.

### Changed
- Documentation only: a new README with a logo, screenshots made from sample data, install
  buttons, and sections on limits, removing Kiosk Kaptain and where its data is kept.
- Tests only, nothing that ships: the test run against Home Assistant 2026.12 passes again.
  `scripts/test_ha_release.sh` now uses the package versions that the tested Home Assistant
  release pins, and one test no longer uses a device lookup that Home Assistant deprecated.

## 0.31.5 / app 0.23.3 (2026-12-21)

### Fixed
- **A tablet Home Assistant refuses now says why, and stops retrying.** It used to show
  *Home Assistant unreachable — retrying* for ever. A tablet linked to another Home
  Assistant user now says so; tap the message to open its local settings (with the PIN
  when one is set), then sign out and sign in as the right user. An app and integration
  that don't speak the same protocol show *Update the app or integration*. *Reconnect*
  in the local settings tries once more.
- The integration only changes to offer app 0.23.3: use *Update all* on the *Apps* card.

## 0.31.4 / app 0.23.2 (2026-12-21)

### Fixed
- **Tablets stop reporting every 5 seconds.** The app sent its full state to Home
  Assistant every 5 seconds, even when nothing had changed. It now reports when something
  changes, and otherwise every 60 seconds. Readings that don't send a report of their own,
  such as the battery level, can now be up to a minute old.
- The integration only changes to offer app 0.23.2: use *Update all* on the *Apps* card.

## 0.31.3 / app 0.23.1 (2026-12-21)

### Security
- **Only the dashboard itself can ask the app for access or log it out.** The app signs
  the dashboard in by handing it an access token when asked. Pages embedded in the
  dashboard could ask too, and an answer could reach a page that opened in the meantime.
  The app now ignores embedded pages, and answers only the page that asked. A page
  embedded from Home Assistant's own address is still trusted by the browser, so embed
  only pages you trust there. Nothing changes in how you sign in or log out.
- This needs Android System WebView (or Chrome) from about 2021 or later. On an older one
  the app asks you to update it instead of signing in.
- The integration only changes to offer app 0.23.1: use *Update all* on the *Apps* card.

## 0.31.2 (2026-12-21)

### Fixed
- **Your names for the voice and ADB entities now stick.** Every restart or reload of
  Kiosk Kaptain deleted the talk button, the Assist satellite, the *Assistant* and
  *Finished speaking detection* selects and the two ADB entities, then created them
  again, which could lose entity IDs, names and other changes you had made to them.
  Startup now removes only entities that an earlier version really retired. If your
  automations use one of these, check its entity ID once after updating.

## 0.31.1 (2026-12-20)

### Fixed
- **The assistant thinks quietly.** Text a conversation agent writes before it uses a
  tool ("I'll do that. The bedroom light is the only one in the Suite, so…", "Let me
  try again in English") was read out, because Home Assistant streams everything the
  agent writes into the spoken answer. The tablet now speaks and shows only the final
  answer. The thinking is kept in the voice log as `thinking`. Long answers now start
  playing once the agent has finished writing instead of while it writes.

## 0.31.0 (2026-12-18)

### Added
- **Kiosk Kaptain ships with the integration.** Every GitHub release now carries the
  app it goes with (`kaptain-<version>.apk`). After Home Assistant starts, the
  integration downloads it into the panel's *Apps* card by itself. Tablets on an older
  app show *Update available*, and *Update all* updates them over Wi-Fi in one tap.
  If the download fails, the card says why and offers *Download* to try again.
- The deploy (`scripts/relay_deploy.py`) builds the app and attaches it to the
  release when it isn't there yet.

## 0.30.0 / app 0.23.0 (2026-12-17)

### Added
- **Install apps over Wi-Fi from Home Assistant.** The panel's new *Apps* card keeps
  APKs in Home Assistant (`/config/kaptain_apps`); *Install…* (or *Install app* on
  selected tablets, or the `kaptain.install_app` action) has each tablet download one
  and install it. Where Kiosk Kaptain is Device Owner, Android installs it without
  asking, Kiosk Kaptain included, so updates need no ADB, no USB and keep working
  after a restart. Tablet cards show how an install is going.
- **Set up a new tablet with a QR code.** *Add a tablet* has *Set up with a QR code*:
  a factory-reset tablet scans it during Android's setup, joins Wi-Fi, downloads Kiosk
  Kaptain from Home Assistant and makes it Device Owner, with no cable. The app then
  opens with the Home Assistant address filled in.

## 0.29.0 / app 0.22.0 (2026-12-17)

### Added
- **Keep ADB debugging on from Home Assistant.** The Kiosk tab has an *ADB debugging*
  choice: *Leave as it is* (the default), *Always on* or *Always off*, also as an
  *ADB debugging* switch entity. Always on keeps USB debugging on (turning it straight
  back on if it is switched off on the tablet) and keeps Wi-Fi connected while the
  screen is off. Needs Kaptain as Device Owner and app 0.22.0.
- **See whether ADB answers over Wi-Fi.** The panel and a new *ADB over Wi-Fi* sensor
  show whether the tablet accepts `adb connect` now. Android 8 forgets ADB over Wi-Fi on
  every restart and lets no app reopen it, so after a restart run `adb tcpip 5555` once
  over USB; the panel says so when it is needed.
- **What you said stays on screen.** The conversation card shows what was heard, in
  quotes, above the answer, and the answer appears as the assistant writes it. Needs app
  0.22.0. Speech to text (Whisper) only returns text once you stop talking, so words can't
  appear while you are still speaking.

## 0.28.0 / app 0.21.0 (2026-12-17)

### Fixed
- **The screen shows what the tablet says.** For longer answers Home Assistant starts
  speaking while the assistant is still writing, so words written before it used a
  device (such as "Vou desligá-la.") were heard but the screen and *Recent conversations*
  showed only the last sentence. Now the tablet is sent everything that is spoken, and the
  voice log keeps it.
- **Speech in English is no longer thrown away.** 0.27.0 ended a conversation after the
  wake word when what was heard read as English, meant for a TV; that also dropped
  English spoken to the tablet on purpose. It is removed: everything heard goes to the
  assistant again.
- The screensaver no longer opens small and then jumps to full size. Its clock and
  weather cards stay hidden for the moment it takes Home Assistant to draw them, then
  fade in already enlarged.

## 0.27.0 (2026-12-17)

### Added
- **English from a TV is ignored after a wake word.** When the assistant speaks another
  language (Portuguese, for example) and what speech to text heard after the wake word
  reads as English, the tablet ends the conversation quietly before the agent gets it:
  nothing is said, and *Recent conversations* lists it as ignored. Follow-ups and
  conversations started with the microphone button are not filtered. Works with any app
  version.

## 0.26.0 (2026-12-17)

### Added
- **The assistant can stay quiet.** An answer that is only "(silêncio)" (or "silêncio",
  "silence", "ignorar", "ignore", or nothing) is not spoken: the tablet goes straight
  back to waiting, and *Recent conversations* marks the conversation *Ignored*. Tell the
  conversation agent in its instructions to answer "(silêncio)" when the wake word was
  set off by the TV or background talk, so it no longer replies to it. Works with any
  app version.
- **Edit the assistant's instructions on the Voice tab.** The *Assistant* card shows the
  instructions (prompt) of the AI conversation agent the tablet's assistant uses
  (Anthropic, OpenAI, Google, Ollama and other agents that have one) and saves changes
  to the agent, which reloads to use them. They apply to every device using that agent.

## 0.25.0 (2026-12-17)

### Added
- **Reduce background noise.** A new choice on the Voice tab: Off (default), Low, Medium,
  High or Highest. Home Assistant lowers steady background noise (a fan, an air
  conditioner, traffic hum) in the conversation's audio before speech to text, with the
  same speex noise reduction it uses for other voice devices. Voices, a TV's included,
  are not removed. Works with any app version.

## 0.24.0 / app 0.20.0 (2026-12-16)

### Added
- **Wake word sensitivity.** A new choice under *Wake word* on the Voice tab: *Normal*
  (the model's own threshold, as before), *Lower* or *Lowest*. If the tablet wakes when
  nobody said the word (TV, music, people talking), lower it: the tablet then needs to be
  surer, for a little longer, before it wakes. Works for every wake word, built-in ones
  included, on top of a custom word's own number. Needs app 0.20.0.

### Fixed
- **The tablet no longer wakes itself while it talks.** With *Keep listening after an
  answer* on, the wake word interrupts an answer, but the microphone also hears the
  tablet's own voice. While an answer plays the tablet is now one step less sensitive,
  and it starts listening for the wake word afresh once the answer ends.

## 0.23.0 / app 0.19.0 (2026-12-11)

### Fixed
- **A conversation where nobody speaks ends after 8 seconds**, not 30. A wake word heard
  by mistake kept the tablet listening for half a minute and then showed "No text
  recognized". Now it goes back to waiting for the wake word quietly, and the Voice tab
  lists it as "No speech heard", so wake words heard by mistake can be spotted.

- **No pause needed after the wake word.** Say "Capitão, acende a luz" in one go: the
  tablet now keeps what it hears while Home Assistant opens the conversation and sends it
  once it has, and no longer blanks the first fraction of a second for the listening
  tone after a wake word. Before, the start of the question was lost, and sometimes the
  whole question (the tablet stopped recording when its first audio arrived too early).
  Needs app 0.19.0.

### Added
- **The voice log times the whole wait.** The tablet reports when the answer's sound
  actually starts, so *Recent conversations* shows how long you waited until you heard
  the answer, and *Sound starts* (fetching the audio, the voice's first words and the
  tablet's buffer) as its own step. Needs app 0.19.0; older apps show the wait until the
  answer was sent, as before.

## 0.22.1 (2026-12-10)

### Fixed
- Remote control: a quick drag on the live screen did nothing on the tablet, because
  letting go within 30 ms of the last move dropped that move. The panel now sends where
  the drag ended before letting go, so quick flicks scroll.

## app 0.18.1 (2026-12-10)

### Fixed
- **Slider colours on older tablets.** Dashboard cards that colour their parts with CSS
  `color-mix()` (for example Fluvy's brightness and colour temperature bars) showed
  those parts without colour on tablets whose WebView is older than Chrome 111, such
  as Android 8 tablets that can't update Chrome. The app now works these colours out
  itself on such WebViews. Nothing changes on newer WebViews. App only.

## 0.22.0 / app 0.18.0 (2026-12-10)

### Added
- **Hide the sidebar on its own.** A tablet's Kiosk tab now has separate *Hide the
  sidebar* and *Hide the toolbar* switches instead of one for both, so a tablet can keep
  the dashboard's view tabs while nobody can open Home Assistant's sidebar. Hiding the
  sidebar also hides the toolbar's menu button that would open it. Tablets that had the
  old switch on keep both hidden. Needs app 0.18.0 (older apps ignore the new switches).

## 0.21.1 (2026-12-10)

### Fixed
- **Kaptain's pages keep their place when tablets report in.** Each live update from a
  tablet redraws the page, and when Home Assistant's controls took a moment to draw, the
  page was briefly too short and jumped back to the top while you were reading or editing
  further down. The page now holds its height until the new content has drawn, so it stays
  where you scrolled to. Changing tab or opening a tablet still starts at the top.

## app 0.17.1 (2026-12-10)

### Fixed
- **"Exit kiosk for 5 minutes" no longer locks again early.** When Android opened a second
  copy of Kaptain's screen during the five minutes (for example after pressing Home, or
  after the app restarted), that copy didn't know about the exit and locked the tablet
  again, so you had to unlock twice. The exit now holds for the full five minutes whatever
  happens to the screen, and an older copy of the screen closes when a new one opens.

## 0.21.0 / app 0.17.0 (2026-12-10)

### Added
- **Remote control.** A tablet's page has a new **Control** tab (and a *Remote control*
  button on the Overview). Turn on *Control mode* to see the tablet's screen live in the
  panel and use it from there: click to tap, drag to swipe, scroll with the mouse wheel,
  and type while the picture has focus (Escape is Back), plus Back, Reload and Dashboard
  buttons and a box for typing longer text. The tablet shows *Remote control from Home
  Assistant* at the top of its screen while it lasts, and it ends as soon as you turn it
  off, leave the tab or close the page. Administrators only. Covers the Kiosk Kaptain
  app's own screen, not other apps or Android's dialogs. Needs app 0.17.0.

## 0.20.0 / app 0.16.0 (2026-12-06)

### Changed
- **The assistant decides whether to keep listening.** With *Keep listening after an
  answer* on, the tablet listens again after an answer from the conversation agent only
  when the agent expects a reply (Home Assistant takes that from an answer ending with a
  question), so after "thank you" it stops. After a command Home Assistant carried out by
  itself, where no agent decides, it still listens briefly for a follow-up such as "and
  in the bedroom?". Needs integration 0.20.0 and app 0.16.0.

### Added
- **Interrupt an answer with a new question.** With *Keep listening after an answer* on
  and a wake word chosen, saying the wake word while the tablet talks stops the answer
  and listens right away, so you don't have to wait for it to finish. The wake word is
  heard on the tablet; nothing is sent until it is. Needs app 0.16.0.

## app 0.15.1 (2026-12-06)

### Fixed
- Screensaver with weather: Home Assistant's weather card filled all the space below the
  clock, which pushed the time and date to the top edge of the screen and kept the forecast
  small. Both cards now keep their own height and are centred together.

## 0.19.0 / app 0.15.0 (2026-12-06)

### Added
- **Follow-up questions without the wake word.** *Keep listening after an answer* on the
  Voice tab: after each answer the tablet listens for about six more seconds, so you can
  say "and in the bedroom?" or "turn it off again" right away. Home Assistant keeps the
  conversation for a few minutes, so the assistant knows what you were talking about. If
  nobody starts speaking, Home Assistant ends the follow-up quietly: no speech to text
  runs on the silence and the Voice tab keeps no entry. Not after an answer you stopped,
  and at most ten in a row. Off by default. Follow-ups show a *Follow-up* chip in the
  Voice tab's conversations. Needs app 0.15.0.

### Changed
- When the assistant asks you something, the tablet's follow-up now also ends after six
  seconds without speech instead of recording for up to 30 seconds (with app 0.15.0).

## 0.18.0 / app 0.14.0 (2026-12-05)

### Added
- **Custom wake words.** Add your own microWakeWord model (a `.tflite` and its `.json`
  description, ESPHome's version 2 format) under *Custom wake words* on the Voice tab.
  Every tablet downloads it, checks it and then offers it under *Wake word* beside the
  built-in ones. A per-word setting tunes how sure the model must be before the tablet
  wakes. Removing a word deletes it from every tablet. Needs app 0.14.0.
- **"Kaptain" wake word** built into app 0.14.0, beside Okay Nabu, Hey Jarvis and Hey
  Mycroft. A microWakeWord model trained for this app with synthetic voices and
  sound-alike words. In testing it woke by mistake about 0.4 times an hour on background
  talk and missed about 7% of synthetic "Kaptain"s (real voices may miss more); about 3%
  of sound-alikes such as "captive" or "curtain" still wake it. A one-word wake word
  false-triggers more easily than a longer phrase.

## 0.17.1 (2026-12-05)

### Changed
- README: the voice features and the privacy notes cover the Voice tab's conversations,
  names and assistant check, the sounds and "stop". User guide: troubleshooting for voice
  commands that are misunderstood or slow.

## 0.17.0 / app 0.13.0 (2026-12-05)

### Added
- **Stop an answer.** Tapping the conversation card on the tablet's screen stops an
  answer or announcement that is playing (and skips a follow-up question). With *Say
  “stop” to interrupt* on (Voice tab), the tablet also listens on the device for "stop"
  while it talks, like Home Assistant's own voice devices; nothing is sent to Home
  Assistant for it. Off by default. Needs app 0.13.0.

## app 0.12.0 (2026-12-05)

### Changed
- **Answers start playing sooner.** The tablet plays spoken answers and announcements
  with Android's ExoPlayer, which starts once a quarter second of audio has arrived.
  Android's own MediaPlayer, used until now, waited for much more of a streamed answer
  before it played anything. No integration update needed.

## 0.16.0 / app 0.11.0 (2026-12-05)

### Changed
- **Faster audio to Home Assistant.** The tablet sends what it records as binary
  WebSocket messages in 40 ms chunks, instead of base64 text in 100 ms chunks that each
  wait for a reply. That is about a quarter less data, and Home Assistant hears the end
  of speech up to 60 ms sooner. *Recent conversations* on the Voice tab shows the effect
  on *Answer after*. Older apps keep working the old way. Needs app 0.11.0.

## 0.15.0 / app 0.10.0 (2026-12-05)

### Added
- **Listening and thinking sounds.** The tablet plays a short tone when it starts
  listening and a softer one once it has heard you and is working on the answer, so you
  know you were heard while you wait. *Sounds* on the Voice tab turns them off. The
  moments of audio while the tone plays are sent as silence, so it is not heard as
  speech. Needs app 0.10.0.

## 0.14.0 (2026-12-05)

### Added
- **Assistant check on the Voice tab.** Shows which assistant the tablet uses and who
  answers its commands. When every command goes to a conversation agent (such as an AI),
  even ones Home Assistant understands and answers in a few hundredths of a second, it
  says so and offers *Answer simple commands locally*, which turns on the assistant's
  *Prefer handling commands locally* option. No app update needed.

## 0.13.0 (2026-12-05)

### Added
- **Names Assist understands, on the Voice tab.** Lists rooms with their other names
  (aliases) and the Assist devices that have some, and adds or removes names right there.
  *Heard but not understood* suggests words from the tablets' recent conversations that
  look misheard, such as a room name written the way it sounds, with the sentence each
  was heard in; pick the room or device it meant and add it as another name. Names are
  Home Assistant's own aliases, so they work for every voice device, and commands that
  match them are usually answered by Home Assistant itself instead of a slower agent. No
  app update needed.

## 0.12.0 (2026-12-05)

### Added
- **Recent conversations on the Voice tab.** The last 50 conversations of each tablet:
  what Home Assistant heard, its answer, whether Home Assistant answered by itself or
  asked the conversation agent, and how long speech to text, the agent and the voice
  took. *Answer after* shows how long the person waited, from the end of speaking until
  the answer started to play; the top line gives the median and the share answered by
  Home Assistant itself. Kept across restarts (text only, no audio), with a *Clear*
  button. Makes misheard words and slow steps visible without reading Home Assistant's
  pipeline debug log, which a restart clears. No app update needed.

## 0.11.2 (2026-12-05)

### Changed
- Checked against Home Assistant 2026.12. Nothing in its breaking changes or deprecations
  affects Kaptain, and every integration test passes on 2026.12.0 (Python 3.14). The
  fleet panel uses none of the list elements the 2026.12 frontend removed.
- CI also runs the integration tests on Home Assistant 2026.12.0, through the new
  `scripts/test_ha_release.sh`. The existing Python 3.13 job only reaches HA 2026.2,
  because HA 2026.3 and later need Python 3.14.

### Fixed
- CI: the integration tests failed on `main` with "No module named 'turbojpeg'", because
  pip does not install the requirements of HA's own components (camera, Assist).
  `scripts/ha_component_requirements.py` lists them and both test jobs install them.
- CI: the Android job failed at once because `android/gradlew` was not executable in git.

## 0.11.1 / app 0.9.1 (2026-12-05)

### Fixed
- Home Assistant closes connections too quickly when it restarts for its "restarting"
  message to reach the tablets. Tablets now cover the dashboard by themselves after 15
  seconds without Home Assistant, and show it again only once the reload has finished.
- The screensaver did not come back after the dashboard reloaded while it was showing
  (for example after a Home Assistant restart at night). It now waits for the page to be
  ready.

## 0.11.0 / app 0.9.0 (2026-12-05)

### Added
- **Starting screen.** While Home Assistant starts or restarts, tablets show "Home
  Assistant is starting" instead of a half-loaded dashboard with missing cards. Once
  every integration has loaded they reload the dashboard and show it. "Waiting for Home
  Assistant" covers the browser's error page when Home Assistant cannot be reached. Needs
  app 0.9.0.

### Changed
- After a restart the tablet checks for the integration every 10 seconds instead of 30.

## 0.10.0 / app 0.8.0 (2026-12-04)

### Added
- **Voice volume.** The Voice tab sets how loud answers and announcements play, with a
  *Test* button that speaks a sentence on the tablet at the chosen volume before you save
  it. Until a volume is chosen the tablet keeps its own. Needs app 0.8.0.

### Fixed
- docs/PROTOCOL.md had a copy of its own first part pasted into the voice report section
  since 0.9.1.

## 0.9.3 (2026-12-04)

### Changed
- Long spoken answers start playing on the tablet while the assistant is still writing
  them, as Home Assistant's own voice devices do, instead of after the whole answer.

## 0.9.2 / app 0.7.1 (2026-12-04)

### Fixed
- The microphone button on the tablet's screen covered Home Assistant's profile and
  notifications at the bottom of its sidebar. It now sits in the bottom-right corner (app
  0.7.1). The Voice tab says it can be turned off when a wake word is chosen.

## 0.9.1 / app 0.7.0 (2026-12-04)

### Added
- **Wake word.** The tablet can listen for *Okay Nabu*, *Hey Jarvis* or *Hey Mycroft* on
  the device, chosen on the Voice tab or the tablet's Assist device page. Nothing leaves
  the tablet until the word is heard. Uses the microWakeWord engine and models from the
  Home Assistant Android app and ESPHome (Apache-2.0). Needs app 0.7.0.

### Fixed
- After an answer that asks a question, the tablet listened again even when nothing was
  said (a silent room can be heard as "."). It now follows up only after real words, at
  most twice in a row (app 0.6.1).

## 0.9.0 / app 0.6.0 (2026-12-04)

### Added
- **Voice: a tablet can be a Home Assistant voice satellite.** Turn on *Use voice* on
  the new Voice tab. The tablet gets an **Assist** satellite entity, like HA's own voice
  devices, with an **Assistant** (pipeline) and a **Finished speaking detection** select
  and a **Talk** button. A conversation starts from the microphone button on the screen,
  the Talk button, or HA (`assist_satellite.start_conversation`); the tablet records only
  while it runs, sends the audio to HA, shows what was heard and answered, and plays the
  spoken answer. Announcements (`assist_satellite.announce`) play on the tablet. With
  voice off the microphone is never used. As device owner the app grants itself the
  microphone. The on-device wake word comes in a later app version. Needs app 0.6.0.

## app 0.5.1 (2026-12-04)

### Fixed
- **No keyboard in other allowed apps while the tablet is kiosk-locked.** Android's own
  swipe lock screen stayed on behind Kaptain; Kaptain draws over it, but other apps don't,
  and Android hides the keyboard while a lock screen is up. As device owner, Kaptain now
  switches the swipe lock screen off while locked and back on when unlocked. A PIN or
  password lock screen is left as it is.

## 0.8.0 / app 0.5.0 (2026-12-03)

### Added
- **Camera orientation per tablet: Follow screen, Landscape or Portrait.** Until now the
  stream turned with the screen, so its frames changed shape when the screen rotated,
  which breaks recorders that need a fixed size. Landscape or Portrait keep one shape.
  Follow screen (the default) is the old behaviour. *Rotate* still corrects a camera
  mounted the wrong way round, on top of this. Needs app 0.5.0.

## 0.7.2 / app 0.4.1 (2026-12-03)

### Fixed
- **A chosen stream size was not used.** The app asked for it in the screen's orientation
  through an older camera call, so a tablet held in portrait got a smaller size. It now
  asks for exactly the size chosen. The camera library can still cap the size below the
  largest the camera lists (the SM-T580's front camera streams at most 1280 × 720); the
  Camera tab then says which size the tablet really streams.

## 0.7.1 (2026-12-03)

### Fixed
- **The Camera tab's stream choices never appeared.** Home Assistant dropped the camera
  sizes and frame rate the app reports, because its report check did not know them yet.

## 0.7.0 / app 0.4.0 (2026-12-03)

### Added
- **Camera stream resolution, JPEG quality and frame rate per tablet.** The Camera tab
  offers only the sizes and frame rates that tablet's camera reports (the app now sends
  them with its state). The defaults are the previous fixed stream: longest side 640,
  quality 65, up to 15 fps. Size and frame rate changes restart the camera for a moment;
  quality applies at once. Needs app 0.4.0.

### Changed
- **The camera can expose longer in a dark room** (app 0.4.0): auto-exposure may slow the
  camera to its slowest frame rate range, so the picture is less dark at night.
- Motion detection samples a fixed number of pixels, so larger stream sizes don't make
  it slower.

## 0.6.2 (2026-12-01)

### Fixed
- **The brightness steps' *Show the screensaver* switches** still sat below their labels
  after 0.6.1.

## 0.6.1 (2026-12-01)

### Fixed
- **Switches sat below their labels** and ran past the bottom of their row. Home
  Assistant now centres its switch in a taller box; the panel centres that box on the row.

## 0.6.0 / app 0.3.1 (2026-11-30)

### Changed
- **The screensaver is a brightness schedule step.** Each step has a *Show the
  screensaver* switch, so it starts and ends with the schedule (for example the last,
  dimmest step) instead of after its own delay. The screensaver's weather is chosen
  under the steps once a step shows it. A screensaver set up in 0.5.x becomes the last
  step's. Needs app 0.3.1.

### Fixed
- **Camera snapshots never loaded in the panel.** The panel added a cache-busting time
  after Home Assistant had signed the snapshot's address, so Home Assistant refused it
  (and logged a failed login each time). The time is now part of the signed address.

## 0.5.2 (2026-11-30)

### Fixed
- **The header was about twice as tall as Home Assistant's in the iPhone app.** The space
  for the notch was added twice; the header now matches Home Assistant's own pages.
- **A tablet's settings tabs sit in the header row**, where the title was, like the view
  tabs on Home Assistant's dashboards, on phones too. The bottom tab bar from 0.5.1 is
  gone. The panel bundles ha-panel-kit 0.5.6.

## 0.5.1 (2026-11-30)

### Fixed
- **Two bars at the top on phones.** A tablet's settings tabs now sit in Home Assistant's
  bottom tab bar on phones, with an icon above each name, as on Home Assistant's own
  tabbed pages. Wide screens are unchanged. The panel bundles ha-panel-kit 0.5.5.

## 0.5.0 / app 0.3.0 (2026-11-30)

### Added
- **Screensaver** (Screen tab). After a set time without a touch or motion, Home
  Assistant's own clock card (time and date) and weather forecast card cover the
  dashboard on the tablet, so the dashboard's theme, language and time format apply. A
  touch or motion brings the dashboard back, and that touch doesn't press anything.
  Choose the weather entity or leave it empty for the first one; without one, only the
  clock shows. The fleet card says when a tablet shows its screensaver. Needs app 0.3.0.

### Fixed
- **Confirming a panel dialog did nothing**, for example switching the fleet cards to
  Camera, adopting a tablet or a bulk change. The panel focused Home Assistant's confirm
  button before it had drawn, which failed and dropped the answer.
- On phones the fleet header squeezed its title into a narrow column; its buttons now
  move to their own row.
- Switches line up with their labels.

## 0.4.4 (2026-11-29)

### Fixed
- **Reloading all YAML configuration failed** with "No Kiosk Kaptain tablets in the
  target". Home Assistant reloads YAML by calling every integration's `reload` action,
  and Kaptain's `kaptain.reload` (reload the page on tablets) refused a call without
  tablets. That action is now **`kaptain.reload_page`**; update automations and scripts
  that used `kaptain.reload`. The Reload dashboard button entity is unchanged.

## 0.4.3 (2026-11-29)

### Changed
- **Home Assistant's real elements everywhere,** so themes and other customisations
  apply to the panel exactly as they do to Home Assistant. The panel bundles
  ha-panel-kit 0.5.3 and loads Home Assistant's elements before it first draws.
  Buttons, icon buttons, the header (with its sidebar button, or a Back arrow on a
  tablet's page), the settings tabs, the Screen / Camera switch, button hints, and the
  allowed-apps and PIN boxes are Home Assistant's own. The page keeps its scroll
  position during live updates.

## 0.4.2 (2026-11-29)

### Changed
- **Panel controls follow Home Assistant.** The panel bundles ha-panel-kit 0.3.2 (MIT,
  in `frontend/ha-panel-kit-0.3.2/`). Dropdowns, times, number boxes, the motion
  sensitivity slider and switches are Home Assistant's own fields; selection checkboxes
  and the kiosk-mode and camera choices are Home Assistant-style checkboxes and radio
  lists. No browser pickers, sliders, number boxes, checkboxes or radio buttons remain.
- **"?" help** comes from the kit (same shared spec, Home Assistant's current default
  colours).
- A switch row toggles when tapped anywhere except the switch and its "?".
- Name and page-path boxes are Home Assistant text fields too, and dropdowns no longer
  show a clear (×) button.

## 0.4.1 / app 0.2.1 (2026-11-29)

### Added
- **Desired state.** Settings per tablet with revisions; tablets apply them, report the
  applied revision, and catch up after being offline. The panel shows *Settings pending*
  until they do.
- **Dashboard.** Assigned page per tablet, optional return after a touch-free delay.
- **Screen.** Brightness schedule, screen off, wake on touch or motion, night limit.
- **Kiosk.** Off, Home app and Locked modes (Lock Task; full lock with Device Owner),
  allowed apps, hiding HA's sidebar and toolbar in the app, PIN-protected local
  settings on the tablet.
- **Motion detection** on the tablet, adapting to dark rooms.
- **Camera.** Snapshots, a live preview pushed frame by frame at the camera's own rate,
  and an optional always-on security camera entity.
- **Screen captures** of what a tablet shows.
- **Fleet panel.** Tabs per tablet, bulk actions including copying settings, 24-hour
  online and motion history bars.
- **Entities**: online, motion, charging, battery, current page, dashboard, screen
  switch, brightness, kiosk mode, motion detection, security camera, reload, capture
  screen, screen capture image, camera.
- **Actions** `kaptain.navigate`, `reload`, `wake`, `screen_off`, `capture_screen`,
  `camera_snapshot` with per-tablet results; `kaptain_event` events.

### Changed
- The screen is a switch plus a brightness number, not a light, so it is not affected
  by "all lights" actions. Retired entities are removed at startup.
- The camera frame-rate setting is gone; the camera always streams at its own rate.
- The camera has three modes: **Off** (not used at all, so motion detection is off
  too and its settings are greyed out), **Motion only** (motion detection, plus a live
  preview and snapshot in the panel for checking it) and **Security** (also streams
  into a camera entity, which exists only in this mode). Settings from earlier
  versions with the camera off but motion on become Motion only, which is what they
  did. Motion settings moved to the Screen tab.
- The brightness schedule's steps use Home Assistant's own number and duration fields
  in aligned rows, with Home Assistant's button for *Add step*; the seconds / minutes /
  hours drop-down is gone.
- The fleet cards switch between **Screen** (latest capture) and **Camera** (live
  video). For Camera you choose: stream from every tablet for this view only (a
  server-side lease that ends within about 10 seconds of leaving, even if the browser
  closes; camera modes are not changed), or only tablets already set to Security.
- The fleet page shows one card per tablet with its latest screen capture and when it
  was taken, and a **Capture all** button. Tablets that are offline or don't answer a
  capture say so on their card.
- The tablet history uses Home Assistant's own history timeline, so hovering a
  segment shows its state, start and end time, and duration.
- Less text in the panel: explanations moved behind small **?** icons that show on
  hover (or a tap on touch screens, closing on the next tap or scroll). Wide screens
  get two columns on the Overview, Screen and Camera tabs.
- The bulk actions bar lists the selected tablets and splits actions into *Do now* and
  *Change settings*, with icons, tooltips and labels that wrap instead of looking cut
  off. Settings dialogs name the tablets they change.

### Fixed
- Home Assistant popups taller than the screen could not scroll on older Android
  WebViews (for example Chrome 101 on Android 8): the app now rewrites the `dvh`/`svh`
  units those WebViews don't support.

## 0.2.0 / app 0.1.0

- Sign-in with HA's login page, dashboard in the app, adoption, Online sensor, fleet
  panel with live updates, rename and area.

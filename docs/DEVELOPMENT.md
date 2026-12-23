# Development

## Layout

- `android/`: Kotlin app (Gradle). JDK 17, Android SDK 35, minSdk 26.
- `custom_components/kaptain/`: HA integration; the panel is `frontend/panel.js`, a
  plain web component with no build step.
- `tests/`: integration tests (pytest-homeassistant-custom-component), and panel render
  and app script tests (`node --test`).
- `docs/`: [design](DESIGN.md), [protocol](PROTOCOL.md), [user guide](USER_GUIDE.md).

## Android app

```sh
cd android
./gradlew testDebugUnitTest lintDebug assembleDebug
adb install -r app/build/outputs/apk/debug/app-debug.apk
```

The script behind `window.externalApp` has its own test, run from the repository root:

```sh
node --test tests/test_external_app.mjs
```

The screensaver script (`assets/screensaver.js`) is tested in a headless Chrome with a
throwaway profile, against a stand-in page with popups. Set `CHROME` to the browser if it
isn't found; without one the tests are skipped:

```sh
node --test tests/test_screensaver.mjs
```

The sign-in bridge also has a test that needs a real WebView: a child frame is refused,
and an answer never reaches a page that replaced the one that asked. CI only compiles it, so
run it on an emulator when you change the bridge, its script or `androidx.webkit`. The same
command runs `ScreenRoutineTest`: the brightness schedule, screensaver and screen off in the
real app with a popup open. Run it when you change `ScreenController` or the screensaver:

```sh
cd android
./gradlew connectedDebugAndroidTest
```

Use an emulator rather than a tablet in use: Gradle uninstalls the app afterwards.

Create `android/local.properties` with `sdk.dir=<path to Android SDK>` (forward
slashes on Windows). It is git-ignored.

### Release signing

`assembleRelease` signs with the key named in `android/keystore.properties`. Without
that file it falls back to the debug key, so the build still works for anyone. The
key and the file are git-ignored (`*.jks`, `*.keystore`, `keystore.properties`); keep
them outside the repo folder if you can, and back both up: an app signed with a lost
key can't be updated in place, only uninstalled and installed again.

1. Create the key once (keytool comes with the JDK; it asks for the passwords):

   ```sh
   keytool -genkeypair -v -keystore /path/outside/repo/kaptain-release.jks \
     -alias kaptain -keyalg RSA -keysize 4096 -validity 10000
   ```

2. Create `android/keystore.properties`:

   ```properties
   storeFile=/path/outside/repo/kaptain-release.jks
   storePassword=<store password>
   keyAlias=kaptain
   keyPassword=<key password>
   ```

   `storeFile` may be absolute or relative to `android/`. Use forward slashes on
   Windows.

3. Build and check the signer:

   ```sh
   ./gradlew assembleRelease
   apksigner verify --print-certs app/build/outputs/apk/release/app-release.apk
   ```

A tablet with a debug-signed build must uninstall it before installing a release-signed
one (and redo Device Owner if it was set). If CI ever signs builds, pass the key in as
Actions secrets in a workflow triggered by `pull_request` (or `workflow_dispatch`), never
`pull_request_target`, which hands secrets to code from forks.

Unit tests cover URL handling, the motion detector, frame conversion and the PIN
check (which shares a test vector with the integration's tests).

Useful on a tablet:

- Debug builds enable WebView debugging: `adb forward tcp:9222
  localabstract:webview_devtools_remote_<pid>` then open `http://127.0.0.1:9222/json`.
- `adb logcat --pid=$(adb shell pidof io.github.amartins14.kaptain)` shows the app's
  log (`KaptainControl`, `KaptainCamera`, `KaptainKiosk`).
- Camera permission for testing: `adb shell pm grant io.github.amartins14.kaptain
  android.permission.CAMERA`.
- The tablet's local settings: tap the top-left corner five times within three seconds.

## HA integration

Home Assistant does not run on Windows; run the tests on Linux, WSL or in the
official container:

```sh
docker run --rm -v "$PWD":/src:ro --entrypoint sh \
  ghcr.io/home-assistant/home-assistant:stable \
  -c 'cp -r /src /work && cd /work && pip install -q -r requirements_test.txt && pytest -q tests'
```

Against a specific Home Assistant release (needs the Python that release needs, 3.14
for 2026.3 and later), in a fresh virtual environment:

```sh
python3.14 -m venv .venv && . .venv/bin/activate
scripts/test_ha_release.sh 2026.12.0
```

Fleet panel:

```sh
node --check custom_components/kaptain/frontend/panel.js
node --test tests/test_panel.mjs
```

hassfest:

```sh
docker run --rm -v "$PWD":/github/workspace:ro ghcr.io/home-assistant/hassfest:latest
```

## Trying changes on a test Home Assistant

Copy `custom_components/kaptain` into the test instance's
`/config/custom_components/`, run `ha core check`, restart Home Assistant and add
**Kiosk Kaptain** under Settings → Devices & services. Panel-only changes
(`frontend/panel.js`) need no restart: reload the browser.

Bump `VERSION` in `const.py`, `version` in `manifest.json` and the version badge in
`README.md` together (tests check that they agree); the panel URL includes the version so
browsers fetch the new file.

## Conventions

- Kiosk Kaptain depends only on Home Assistant itself: no other custom integrations.
- Settings changes are validated as a whole (`settings.py`); retired settings go in
  `RETIRED` so stored values are dropped instead of breaking validation.
- An entity that is removed, renamed or moved to another platform must be added to
  `RETIRED_ENTITY_KEYS` in `const.py` as `(platform, key)`. Startup removes only those
  registry entries; everything else is left alone.

## Releasing and deploying

One command publishes the GitHub release, updates Home Assistant and installs the app
on the tablet. Relay runs it after a change reaches `main`; you can also run it by hand
from a clean checkout of `main`:

```sh
python scripts/relay_deploy.py deploy   # release, then Home Assistant, then the app
python scripts/relay_deploy.py verify   # fails unless all three run this checkout
```

`--steps release,ha,app` picks steps. What each step does:

- **release** (`scripts/kaptain_release.py`): reads the top section of `CHANGELOG.md`.
  `## 0.29.0 / app 0.22.0` is released as tag `v0.29.0`, named `v0.29.0 / app 0.22.0`;
  `## app 0.18.1` as `app-v0.18.1`, named `app 0.18.1`. The section text is the release
  body. The versions must match `manifest.json` and the app's `versionName`. Nothing is
  published when the tag exists. It uses the signed-in `gh` CLI.
- **ha** (`scripts/kaptain_ha.py`): copies `custom_components/kaptain` into Home
  Assistant through the File Explorer app over HA's ingress, so it needs no SSH or Samba.
  Each file is read back before anything installed is touched. The old copy moves to
  `/config/kaptain_install/backups/`, and the two newest of these backups are kept. It then
  runs HA's configuration check, restarts HA and waits until it loads the new version.
  If either fails, it puts the old copy back.
- **app** (`scripts/kaptain_apk.py`): asks Home Assistant which tablets run another app
  version. If any do, it builds the app (`gradlew assembleDebug`), uploads it to Kiosk
  Kaptain (`POST /api/kaptain/apps`) and runs `kaptain.install_app` on those tablets, which
  install it over Wi-Fi. Where Kiosk Kaptain is Device Owner, Android installs it without
  asking. It then waits until they report the new version. No ADB or USB is needed.

`## Unreleased` at the top of `CHANGELOG.md` is skipped. The release uses the first
versioned section.

Settings live in environment variables or in `deploy.local.json` at the repository root,
which is git-ignored. Never commit it. `KAPTAIN_DEPLOY_LOCAL_FILE` can point to the file
somewhere else, outside the repository (Relay sets it from the deployment's credential
reference). The release and app steps read:

| Key | Variable | |
| --- | --- | --- |
| `ha_url` | `KAPTAIN_HA_URL` | Home Assistant's address |
| `token` | `KAPTAIN_HA_TOKEN` | An administrator's long-lived access token |
| `verify_tls` | `KAPTAIN_VERIFY_TLS` | `false` to accept a self-signed certificate |
| `java_home` | `JAVA_HOME` | JDK 17 for Gradle |
| `local_properties` | `KAPTAIN_LOCAL_PROPERTIES` | An `android/local.properties` to copy into a checkout that has none, such as Relay's deploy checkout |
| `file_explorer` | `KAPTAIN_FILE_EXPLORER` | The File Explorer app's slug (default `a0d7b954_file-explorer`) |

For example:

```json
{
  "ha_url": "http://<HA address>",
  "token": "<long-lived access token of an administrator>",
  "java_home": "<JDK 17 folder>",
  "local_properties": "<path to a working android/local.properties>"
}
```

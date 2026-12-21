package io.github.amartins14.kaptain

import org.json.JSONArray
import org.json.JSONObject

/**
 * The settings document HA pushes (see custom_components/kaptain/settings.py). Missing
 * values fall back to the same defaults as HA, so an older HA or a tablet that has never
 * been configured still behaves sensibly.
 */
data class TabletConfig(
    val dashboardPath: String = "/",
    val returnAfterSeconds: Int = 0,
    val schedule: List<Step> = listOf(Step(100, 60), Step(40, 120), Step(10, 300)),
    val offAfter: Boolean = false,
    val wakeOnTouch: Boolean = true,
    val wakeOnMotion: Boolean = true,
    val night: Night = Night(),
    val screensaver: Screensaver = Screensaver(),
    val kioskMode: String = "off",
    val hideSidebar: Boolean = false,
    val hideToolbar: Boolean = false,
    val allowPackages: List<String> = emptyList(),
    /** Keep Android debugging (ADB) on (true) or off (false); null: leave it as it is. */
    val adb: Boolean? = null,
    val pinHash: String? = null,
    val pinSalt: String? = null,
    val motionEnabled: Boolean = false,
    val motionSensitivity: Int = 50,
    val motionCooldownSeconds: Int = 10,
    val cameraEnabled: Boolean = false,
    val securityCamera: Boolean = false,
    val cameraRotation: Int = 0,
    /** Stream frame size as width to height, or null for the default (longest side 640). */
    val cameraResolution: Pair<Int, Int>? = null,
    /** JPEG quality of streamed frames and snapshots, 10 to 100. */
    val cameraQuality: Int = 65,
    /** Most frames per second sent while streaming. */
    val cameraMaxFps: Int = 15,
    /** Frame shape: "screen" (turns with the screen), "landscape" or "portrait" (fixed). */
    val cameraOrientation: String = "screen",
    /** The tablet is an HA voice satellite; off: the microphone is never used. */
    val voiceEnabled: Boolean = false,
    /** Wake word model id, or null for none (button and HA only). */
    val voiceWakeWord: String? = null,
    /** Show the microphone button on the screen. */
    val voiceButton: Boolean = true,
    /** Volume for answers and announcements in percent, or null to leave the tablet's own. */
    val voiceVolume: Int? = null,
    /** A short tone when listening starts and another when the tablet has heard you. */
    val voiceSounds: Boolean = true,
    /** Listen for "stop" on the device while an answer or announcement plays. */
    val voiceStopWord: Boolean = false,
    /**
     * Listen again after every answer, for a follow-up without the wake word. Null: HA's
     * integration is older than 0.19.0 and doesn't know follow-ups.
     */
    val voiceFollowUp: Boolean? = null,
    /** How readily the wake word wakes the tablet: "normal", "low" or "lowest" (see MicroWakeWord.Sensitivity). */
    val voiceWakeSensitivity: String = "normal",
) {
    /** A brightness step; [screensaver]: HA's clock (and weather) cards cover the dashboard during it. */
    data class Step(val level: Int, val seconds: Int, val screensaver: Boolean = false)
    /** The screensaver's weather card entity; null: the first weather entity. */
    data class Screensaver(val weatherEntity: String? = null)
    data class Night(val enabled: Boolean = false, val start: String = "23:00", val end: String = "06:30", val maxLevel: Int = 5)

    /** Whether the camera must run (motion, security stream). Previews and snapshots are on demand. */
    val cameraNeededContinuously: Boolean get() = motionEnabled || (cameraEnabled && securityCamera)

    companion object {
        fun parse(json: JSONObject?): TabletConfig {
            val d = TabletConfig()
            if (json == null) return d
            val dash = json.optJSONObject("dashboard") ?: JSONObject()
            val screen = json.optJSONObject("screen") ?: JSONObject()
            val night = screen.optJSONObject("night") ?: JSONObject()
            val saver = screen.optJSONObject("screensaver") ?: JSONObject()
            val kiosk = json.optJSONObject("kiosk") ?: JSONObject()
            val motion = json.optJSONObject("motion") ?: JSONObject()
            val camera = json.optJSONObject("camera") ?: JSONObject()
            val voice = json.optJSONObject("voice") ?: JSONObject()
            return TabletConfig(
                dashboardPath = dash.optString("path", d.dashboardPath).ifEmpty { "/" },
                returnAfterSeconds = dash.optInt("return_after", d.returnAfterSeconds),
                schedule = screen.optJSONArray("schedule")?.let(::steps)?.takeIf { it.isNotEmpty() } ?: d.schedule,
                offAfter = screen.optBoolean("off_after", d.offAfter),
                wakeOnTouch = screen.optBoolean("wake_on_touch", d.wakeOnTouch),
                wakeOnMotion = screen.optBoolean("wake_on_motion", d.wakeOnMotion),
                night = Night(
                    enabled = night.optBoolean("enabled", d.night.enabled),
                    start = night.optString("start", d.night.start),
                    end = night.optString("end", d.night.end),
                    maxLevel = night.optInt("max_level", d.night.maxLevel),
                ),
                screensaver = Screensaver(
                    weatherEntity = saver.optString("weather_entity").takeIf { WEATHER.matches(it) },
                ),
                kioskMode = kiosk.optString("mode", d.kioskMode),
                // hide_navigation: one switch for both, from integrations before 0.22.0.
                hideSidebar = kiosk.optBoolean("hide_sidebar", kiosk.optBoolean("hide_navigation", d.hideSidebar)),
                hideToolbar = kiosk.optBoolean("hide_toolbar", kiosk.optBoolean("hide_navigation", d.hideToolbar)),
                allowPackages = kiosk.optJSONArray("allow_packages")?.let(::strings) ?: emptyList(),
                adb = if (kiosk.has("adb") && !kiosk.isNull("adb")) kiosk.optBoolean("adb") else null,
                pinHash = kiosk.optString("pin_hash").takeIf { it.length == 64 },
                pinSalt = kiosk.optString("pin_salt").takeIf { it.length == 32 },
                motionEnabled = motion.optBoolean("enabled", d.motionEnabled),
                motionSensitivity = motion.optInt("sensitivity", d.motionSensitivity).coerceIn(1, 100),
                motionCooldownSeconds = motion.optInt("cooldown", d.motionCooldownSeconds).coerceIn(2, 600),
                cameraEnabled = camera.optBoolean("enabled", d.cameraEnabled),
                securityCamera = camera.optBoolean("security", d.securityCamera),
                cameraRotation = camera.optInt("rotation", d.cameraRotation).let { if (it in setOf(0, 90, 180, 270)) it else 0 },
                cameraResolution = size(camera.optString("resolution")),
                cameraQuality = camera.optInt("quality", d.cameraQuality).coerceIn(10, 100),
                cameraMaxFps = camera.optInt("max_fps", d.cameraMaxFps).coerceIn(1, 60),
                voiceEnabled = voice.optBoolean("enabled", d.voiceEnabled),
                voiceWakeWord = voice.optString("wake_word").takeIf { WAKE_WORD.matches(it) },
                voiceButton = voice.optBoolean("button", d.voiceButton),
                voiceVolume = if (voice.isNull("volume")) null else voice.optInt("volume").coerceIn(0, 100),
                voiceSounds = voice.optBoolean("sounds", d.voiceSounds),
                voiceStopWord = voice.optBoolean("stop_word", d.voiceStopWord),
                voiceFollowUp = if (voice.has("follow_up")) voice.optBoolean("follow_up") else null,
                voiceWakeSensitivity = voice.optString("wake_sensitivity").takeIf { it in MicroWakeWord.SENSITIVITIES } ?: d.voiceWakeSensitivity,
                cameraOrientation = camera.optString("orientation", d.cameraOrientation).takeIf { it in ORIENTATIONS } ?: d.cameraOrientation,
            )
        }

        private val WEATHER = Regex("^weather\\.[a-z0-9_]+$")
        private val WAKE_WORD = Regex("^[a-z0-9_]{1,40}$")

        private val ORIENTATIONS = setOf("screen", "landscape", "portrait")

        private val SIZE = Regex("^([1-9][0-9]{1,4})x([1-9][0-9]{1,4})$")

        /** "1280x720" as 1280 to 720; null for anything else (the default size). */
        fun size(text: String?): Pair<Int, Int>? =
            text?.let { SIZE.matchEntire(it) }?.let { it.groupValues[1].toInt() to it.groupValues[2].toInt() }

        private fun steps(array: JSONArray): List<Step> = (0 until array.length()).mapNotNull { i ->
            array.optJSONObject(i)?.let { Step(it.optInt("level", 100).coerceIn(0, 100), it.optInt("seconds", 60).coerceAtLeast(1), it.optBoolean("screensaver", false)) }
        }

        private fun strings(array: JSONArray): List<String> = (0 until array.length()).map { array.optString(it) }.filter { it.isNotEmpty() }

        /** Minutes since midnight for "HH:MM", or null. */
        fun minutes(text: String): Int? {
            val parts = text.split(':')
            if (parts.size != 2) return null
            val h = parts[0].toIntOrNull() ?: return null
            val m = parts[1].toIntOrNull() ?: return null
            if (h !in 0..23 || m !in 0..59) return null
            return h * 60 + m
        }

        /** Whether [nowMinutes] falls in the night window [start, end), which may cross midnight. */
        fun inWindow(nowMinutes: Int, start: String, end: String): Boolean {
            val s = minutes(start) ?: return false
            val e = minutes(end) ?: return false
            return when {
                s == e -> false
                s < e -> nowMinutes in s until e
                else -> nowMinutes >= s || nowMinutes < e
            }
        }
    }
}

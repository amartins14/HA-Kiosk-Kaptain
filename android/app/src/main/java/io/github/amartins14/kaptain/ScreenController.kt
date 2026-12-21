package io.github.amartins14.kaptain

import android.app.Activity
import android.app.admin.DevicePolicyManager
import android.content.ComponentName
import android.graphics.Color
import android.os.Handler
import android.os.Looper
import android.os.PowerManager
import android.view.View
import android.view.WindowManager
import android.widget.FrameLayout
import org.json.JSONObject
import java.util.Calendar

/**
 * Feature 2: the brightness timeline. Each schedule step holds a level for some seconds and
 * shows the dashboard or the screensaver; after the last step the screen turns off (if
 * off_after) or stays at the last step.
 * Touch and motion restart it from the first step (when enabled). A night window caps
 * every level. All timers run on the tablet, so it keeps working while HA is away.
 *
 * Brightness is the activity's window brightness, which needs no permission. "Off" is a
 * real screen-off with Device Owner (lockNow); otherwise the window goes to the lowest
 * backlight behind a black cover, and the next touch only wakes it.
 */
class ScreenController(
    private val activity: Activity,
    private val root: FrameLayout,
    private val onSaver: (Boolean) -> Unit,
    private val onChange: () -> Unit,
) {

    private val handler = Handler(Looper.getMainLooper())
    private val cover = View(activity).apply {
        setBackgroundColor(Color.BLACK)
        visibility = View.GONE
        isClickable = true
    }
    private var config = TabletConfig()
    private var step = 0
    private var held: Int? = null  // Level held by a Wake action until the next touch/motion.
    var isOff = false
        private set
    private var level = 100
    private var nightActive = false
    /** The screensaver covers the dashboard (drawn in the page by [Screensaver]). */
    var saverShown = false
        private set

    private val nextStep = Runnable { advance() }
    private val nightCheck = object : Runnable {
        override fun run() {
            val now = inNight()
            if (now != nightActive) apply()
            handler.postDelayed(this, 60_000)
        }
    }

    init {
        root.addView(cover, FrameLayout.LayoutParams(FrameLayout.LayoutParams.MATCH_PARENT, FrameLayout.LayoutParams.MATCH_PARENT))
        handler.postDelayed(nightCheck, 60_000)
    }

    fun update(config: TabletConfig, previous: TabletConfig?) {
        this.config = config
        if (previous == null || previous.schedule != config.schedule || previous.offAfter != config.offAfter) {
            restart()
        } else {
            apply()
        }
        if (previous != null && previous.screensaver != config.screensaver && saverShown) onSaver(true)  // New weather card.
    }

    /** Touch: returns true when the touch was used to wake the screen (and must not click). */
    fun onTouch(): Boolean {
        // A touch always ends the screensaver (restarting the schedule), and is used up by it.
        val wasSaver = saverShown
        if (!config.wakeOnTouch && !isOff && !wasSaver) return false
        val wasOff = isOff
        held = null
        restart()
        return wasOff || wasSaver
    }

    fun onMotion() {
        if (config.wakeOnMotion) {
            held = null
            restart()
        }
    }

    fun wake(level: Int?) {
        held = level
        restart()
    }

    fun off() {
        handler.removeCallbacks(nextStep)
        held = null
        turnOff()
    }

    fun destroy() {
        handler.removeCallbacksAndMessages(null)
    }

    fun state(into: JSONObject) {
        into.put("screen", JSONObject()
            .put("on", !isOff)
            .put("level", if (isOff) 0 else level)
            .put("step", if (isOff) -1 else step)
            .put("night", nightActive)
            .put("screensaver", saverShown)
            .put("method", if (deviceOwner()) "lock" else "dim"))
    }

    // ---- Internals -------------------------------------------------------------------

    /** Shows or hides the screensaver to match the current step (never while off). */
    private fun syncSaver() {
        val want = !isOff && held == null && config.schedule.getOrNull(step)?.screensaver == true
        if (want != saverShown) {
            saverShown = want
            onSaver(want)
        }
    }

    private fun restart() {
        step = 0
        if (isOff) turnOn()
        apply()
        schedule()
    }

    private fun schedule() {
        handler.removeCallbacks(nextStep)
        val current = config.schedule.getOrNull(step) ?: return
        handler.postDelayed(nextStep, current.seconds * 1000L)
    }

    private fun advance() {
        if (step < config.schedule.size - 1) {
            step++
            held = null
            apply()
            schedule()
        } else if (config.offAfter) {
            turnOff()
        }
    }

    private fun apply() {
        nightActive = inNight()
        val target = held ?: config.schedule.getOrNull(step)?.level ?: 100
        level = if (nightActive) minOf(target, config.night.maxLevel) else target
        if (!isOff) setWindowBrightness(level)
        syncSaver()
        onChange()
    }

    private fun turnOff() {
        isOff = true
        syncSaver()
        if (deviceOwner()) {
            setWindowBrightness(0)
            activity.getSystemService(DevicePolicyManager::class.java).lockNow()
        } else {
            setWindowBrightness(0)
            cover.visibility = View.VISIBLE
            cover.bringToFront()
        }
        onChange()
    }

    private fun turnOn() {
        isOff = false
        cover.visibility = View.GONE
        val power = activity.getSystemService(PowerManager::class.java)
        if (!power.isInteractive) {
            @Suppress("DEPRECATION")
            power.newWakeLock(PowerManager.SCREEN_BRIGHT_WAKE_LOCK or PowerManager.ACQUIRE_CAUSES_WAKEUP, "Kaptain:wake")
                .acquire(3000)
        }
    }

    private fun setWindowBrightness(percent: Int) {
        val attrs = activity.window.attributes
        // 0 would mean "use the system level" on some devices: use the lowest real value.
        attrs.screenBrightness = (percent.coerceIn(0, 100) / 100f).coerceAtLeast(WindowManager.LayoutParams.BRIGHTNESS_OVERRIDE_OFF + 0.004f)
        activity.window.attributes = attrs
    }

    private fun inNight(): Boolean {
        if (!config.night.enabled) return false
        val c = Calendar.getInstance()
        return TabletConfig.inWindow(c.get(Calendar.HOUR_OF_DAY) * 60 + c.get(Calendar.MINUTE), config.night.start, config.night.end)
    }

    private fun deviceOwner(): Boolean {
        val dpm = activity.getSystemService(DevicePolicyManager::class.java)
        return dpm.isDeviceOwnerApp(activity.packageName) &&
            dpm.isAdminActive(ComponentName(activity, KaptainAdminReceiver::class.java))
    }
}

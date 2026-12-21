package io.github.amartins14.kaptain

import android.app.Activity
import android.graphics.Bitmap
import android.os.Handler
import android.os.SystemClock
import android.util.Base64
import android.view.InputDevice
import android.view.KeyCharacterMap
import android.view.KeyEvent
import android.view.MotionEvent
import android.view.PixelCopy
import org.json.JSONObject
import java.io.ByteArrayOutputStream
import java.util.concurrent.Executor

/**
 * Remote control from the Kiosk Kaptain panel: while HA holds a lease (renewed while an
 * administrator watches), streams what this app's window shows and replays the
 * administrator's touches, scrolling, keys and text into the same window.
 *
 * Only the app's own window: other apps and system dialogs are neither shown nor
 * controlled, and nothing needs extra permissions. [indicator] shows people at the
 * tablet that it is being controlled.
 */
class RemoteControl(
    private val activity: Activity,
    private val main: Handler,
    private val worker: Executor,
    private val indicator: (Boolean) -> Unit,
    /** Sends one JPEG frame (base64); the callback says whether HA accepted it. */
    private val send: (String, (Boolean) -> Unit) -> Unit,
    /** Someone touched the screen remotely: keep it awake, as a real touch would. */
    private val onTouch: () -> Unit,
) {
    private var until = 0L
    private var inFlight = false
    private var lastSentAt = 0L
    private var lastHash = 0L
    private var framesThisSecond = 0
    private var secondStartedAt = 0L
    @Volatile var fps = 0f
        private set

    // The remote touch in progress, if any.
    private var downTime = 0L
    private var touching = false

    val active get() = SystemClock.elapsedRealtime() < until

    /** HA's lease: stream for [seconds] more; 0 ends remote control now. */
    fun lease(seconds: Int) {
        val wasActive = active
        until = if (seconds > 0) SystemClock.elapsedRealtime() + seconds * 1000L else 0L
        main.removeCallbacks(tick)
        if (active) {
            if (!wasActive) {
                lastHash = 0L
                onTouch()  // Wake the screen so there is something to see.
            }
            indicator(true)
            main.post(tick)
        } else {
            stop()
        }
    }

    fun state(into: JSONObject) {
        into.put("remote", JSONObject().put("supported", true).put("active", active).put("fps", Math.round(fps * 10) / 10.0))
    }

    fun destroy() = stop()

    private fun stop() {
        until = 0L
        main.removeCallbacks(tick)
        if (touching) cancelTouch()
        fps = 0f
        indicator(false)
    }

    private val tick = object : Runnable {
        override fun run() {
            if (!active) return stop()
            val now = SystemClock.elapsedRealtime()
            if (!inFlight && now - lastSentAt >= MIN_FRAME_MS) capture()
            main.postDelayed(this, TICK_MS)
        }
    }

    private fun capture() {
        val view = activity.window?.decorView ?: return
        if (view.width == 0 || view.height == 0) return
        val scale = RemoteInput.scaleFor(view.width, view.height, MAX_SIDE)
        val w = maxOf(1, (view.width * scale).toInt())
        val h = maxOf(1, (view.height * scale).toInt())
        // PixelCopy scales into the bitmap it is given: no full-size copy is made.
        val bitmap = Bitmap.createBitmap(w, h, Bitmap.Config.ARGB_8888)
        inFlight = true
        try {
            PixelCopy.request(activity.window, bitmap, { result ->
                if (result != PixelCopy.SUCCESS) {
                    bitmap.recycle()
                    inFlight = false
                    return@request
                }
                worker.execute { encode(bitmap) }
            }, main)
        } catch (e: Exception) {
            bitmap.recycle()
            inFlight = false
        }
    }

    private fun encode(bitmap: Bitmap) {
        val pixels = IntArray(bitmap.width * bitmap.height)
        bitmap.getPixels(pixels, 0, bitmap.width, 0, 0, bitmap.width, bitmap.height)
        val hash = RemoteInput.hash(pixels)
        val now = SystemClock.elapsedRealtime()
        // An unchanged screen is sent again only now and then, so the viewer knows the
        // tablet is still there and HA notices a viewer that went away.
        if (hash == lastHash && now - lastSentAt < KEEPALIVE_MS) {
            bitmap.recycle()
            main.post { inFlight = false }
            return
        }
        val out = ByteArrayOutputStream()
        bitmap.compress(Bitmap.CompressFormat.JPEG, QUALITY, out)
        bitmap.recycle()
        val b64 = Base64.encodeToString(out.toByteArray(), Base64.NO_WRAP)
        main.post {
            if (!active) {
                inFlight = false
                return@post
            }
            lastHash = hash
            lastSentAt = now
            countFrame(now)
            send(b64) { _ -> main.post { inFlight = false } }
        }
    }

    private fun countFrame(now: Long) {
        if (now - secondStartedAt >= 1000) {
            fps = framesThisSecond * 1000f / maxOf(1L, now - secondStartedAt)
            framesThisSecond = 0
            secondStartedAt = now
        }
        framesThisSecond++
    }

    // ---- Input -----------------------------------------------------------------------

    /** One input event from HA (main thread). Ignored unless remote control is on. */
    fun input(event: JSONObject) {
        if (!active) return
        val view = activity.window?.decorView ?: return
        val x = RemoteInput.toPixel(event.optDouble("x", 0.0), view.width)
        val y = RemoteInput.toPixel(event.optDouble("y", 0.0), view.height)
        when (event.optString("input")) {
            "down" -> {
                if (touching) cancelTouch()
                onTouch()
                downTime = SystemClock.uptimeMillis()
                touching = true
                touch(MotionEvent.ACTION_DOWN, x, y)
                main.removeCallbacks(touchTimeout)
                main.postDelayed(touchTimeout, TOUCH_TIMEOUT_MS)
            }
            "move" -> if (touching) {
                touch(MotionEvent.ACTION_MOVE, x, y)
                main.removeCallbacks(touchTimeout)
                main.postDelayed(touchTimeout, TOUCH_TIMEOUT_MS)
            }
            "up" -> if (touching) {
                touch(MotionEvent.ACTION_UP, x, y)
                touching = false
                main.removeCallbacks(touchTimeout)
            }
            "cancel" -> if (touching) cancelTouch()
            "scroll" -> scroll(x, y, event.optDouble("dx", 0.0).toFloat(), event.optDouble("dy", 0.0).toFloat())
            "key" -> RemoteInput.keyCode(event.optString("key"))?.let { key(it) }
            "text" -> text(event.optString("text"))
        }
    }

    // A touch whose "up" never came (the viewer's connection dropped mid-swipe) is cancelled.
    private val touchTimeout = Runnable { if (touching) cancelTouch() }

    private var lastX = 0f
    private var lastY = 0f

    private fun cancelTouch() {
        touch(MotionEvent.ACTION_CANCEL, lastX, lastY)
        touching = false
        main.removeCallbacks(touchTimeout)
    }

    private fun touch(action: Int, x: Float, y: Float) {
        lastX = x
        lastY = y
        val props = MotionEvent.PointerProperties().apply { id = 0; toolType = MotionEvent.TOOL_TYPE_FINGER }
        val coords = MotionEvent.PointerCoords().apply { this.x = x; this.y = y; pressure = 1f; size = 1f }
        val ev = MotionEvent.obtain(downTime, SystemClock.uptimeMillis(), action, 1, arrayOf(props), arrayOf(coords),
            0, 0, 1f, 1f, REMOTE_DEVICE_ID, 0, InputDevice.SOURCE_TOUCHSCREEN, 0)
        try {
            activity.dispatchTouchEvent(ev)
        } finally {
            ev.recycle()
        }
    }

    private fun scroll(x: Float, y: Float, dx: Float, dy: Float) {
        onTouch()
        val props = MotionEvent.PointerProperties().apply { id = 0; toolType = MotionEvent.TOOL_TYPE_MOUSE }
        val coords = MotionEvent.PointerCoords().apply {
            this.x = x
            this.y = y
            // Android's wheel axis is positive upwards; HA's dy is positive downwards, like the web.
            setAxisValue(MotionEvent.AXIS_VSCROLL, -dy)
            setAxisValue(MotionEvent.AXIS_HSCROLL, dx)
        }
        val now = SystemClock.uptimeMillis()
        val ev = MotionEvent.obtain(now, now, MotionEvent.ACTION_SCROLL, 1, arrayOf(props), arrayOf(coords),
            0, 0, 1f, 1f, REMOTE_DEVICE_ID, 0, InputDevice.SOURCE_MOUSE, 0)
        try {
            activity.window?.decorView?.dispatchGenericMotionEvent(ev)
        } finally {
            ev.recycle()
        }
    }

    private fun key(code: Int) {
        onTouch()
        val now = SystemClock.uptimeMillis()
        activity.dispatchKeyEvent(KeyEvent(now, now, KeyEvent.ACTION_DOWN, code, 0))
        activity.dispatchKeyEvent(KeyEvent(now, SystemClock.uptimeMillis(), KeyEvent.ACTION_UP, code, 0))
    }

    /** Types into the focused field, as a hardware keyboard would. */
    private fun text(text: String) {
        if (text.isEmpty()) return
        onTouch()
        val events = KeyCharacterMap.load(KeyCharacterMap.VIRTUAL_KEYBOARD).getEvents(text.toCharArray())
        if (events != null) {
            events.forEach { activity.dispatchKeyEvent(it) }
        } else {
            // Characters the virtual keyboard map has no keys for (accents, emoji): one
            // "multiple" key event carries the text itself, which WebView inserts.
            val now = SystemClock.uptimeMillis()
            activity.dispatchKeyEvent(KeyEvent(now, text, KeyCharacterMap.VIRTUAL_KEYBOARD, 0))
        }
    }

    companion object {
        private const val MAX_SIDE = 1024
        private const val QUALITY = 60
        private const val MIN_FRAME_MS = 80L   // At most about 12 frames a second.
        private const val TICK_MS = 40L
        private const val KEEPALIVE_MS = 2_000L
        private const val TOUCH_TIMEOUT_MS = 5_000L
        private const val REMOTE_DEVICE_ID = 0
    }
}

/** Remote control maths without Android types: covered by plain JVM tests. */
object RemoteInput {
    /** A fraction of the screen (0 to 1) as a pixel position on a side of [size] pixels. */
    fun toPixel(fraction: Double, size: Int): Float {
        if (size <= 0 || fraction.isNaN()) return 0f
        return (fraction.coerceIn(0.0, 1.0) * (size - 1)).toFloat()
    }

    /** Scale (at most 1) so the longer side is at most [maxSide]. */
    fun scaleFor(width: Int, height: Int, maxSide: Int): Float {
        val longest = maxOf(width, height)
        return if (longest <= maxSide || longest <= 0) 1f else maxSide.toFloat() / longest
    }

    /** A cheap fingerprint of a frame's pixels, to skip sending a screen that did not change. */
    fun hash(pixels: IntArray): Long {
        var h = 1125899906842597L
        for (p in pixels) h = 31 * h + p
        return h
    }

    /** The Android key code for a key name the panel sends, or null. */
    fun keyCode(name: String): Int? = when (name) {
        "back" -> KeyEvent.KEYCODE_BACK
        "enter" -> KeyEvent.KEYCODE_ENTER
        "backspace" -> KeyEvent.KEYCODE_DEL
        "delete" -> KeyEvent.KEYCODE_FORWARD_DEL
        "tab" -> KeyEvent.KEYCODE_TAB
        "escape" -> KeyEvent.KEYCODE_ESCAPE
        "left" -> KeyEvent.KEYCODE_DPAD_LEFT
        "right" -> KeyEvent.KEYCODE_DPAD_RIGHT
        "up" -> KeyEvent.KEYCODE_DPAD_UP
        "down" -> KeyEvent.KEYCODE_DPAD_DOWN
        "home" -> KeyEvent.KEYCODE_MOVE_HOME
        "end" -> KeyEvent.KEYCODE_MOVE_END
        else -> null
    }
}

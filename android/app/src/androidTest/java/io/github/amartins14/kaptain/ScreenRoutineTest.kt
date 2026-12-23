package io.github.amartins14.kaptain

import android.content.Intent
import android.os.PowerManager
import android.os.SystemClock
import android.view.MotionEvent
import android.view.ViewGroup
import android.webkit.WebView
import androidx.core.view.ViewCompat
import androidx.core.view.WindowInsetsCompat
import androidx.test.ext.junit.runners.AndroidJUnit4
import androidx.test.platform.app.InstrumentationRegistry
import org.json.JSONObject
import org.junit.After
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Before
import org.junit.Test
import org.junit.runner.RunWith
import java.net.InetAddress
import java.net.ServerSocket
import java.util.concurrent.CountDownLatch
import java.util.concurrent.TimeUnit
import java.util.concurrent.atomic.AtomicReference
import kotlin.concurrent.thread

/**
 * The brightness schedule in the real app while a popup is open in the page: every step's
 * brightness, the screensaver and the screen off, and that the touch that ends them presses
 * nothing. The page is a stand-in for Home Assistant, whose popups are modal dialogs, served
 * from this device.
 *
 * It replaces the app's sign-in, so run it on an emulator. With the app as Device Owner it
 * checks the real screen off instead of the black cover.
 */
@RunWith(AndroidJUnit4::class)
class ScreenRoutineTest {

    private val instrumentation = InstrumentationRegistry.getInstrumentation()
    private val core get() = instrumentation.targetContext.core
    private lateinit var server: ServerSocket
    private lateinit var activity: MainActivity
    private lateinit var webView: WebView

    @Before
    fun setUp() {
        server = ServerSocket(0, 50, InetAddress.getByName("127.0.0.1"))
        thread(isDaemon = true) { serve() }
        // Android's own first-time notice about full-screen apps would take the first touch.
        instrumentation.uiAutomation.executeShellCommand("settings put secure immersive_mode_confirmations confirmed").close()
        core.settings.baseUrl = "http://127.0.0.1:${server.localPort}"
        core.settings.refreshToken = "refresh"
        core.onConfig(1, JSONObject("""{"screen": {"off_after": true, "schedule": [
            {"level": 80, "seconds": $STEP}, {"level": 40, "seconds": $STEP}, {"level": 20, "seconds": $STEP, "screensaver": true}]}}"""))
        activity = instrumentation.startActivitySync(
            Intent(instrumentation.targetContext, MainActivity::class.java).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)) as MainActivity
        instrumentation.runOnMainSync { webView = find(activity.window.decorView as ViewGroup)!! }
        waitFor("the page") { js("!!window.ready") == "true" }
        waitFor("the window to have focus") { activity.hasWindowFocus() }
    }

    @After
    fun tearDown() {
        wake()
        instrumentation.runOnMainSync { activity.finish() }
        instrumentation.targetContext.stopService(Intent(instrumentation.targetContext, KaptainService::class.java))
        core.signOut()
        core.settings.baseUrl = null
        server.close()
    }

    @Test
    fun withoutAPopup() = routine("")

    @Test
    fun withACentredPopup() = routine("width:300px;height:300px")

    @Test
    fun withABottomSheet() = routine("margin:auto 0 0;width:100%;max-width:none;height:60%")

    /** A tap opens the popup, as a person would; then nobody touches the tablet. */
    private fun routine(popup: String) {
        js("window.css = '$popup'")
        tap()
        val start = SystemClock.elapsedRealtime()
        waitFor("the tap to reach the page") { js("presses") == "1" }
        assertEquals("${popup != ""}", js("popup.open"))
        for ((step, level) in listOf(80, 40, 20).withIndex()) {
            waitFor("step $step") { screen().getInt("step") == step }
            assertStartedOnTime(step, start)
            assertEquals(level, screen().getInt("level"))
            assertEquals(level / 100f, activity.window.attributes.screenBrightness, 0.001f)
        }
        waitFor("the screensaver over everything") { js("covered()") == "true" }
        assertEquals("${popup != ""}", js("popup.open"))

        waitFor("the screen to go off") { !screen().getBoolean("on") }
        assertStartedOnTime(3, start)
        assertTrue(activity.window.attributes.screenBrightness < 0.01f)
        if (screen().getString("method") == "lock") {
            waitFor("the display to turn off") { !power().isInteractive }
            wake()
        } else {
            tap()
        }
        waitFor("the screen to be on") { screen().getBoolean("on") }
        assertUntouched(popup)

        waitFor("the screensaver again") { js("covered()") == "true" }
        // The popup's text field may have brought up the keyboard, a window of its own.
        waitFor("the keyboard to go") { !keyboardShown() }
        tap()
        waitFor("the screensaver to end") { js("covered()") == "false" }
        assertFalse(screen().getBoolean("screensaver"))
        assertUntouched(popup)
    }

    /** The touch that woke the tablet pressed nothing, and the popup is still open. */
    private fun assertUntouched(popup: String) {
        SystemClock.sleep(300)
        assertEquals("only the tap that opened the popup", "1", js("presses"))
        assertEquals("${popup != ""}", js("popup.open"))
    }

    private fun assertStartedOnTime(step: Int, start: Long) {
        val late = SystemClock.elapsedRealtime() - start - step * STEP * 1000L
        assertTrue("step $step started $late ms late", late in -500..2000)
    }

    private fun screen(): JSONObject {
        val state = JSONObject()
        instrumentation.runOnMainSync { (activity as Core.Ui).uiState(state) }
        return state.getJSONObject("screen")
    }

    private fun keyboardShown(): Boolean {
        var shown = false
        instrumentation.runOnMainSync {
            shown = ViewCompat.getRootWindowInsets(webView)?.isVisible(WindowInsetsCompat.Type.ime()) == true
        }
        return shown
    }

    private fun power() = instrumentation.targetContext.getSystemService(PowerManager::class.java)

    private fun wake() {
        instrumentation.runOnMainSync { (activity as Core.Ui).runAction("wake", JSONObject()) { _, _, _ -> } }
        waitFor("the display to turn on") { power().isInteractive }
        waitFor("the window to have focus") { activity.hasWindowFocus() }
    }

    private fun tap() {
        val now = SystemClock.uptimeMillis()
        val x = activity.window.decorView.width / 2f
        val y = activity.window.decorView.height * 0.75f
        for (action in listOf(MotionEvent.ACTION_DOWN, MotionEvent.ACTION_UP)) {
            val event = MotionEvent.obtain(now, SystemClock.uptimeMillis(), action, x, y, 0)
            instrumentation.sendPointerSync(event)
            event.recycle()
        }
    }

    private fun js(code: String): String {
        val result = AtomicReference<String>()
        val done = CountDownLatch(1)
        instrumentation.runOnMainSync { webView.evaluateJavascript(code) { result.set(it); done.countDown() } }
        assertTrue("no result from: $code", done.await(PATIENCE, TimeUnit.SECONDS))
        return result.get()
    }

    private fun waitFor(what: String, condition: () -> Boolean) {
        val end = SystemClock.elapsedRealtime() + PATIENCE * 1000
        while (!condition()) {
            assertTrue("timed out waiting for $what", SystemClock.elapsedRealtime() < end)
            Thread.sleep(50)
        }
    }

    private fun find(group: ViewGroup): WebView? = (0 until group.childCount).firstNotNullOfOrNull { i ->
        group.getChildAt(i).let { it as? WebView ?: (it as? ViewGroup)?.let(::find) }
    }

    /** The page for "/", and "not found" for everything else, such as signing in. */
    private fun serve() {
        while (!server.isClosed) runCatching {
            server.accept().use { socket ->
                val lines = socket.getInputStream().bufferedReader()
                val path = lines.readLine().split(' ')[1].substringBefore('?')
                while (!lines.readLine().isNullOrEmpty()) Unit
                val (status, body) = if (path == "/") "200 OK" to PAGE.toByteArray() else "404 Not Found" to ByteArray(0)
                socket.getOutputStream().write(("HTTP/1.1 $status\r\nContent-Type: text/html; charset=utf-8\r\n" +
                    "Content-Length: ${body.size}\r\nConnection: close\r\n\r\n").toByteArray() + body)
            }
        }
    }

    private companion object {
        /** Seconds each brightness step lasts. */
        const val STEP = 4
        const val PATIENCE = 45L
        val PAGE = """<!doctype html><meta name="viewport" content="width=device-width"><style>
            body{margin:0;--primary-background-color:#123456}</style><home-assistant></home-assistant><script>
            const ha = document.querySelector('home-assistant');
            ha.attachShadow({mode: 'open'}).innerHTML =
              '<button style="position:fixed;inset:0;width:100%">Light</button><dialog><input></dialog>';
            ha.hass = {states: {}};
            window.loadCardHelpers = () => Promise.resolve({createCardElement: () => document.createElement('div')});
            window.presses = 0;
            document.addEventListener('pointerdown', () => presses++);
            window.popup = ha.shadowRoot.querySelector('dialog');
            ha.shadowRoot.querySelector('button').onclick = () => {
              if (css) { popup.style.cssText = css; popup.showModal(); }
            };
            window.covered = () => {
              const saver = ha.shadowRoot.getElementById('kaptain-saver');
              return !!saver && [0, 0.25, 0.5, 0.75, 1].every(x => [0, 0.25, 0.5, 0.75, 1].every(y => {
                const hit = ha.shadowRoot.elementFromPoint(Math.min(innerWidth - 1, innerWidth * x), Math.min(innerHeight - 1, innerHeight * y));
                return hit === saver || saver.contains(hit);
              }));
            };
            window.ready = true;
            </script>"""
    }
}

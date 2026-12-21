package io.github.amartins14.kaptain

import android.content.Context
import android.content.ContextWrapper
import android.content.SharedPreferences
import android.webkit.WebResourceRequest
import android.webkit.WebResourceResponse
import android.webkit.WebView
import android.webkit.WebViewClient
import androidx.test.ext.junit.runners.AndroidJUnit4
import androidx.test.platform.app.InstrumentationRegistry
import androidx.webkit.WebViewCompat
import okhttp3.MediaType.Companion.toMediaType
import okhttp3.OkHttpClient
import okhttp3.Protocol
import okhttp3.Response
import okhttp3.ResponseBody.Companion.toResponseBody
import org.junit.After
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Before
import org.junit.Test
import org.junit.runner.RunWith
import java.util.concurrent.CountDownLatch
import java.util.concurrent.TimeUnit
import java.util.concurrent.atomic.AtomicInteger
import java.util.concurrent.atomic.AtomicReference

/**
 * The bridge in a real WebView: which frame a message comes from, and what happens to an
 * answer whose document is gone, is decided there and can't be shown by a JVM test.
 * Pages and HA's token endpoint are served from memory; nothing uses the network.
 */
@RunWith(AndroidJUnit4::class)
class ExternalAuthBridgeTest {

    private val base = "https://ha.example.com"
    private val instrumentation = InstrumentationRegistry.getInstrumentation()
    private val tokenRequests = AtomicInteger()
    private val sessionsEnded = AtomicInteger()
    private val requested = CountDownLatch(1)
    @Volatile private var release = CountDownLatch(0)
    private lateinit var settings: Settings
    private lateinit var webView: WebView

    /** Separate settings, so running this on a tablet leaves its sign-in alone. */
    private class TestContext(base: Context) : ContextWrapper(base) {
        override fun getSharedPreferences(name: String, mode: Int): SharedPreferences =
            super.getSharedPreferences("bridge_test_$name", mode)
    }

    @Before
    fun setUp() {
        settings = Settings(TestContext(instrumentation.targetContext))
        settings.baseUrl = base
        settings.refreshToken = "refresh"
        val http = OkHttpClient.Builder().addInterceptor { chain ->
            tokenRequests.incrementAndGet()
            requested.countDown()
            release.await(2 * PATIENCE, TimeUnit.SECONDS)
            Response.Builder().request(chain.request()).protocol(Protocol.HTTP_1_1).code(200).message("OK")
                .body("""{"access_token":"secret","expires_in":1800}""".toResponseBody("application/json".toMediaType()))
                .build()
        }.build()
        instrumentation.runOnMainSync {
            webView = WebView(instrumentation.targetContext)
            webView.settings.javaScriptEnabled = true
            webView.webViewClient = object : WebViewClient() {
                override fun shouldInterceptRequest(view: WebView, request: WebResourceRequest) =
                    WebResourceResponse("text/html", "utf-8", page(request.url.path.orEmpty()).byteInputStream())
            }
            // Runs before the app's own script, so tests can also try the raw channel.
            WebViewCompat.addDocumentStartJavaScript(webView, "window.raw = window.kaptainAuthChannel;", setOf(base))
            val bridge = ExternalAuthBridge(webView, TokenManager(settings, http), { base }, { sessionsEnded.incrementAndGet() })
            assertTrue("this WebView is too old for the bridge", bridge.install(base))
        }
    }

    @After
    fun tearDown() {
        release.countDown()
        instrumentation.runOnMainSync { webView.destroy() }
        settings.refreshToken = null
        settings.baseUrl = null
    }

    private fun page(path: String): String {
        val body = if (path == "/parent") "<iframe src='/child'></iframe>" else ""
        // Every page listens on the names and the channel an answer could arrive on.
        return """<!doctype html><title>$path</title><script>
            window.got = [];
            window.rawGot = [];
            window.cb = (...args) => got.push(args);
            if (window.raw) raw.addEventListener('message', e => rawGot.push(e.data));
            </script>$body<script>window.ready = true;</script>"""
    }

    private fun js(code: String): String {
        val result = AtomicReference<String>()
        val done = CountDownLatch(1)
        instrumentation.runOnMainSync { webView.evaluateJavascript(code) { result.set(it); done.countDown() } }
        assertTrue("no result from: $code", done.await(PATIENCE, TimeUnit.SECONDS))
        return result.get()
    }

    private fun waitFor(condition: String) {
        val end = System.currentTimeMillis() + PATIENCE * 1000
        while (js("!!($condition)") != "true") {
            assertTrue("timed out waiting for: $condition", System.currentTimeMillis() < end)
            Thread.sleep(50)
        }
    }

    private fun load(path: String) {
        instrumentation.runOnMainSync { webView.loadUrl(base + path) }
        waitFor("document.title === '$path' && window.ready")
    }

    private fun ask(method: String, callback: String = "cb") =
        js("""externalApp.$method('{"callback":"$callback"}')""")

    @Test
    fun theDashboardSignsInAndLogsOut() {
        load("/dashboard")
        ask("getExternalAuth")
        waitFor("got.length === 1")
        assertEquals("\"secret\"", js("got[0][0] === true && got[0][1].access_token"))
        ask("revokeExternalAuth")
        waitFor("got.length === 2")
        assertEquals("true", js("got[1][0]"))
        instrumentation.waitForIdleSync()
        assertNull(settings.refreshToken)
        assertEquals(1, sessionsEnded.get())
    }

    @Test
    fun aSameOriginChildFrameIsIgnoredEvenOnTheRawChannel() {
        load("/parent")
        waitFor("frames[0].ready")
        assertEquals("\"undefined\"", js("typeof frames[0].externalApp"))
        assertEquals("the child must really have a channel to try", "\"object\"", js("typeof frames[0].raw"))
        for (method in listOf("getExternalAuth", "revokeExternalAuth")) {
            js("""frames[0].eval(`raw.postMessage(JSON.stringify({id: 1, method: '$method', payload: '{"callback":"cb"}'}))`)""")
        }
        // Asked later, so once this is answered the child's messages were handled too.
        ask("getExternalAuth")
        waitFor("got.length === 1")
        assertEquals("[]", js("frames[0].got.concat(frames[0].rawGot)"))
        assertEquals("only the top page's request", 1, tokenRequests.get())
        assertNotNull(settings.refreshToken)
        assertEquals(0, sessionsEnded.get())
    }

    @Test
    fun anAnswerIsDroppedWhenItsDocumentWasReplaced() {
        release = CountDownLatch(1)
        load("/first")
        ask("getExternalAuth")
        assertTrue(requested.await(PATIENCE, TimeUnit.SECONDS))
        load("/second")  // Same origin: the app still sees a trusted dashboard.
        release.countDown()
        // Answers are sent in order, so the first page's would have arrived before this one.
        js("window.own = []; window.ownCallback = (...args) => own.push(args);")
        ask("getExternalAuth", "ownCallback")
        waitFor("own.length === 1")
        assertEquals("[]", js("got"))
        assertEquals("only the answer to its own request", "1", js("rawGot.length"))
    }

    private companion object {
        /** Seconds to wait for a step. The first page on a slow emulator takes a while. */
        const val PATIENCE = 45L
    }
}

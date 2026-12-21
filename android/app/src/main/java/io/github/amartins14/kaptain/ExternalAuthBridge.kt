package io.github.amartins14.kaptain

import android.annotation.SuppressLint
import android.net.Uri
import android.os.Handler
import android.os.Looper
import android.util.Log
import android.webkit.WebView
import androidx.webkit.JavaScriptReplyProxy
import androidx.webkit.ScriptHandler
import androidx.webkit.WebMessageCompat
import androidx.webkit.WebViewCompat
import androidx.webkit.WebViewFeature
import java.util.concurrent.Executors

/**
 * Implements HA frontend's external-app bridge (`window.externalApp`), the same
 * contract the official Companion app uses. With `external_auth=1` in the URL, the
 * frontend asks this bridge for access tokens instead of showing its own login, so
 * the tablet never signs in twice.
 *
 * Only the top document of the dashboard, on the configured HA origin, is answered:
 * - The WebView tells the app which frame and origin each message comes from (a plain
 *   `addJavascriptInterface` object can't), so calls from child frames are dropped.
 * - Answers go through the reply proxy of the document that asked. The WebView drops
 *   them once that document is gone, so a page loaded meanwhile never receives a token.
 *
 * BridgeRequests decides what to answer; assets/external-app.js builds
 * `window.externalApp` on top of this channel.
 */
@SuppressLint("RequiresFeature")  // install() checks both features before anything else is used.
class ExternalAuthBridge(
    private val webView: WebView,
    tokens: TokenManager,
    /** The HA address while the dashboard is shown, else null. Called on the main thread. */
    trustedBase: () -> String?,
    onSessionEnded: () -> Unit,
) : WebViewCompat.WebMessageListener {
    private val main = Handler(Looper.getMainLooper())
    private val worker = Executors.newSingleThreadExecutor()
    private val requests = BridgeRequests(
        trustedBase = trustedBase,
        accessToken = tokens::accessToken,
        signOut = tokens::signOut,
        onSessionEnded = onSessionEnded,
        onMain = { main.post(it) },
        onWorker = { worker.execute(it) },
    )
    private var installedBase: String? = null
    private var script: ScriptHandler? = null

    /**
     * Offers the bridge to pages of [base] loaded from now on, and to no other origin.
     * Returns false when this WebView can't do that safely; there is no weaker fallback.
     */
    fun install(base: String): Boolean {
        if (installedBase == base) return true
        if (!WebViewFeature.isFeatureSupported(WebViewFeature.WEB_MESSAGE_LISTENER) ||
            !WebViewFeature.isFeatureSupported(WebViewFeature.DOCUMENT_START_SCRIPT)
        ) return false
        return try {
            script?.remove()
            script = null
            if (installedBase != null) WebViewCompat.removeWebMessageListener(webView, CHANNEL)
            installedBase = null
            val source = webView.context.assets.open(SCRIPT_ASSET).bufferedReader().use { it.readText() }
            script = WebViewCompat.addDocumentStartJavaScript(webView, source, setOf(base))
            WebViewCompat.addWebMessageListener(webView, CHANNEL, setOf(base), this)
            installedBase = base
            true
        } catch (e: Exception) {
            Log.w("KaptainAuth", "sign-in bridge unavailable", e)
            false
        }
    }

    /** Runs on the main thread. */
    override fun onPostMessage(
        view: WebView, message: WebMessageCompat, sourceOrigin: Uri, isMainFrame: Boolean, replyProxy: JavaScriptReplyProxy,
    ) {
        if (message.type != WebMessageCompat.TYPE_STRING) return
        requests.handle(isMainFrame, sourceOrigin.toString(), message.data) { replyProxy.postMessage(it) }
    }

    companion object {
        private const val CHANNEL = "kaptainAuthChannel"
        private const val SCRIPT_ASSET = "external-app.js"
    }
}

package io.github.amartins14.kaptain

import java.net.URI
import java.net.URLDecoder
import java.net.URLEncoder

/**
 * Pure URL helpers for talking to Home Assistant. No Android types, so they are
 * covered by plain JVM unit tests.
 *
 * Login uses HA's OAuth2 flow with the HA base URL as `client_id` and a redirect on
 * the same host. HA accepts a same-host redirect without fetching a client page, so
 * no external hosting is needed. The redirect is intercepted in the WebView before
 * it loads.
 */
object HaUrls {

    const val CALLBACK_PATH = "/kaptain/auth-callback"

    /**
     * Normalises user input to `scheme://host[:port]` with no path or trailing slash.
     * Input without a scheme gets `http://` when port 8123 is given (HA's default local
     * port) and `https://` otherwise. Returns null when the input is not usable.
     */
    fun normalizeBase(input: String): String? {
        var text = input.trim()
        if (text.isEmpty() || text.any { it.isWhitespace() }) return null
        if (!text.contains("://")) {
            val hostPort = text.substringBefore('/')
            text = (if (hostPort.endsWith(":8123")) "http://" else "https://") + text
        }
        val uri = try {
            URI(text)
        } catch (e: Exception) {
            return null
        }
        val scheme = uri.scheme?.lowercase() ?: return null
        if (scheme != "http" && scheme != "https") return null
        val host = uri.host ?: return null
        if (uri.userInfo != null) return null
        val port = if (uri.port == -1) "" else ":${uri.port}"
        val hostText = if (host.contains(':') && !host.startsWith("[")) "[$host]" else host
        return "$scheme://${hostText.lowercase()}$port"
    }

    fun clientId(base: String) = "$base/"

    fun redirectUri(base: String) = "$base$CALLBACK_PATH"

    fun authorizeUrl(base: String, state: String): String =
        "$base/auth/authorize?response_type=code" +
            "&client_id=${enc(clientId(base))}" +
            "&redirect_uri=${enc(redirectUri(base))}" +
            "&state=${enc(state)}"

    fun tokenUrl(base: String) = "$base/auth/token"

    fun websocketUrl(base: String): String {
        val ws = when {
            base.startsWith("https://") -> "wss://" + base.removePrefix("https://")
            else -> "ws://" + base.removePrefix("http://")
        }
        return "$ws/api/websocket"
    }

    /** Dashboard URL with `external_auth=1`, so the HA frontend asks the app for tokens. */
    fun dashboardUrl(base: String, path: String): String {
        var p = path.trim().ifEmpty { "/" }
        if (!p.startsWith("/")) p = "/$p"
        val sep = if (p.contains('?')) "&" else "?"
        return "$base$p${sep}external_auth=1"
    }

    /** True when [url] is on exactly the same origin as [base]. */
    fun sameOrigin(url: String?, base: String): Boolean {
        if (url == null) return false
        return try {
            val u = URI(url)
            val b = URI(base)
            u.scheme.equals(b.scheme, true) &&
                u.host.equals(b.host, true) &&
                effectivePort(u) == effectivePort(b)
        } catch (e: Exception) {
            false
        }
    }

    sealed class Callback {
        data class Code(val code: String) : Callback()
        data class Error(val reason: String) : Callback()
    }

    /**
     * Parses the OAuth redirect. Returns null when [url] is not our callback, so the
     * WebView should load it normally.
     */
    fun parseCallback(url: String, base: String, expectedState: String?): Callback? {
        val uri = try {
            URI(url)
        } catch (e: Exception) {
            return null
        }
        if (!sameOrigin(url, base) || uri.path != CALLBACK_PATH) return null
        val params = query(uri.rawQuery)
        if (expectedState == null || params["state"] != expectedState) {
            return Callback.Error("state_mismatch")
        }
        params["error"]?.let { return Callback.Error(it) }
        val code = params["code"]?.takeIf { it.isNotEmpty() } ?: return Callback.Error("missing_code")
        return Callback.Code(code)
    }

    private fun effectivePort(u: URI): Int = when {
        u.port != -1 -> u.port
        u.scheme.equals("https", true) -> 443
        else -> 80
    }

    private fun query(raw: String?): Map<String, String> {
        if (raw.isNullOrEmpty()) return emptyMap()
        return raw.split('&').filter { it.isNotEmpty() }.associate { part ->
            val k = part.substringBefore('=')
            val v = part.substringAfter('=', "")
            dec(k) to dec(v)
        }
    }

    private fun enc(s: String) = URLEncoder.encode(s, "UTF-8")
    private fun dec(s: String) = URLDecoder.decode(s, "UTF-8")
}

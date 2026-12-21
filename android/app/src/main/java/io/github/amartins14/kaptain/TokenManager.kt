package io.github.amartins14.kaptain

import okhttp3.FormBody
import okhttp3.OkHttpClient
import okhttp3.Request
import org.json.JSONObject
import java.io.IOException

/**
 * Owns the HA session: exchanges the login code, keeps the access token in memory
 * and refreshes it with the stored refresh token. Thread-safe; network calls must
 * not run on the main thread.
 */
class TokenManager(private val settings: Settings, private val http: OkHttpClient) {

    /** The refresh token was rejected; the user must sign in again. */
    class SessionExpired : Exception("session_expired")

    private var accessToken: String? = null
    private var expiresAtMillis = 0L

    val hasSession: Boolean get() = settings.baseUrl != null && settings.refreshToken != null

    @Synchronized
    fun exchangeCode(base: String, code: String) {
        val json = post(
            base,
            FormBody.Builder()
                .add("grant_type", "authorization_code")
                .add("code", code)
                .add("client_id", HaUrls.clientId(base))
                .build()
        )
        val refresh = json.optString("refresh_token").ifEmpty { throw IOException("no_refresh_token") }
        settings.baseUrl = base
        settings.refreshToken = refresh
        remember(json)
    }

    /** Returns a valid access token, refreshing it if it expires within a minute. */
    @Synchronized
    fun accessToken(force: Boolean = false): Pair<String, Long> {
        val now = System.currentTimeMillis()
        val current = accessToken
        if (!force && current != null && expiresAtMillis - now > 60_000) {
            return current to (expiresAtMillis - now) / 1000
        }
        val base = settings.baseUrl ?: throw SessionExpired()
        val refresh = settings.refreshToken ?: throw SessionExpired()
        val json = post(
            base,
            FormBody.Builder()
                .add("grant_type", "refresh_token")
                .add("refresh_token", refresh)
                .add("client_id", HaUrls.clientId(base))
                .build()
        )
        remember(json)
        return accessToken!! to (expiresAtMillis - System.currentTimeMillis()) / 1000
    }

    @Synchronized
    fun signOut() {
        accessToken = null
        expiresAtMillis = 0
        settings.refreshToken = null
    }

    private fun remember(json: JSONObject) {
        accessToken = json.optString("access_token").ifEmpty { throw IOException("no_access_token") }
        expiresAtMillis = System.currentTimeMillis() + json.optLong("expires_in", 1800) * 1000
    }

    private fun post(base: String, body: FormBody): JSONObject {
        val request = Request.Builder().url(HaUrls.tokenUrl(base)).post(body).build()
        http.newCall(request).execute().use { response ->
            val text = response.body?.string().orEmpty()
            if (response.code == 400 || response.code == 403) {
                // invalid_grant: refresh token revoked or expired.
                throw SessionExpired()
            }
            if (!response.isSuccessful) throw IOException("token_http_${response.code}")
            return JSONObject(text)
        }
    }
}

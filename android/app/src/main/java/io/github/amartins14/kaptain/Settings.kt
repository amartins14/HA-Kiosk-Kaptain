package io.github.amartins14.kaptain

import android.content.Context
import java.util.UUID

/** Non-secret app settings. Secrets go through [SecureStore]. */
class Settings(context: Context) {

    private val prefs = context.getSharedPreferences("kaptain", Context.MODE_PRIVATE)
    val secure = SecureStore(context.getSharedPreferences("kaptain_secure", Context.MODE_PRIVATE))

    var baseUrl: String?
        get() = prefs.getString(KEY_BASE_URL, null)
        set(value) = prefs.edit().putString(KEY_BASE_URL, value).apply()

    /** HA's address from a setup QR code, offered on the sign-in screen. */
    var suggestedUrl: String?
        get() = prefs.getString(KEY_SUGGESTED_URL, null)
        set(value) = prefs.edit().putString(KEY_SUGGESTED_URL, value).apply()

    /** Dashboard path shown until HA's desired state says otherwise (M2). */
    var dashboardPath: String
        get() = prefs.getString(KEY_DASHBOARD, "/") ?: "/"
        set(value) = prefs.edit().putString(KEY_DASHBOARD, value).apply()

    /** Stable random ID for this installation; identifies the tablet to HA. */
    val installationId: String
        get() = prefs.getString(KEY_INSTALLATION_ID, null) ?: UUID.randomUUID().toString().also {
            prefs.edit().putString(KEY_INSTALLATION_ID, it).apply()
        }

    var refreshToken: String?
        get() = secure.get(KEY_REFRESH_TOKEN)
        set(value) = secure.put(KEY_REFRESH_TOKEN, value)

    /** Last settings document from HA, so the tablet behaves the same after a reboot offline. */
    var lastConfig: String?
        get() = prefs.getString(KEY_CONFIG, null)
        set(value) = prefs.edit().putString(KEY_CONFIG, value).apply()

    var lastRevision: Int
        get() = prefs.getInt(KEY_REVISION, -1)
        set(value) = prefs.edit().putInt(KEY_REVISION, value).apply()

    /**
     * Wall-clock time (ms) until which the kiosk lock is lifted ("Exit kiosk for 5
     * minutes"). Kept here, not in the activity, so a new or second copy of the activity
     * and an app restart honour it instead of locking again.
     */
    var kioskExitUntil: Long
        get() = prefs.getLong(KEY_KIOSK_EXIT_UNTIL, 0L)
        set(value) = prefs.edit().putLong(KEY_KIOSK_EXIT_UNTIL, value).apply()

    private companion object {
        const val KEY_KIOSK_EXIT_UNTIL = "kiosk_exit_until"
        const val KEY_CONFIG = "last_config"
        const val KEY_REVISION = "last_revision"
        const val KEY_BASE_URL = "base_url"
        const val KEY_SUGGESTED_URL = "suggested_url"
        const val KEY_DASHBOARD = "dashboard_path"
        const val KEY_INSTALLATION_ID = "installation_id"
        const val KEY_REFRESH_TOKEN = "refresh_token"
    }
}

package io.github.amartins14.kaptain

import android.app.Activity
import android.app.PendingIntent
import android.app.admin.DeviceAdminReceiver
import android.app.admin.DevicePolicyManager
import android.content.BroadcastReceiver
import android.content.Context
import android.content.Intent
import android.content.pm.PackageInstaller
import android.os.Build
import android.os.Bundle
import android.os.PersistableBundle
import android.util.Log
import okhttp3.OkHttpClient
import okhttp3.Request
import org.json.JSONObject
import java.io.File
import java.security.MessageDigest

/**
 * Installs apps that Home Assistant sends (action `install_app`), over Wi-Fi: the APK is
 * downloaded from HA's short-lived link, checked against its SHA-256 and handed to
 * Android's PackageInstaller. As Device Owner Android installs it without asking, which
 * also lets Kaptain update itself (Android restarts the app). Otherwise Android asks the
 * person at the tablet to confirm.
 *
 * The last install's state is kept, so it is still reported after an update restarts the app.
 */
class AppInstaller(private val context: Context, private val http: OkHttpClient, private val changed: () -> Unit) {

    private val prefs = context.getSharedPreferences("kaptain", Context.MODE_PRIVATE)
    @Volatile private var busy = false

    private var last: JSONObject?
        get() = prefs.getString(KEY_STATE, null)?.let { runCatching { JSONObject(it) }.getOrNull() }
        set(value) = prefs.edit().putString(KEY_STATE, value?.toString()).apply()

    init {
        // Kaptain updated itself: the app restarted before the result could be reported.
        val state = last
        if (state != null && state.optString("state") in setOf("installing", "waiting") &&
            state.optString("package") == context.packageName &&
            state.optLong("version_code", Long.MAX_VALUE) <= BuildConfig.VERSION_CODE) {
            set("installed", context.packageName, BuildConfig.VERSION_CODE.toLong(), null)
        }
    }

    /** Start an install; [done] answers the action once the download has started. */
    fun install(base: String?, params: JSONObject, done: (String, String?) -> Unit) {
        val path = params.optString("path")
        val sha256 = params.optString("sha256").lowercase()
        val size = params.optLong("size", -1)
        val versionCode = if (params.isNull("version_code")) null else params.optLong("version_code")
        if (base == null) return done("failed", "not_signed_in")
        if (!path.startsWith(DOWNLOAD_PREFIX)) return done("failed", "bad_path")
        val pkg = params.optString("package").takeIf { PACKAGE.matches(it) }
        if (pkg == null || !SHA256.matches(sha256) || size !in 1..MAX_BYTES) return done("failed", "bad_params")
        if (busy) return done("failed", "busy")
        busy = true
        set("downloading", pkg, versionCode, null)
        done("ok", null)
        Thread {
            val file = File(context.cacheDir, "install.apk")
            try {
                download(base.trimEnd('/') + path, file, sha256, size)
                set("installing", pkg, versionCode, null)
                commit(file, pkg)
            } catch (e: Exception) {
                Log.w(TAG, "install: ${e.javaClass.simpleName}: ${e.message}")
                set("failed", pkg, versionCode, e.message ?: e.javaClass.simpleName)
            } finally {
                file.delete()
                busy = false
            }
        }.apply { isDaemon = true }.start()
    }

    private fun download(url: String, into: File, sha256: String, size: Long) {
        http.newCall(Request.Builder().url(url).build()).execute().use { response ->
            if (!response.isSuccessful) throw IllegalStateException("download failed (HTTP ${response.code})")
            val body = response.body ?: throw IllegalStateException("download failed (empty)")
            val digest = MessageDigest.getInstance("SHA-256")
            var total = 0L
            body.byteStream().use { input ->
                into.outputStream().use { output ->
                    val buffer = ByteArray(1 shl 16)
                    while (true) {
                        val n = input.read(buffer)
                        if (n < 0) break
                        total += n
                        if (total > size) throw IllegalStateException("download larger than expected")
                        digest.update(buffer, 0, n)
                        output.write(buffer, 0, n)
                    }
                }
            }
            val hex = digest.digest().joinToString("") { "%02x".format(it) }
            if (total != size || hex != sha256) throw IllegalStateException("download did not match its checksum")
        }
    }

    private fun commit(file: File, pkg: String) {
        val installer = context.packageManager.packageInstaller
        val params = PackageInstaller.SessionParams(PackageInstaller.SessionParams.MODE_FULL_INSTALL).apply { setAppPackageName(pkg) }
        val id = installer.createSession(params)
        installer.openSession(id).use { session ->
            session.openWrite("app.apk", 0, file.length()).use { out ->
                file.inputStream().use { it.copyTo(out) }
                session.fsync(out)
            }
            val intent = Intent(context, InstallResultReceiver::class.java).setPackage(context.packageName)
            val flags = PendingIntent.FLAG_UPDATE_CURRENT or (if (Build.VERSION.SDK_INT >= 31) PendingIntent.FLAG_MUTABLE else 0)
            session.commit(PendingIntent.getBroadcast(context, id, intent, flags).intentSender)
        }
    }

    /** PackageInstaller's answer, from [InstallResultReceiver]. */
    fun onResult(context: Context, intent: Intent) {
        val state = last
        val pkg = intent.getStringExtra(PackageInstaller.EXTRA_PACKAGE_NAME) ?: state?.optString("package")
        val version = state?.takeIf { !it.isNull("version_code") }?.optLong("version_code")
        when (val status = intent.getIntExtra(PackageInstaller.EXTRA_STATUS, PackageInstaller.STATUS_FAILURE)) {
            PackageInstaller.STATUS_PENDING_USER_ACTION -> {
                // Not Device Owner: Android asks the person at the tablet.
                set("waiting", pkg, version, null)
                @Suppress("DEPRECATION")
                val confirm = intent.getParcelableExtra<Intent>(Intent.EXTRA_INTENT)
                confirm?.let { runCatching { context.startActivity(it.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)) } }
            }
            PackageInstaller.STATUS_SUCCESS -> set("installed", pkg, version, null)
            else -> set("failed", pkg, version,
                intent.getStringExtra(PackageInstaller.EXTRA_STATUS_MESSAGE)?.take(200) ?: "status $status")
        }
    }

    private fun set(state: String, pkg: String?, versionCode: Long?, error: String?) {
        last = JSONObject().put("state", state).put("package", pkg ?: JSONObject.NULL)
            .put("version_code", versionCode ?: JSONObject.NULL).put("error", error ?: JSONObject.NULL)
        changed()
    }

    fun state(into: JSONObject) {
        last?.let { into.put("install", it) }
    }

    companion object {
        private const val TAG = "KaptainInstall"
        private const val KEY_STATE = "install_state"
        const val DOWNLOAD_PREFIX = "/api/kaptain/apps/file/"
        const val MAX_BYTES = 300L * 1024 * 1024
        private val SHA256 = Regex("^[0-9a-f]{64}$")
        private val PACKAGE = Regex("^[A-Za-z][A-Za-z0-9_]*(\\.[A-Za-z][A-Za-z0-9_]*)+$")
    }
}

/** Receives PackageInstaller's result for an install started by [AppInstaller]. */
class InstallResultReceiver : BroadcastReceiver() {
    override fun onReceive(context: Context, intent: Intent) {
        context.core.installer.onResult(context, intent)
    }
}

/**
 * Device admin receiver; only does anything when Kaptain is Device Owner. After Android's
 * setup made it Device Owner from a QR code, it remembers the Home Assistant address the
 * code carried (for the sign-in screen) and opens the app.
 */
class KaptainAdminReceiver : DeviceAdminReceiver() {
    override fun onProfileProvisioningComplete(context: Context, intent: Intent) {
        @Suppress("DEPRECATION")
        val extras = intent.getParcelableExtra<PersistableBundle>(DevicePolicyManager.EXTRA_PROVISIONING_ADMIN_EXTRAS_BUNDLE)
        extras?.getString("ha_url")?.takeIf { it.startsWith("http://") || it.startsWith("https://") }?.let {
            context.core.settings.suggestedUrl = it
        }
        runCatching {
            context.startActivity(Intent(context, MainActivity::class.java).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK))
        }
    }
}

/**
 * Android 10 and later ask the app which kind of setup it wants during QR setup: a fully
 * managed device (Device Owner). Android 8 and 9 never open this.
 */
class ProvisioningModeActivity : Activity() {
    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        setResult(RESULT_OK, Intent().putExtra("android.app.extra.PROVISIONING_MODE", 1 /* FULLY_MANAGED_DEVICE */))
        finish()
    }
}

/** Android 12 and later open this at the end of QR setup; Kaptain needs nothing more there. */
class PolicyComplianceActivity : Activity() {
    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        setResult(RESULT_OK)
        finish()
    }
}

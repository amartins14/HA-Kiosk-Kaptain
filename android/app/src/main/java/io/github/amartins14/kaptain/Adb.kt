package io.github.amartins14.kaptain

import android.annotation.SuppressLint
import android.app.admin.DevicePolicyManager
import android.content.ComponentName
import android.content.Context
import android.database.ContentObserver
import android.os.Handler
import android.os.Looper
import android.os.UserManager
import android.provider.Settings as AndroidSettings
import android.util.Log
import org.json.JSONObject
import java.net.InetSocketAddress
import java.net.Socket

/**
 * Keeps Android's debugging (ADB) on or off as HA asks (settings kiosk.adb), so a kiosk
 * tablet stays reachable for app installs. Needs Kaptain as Device Owner; without it,
 * nothing is changed and the tablet only reports what it sees.
 *
 * - true: USB debugging on (and kept on: switching it off in Android's settings turns it
 *   straight back on), the "no debugging" restriction lifted, and Wi-Fi kept awake while
 *   the screen is off so the tablet stays reachable over the network.
 * - false: debugging off (and kept off).
 * - null: left as it is.
 *
 * ADB over Wi-Fi itself listens only after `adb tcpip <port>` from a computer: Android 8
 * lets no app open that port, and forgets it on every restart. Turning debugging back on
 * restarts ADB on the port it had, so a tablet that has not restarted is reachable again.
 * The report says whether that port is listening, so HA can show it.
 */
class AdbController(private val context: Context, private val changed: () -> Unit) {

    private val main = Handler(Looper.getMainLooper())
    private val dpm = context.getSystemService(DevicePolicyManager::class.java)
    private val admin = ComponentName(context, KaptainAdminReceiver::class.java)
    private var wanted: Boolean? = null
    private var error: String? = null

    @Volatile private var port: Int? = null
    @Volatile private var listening = false
    @Volatile private var probing = false

    private val observer = object : ContentObserver(main) {
        override fun onChange(selfChange: Boolean) {
            // Someone switched debugging in Android's settings: put it back as HA wants it.
            if (wanted != null && enabled() != wanted) enforce()
            probe()
            changed()
        }
    }

    init {
        runCatching {
            context.contentResolver.registerContentObserver(
                AndroidSettings.Global.getUriFor(AndroidSettings.Global.ADB_ENABLED), false, observer)
        }
    }

    private val deviceOwner: Boolean get() = runCatching { dpm.isDeviceOwnerApp(context.packageName) }.getOrDefault(false)

    /** Apply HA's choice (kiosk.adb). */
    fun update(config: TabletConfig) {
        wanted = config.adb
        enforce()
        probe()
    }

    private fun enforce() {
        val want = wanted ?: return
        if (!deviceOwner) {
            error = "not_device_owner"
            return
        }
        error = try {
            if (want) {
                dpm.clearUserRestriction(admin, UserManager.DISALLOW_DEBUGGING_FEATURES)
                // Wi-Fi stays connected with the screen off (Android 8 and older honour it).
                runCatching {
                    @Suppress("DEPRECATION")
                    dpm.setGlobalSetting(admin, AndroidSettings.Global.WIFI_SLEEP_POLICY,
                        AndroidSettings.Global.WIFI_SLEEP_POLICY_NEVER.toString())
                }
            }
            if (enabled() != want) dpm.setGlobalSetting(admin, AndroidSettings.Global.ADB_ENABLED, if (want) "1" else "0")
            null
        } catch (e: Exception) {
            Log.w("KaptainAdb", "adb: ${e.javaClass.simpleName}")
            e.javaClass.simpleName
        }
    }

    private fun enabled(): Boolean =
        AndroidSettings.Global.getInt(context.contentResolver, AndroidSettings.Global.ADB_ENABLED, 0) == 1

    /** Check, off the main thread, whether ADB answers on its network port. */
    fun probe() {
        if (probing) return
        probing = true
        Thread {
            val p = tcpPort(systemProperty("service.adb.tcp.port"), systemProperty("persist.adb.tcp.port"))
            val open = p != null && enabled() && try {
                Socket().use { it.connect(InetSocketAddress("127.0.0.1", p), 500) }
                true
            } catch (e: Exception) {
                false
            }
            val different = p != port || open != listening
            port = p
            listening = open
            probing = false
            if (different) main.post { changed() }
        }.apply { isDaemon = true }.start()
    }

    fun state(into: JSONObject) {
        probe()
        into.put("adb", JSONObject()
            .put("managed", wanted ?: JSONObject.NULL)
            .put("can_manage", deviceOwner)
            .put("enabled", enabled())
            .put("wifi_port", port ?: JSONObject.NULL)
            .put("wifi_listening", listening)
            .put("error", error ?: JSONObject.NULL))
    }

    @SuppressLint("PrivateApi", "DiscouragedPrivateApi")
    private fun systemProperty(name: String): String? = try {
        Class.forName("android.os.SystemProperties").getMethod("get", String::class.java).invoke(null, name) as? String
    } catch (e: Exception) {
        null
    }

    companion object {
        /**
         * The port ADB listens on over the network, as adbd picks it: service.adb.tcp.port
         * (set by `adb tcpip`, "0" after `adb usb`), else persist.adb.tcp.port. Null: none
         * (USB only).
         */
        fun tcpPort(service: String?, persist: String?): Int? {
            val value = service?.trim()?.takeIf { it.isNotEmpty() } ?: persist?.trim()
            return value?.toIntOrNull()?.takeIf { it in 1..65535 }
        }
    }
}

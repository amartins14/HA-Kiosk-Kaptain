package io.github.amartins14.kaptain

import android.app.Activity
import android.app.ActivityManager
import android.app.admin.DevicePolicyManager
import android.content.ComponentName
import android.content.Intent
import android.content.pm.PackageManager
import android.os.Build
import android.os.Handler
import android.os.Looper
import android.provider.Settings as AndroidSettings
import android.util.Log
import android.webkit.WebView
import org.json.JSONObject
import java.security.MessageDigest

/**
 * Feature 3: kiosk modes.
 * - off: a normal app.
 * - launcher: Kaptain is the Home app (the person at the tablet chooses it once), so
 *   Home always returns here.
 * - locked: Lock Task. As Device Owner: full lock (Home, Recents and notifications
 *   blocked; allow_packages may still appear, e.g. an assistant). Without Device Owner:
 *   Android screen pinning, which a person can undo with a key combination.
 */
class KioskController(
    private val activity: Activity,
    private val settings: Settings,
    private val onChange: () -> Unit,
) {

    private val handler = Handler(Looper.getMainLooper())
    private val dpm = activity.getSystemService(DevicePolicyManager::class.java)
    private val admin = ComponentName(activity, KaptainAdminReceiver::class.java)
    private var config = TabletConfig()
    // The temporary exit lives in [Settings], shared by every copy of the activity and
    // kept across an app restart; this copy only schedules its own relock.
    private val relock = Runnable { if (!temporarilyUnlocked) settings.kioskExitUntil = 0; apply() }

    val deviceOwner: Boolean get() = dpm.isDeviceOwnerApp(activity.packageName)

    /** As device owner, grant this app a runtime permission without asking. False if not possible. */
    fun grantSelf(permission: String): Boolean = deviceOwner && try {
        dpm.setPermissionGrantState(admin, activity.packageName, permission, DevicePolicyManager.PERMISSION_GRANT_STATE_GRANTED)
    } catch (e: Exception) {
        false
    }

    fun update(config: TabletConfig, previous: TabletConfig?) {
        this.config = config
        apply()
        if (config.kioskMode == "launcher" && previous?.kioskMode != "launcher" && !isHomeApp()) {
            // Ask the person at the tablet to pick Kaptain as the Home app.
            runCatching { activity.startActivity(Intent(AndroidSettings.ACTION_HOME_SETTINGS)) }
        }
    }

    /** Re-apply on resume: Lock Task only starts from a foreground activity. */
    fun onResume() = apply()

    /** From the PIN-protected settings: leave the lock for five minutes. */
    fun exitTemporarily() {
        settings.kioskExitUntil = System.currentTimeMillis() + EXIT_MS
        apply()
    }

    val temporarilyUnlocked: Boolean
        get() = exitActive(settings.kioskExitUntil, System.currentTimeMillis())

    /** The activity is going away: its relock timer goes with it. */
    fun destroy() = handler.removeCallbacks(relock)

    private fun scheduleRelock() {
        handler.removeCallbacks(relock)
        val left = settings.kioskExitUntil - System.currentTimeMillis()
        if (temporarilyUnlocked) handler.postDelayed(relock, left + 250)
    }

    private fun apply() {
        scheduleRelock()
        val wantLock = config.kioskMode == "locked" && !temporarilyUnlocked
        // Android's own lock screen (swipe, no PIN) stays behind Kaptain while locked. Kaptain
        // draws over it, but other allowed apps don't, and Android hides the keyboard there
        // while a lock screen is up. The device owner switches it off while locked and back
        // on when unlocked; a PIN or password lock screen is left alone (Android refuses).
        if (deviceOwner) {
            try {
                dpm.setKeyguardDisabled(admin, wantLock)
            } catch (e: Exception) {
                Log.w("KaptainKiosk", "keyguard: ${e.javaClass.simpleName}")
            }
        }
        try {
            if (wantLock) {
                if (deviceOwner) {
                    val packages = (listOf(activity.packageName) + config.allowPackages).distinct().toTypedArray()
                    dpm.setLockTaskPackages(admin, packages)
                    if (Build.VERSION.SDK_INT >= 28) {
                        dpm.setLockTaskFeatures(admin, DevicePolicyManager.LOCK_TASK_FEATURE_NONE)
                    }
                }
                if (lockState() == ActivityManager.LOCK_TASK_MODE_NONE) activity.startLockTask()
            } else if (lockState() != ActivityManager.LOCK_TASK_MODE_NONE) {
                activity.stopLockTask()
            }
        } catch (e: Exception) {
            Log.w("KaptainKiosk", "lock task: ${e.javaClass.simpleName}")
        }
        onChange()
    }

    private fun lockState(): Int = activity.getSystemService(ActivityManager::class.java).lockTaskModeState

    fun isHomeApp(): Boolean {
        val home = Intent(Intent.ACTION_MAIN).addCategory(Intent.CATEGORY_HOME)
        val info = activity.packageManager.resolveActivity(home, PackageManager.MATCH_DEFAULT_ONLY)
        return info?.activityInfo?.packageName == activity.packageName
    }

    fun state(into: JSONObject) {
        val lock = lockState()
        val state = when {
            temporarilyUnlocked -> "temporarily_unlocked"
            lock == ActivityManager.LOCK_TASK_MODE_LOCKED -> "locked"
            lock == ActivityManager.LOCK_TASK_MODE_PINNED -> "pinned"
            config.kioskMode == "launcher" && isHomeApp() -> "launcher"
            config.kioskMode == "launcher" -> "launcher_not_default"
            // Without Device Owner, Android asks the person at the tablet to confirm pinning.
            config.kioskMode == "locked" && !deviceOwner -> "pin_requested"
            config.kioskMode == "locked" -> "lock_failed"
            else -> "off"
        }
        into.put("kiosk", JSONObject()
            .put("state", state)
            .put("device_owner", deviceOwner)
            .put("home_app", isHomeApp()))
    }

    companion object {
        /** How long "Exit kiosk" lifts the lock. */
        const val EXIT_MS = 5 * 60_000L

        /**
         * Whether a temporary exit ending at [until] still lasts at [now]. A deadline more
         * than [EXIT_MS] ahead means the clock moved back, so it no longer counts.
         */
        fun exitActive(until: Long, now: Long): Boolean = until > now && until - now <= EXIT_MS

        /** Checks a typed PIN against HA's salted SHA-256 (see settings.pin_hash). */
        fun pinMatches(pin: String, salt: String?, hash: String?): Boolean {
            if (salt == null || hash == null) return false
            val digest = MessageDigest.getInstance("SHA-256").digest((salt + pin).toByteArray())
            val hex = digest.joinToString("") { "%02x".format(it) }
            return MessageDigest.isEqual(hex.toByteArray(), hash.toByteArray())
        }
    }
}

/**
 * Remembers the last value it was given, starting at false, and reports only a change.
 * No Android types: covered by plain JVM tests.
 */
class FlagChange {
    private var last = false

    fun update(value: Boolean, changed: () -> Unit) {
        if (value == last) return
        last = value
        changed()
    }
}

/**
 * Hides HA's sidebar (with the menu buttons that open it) and/or the dashboard toolbar
 * inside Kaptain's own WebView only (never for other HA users). This is the one part that
 * depends on HA's internal page structure: it is kept here, re-applied every second (HA
 * re-renders panels), and fails open. If the parts are not found, navigation stays
 * visible and the tablet reports it.
 */
class NavigationHider(private val webView: WebView) {
    @Volatile var hidden: Boolean = false
        private set

    private val seen = FlagChange()

    fun apply(sidebar: Boolean, toolbar: Boolean) {
        webView.evaluateJavascript(script(sidebar, toolbar), null)
        if (!sidebar && !toolbar) hidden = false
    }

    /** Reads whether the last pass found and hid the parts; calls [changed] only when that flipped. */
    fun refresh(changed: () -> Unit) {
        webView.evaluateJavascript("!!window.__kaptainNavOk") { value ->
            hidden = value == "true"
            seen.update(hidden, changed)
        }
    }

    private fun script(sidebar: Boolean, toolbar: Boolean) = """
        (function(side, bar){
          var ID='kaptain-nav';
          var on = side || bar;
          // css null: this part stays visible (its style is removed).
          function put(root, css){
            if(!root) return false;
            var s = root.querySelector('#'+ID);
            if(css===null){ if(s) s.remove(); return true; }
            if(!s){ s=document.createElement('style'); s.id=ID; root.appendChild(s); }
            if(s.textContent!==css) s.textContent=css;
            return true;
          }
          function pass(){
            var main = document.querySelector('home-assistant');
            main = main && main.shadowRoot && main.shadowRoot.querySelector('home-assistant-main');
            var mr = main && main.shadowRoot;
            if(!mr) return false;
            var sideOk = put(mr, side ? 'ha-sidebar{display:none!important} ha-drawer{--mdc-drawer-width:0px!important}' : null);
            var drawer = mr.querySelector('ha-drawer');
            // HA 2026.x: .sidebar-shell + .app-content (padded by the sidebar width);
            // older releases: mdc-drawer classes.
            put(drawer && drawer.shadowRoot, side ?
              '.sidebar-shell,.mdc-drawer{display:none!important}' +
              ' .app-content,.mdc-drawer-app-content{padding-left:0!important;padding-right:0!important;padding-inline-start:0!important;margin-left:0!important;margin-right:0!important}' : null);
            var resolver = mr.querySelector('partial-panel-resolver');
            var panel = resolver && resolver.lastElementChild;
            var hui = panel && panel.shadowRoot && panel.shadowRoot.querySelector('hui-root');
            // With only the sidebar hidden, the toolbar's menu button (shown on narrow
            // screens) would open an empty drawer, so it goes too.
            var css = bar ? '.header{display:none!important} #view{padding-top:0!important;min-height:100vh!important}'
              : side ? 'ha-menu-button{display:none!important}' : null;
            var barOk = put(hui && hui.shadowRoot, css);
            return sideOk && barOk;
          }
          clearInterval(window.__kaptainNav);
          window.__kaptainNavOk = false;
          if(on){
            window.__kaptainNav = setInterval(function(){ try { window.__kaptainNavOk = pass(); } catch(e){ window.__kaptainNavOk=false; } }, 1000);
          }
          try { pass(); } catch(e){}
        })($sidebar, $toolbar);
    """.trimIndent()
}

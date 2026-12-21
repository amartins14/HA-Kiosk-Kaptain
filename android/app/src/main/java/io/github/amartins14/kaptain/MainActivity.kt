package io.github.amartins14.kaptain

import android.Manifest
import android.annotation.SuppressLint
import android.app.Activity
import android.content.Intent
import android.content.pm.PackageManager
import android.graphics.Bitmap
import android.graphics.Color
import android.graphics.Typeface
import android.net.Uri
import android.os.Bundle
import android.os.Handler
import android.os.Looper
import android.os.SystemClock
import android.provider.Settings as AndroidSettings
import android.text.InputType
import android.util.Base64
import android.view.Gravity
import android.view.MotionEvent
import android.view.PixelCopy
import android.view.View
import android.view.ViewGroup
import android.view.WindowManager
import android.view.inputmethod.EditorInfo
import android.webkit.WebResourceError
import android.webkit.WebResourceRequest
import android.webkit.WebView
import android.webkit.WebViewClient
import android.widget.Button
import android.widget.EditText
import android.widget.FrameLayout
import android.widget.LinearLayout
import android.widget.TextView
import org.json.JSONObject
import java.io.ByteArrayOutputStream
import java.lang.ref.WeakReference
import java.security.SecureRandom
import java.util.concurrent.Executors

/**
 * The single full-screen activity: setup and sign-in, then the dashboard WebView with
 * the screen schedule, kiosk lock and actions from HA.
 *
 * Local settings: tap the top-left corner five times within three seconds. When HA has
 * set a PIN for this tablet, the PIN is asked first.
 */
class MainActivity : Activity(), Core.Ui {

    private val core by lazy { applicationContext.core }
    private val settings get() = core.settings
    private val tokens get() = core.tokens
    private val main = Handler(Looper.getMainLooper())
    private val worker = Executors.newSingleThreadExecutor()

    private lateinit var root: FrameLayout
    private lateinit var webView: WebView
    private lateinit var authBridge: ExternalAuthBridge
    private lateinit var statusChip: TextView
    private lateinit var micButton: TextView
    private lateinit var voiceCard: LinearLayout
    private lateinit var voiceStatus: TextView
    private lateinit var voiceText: TextView
    private lateinit var screen: ScreenController
    private lateinit var kiosk: KioskController
    private lateinit var navHider: NavigationHider
    private lateinit var saver: Screensaver
    private lateinit var remoteChip: TextView
    private lateinit var remote: RemoteControl

    private var loginState: String? = null
    private var pendingBase: String? = null
    private var mode = Mode.SETUP
    private val cornerTaps = ArrayDeque<Long>()
    private var lastTouchAt = SystemClock.elapsedRealtime()
    private var currentPage: String? = null
    private var config = TabletConfig()
    private var reloadDelayMs = 2_000L
    private var pinFailures = 0
    private var pinLockedUntil = 0L

    // Covers the dashboard while HA starts, restarts or cannot be reached, so the screen
    // never shows a half-loaded dashboard (cards whose integrations had not loaded yet).
    private lateinit var startingCover: LinearLayout
    private lateinit var startingTitle: TextView
    private var haStarting = false     // HA said it is starting or stopping.
    private var pageFailed = false     // The last dashboard load could not reach HA.
    private var pageLoading = false    // A dashboard load has not finished yet.
    private var haLost = false         // The control connection has been down for a while.
    private var lostScheduled = false
    private var haBoot: String? = null // Changes when HA restarts.

    private enum class Mode { SETUP, LOGIN, DASHBOARD }

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        // Android can start a second copy of this screen (for example Home opens one in its
        // own task next to one started from the app icon). Keep only the newest, so two
        // dashboards, kiosk controllers and microphones never run side by side.
        current?.get()?.takeIf { it !== this && !it.isFinishing }?.finish()
        current = WeakReference(this)
        window.addFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON)
        if (BuildConfig.DEBUG) WebView.setWebContentsDebuggingEnabled(true)

        root = FrameLayout(this).apply { setBackgroundColor(Color.BLACK) }
        webView = createWebView()
        authBridge = ExternalAuthBridge(
            webView = webView,
            tokens = tokens,
            trustedBase = { if (mode == Mode.DASHBOARD) settings.baseUrl else null },
            onSessionEnded = { onSessionEnded() },
        )
        statusChip = TextView(this).apply {
            setTextColor(Color.WHITE)
            textSize = 14f
            setPadding(dp(12), dp(6), dp(12), dp(6))
            setBackgroundColor(0xCC333333.toInt())
            visibility = View.GONE
        }
        root.addView(webView, FrameLayout.LayoutParams(MATCH, MATCH))
        buildStartingCover()
        // Above the microphone button, which shares the bottom-right corner.
        root.addView(statusChip, FrameLayout.LayoutParams(WRAP, WRAP, Gravity.BOTTOM or Gravity.END).apply {
            setMargins(dp(12), dp(12), dp(12), dp(96))
        })
        buildVoiceViews()
        // Tells people at the tablet that an administrator is using it from Home Assistant.
        // Not clickable, so touches pass through to the dashboard below.
        remoteChip = TextView(this).apply {
            text = getString(R.string.remote_control_on)
            setTextColor(Color.WHITE)
            textSize = 13f
            setPadding(dp(12), dp(4), dp(12), dp(4))
            background = android.graphics.drawable.GradientDrawable().apply {
                cornerRadius = dp(14).toFloat()
                setColor(0xCC1565C0.toInt())
            }
            visibility = View.GONE
        }
        root.addView(remoteChip, FrameLayout.LayoutParams(WRAP, WRAP, Gravity.TOP or Gravity.CENTER_HORIZONTAL).apply {
            setMargins(dp(12), dp(8), dp(12), dp(12))
        })
        setContentView(root)
        saver = Screensaver(webView)
        screen = ScreenController(this, root, onSaver = { show ->
            if (show) saver.show(config.screensaver.weatherEntity) else saver.hide()
        }) { core.reportSoon() }
        kiosk = KioskController(this, settings) { core.reportSoon() }
        navHider = NavigationHider(webView)
        remote = RemoteControl(this, main, worker,
            indicator = { on ->
                remoteChip.visibility = if (on) View.VISIBLE else View.GONE
                if (on) remoteChip.bringToFront()
            },
            send = { b64, done -> core.sendScreenFrame(b64, done) },
            onTouch = {
                lastTouchAt = SystemClock.elapsedRealtime()
                if (mode == Mode.DASHBOARD) screen.wake(null)
            })

        if (tokens.hasSession) showDashboard() else showSetup(null)
        main.postDelayed(idleCheck, 5_000)
    }

    override fun onResume() {
        super.onResume()
        if (mode == Mode.DASHBOARD) kiosk.onResume()
    }

    override fun onWindowFocusChanged(hasFocus: Boolean) {
        super.onWindowFocusChanged(hasFocus)
        if (hasFocus) hideSystemBars()
    }

    override fun onDestroy() {
        if (core.ui === this) core.ui = null
        if (current?.get() === this) current = null
        main.removeCallbacksAndMessages(null)
        kiosk.destroy()
        remote.destroy()
        screen.destroy()
        webView.destroy()
        super.onDestroy()
    }

    @Deprecated("Back is handled inside the dashboard; it never leaves the app.")
    override fun onBackPressed() {
        when {
            root.findViewWithTag<View>(PANEL_TAG) != null && mode == Mode.DASHBOARD -> closePanel()
            mode == Mode.DASHBOARD -> if (webView.canGoBack()) webView.goBack()
            mode == Mode.LOGIN -> showSetup(null)
        }
    }

    override fun dispatchTouchEvent(ev: MotionEvent): Boolean {
        if (ev.actionMasked == MotionEvent.ACTION_DOWN) {
            lastTouchAt = SystemClock.elapsedRealtime()
            if (mode == Mode.DASHBOARD && screen.onTouch()) return true  // Touch only woke the screen.
            if (ev.x < dp(80) && ev.y < dp(80)) {
                val now = SystemClock.uptimeMillis()
                cornerTaps.addLast(now)
                while (cornerTaps.isNotEmpty() && now - cornerTaps.first() > 3000) cornerTaps.removeFirst()
                if (cornerTaps.size >= 5) {
                    cornerTaps.clear()
                    openLocalSettings()
                    return true
                }
            }
        }
        return super.dispatchTouchEvent(ev)
    }

    override fun onRequestPermissionsResult(requestCode: Int, permissions: Array<out String>, grantResults: IntArray) {
        super.onRequestPermissionsResult(requestCode, permissions, grantResults)
        core.camera?.update(config)
        core.reportSoon()
    }

    // ---- Core.Ui ---------------------------------------------------------------------

    override fun applyConfig(config: TabletConfig, previous: TabletConfig?) {
        this.config = config
        if (mode != Mode.DASHBOARD) return
        screen.update(config, previous)
        kiosk.update(config, previous)
        if (previous == null || previous.hideSidebar != config.hideSidebar || previous.hideToolbar != config.hideToolbar) {
            navHider.apply(config.hideSidebar, config.hideToolbar)
        }
        if (previous != null && previous.dashboardPath != config.dashboardPath) loadDashboard()
        if (config.voiceEnabled && checkSelfPermission(Manifest.permission.RECORD_AUDIO) != PackageManager.PERMISSION_GRANTED &&
            !kiosk.grantSelf(Manifest.permission.RECORD_AUDIO)) {
            requestPermissions(arrayOf(Manifest.permission.RECORD_AUDIO), REQUEST_MICROPHONE)
        }
        micButton.visibility = if (config.voiceEnabled && config.voiceButton) View.VISIBLE else View.GONE
        if (!config.voiceEnabled) voiceCard.visibility = View.GONE
        val needsCamera = config.motionEnabled || config.cameraEnabled
        if (needsCamera && checkSelfPermission(Manifest.permission.CAMERA) != PackageManager.PERMISSION_GRANTED) {
            requestPermissions(arrayOf(Manifest.permission.CAMERA), REQUEST_CAMERA)
        }
    }

    override fun runAction(action: String, params: JSONObject, done: (String, String?, String?) -> Unit) {
        if (mode != Mode.DASHBOARD) return done("failed", "not_signed_in", null)
        when (action) {
            "reload" -> {
                loadDashboard(currentPage)
                done("ok", null, null)
            }
            "navigate" -> {
                val path = params.optString("path")
                if (!path.startsWith("/")) return done("failed", "bad_path", null)
                loadDashboard(path)
                done("ok", null, null)
            }
            "wake" -> {
                screen.wake(params.optInt("level", 0).takeIf { it in 1..100 })
                done("ok", null, null)
            }
            "screen_off" -> {
                screen.off()
                done("ok", null, null)
            }
            "capture_screen" -> captureScreen(done)
            else -> done("unsupported", null, null)
        }
    }

    override fun uiState(into: JSONObject) {
        remote.state(into)
        if (mode != Mode.DASHBOARD) return
        currentPage?.let { into.put("page", it) }
        screen.state(into)
        kiosk.state(into)
        into.getJSONObject("kiosk").put("navigation_hidden", navHider.hidden)
    }

    override fun onVoice(phase: String, text: String?) {
        if (mode != Mode.DASHBOARD) return
        if (phase == "idle") {
            voiceCard.visibility = View.GONE
            micButton.alpha = 1f
            return
        }
        if (phase == "listening") screen.wake(null)
        voiceStatus.text = getString(when (phase) {
            "listening" -> R.string.voice_listening
            "processing" -> R.string.voice_processing
            "responding" -> R.string.voice_responding
            else -> R.string.voice_error
        })
        voiceText.text = text ?: ""
        voiceText.visibility = if (text.isNullOrBlank()) View.GONE else View.VISIBLE
        voiceCard.visibility = View.VISIBLE
        voiceCard.bringToFront()
        micButton.alpha = 0.5f
    }

    /** The microphone button (bottom left) and the conversation card (bottom centre). */
    private fun buildVoiceViews() {
        micButton = TextView(this).apply {
            text = "🎙"
            textSize = 26f
            gravity = Gravity.CENTER
            contentDescription = getString(R.string.voice_talk)
            background = android.graphics.drawable.GradientDrawable().apply {
                shape = android.graphics.drawable.GradientDrawable.OVAL
                setColor(0xCC1E2228.toInt())
            }
            visibility = View.GONE
            setOnClickListener { core.voice?.talk() }
        }
        // Bottom right: Home Assistant's sidebar (profile, notifications) runs down the left edge.
        root.addView(micButton, FrameLayout.LayoutParams(dp(64), dp(64), Gravity.BOTTOM or Gravity.END).apply {
            setMargins(dp(20), dp(20), dp(20), dp(20))
        })
        voiceStatus = TextView(this).apply {
            setTextColor(0xFF9FD3FF.toInt())
            textSize = 16f
            typeface = Typeface.DEFAULT_BOLD
        }
        voiceText = TextView(this).apply {
            setTextColor(Color.WHITE)
            textSize = 20f
            setPadding(0, dp(6), 0, 0)
        }
        voiceCard = LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
            setPadding(dp(24), dp(16), dp(24), dp(18))
            background = android.graphics.drawable.GradientDrawable().apply {
                cornerRadius = dp(20).toFloat()
                setColor(0xEE1E2228.toInt())
            }
            addView(voiceStatus)
            addView(voiceText)
            visibility = View.GONE
            // A tap stops an answer or announcement that is playing, and hides the card.
            setOnClickListener {
                core.voice?.stopSpeaking()
                visibility = View.GONE
            }
        }
        root.addView(voiceCard, FrameLayout.LayoutParams(dp(560), WRAP, Gravity.BOTTOM or Gravity.CENTER_HORIZONTAL).apply {
            setMargins(dp(20), dp(20), dp(20), dp(28))
        })
    }

    override fun onRemote(seconds: Int) = remote.lease(seconds)

    override fun onRemoteInput(event: JSONObject) = remote.input(event)

    override fun onHomeAssistant(state: String, boot: String) {
        if (mode != Mode.DASHBOARD) return
        val restarted = haBoot != null && boot.isNotEmpty() && boot != haBoot
        if (boot.isNotEmpty()) haBoot = boot
        when (state) {
            "starting", "stopping" -> {
                haStarting = true
                updateStartingCover(if (state == "stopping") R.string.restarting_title else R.string.starting_title)
                root.removeCallbacks(giveUpWaiting)
                root.postDelayed(giveUpWaiting, START_TIMEOUT_MS)
            }
            "running" -> if (haStarting || restarted) {
                // The open dashboard was loaded while HA was still starting (or before it
                // restarted): load it again now that every integration is ready.
                haStarting = false
                root.removeCallbacks(giveUpWaiting)
                loadDashboard(currentPage)
            }
        }
    }

    /** Never wait for HA forever (for example when the integration was removed meanwhile). */
    private val giveUpWaiting = Runnable {
        if (haStarting || haLost) {
            haStarting = false
            haLost = false
            loadDashboard(currentPage)
        }
    }

    /** HA has been gone for a while (restarting, most likely): cover the stale dashboard. */
    private val markLost = Runnable {
        lostScheduled = false
        if (mode == Mode.DASHBOARD && haBoot != null) {
            haLost = true
            updateStartingCover()
            root.removeCallbacks(giveUpWaiting)
            root.postDelayed(giveUpWaiting, START_TIMEOUT_MS)
        }
    }

    private val revealDashboard = Runnable {
        if (!haStarting && !haLost && !pageFailed && !pageLoading) startingCover.visibility = View.GONE
    }

    /** Shows the cover with [title], or hides it once HA runs and the dashboard has loaded. */
    private fun updateStartingCover(title: Int? = null) {
        root.removeCallbacks(revealDashboard)
        if (haStarting || haLost || pageFailed) {
            startingTitle.text = getString(title ?: if (haStarting) R.string.starting_title else R.string.waiting_title)
            startingCover.visibility = View.VISIBLE
        } else if (startingCover.visibility == View.VISIBLE && !pageLoading) {
            // Give the dashboard a moment to draw its cards before revealing it.
            root.postDelayed(revealDashboard, REVEAL_DELAY_MS)
        }
    }

    private fun buildStartingCover() {
        startingTitle = label("", 28f, "#FFFFFF", bold = true).apply { gravity = Gravity.CENTER }
        startingCover = LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
            gravity = Gravity.CENTER
            setBackgroundColor(Color.parseColor("#111418"))
            isClickable = true  // Nothing underneath is usable meanwhile.
            visibility = View.GONE
            addView(android.widget.ProgressBar(this@MainActivity).apply { isIndeterminate = true },
                LinearLayout.LayoutParams(dp(56), dp(56)).apply { bottomMargin = dp(24) })
            addView(startingTitle)
            addView(label(getString(R.string.starting_text), 18f, "#B0B8C0").apply {
                gravity = Gravity.CENTER
                setPadding(dp(24), dp(8), dp(24), 0)
            })
        }
        root.addView(startingCover, FrameLayout.LayoutParams(MATCH, MATCH))
    }

    override fun onMotion(active: Boolean) {
        if (active && mode == Mode.DASHBOARD) screen.onMotion()
    }

    override fun onConnectionState(state: ControlConnection.State) {
        if (mode != Mode.DASHBOARD) return
        when (state) {
            // A short network blip leaves the dashboard alone; a longer absence covers it.
            ControlConnection.State.OFFLINE -> if (!haLost && !lostScheduled) {
                lostScheduled = true
                root.postDelayed(markLost, LOST_AFTER_MS)
            }
            // While HA starts the integration may not be loaded yet: keep waiting.
            ControlConnection.State.CONNECTING, ControlConnection.State.INTEGRATION_MISSING -> Unit
            else -> {
                root.removeCallbacks(markLost)
                lostScheduled = false
                if (state.isRefusal && haStarting) {
                    // No "running" event follows a refusal: stop waiting and load what HA serves.
                    haStarting = false
                    haLost = false
                    root.removeCallbacks(giveUpWaiting)
                    loadDashboard(currentPage)
                    updateStartingCover()
                } else if (haLost) {
                    haLost = false
                    updateStartingCover()
                }
            }
        }
        if (state == ControlConnection.State.PENDING || state == ControlConnection.State.ADOPTED || state.isRefusal) {
            // HA is reachable again: reset the dashboard retry, and reload if it failed meanwhile.
            reloadDelayMs = 2_000L
            if (root.removeCallbacks(reloadDashboard)) reloadDashboard.run()
        }
        val text = when (state) {
            ControlConnection.State.ADOPTED -> null
            ControlConnection.State.CONNECTING -> getString(R.string.status_connecting)
            ControlConnection.State.PENDING -> getString(R.string.status_pending)
            ControlConnection.State.INTEGRATION_MISSING -> getString(R.string.status_integration_missing)
            ControlConnection.State.OFFLINE -> getString(R.string.status_offline)
            ControlConnection.State.REJECTED -> getString(R.string.status_rejected)
            ControlConnection.State.SESSION_EXPIRED -> {
                onSessionEnded()
                return
            }
            ControlConnection.State.REFUSED -> getString(R.string.status_refused)
            ControlConnection.State.UPDATE_NEEDED -> getString(R.string.status_update_needed)
        }
        statusChip.text = text
        // A refused tablet signs out from the local settings, behind the PIN when one is set.
        if (state == ControlConnection.State.REFUSED) {
            statusChip.setOnClickListener { openLocalSettings() }
        } else {
            statusChip.setOnClickListener(null)
            statusChip.isClickable = false
        }
        statusChip.visibility = if (text == null) View.GONE else View.VISIBLE
        statusChip.bringToFront()
    }

    // ---- Dashboard -------------------------------------------------------------------

    private fun showDashboard() {
        if (settings.baseUrl == null) return showSetup(null)
        mode = Mode.DASHBOARD
        hideSetup()
        webView.clearHistory()
        KaptainService.start(this)
        core.start()
        config = core.config  // Last known settings, so the right dashboard loads at once.
        core.ui = this        // Applies screen, kiosk and navigation settings.
        loadDashboard()
    }

    /** Loads [path], or the assigned dashboard when null. */
    private fun loadDashboard(path: String? = null) {
        val base = settings.baseUrl ?: return
        if (!authBridge.install(base)) return showSetup(getString(R.string.setup_webview_outdated))
        pageLoading = true
        webView.loadUrl(HaUrls.dashboardUrl(base, path ?: config.dashboardPath))
    }

    private val reloadDashboard = Runnable { if (mode == Mode.DASHBOARD) loadDashboard(currentPage) }

    /** Returns to the assigned dashboard after return_after seconds without a touch. */
    private val idleCheck = object : Runnable {
        override fun run() {
            val after = config.returnAfterSeconds
            val page = currentPage
            if (mode == Mode.DASHBOARD && after > 0 && page != null && samePage(page, config.dashboardPath).not() &&
                SystemClock.elapsedRealtime() - lastTouchAt > after * 1000L
            ) {
                loadDashboard()
                lastTouchAt = SystemClock.elapsedRealtime()
            }
            navHider.refresh { core.reportSoon() }
            main.postDelayed(this, 5_000)
        }
    }

    private fun samePage(page: String, assigned: String): Boolean {
        val strip = { p: String -> p.substringBefore('?').trimEnd('/').ifEmpty { "/" } }
        return strip(page) == strip(assigned) || (strip(assigned) == "/" && page.startsWith("/home"))
    }

    private fun captureScreen(done: (String, String?, String?) -> Unit) {
        val view = window.decorView
        if (view.width == 0 || view.height == 0) return done("failed", "no_window", null)
        val bitmap = Bitmap.createBitmap(view.width, view.height, Bitmap.Config.ARGB_8888)
        try {
            PixelCopy.request(window, bitmap, { result ->
                if (result != PixelCopy.SUCCESS) {
                    bitmap.recycle()
                    done("failed", "capture_failed", null)
                    return@request
                }
                worker.execute {
                    val scale = minOf(1f, 1280f / bitmap.width)
                    val scaled = if (scale < 1f) Bitmap.createScaledBitmap(bitmap, (bitmap.width * scale).toInt(), (bitmap.height * scale).toInt(), true) else bitmap
                    val out = ByteArrayOutputStream()
                    scaled.compress(Bitmap.CompressFormat.JPEG, 75, out)
                    if (scaled !== bitmap) scaled.recycle()
                    bitmap.recycle()
                    val b64 = Base64.encodeToString(out.toByteArray(), Base64.NO_WRAP)
                    main.post { done("ok", null, b64) }
                }
            }, main)
        } catch (e: Exception) {
            bitmap.recycle()
            done("failed", "capture_failed", null)
        }
    }

    private fun onPageUnreachable() {
        when (mode) {
            Mode.LOGIN -> showSetup(getString(R.string.setup_unreachable, pendingBase.orEmpty()))
            Mode.DASHBOARD -> {
                pageFailed = true
                updateStartingCover()
                // A refusal says more than "unreachable", and nothing would bring it back.
                if (!core.connectionState.isRefusal) {
                    statusChip.text = getString(R.string.status_offline)
                    statusChip.visibility = View.VISIBLE
                }
                val delay = reloadDelayMs
                reloadDelayMs = (reloadDelayMs * 2).coerceAtMost(60_000)
                root.removeCallbacks(reloadDashboard)
                root.postDelayed(reloadDashboard, delay)
            }
            Mode.SETUP -> Unit
        }
    }

    // ---- Local settings (PIN) --------------------------------------------------------

    private fun openLocalSettings() {
        if (mode != Mode.DASHBOARD) return showSetup(null)
        if (config.pinHash == null) return showPanel()
        if (SystemClock.elapsedRealtime() < pinLockedUntil) return
        val pin = EditText(this).apply {
            inputType = InputType.TYPE_CLASS_NUMBER or InputType.TYPE_NUMBER_VARIATION_PASSWORD
            hint = getString(R.string.pin_hint)
            setTextColor(Color.WHITE)
            setHintTextColor(Color.parseColor("#6B7580"))
            textSize = 24f
            gravity = Gravity.CENTER
            imeOptions = EditorInfo.IME_ACTION_DONE
        }
        val error = label("", 16f, "#FF8A80")
        val check = {
            if (KioskController.pinMatches(pin.text.toString(), config.pinSalt, config.pinHash)) {
                pinFailures = 0
                showPanel()
            } else {
                pin.setText("")
                pinFailures++
                if (pinFailures >= 5) {
                    pinFailures = 0
                    pinLockedUntil = SystemClock.elapsedRealtime() + 60_000
                    closePanel()
                } else {
                    error.text = getString(R.string.pin_wrong)
                }
            }
        }
        pin.setOnEditorActionListener { _, _, _ -> check(); true }
        panel(
            label(getString(R.string.pin_title), 24f, "#FFFFFF", bold = true),
            pin,
            error,
            button(getString(R.string.pin_unlock)) { check() },
            button(getString(R.string.panel_close)) { closePanel() },
        )
        pin.requestFocus()
    }

    private fun showPanel() {
        val stateText = listOf(
            getString(R.string.panel_server, settings.baseUrl.orEmpty()),
            getString(R.string.panel_connection, core.connectionState.name.lowercase()),
            getString(R.string.panel_revision, core.revision),
            getString(R.string.panel_kiosk, config.kioskMode + if (kiosk.deviceOwner) " · Device Owner" else ""),
            getString(R.string.panel_version, BuildConfig.VERSION_NAME),
        ).joinToString("\n")
        val buttons = mutableListOf<View>(
            label(getString(R.string.app_name), 24f, "#FFFFFF", bold = true),
            label(stateText, 15f, "#B0B8C0"),
            button(getString(R.string.panel_back)) { closePanel() },
            button(getString(R.string.panel_reconnect)) { core.connection?.reconnect(); loadDashboard(); closePanel() },
        )
        if (config.kioskMode == "locked" && !kiosk.temporarilyUnlocked) {
            buttons += button(getString(R.string.panel_exit_kiosk)) { kiosk.exitTemporarily(); closePanel() }
        }
        if (config.kioskMode != "locked" || kiosk.temporarilyUnlocked) {
            buttons += button(getString(R.string.panel_android_settings)) {
                runCatching { startActivity(Intent(AndroidSettings.ACTION_SETTINGS)) }
            }
            buttons += button(getString(R.string.panel_app_info)) {
                runCatching { startActivity(Intent(AndroidSettings.ACTION_APPLICATION_DETAILS_SETTINGS, Uri.parse("package:$packageName"))) }
            }
        }
        buttons += button(getString(R.string.panel_sign_out)) {
            core.signOut()
            showSetup(null)
        }
        panel(*buttons.toTypedArray())
    }

    private fun panel(vararg views: View) {
        closePanel()
        val content = LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
            gravity = Gravity.CENTER_HORIZONTAL
            setPadding(dp(32), dp(32), dp(32), dp(32))
        }
        val width = dp(480).coerceAtMost(resources.displayMetrics.widthPixels - dp(64))
        views.forEach { content.addView(it, LinearLayout.LayoutParams(width, WRAP).apply { topMargin = dp(10) }) }
        val shade = FrameLayout(this).apply {
            tag = PANEL_TAG
            setBackgroundColor(0xF0111418.toInt())
            isClickable = true
        }
        shade.addView(content, FrameLayout.LayoutParams(WRAP, WRAP, Gravity.CENTER))
        root.addView(shade, FrameLayout.LayoutParams(MATCH, MATCH))
    }

    private fun closePanel() {
        root.findViewWithTag<View>(PANEL_TAG)?.let { root.removeView(it) }
    }

    // ---- Setup and login -------------------------------------------------------------

    private fun showSetup(message: String?) {
        mode = Mode.SETUP
        core.ui = null
        closePanel()
        webView.visibility = View.GONE
        statusChip.visibility = View.GONE
        haStarting = false
        pageFailed = false
        haLost = false
        root.removeCallbacks(markLost)
        lostScheduled = false
        root.removeCallbacks(giveUpWaiting)
        startingCover.visibility = View.GONE
        root.findViewWithTag<View>(SETUP_TAG)?.let { root.removeView(it) }

        val panel = LinearLayout(this).apply {
            tag = SETUP_TAG
            orientation = LinearLayout.VERTICAL
            gravity = Gravity.CENTER_HORIZONTAL
            setBackgroundColor(Color.parseColor("#111418"))
            setPadding(dp(32), dp(48), dp(32), dp(32))
        }
        val url = EditText(this).apply {
            hint = getString(R.string.setup_url_hint)
            setText(pendingBase ?: settings.baseUrl ?: settings.suggestedUrl.orEmpty())
            setTextColor(Color.WHITE)
            setHintTextColor(Color.parseColor("#6B7580"))
            textSize = 20f
            isSingleLine = true
            inputType = InputType.TYPE_CLASS_TEXT or InputType.TYPE_TEXT_VARIATION_URI
            imeOptions = EditorInfo.IME_ACTION_GO
        }
        val error = label(message.orEmpty(), 16f, "#FF8A80")
        val submit = {
            val base = HaUrls.normalizeBase(url.text.toString())
            if (base == null) error.text = getString(R.string.setup_invalid_url) else startLogin(base)
        }
        url.setOnEditorActionListener { _, _, _ -> submit(); true }

        val width = LinearLayout.LayoutParams(dp(560).coerceAtMost(resources.displayMetrics.widthPixels - dp(64)), WRAP)
        panel.addView(label(getString(R.string.setup_title), 32f, "#FFFFFF", bold = true))
        panel.addView(label(getString(R.string.setup_subtitle), 18f, "#B0B8C0").apply { setPadding(0, dp(8), 0, dp(32)) })
        panel.addView(url, width)
        panel.addView(error, width)
        panel.addView(button(getString(R.string.setup_sign_in)) { submit() }, width)
        root.addView(panel, FrameLayout.LayoutParams(MATCH, MATCH))
    }

    private fun hideSetup() {
        root.findViewWithTag<View>(SETUP_TAG)?.let { root.removeView(it) }
        webView.visibility = View.VISIBLE
    }

    private fun startLogin(base: String) {
        mode = Mode.LOGIN
        // Saved only after a successful code exchange (TokenManager.exchangeCode), so a
        // mistyped address never replaces a working session's server.
        pendingBase = base
        hideSetup()
        val state = ByteArray(24).also { SecureRandom().nextBytes(it) }.joinToString("") { "%02x".format(it) }
        loginState = state
        webView.loadUrl(HaUrls.authorizeUrl(base, state))
    }

    private fun onCallback(result: HaUrls.Callback) {
        val base = pendingBase ?: return showSetup(getString(R.string.setup_login_failed))
        loginState = null
        webView.stopLoading()
        when (result) {
            is HaUrls.Callback.Error -> showSetup(getString(R.string.setup_login_failed))
            is HaUrls.Callback.Code -> worker.execute {
                val ok = try {
                    core.stop()
                    tokens.exchangeCode(base, result.code)
                    true
                } catch (e: Exception) {
                    false
                }
                runOnUiThread {
                    if (ok) {
                        pendingBase = null
                        showDashboard()
                    } else {
                        showSetup(getString(R.string.setup_login_failed))
                    }
                }
            }
        }
    }

    private fun onSessionEnded() {
        if (mode == Mode.SETUP) return
        core.signOut()
        showSetup(getString(R.string.setup_session_expired))
    }

    // ---- WebView ---------------------------------------------------------------------

    @SuppressLint("SetJavaScriptEnabled")
    private fun createWebView(): WebView = WebView(this).apply {
        settings.javaScriptEnabled = true
        settings.domStorageEnabled = true
        settings.mediaPlaybackRequiresUserGesture = false
        settings.setSupportZoom(false)
        setBackgroundColor(Color.BLACK)
        webViewClient = object : WebViewClient() {
            override fun shouldOverrideUrlLoading(view: WebView, request: WebResourceRequest): Boolean =
                intercept(request.url.toString())

            override fun onPageStarted(view: WebView, url: String, favicon: Bitmap?) {
                // Fallback for redirects that bypass shouldOverrideUrlLoading.
                if (intercept(url)) view.stopLoading() else if (mode == Mode.DASHBOARD) pageFailed = false
            }

            override fun onPageFinished(view: WebView, url: String) {
                if (mode == Mode.DASHBOARD) {
                    WebCompat.apply(view)
                    if (config.hideSidebar || config.hideToolbar) navHider.apply(config.hideSidebar, config.hideToolbar)
                    saver.onPageFinished()
                    pageLoading = false
                    if (!pageFailed) updateStartingCover()
                }
            }

            override fun doUpdateVisitedHistory(view: WebView, url: String, isReload: Boolean) {
                // Also fires for HA's in-app navigation (history.pushState).
                if (mode == Mode.DASHBOARD && isHaPage(url)) {
                    val uri = Uri.parse(url)
                    val query = uri.queryParameterNames.filter { it != "external_auth" }
                        .joinToString("&") { "$it=${uri.getQueryParameter(it)}" }
                    val page = (uri.path ?: "/") + if (query.isNotEmpty()) "?$query" else ""
                    if (page != currentPage) {
                        currentPage = page
                        core.reportSoon()
                    }
                }
            }

            override fun onReceivedError(view: WebView, request: WebResourceRequest, error: WebResourceError) {
                if (request.isForMainFrame) onPageUnreachable()
            }
        }
    }

    /** Returns true when the navigation is handled here and must not load. */
    private fun intercept(url: String): Boolean {
        val base = (if (mode == Mode.LOGIN) pendingBase else settings.baseUrl) ?: return true
        if (mode == Mode.LOGIN) {
            HaUrls.parseCallback(url, base, loginState)?.let {
                onCallback(it)
                return true
            }
        }
        // Kiosk: never leave the HA origin inside the dashboard WebView.
        return !HaUrls.sameOrigin(url, base)
    }

    private fun isHaPage(url: String?): Boolean = settings.baseUrl?.let { HaUrls.sameOrigin(url, it) } == true

    // ---- Small view helpers ----------------------------------------------------------

    private fun label(text: String, size: Float, color: String, bold: Boolean = false) = TextView(this).apply {
        this.text = text
        textSize = size
        setTextColor(Color.parseColor(color))
        if (bold) typeface = Typeface.DEFAULT_BOLD
    }

    private fun button(text: String, onClick: () -> Unit) = Button(this).apply {
        this.text = text
        textSize = 18f
        setOnClickListener { onClick() }
    }

    @Suppress("DEPRECATION")
    private fun hideSystemBars() {
        window.decorView.systemUiVisibility = (View.SYSTEM_UI_FLAG_IMMERSIVE_STICKY
            or View.SYSTEM_UI_FLAG_FULLSCREEN
            or View.SYSTEM_UI_FLAG_HIDE_NAVIGATION
            or View.SYSTEM_UI_FLAG_LAYOUT_STABLE
            or View.SYSTEM_UI_FLAG_LAYOUT_HIDE_NAVIGATION
            or View.SYSTEM_UI_FLAG_LAYOUT_FULLSCREEN)
    }

    private fun dp(v: Int) = (v * resources.displayMetrics.density).toInt()

    private companion object {
        const val SETUP_TAG = "setup"
        const val PANEL_TAG = "panel"
        const val REQUEST_CAMERA = 7
        const val REQUEST_MICROPHONE = 8
        const val START_TIMEOUT_MS = 5 * 60_000L
        const val REVEAL_DELAY_MS = 2_500L
        const val LOST_AFTER_MS = 15_000L
        const val MATCH = ViewGroup.LayoutParams.MATCH_PARENT
        const val WRAP = ViewGroup.LayoutParams.WRAP_CONTENT

        /** The newest copy of this screen; an older one finishes when a new one starts. */
        var current: WeakReference<MainActivity>? = null
    }
}

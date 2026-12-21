package io.github.amartins14.kaptain

import android.app.Application
import android.content.Context
import android.content.Intent
import android.content.IntentFilter
import android.os.BatteryManager
import android.os.Handler
import android.os.Looper
import okhttp3.OkHttpClient
import org.json.JSONArray
import org.json.JSONObject
import java.util.concurrent.TimeUnit

class KaptainApp : Application() {
    lateinit var core: Core
        private set

    override fun onCreate() {
        super.onCreate()
        core = Core(this)
    }
}

val Context.core: Core get() = (applicationContext as KaptainApp).core

/**
 * The tablet's brain, shared by the activity (screen, dashboard, kiosk) and the service
 * (connection, camera). Owns the session, the control connection, the current settings
 * and the state reports. All UI work is posted to the main thread.
 */
class Core(private val context: Context) : ControlConnection.Listener {

    /** The full-screen activity: dashboard, screen and kiosk. */
    interface Ui {
        fun applyConfig(config: TabletConfig, previous: TabletConfig?)
        fun runAction(action: String, params: JSONObject, done: (result: String, error: String?, image: String?) -> Unit)
        fun uiState(into: JSONObject)
        fun onMotion(active: Boolean)
        fun onConnectionState(state: ControlConnection.State)
        /** Voice conversation phase (idle, listening, processing, responding, error) and its text. */
        fun onVoice(phase: String, text: String?)
        /** Home Assistant is "starting", "running" or "stopping"; [boot] changes when HA restarts. */
        fun onHomeAssistant(state: String, boot: String)
        /** Remote control from the panel: stream the screen for [seconds] more (0 ends it). */
        fun onRemote(seconds: Int)
        /** Remote control: a touch step, scroll, key or text. */
        fun onRemoteInput(event: JSONObject)
    }

    /** The voice satellite (microphone and answers). */
    interface Voice {
        fun update(config: TabletConfig)
        fun talk()
        /** Stop the answer or announcement that is playing (a tap on the conversation card). */
        fun stopSpeaking()
        fun onEvent(event: JSONObject)
        fun state(into: JSONObject)
        /** The custom wake words changed (downloaded, removed or retuned). */
        fun wakeWordsChanged()
    }

    /** The camera (in the foreground service). */
    interface Camera {
        fun update(config: TabletConfig)
        /** Stream for [seconds]; with [override] even if the camera mode is Off (fleet view). */
        fun preview(seconds: Int, override: Boolean = false)
        fun snapshot(done: (jpegB64: String?, error: String?) -> Unit)
        fun cameraState(into: JSONObject)
    }

    val settings = Settings(context)
    val http: OkHttpClient = OkHttpClient.Builder()
        .connectTimeout(15, TimeUnit.SECONDS)
        .readTimeout(30, TimeUnit.SECONDS)
        .followRedirects(false)
        .build()
    val tokens = TokenManager(settings, http)
    private val main = Handler(Looper.getMainLooper())
    /** Wake word models added in HA, downloaded to this tablet. */
    val customWakeWords = CustomWakeWords(context).also {
        it.onChange = {
            main.post {
                voice?.wakeWordsChanged()
                reportSoon()
            }
        }
    }

    var connection: ControlConnection? = null
        private set
    var ui: Ui? = null
        set(value) {
            field = value
            value?.let { ui -> main.post { ui.applyConfig(config, null); ui.onConnectionState(connectionState) } }
        }
    var camera: Camera? = null
        set(value) {
            field = value
            value?.update(config)
        }

    var voice: Voice? = null
        set(value) {
            field = value
            value?.update(config)
        }

    var config: TabletConfig = TabletConfig.parse(settings.lastConfig?.let { runCatching { JSONObject(it) }.getOrNull() })
        private set
    var revision: Int = settings.lastRevision
        private set
    var connectionState = ControlConnection.State.CONNECTING
        private set

    /** Keeps ADB on or off as HA asks (Device Owner only). */
    private val adb = AdbController(context) { reportSoon() }.also { it.update(config) }

    private val reportNow = Runnable { sendReport() }

    /** Installs apps HA sends (action install_app). */
    val installer = AppInstaller(context, http) { reportSoon() }
    private val heartbeat = object : Runnable {
        override fun run() {
            sendReport()
            main.postDelayed(this, 60_000)
        }
    }

    /** Start (or keep) the control connection. Safe to call repeatedly. */
    fun start() {
        if (!tokens.hasSession) return
        if (connection == null) {
            connection = ControlConnection(settings, tokens, http, this).also { it.start() }
            main.removeCallbacks(heartbeat)
            main.postDelayed(heartbeat, 60_000)
        }
    }

    fun stop() {
        connection?.stop()
        connection = null
        main.removeCallbacks(heartbeat)
    }

    fun signOut() {
        stop()
        tokens.signOut()
        // The next sign-in must not start out showing how the last session ended.
        connectionState = ControlConnection.State.CONNECTING
    }

    /** Ask for a state report soon (coalesces bursts of changes). */
    fun reportSoon() {
        main.removeCallbacks(reportNow)
        main.postDelayed(reportNow, 400)
    }

    fun sendEvent(event: String) {
        connection?.sendEvent(event)
    }

    /** Called by the camera when motion starts or stops. */
    fun onMotion(active: Boolean) {
        sendEvent(if (active) "motion_started" else "motion_stopped")
        main.post { ui?.onMotion(active) }
        reportSoon()
    }

    fun sendFrame(jpegB64: String, done: (Boolean) -> Unit) {
        val c = connection
        if (c == null) done(false) else c.sendFrame(jpegB64, done)
    }

    fun sendScreenFrame(jpegB64: String, done: (Boolean) -> Unit) {
        val c = connection
        if (c == null) done(false) else c.sendScreenFrame(jpegB64, done)
    }

    fun voiceStart(wakeWord: String?, followUp: Boolean = false, done: (Boolean) -> Unit) {
        val c = connection
        if (c == null) done(false) else c.voiceStart(wakeWord, followUp, done)
    }

    fun voiceAudio(pcm: ByteArray, length: Int, done: (Boolean) -> Unit) {
        val c = connection
        if (c == null) done(false) else c.voiceAudio(pcm, length, done)
    }

    fun voiceAudioEnd() {
        connection?.voiceAudioEnd()
    }

    fun voicePlayed() {
        connection?.voicePlayed()
    }

    fun voicePlaying() {
        connection?.voicePlaying()
    }

    /** From the voice controller (main thread): show the conversation on screen. */
    fun onVoicePhase(phase: String, text: String?) {
        ui?.onVoice(phase, text)
    }

    // ---- ControlConnection.Listener (connection thread) ---------------------------

    override fun onVoice(event: JSONObject) {
        main.post { voice?.onEvent(event) }
    }

    override fun onWakeWords(models: JSONArray) {
        customWakeWords.sync(models) { id, done ->
            val c = connection
            if (c == null) done(null) else c.wakeWordModel(id, done)
        }
    }

    override fun onHomeAssistant(state: String, boot: String) {
        main.post { ui?.onHomeAssistant(state, boot) }
    }

    override fun onRemote(seconds: Int) {
        main.post {
            ui?.onRemote(seconds)
            reportSoon()
        }
    }

    override fun onInput(event: JSONObject) {
        main.post { ui?.onRemoteInput(event) }
    }

    override fun onState(state: ControlConnection.State) {
        connectionState = state
        main.post {
            ui?.onConnectionState(state)
            if (state == ControlConnection.State.ADOPTED) sendReport()
            if (state == ControlConnection.State.SESSION_EXPIRED) stop()
        }
    }

    override fun onConfig(revision: Int, config: JSONObject) {
        main.post {
            val previous = this.config
            this.config = TabletConfig.parse(config)
            this.revision = revision
            settings.lastConfig = config.toString()
            settings.lastRevision = revision
            ui?.applyConfig(this.config, previous)
            camera?.update(this.config)
            voice?.update(this.config)
            adb.update(this.config)
            reportSoon()
        }
    }

    override fun onStream(previewSeconds: Int, override: Boolean) {
        main.post { camera?.preview(previewSeconds, override) }
    }

    override fun onAction(actionId: String, action: String, params: JSONObject, expiresInSeconds: Int) {
        val deadline = System.currentTimeMillis() + expiresInSeconds * 1000L
        main.post {
            val reply = { result: String, error: String?, image: String? ->
                // An action that finished after its deadline is not reported: HA gave up on it.
                if (System.currentTimeMillis() <= deadline) {
                    connection?.sendActionResult(actionId, action, result, error, image)
                }
                reportSoon()
            }
            if (System.currentTimeMillis() > deadline) return@post
            when (action) {
                "install_app" -> installer.install(settings.baseUrl, params) { result, error -> reply(result, error, null) }
                "camera_snapshot" -> {
                    val cam = camera
                    if (cam == null || !config.cameraEnabled) reply("failed", "camera_disabled", null)
                    else cam.snapshot { image, error -> main.post { reply(if (image != null) "ok" else "failed", error, image) } }
                }
                else -> {
                    val target = ui
                    if (target == null) reply("failed", "ui_unavailable", null)
                    else target.runAction(action, params) { result, error, image -> reply(result, error, image) }
                }
            }
        }
    }

    // ---- Reports ------------------------------------------------------------------

    private fun sendReport() {
        val c = connection ?: return
        val state = JSONObject()
        if (revision >= 0) state.put("applied_revision", revision)
        ui?.uiState(state)
        camera?.cameraState(state)
        voice?.state(state)
        adb.state(state)
        installer.state(state)
        battery()?.let { state.put("battery", it) }
        c.sendReport(state)
    }

    private fun battery(): JSONObject? {
        val intent = context.registerReceiver(null, IntentFilter(Intent.ACTION_BATTERY_CHANGED)) ?: return null
        val level = intent.getIntExtra(BatteryManager.EXTRA_LEVEL, -1)
        val scale = intent.getIntExtra(BatteryManager.EXTRA_SCALE, 100)
        val plugged = intent.getIntExtra(BatteryManager.EXTRA_PLUGGED, 0)
        if (level < 0 || scale <= 0) return null
        return JSONObject().put("level", level * 100 / scale).put("charging", plugged != 0)
    }
}

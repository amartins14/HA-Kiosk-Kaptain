package io.github.amartins14.kaptain

import android.os.Build
import android.util.Log
import okhttp3.OkHttpClient
import okhttp3.Request
import okhttp3.Response
import okhttp3.WebSocket
import okhttp3.WebSocketListener
import okio.ByteString.Companion.toByteString
import org.json.JSONArray
import org.json.JSONObject
import java.util.concurrent.ConcurrentHashMap
import java.util.concurrent.Executors
import java.util.concurrent.TimeUnit
import java.util.concurrent.atomic.AtomicInteger

/**
 * The tablet's control channel: one persistent connection to HA's `/api/websocket`,
 * authenticated with the user's access token, that calls the integration's
 * `kaptain/...` commands.
 *
 * `kaptain/register` is a subscription: HA uses it to send status, settings ("config"),
 * camera stream leases ("stream"), remote control ("remote", "input") and one-shot actions. The tablet answers with
 * `kaptain/report`, `kaptain/event`, `kaptain/action_result` and `kaptain/frame`.
 */
class ControlConnection(
    private val settings: Settings,
    private val tokens: TokenManager,
    http: OkHttpClient,
    private val listener: Listener,
) {
    enum class State { CONNECTING, OFFLINE, INTEGRATION_MISSING, PENDING, ADOPTED, REJECTED, SESSION_EXPIRED, REFUSED, UPDATE_NEEDED;

        /** Home Assistant refused to register this tablet and will keep doing so: nothing retries by itself. */
        val isRefusal get() = this == REFUSED || this == UPDATE_NEEDED
    }

    interface Listener {
        fun onState(state: State)
        fun onConfig(revision: Int, config: JSONObject)
        fun onStream(previewSeconds: Int, override: Boolean)
        fun onAction(actionId: String, action: String, params: JSONObject, expiresInSeconds: Int)
        fun onVoice(event: JSONObject)
        /** The custom wake word models HA has (without their files; see CustomWakeWords). */
        fun onWakeWords(models: JSONArray)
        /** Home Assistant is "starting", "running" or "stopping"; [boot] changes when HA restarts. */
        fun onHomeAssistant(state: String, boot: String)
        /** Remote control: stream the screen for [seconds] more (0 ends it). */
        fun onRemote(seconds: Int)
        /** Remote control: a touch step, scroll, key or text from the panel. */
        fun onInput(event: JSONObject)
    }

    private val client = http.newBuilder().pingInterval(30, TimeUnit.SECONDS).build()
    private val scheduler = Executors.newSingleThreadScheduledExecutor()
    @Volatile private var socket: WebSocket? = null
    private val nextId = AtomicInteger(1)
    private var registerId = -1
    private var backoffSeconds = 2L
    private var authRetried = false
    private val replies = ConcurrentHashMap<Int, (Boolean) -> Unit>()
    /** Replies that need the result's content (success: the result, failure: null). */
    private val results = ConcurrentHashMap<Int, (JSONObject?) -> Unit>()
    /** HA's binary handler for this conversation's audio, or -1 to send it as JSON. */
    @Volatile private var voiceBinaryId = -1
    @Volatile private var running = false
    @Volatile var state = State.CONNECTING
        private set

    fun start() {
        if (running) return
        running = true
        scheduler.execute { connect() }
    }

    fun stop() {
        running = false
        scheduler.execute {
            socket?.close(1000, null)
            socket = null
            failReplies()
        }
    }

    /** Reconnect now, from the local settings screen. After a refusal this is one new attempt. */
    fun reconnect() {
        scheduler.execute {
            if (state.isRefusal) running = true
            socket?.cancel()
            socket = null
            backoffSeconds = 2
            if (running) connect()
        }
    }

    // ---- Sending ---------------------------------------------------------------------

    fun sendReport(state: JSONObject) = command("kaptain/report", JSONObject().put("state", state))

    fun sendEvent(event: String) = command("kaptain/event", JSONObject().put("event", event))

    fun sendActionResult(actionId: String, action: String, result: String, error: String? = null, imageB64: String? = null) {
        val body = JSONObject().put("action_id", actionId).put("action", action).put("result", result)
        if (error != null) body.put("error", error)
        if (imageB64 != null) body.put("image", imageB64)
        command("kaptain/action_result", body)
    }

    /** Sends one camera frame; [done] runs with true when HA accepted it. */
    fun sendFrame(imageB64: String, done: (Boolean) -> Unit) {
        if (!command("kaptain/frame", JSONObject().put("image", imageB64), done)) done(false)
    }

    /** Sends one frame of the screen during remote control; [done] runs with true when HA accepted it. */
    fun sendScreenFrame(imageB64: String, done: (Boolean) -> Unit) {
        if (!command("kaptain/screen/frame", JSONObject().put("image", imageB64), done)) done(false)
    }

    /**
     * Voice: a conversation starts; [done] runs with true when HA is listening. HA
     * (0.16.0+) answers with a binary handler id: audio then goes as binary messages.
     * [followUp]: listening again after an answer (HA 0.19.0+ only).
     */
    fun voiceStart(wakeWord: String?, followUp: Boolean, done: (Boolean) -> Unit) {
        val body = JSONObject()
        if (wakeWord != null) body.put("wake_word", wakeWord)
        if (followUp) body.put("follow_up", true)
        voiceBinaryId = -1
        val sent = command("kaptain/voice/start", body, result = { result ->
            voiceBinaryId = result?.optJSONObject("result")?.optInt("binary_handler_id", -1)?.takeIf { it in 0..255 } ?: -1
            done(result != null)
        })
        if (!sent) done(false)
    }

    /**
     * One chunk of recorded 16-bit PCM. As a binary message: no reply, HA's "stop" voice
     * event ends the recording. Otherwise as base64 JSON, and [done] runs with false
     * once HA stops listening.
     */
    fun voiceAudio(pcm: ByteArray, length: Int, done: (Boolean) -> Unit) {
        val id = voiceBinaryId
        if (id >= 0) {
            val ws = socket
            val frame = ByteArray(length + 1).also { it[0] = id.toByte(); System.arraycopy(pcm, 0, it, 1, length) }
            if (ws == null || state != State.ADOPTED || !ws.send(frame.toByteString())) done(false)
            return
        }
        val b64 = android.util.Base64.encodeToString(pcm, 0, length, android.util.Base64.NO_WRAP)
        if (!command("kaptain/voice/audio", JSONObject().put("audio", b64), done)) done(false)
    }

    /** The tablet stopped recording by itself: tell HA the audio ended (binary path only). */
    fun voiceAudioEnd() {
        val id = voiceBinaryId
        voiceBinaryId = -1
        if (id >= 0 && state == State.ADOPTED) socket?.send(byteArrayOf(id.toByte()).toByteString())
    }

    fun voicePlayed() = command("kaptain/voice/played", JSONObject())

    /** The answer's sound started (HA 0.23.0+ notes it in the voice log; older HA ignores it). */
    fun voicePlaying() = command("kaptain/voice/playing", JSONObject())

    /** Download a custom wake word model; [done] gets HA's reply, or null. */
    fun wakeWordModel(id: String, done: (JSONObject?) -> Unit) {
        if (!command("kaptain/wake_words/model", JSONObject().put("wake_word_id", id), result = done)) done(null)
    }

    private fun command(
        type: String, body: JSONObject, reply: ((Boolean) -> Unit)? = null, result: ((JSONObject?) -> Unit)? = null,
    ): Boolean {
        val ws = socket ?: return false
        if (state != State.ADOPTED) return false
        val id = nextId.getAndIncrement()
        body.put("id", id).put("type", type).put("installation_id", settings.installationId)
        if (reply != null) replies[id] = reply
        if (result != null) results[id] = result
        val sent = ws.send(body.toString())
        if (!sent) {
            replies.remove(id)
            results.remove(id)
        }
        return sent
    }

    // ---- Connection ------------------------------------------------------------------

    private fun connect() {
        if (!running) return
        val base = settings.baseUrl ?: return emit(State.SESSION_EXPIRED)
        emit(State.CONNECTING)
        registerId = -1
        val request = Request.Builder().url(HaUrls.websocketUrl(base)).build()
        socket = client.newWebSocket(request, SocketListener())
    }

    private inner class SocketListener : WebSocketListener() {
        override fun onMessage(webSocket: WebSocket, text: String) {
            scheduler.execute { handle(webSocket, text) }
        }

        override fun onFailure(webSocket: WebSocket, t: Throwable, response: Response?) {
            Log.w(TAG, "connection failed: ${t.javaClass.simpleName}")
            scheduler.execute { if (webSocket === socket) retry(State.OFFLINE) }
        }

        override fun onClosed(webSocket: WebSocket, code: Int, reason: String) {
            scheduler.execute { if (webSocket === socket && running) retry(State.OFFLINE) }
        }
    }

    private fun handle(ws: WebSocket, text: String) {
        if (ws !== socket) return
        val msg = try {
            JSONObject(text)
        } catch (e: Exception) {
            return
        }
        when (msg.optString("type")) {
            "auth_required" -> authenticate(ws)
            "auth_ok" -> {
                authRetried = false
                backoffSeconds = 2
                register(ws)
            }
            "auth_invalid" -> {
                // The access token may have been revoked early: refresh once, then give up.
                if (authRetried) {
                    emit(State.SESSION_EXPIRED)
                    running = false
                    ws.close(1000, null)
                } else {
                    authRetried = true
                    ws.close(1000, null)
                    socket = null
                    scheduler.execute { connect() }
                }
            }
            "result" -> {
                val id = msg.optInt("id")
                if (id == registerId) onRegisterResult(ws, msg)
                else results.remove(id)?.invoke(msg.takeIf { it.optBoolean("success") })
                    ?: replies.remove(id)?.invoke(msg.optBoolean("success"))
            }
            "event" -> if (msg.optInt("id") == registerId) onChannel(msg.optJSONObject("event"))
        }
    }

    private fun onChannel(event: JSONObject?) {
        event ?: return
        when (event.optString("kind")) {
            "status" -> applyStatus(event.optString("status"))
            "config" -> listener.onConfig(event.optInt("revision"), event.optJSONObject("config") ?: JSONObject())
            "stream" -> listener.onStream(event.optInt("preview_seconds"), event.optBoolean("override"))
            "action" -> listener.onAction(
                event.optString("action_id"),
                event.optString("action"),
                event.optJSONObject("params") ?: JSONObject(),
                event.optInt("expires_in", 30),
            )
            "voice" -> listener.onVoice(event)
            "wake_words" -> listener.onWakeWords(event.optJSONArray("models") ?: JSONArray())
            "ha" -> onHomeAssistant(event)
            "remote" -> listener.onRemote(event.optInt("seconds"))
            "input" -> listener.onInput(event)
        }
    }

    private fun authenticate(ws: WebSocket) {
        try {
            val (token, _) = tokens.accessToken(force = authRetried)
            ws.send(JSONObject().put("type", "auth").put("access_token", token).toString())
        } catch (e: TokenManager.SessionExpired) {
            emit(State.SESSION_EXPIRED)
            running = false
            ws.close(1000, null)
        } catch (e: Exception) {
            ws.cancel()
            retry(State.OFFLINE)
        }
    }

    private fun register(ws: WebSocket) {
        registerId = nextId.getAndIncrement()
        val device = JSONObject()
            .put("manufacturer", Build.MANUFACTURER)
            .put("model", Build.MODEL)
            .put("android_version", Build.VERSION.RELEASE)
            .put("sdk", Build.VERSION.SDK_INT)
        val msg = JSONObject()
            .put("id", registerId)
            .put("type", "kaptain/register")
            .put("protocol", PROTOCOL)
            .put("installation_id", settings.installationId)
            .put("app_version", BuildConfig.VERSION_NAME)
            .put("device", device)
        ws.send(msg.toString())
    }

    private fun onRegisterResult(ws: WebSocket, msg: JSONObject) {
        if (!running) return  // Stopped (signing out) while the reply was queued.
        if (msg.optBoolean("success")) {
            msg.optJSONObject("result")?.optJSONObject("ha")?.let { onHomeAssistant(it) }
            applyStatus(msg.optJSONObject("result")?.optString("status"))
            return
        }
        val code = msg.optJSONObject("error")?.optString("code")
        val failure = registerFailureState(code)
        if (failure == State.INTEGRATION_MISSING) {
            // Integration not installed, or HA is still starting and has not loaded it
            // yet (common right after an HA restart). Check again soon either way.
            emit(failure)
            ws.close(1000, null)
            socket = null
            scheduler.schedule({ connect() }, INTEGRATION_RETRY_SECONDS, TimeUnit.SECONDS)
        } else if (failure.isRefusal) {
            Log.w(TAG, "register refused: $code")
            // Dropping the socket first makes its close and failure callbacks do nothing.
            running = false
            socket = null
            ws.close(1000, null)
            failReplies()
            emit(failure)
        } else {
            Log.w(TAG, "register failed: $code")
            ws.close(1000, null)
            retry(failure)
        }
    }

    private fun onHomeAssistant(ha: JSONObject) {
        val state = ha.optString("state")
        if (state.isNotEmpty()) listener.onHomeAssistant(state, ha.optString("boot"))
    }

    private fun applyStatus(status: String?) {
        when (status) {
            "adopted" -> emit(State.ADOPTED)
            "pending" -> emit(State.PENDING)
            "rejected" -> emit(State.REJECTED)
        }
    }

    private fun retry(state: State) {
        socket = null
        failReplies()
        if (!running) return
        emit(state)
        val delay = backoffSeconds
        backoffSeconds = (backoffSeconds * 2).coerceAtMost(60)
        scheduler.schedule({ connect() }, delay, TimeUnit.SECONDS)
    }

    private fun failReplies() {
        val pending = replies.values.toList()
        replies.clear()
        pending.forEach { it(false) }
        val pendingResults = results.values.toList()
        results.clear()
        pendingResults.forEach { it(null) }
        voiceBinaryId = -1
    }

    private fun emit(state: State) {
        this.state = state
        listener.onState(state)
    }

    private companion object {
        const val TAG = "KaptainControl"
        const val PROTOCOL = 1
        const val INTEGRATION_RETRY_SECONDS = 10L
    }
}

/** The state a failed `kaptain/register` leads to, from HA's error code. */
internal fun registerFailureState(code: String?): ControlConnection.State = when (code) {
    "unauthorized" -> ControlConnection.State.REFUSED  // Linked to another Home Assistant user.
    "unsupported_protocol" -> ControlConnection.State.UPDATE_NEEDED
    "unknown_command" -> ControlConnection.State.INTEGRATION_MISSING
    else -> ControlConnection.State.OFFLINE
}

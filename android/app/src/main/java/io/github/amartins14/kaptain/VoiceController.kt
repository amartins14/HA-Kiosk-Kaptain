package io.github.amartins14.kaptain

import android.Manifest
import android.content.Context
import android.content.pm.PackageManager
import android.media.AudioFormat
import android.media.AudioManager
import android.media.AudioRecord
import android.media.MediaRecorder
import android.media.ToneGenerator
import android.os.Handler
import android.os.Looper
import android.os.SystemClock
import android.util.Log
import androidx.core.content.ContextCompat
import androidx.media3.common.AudioAttributes
import androidx.media3.common.C
import androidx.media3.common.MediaItem
import androidx.media3.common.PlaybackException
import androidx.media3.common.Player
import androidx.media3.common.util.UnstableApi
import androidx.media3.exoplayer.DefaultLoadControl
import androidx.media3.exoplayer.ExoPlayer
import org.json.JSONArray
import org.json.JSONObject

/**
 * The tablet as a Home Assistant voice satellite. With Voice on, a conversation starts
 * from the on-screen microphone, HA (the Talk button, start_conversation) or, later, a
 * wake word. While it runs the microphone records 16 kHz, 16-bit mono audio and sends it
 * to HA in 40 ms chunks (binary WebSocket messages with HA 0.16.0+); HA runs the Assist pipeline, says when speech ended and sends
 * the answer to play. With Voice off the microphone is never opened.
 *
 * All state changes run on the main thread; recording runs on its own thread.
 */
class VoiceController(private val context: Context, private val core: Core) : Core.Voice {

    private val main = Handler(Looper.getMainLooper())
    @Volatile private var config = TabletConfig()
    @Volatile private var recording = false
    private var recorder: Thread? = null
    private var player: ExoPlayer? = null
    @Volatile private var phase = "idle"
    private var continueAfterAnswer = false
    /** Home Assistant answered by itself (a command); null: HA didn't say (older than 0.20.0). */
    private var answeredLocally: Boolean? = null
    private var answerToPlay = false
    private var playingAnswer = false
    /** What HA heard last, and how many follow-ups in a row were answered. */
    private var lastHeard = ""
    private var followUps = 0
    /** The answer was stopped (tap or "stop"): don't listen for a follow-up after it. */
    private var stoppedByUser = false
    private val idleLater = Runnable { setPhase("idle", null) }
    private val builtIn by lazy { MicroWakeWord.models(context) }
    /** The wake words this tablet can listen for: built in, then custom ones from HA. */
    private fun models(): List<MicroWakeWord.Model> {
        val ids = builtIn.map { it.id }.toSet()
        return builtIn + core.customWakeWords.models.filter { it.id !in ids }
    }
    private val stopModel by lazy { MicroWakeWord.models(context, MicroWakeWord.STOP_WORDS).firstOrNull() }
    /** An answer or announcement is playing (the stop word is listened for meanwhile). */
    @Volatile private var speaking = false
    /** What to do once playback ends or is stopped. */
    private var afterPlay: (() -> Unit)? = null
    @Volatile private var micBusy = false
    private val audio by lazy { context.getSystemService(Context.AUDIO_SERVICE) as AudioManager }
    /** A volume HA asked to try (the Voice tab's test), used for the next playback only. */
    private var testVolume: Int? = null
    /** Recorded audio is sent as silence until then, so the listening tone isn't heard as speech. */
    @Volatile private var muteUntil = 0L
    /**
     * HA has the conversation (kaptain/voice/start answered). Until then the microphone
     * thread keeps what it records instead of sending it: words said straight after the
     * wake word would otherwise be lost, and audio sent before the start made HA refuse
     * it and the tablet stop recording altogether.
     */
    @Volatile private var streamOpen = false
    /** Audio recorded before [streamOpen], in order. Microphone thread only. */
    private val pending = ArrayDeque<ByteArray>()
    private var tones: ToneGenerator? = null

    override fun update(config: TabletConfig) {
        val wasOn = this.config.voiceEnabled
        val volumeChanged = config.voiceVolume != this.config.voiceVolume
        this.config = config
        if (wasOn && !config.voiceEnabled) cancel()
        if (config.voiceEnabled && volumeChanged) applyVolume(config.voiceVolume)
        ensureMicrophone() // Starts or (by itself) ends wake word listening.
    }

    /** Start a conversation now (microphone button, HA's listen). */
    override fun talk() {
        followUps = 0
        listen(followUp = false)
    }

    /** [followUp]: listening again after an answer; HA ends it quietly if nobody speaks. */
    private fun listen(followUp: Boolean) {
        if (!config.voiceEnabled || recording) return
        if (!hasMicrophone()) {
            setPhase("error", context.getString(R.string.voice_no_microphone))
            main.postDelayed(idleLater, 4000)
            return
        }
        stopPlayer()
        main.removeCallbacks(idleLater)
        continueAfterAnswer = false
        answeredLocally = null
        answerToPlay = false
        playingAnswer = false
        stoppedByUser = false
        lastHeard = ""
        setPhase("listening", null)
        streamOpen = false
        // HA older than 0.19.0 refuses the follow_up flag: send it only when HA knows it.
        core.voiceStart(null, followUp && config.voiceFollowUp != null) { ok ->
            streamOpen = ok
            main.post {
                if (ok) startRecording() else {
                    setPhase("error", context.getString(R.string.voice_unavailable))
                    main.postDelayed(idleLater, 4000)
                }
            }
        }
    }

    override fun stopSpeaking() {
        if (!speaking) return
        Log.i(TAG, "answer stopped")
        val then = afterPlay
        continueAfterAnswer = false // Stopping means: no follow-up question either.
        stoppedByUser = true
        stopPlayer()
        then?.invoke()
    }

    /** One message from HA about the conversation (see the integration's assist_satellite.py). */
    override fun onEvent(event: JSONObject) {
        when (event.optString("event")) {
            "listen" -> talk()
            "volume" -> {
                testVolume = event.optInt("volume").coerceIn(0, 100)
                applyVolume(testVolume)
            }
            "stop" -> {
                stopRecording()
                if (phase == "listening") setPhase("processing", null)
            }
            "stt" -> {
                lastHeard = event.optString("text")
                setPhase("processing", withHeard(""))
            }
            "answer_text" -> {
                // The answer as the assistant writes it: shown live under what was heard.
                if (phase == "processing" || phase == "responding") {
                    setPhase("responding", withHeard(event.optString("text")))
                }
            }
            "response" -> {
                continueAfterAnswer = event.optBoolean("continue_conversation")
                answeredLocally = if (event.has("local") && !event.isNull("local")) event.optBoolean("local") else null
                answerToPlay = true
                setPhase("responding", withHeard(event.optString("text")))
            }
            "play" -> {
                playingAnswer = true
                play(listOf(event.optString("url")), onSound = { core.voicePlaying() }) { answered() }
            }
            "announce" -> {
                stopRecording()
                main.removeCallbacks(idleLater)
                setPhase("responding", event.optString("text").takeIf { it.isNotBlank() })
                val urls = listOfNotNull(event.optString("preannounce").takeIf { it.isNotBlank() && it != "null" }, event.optString("url"))
                play(urls) {
                    core.voicePlayed()
                    setPhase("idle", null)
                }
            }
            "error" -> {
                stopRecording()
                answerToPlay = false
                setPhase("error", event.optString("message").takeIf { it.isNotBlank() } ?: context.getString(R.string.voice_unavailable))
                main.postDelayed(idleLater, 5000)
            }
            "end" -> {
                stopRecording()
                if (phase == "listening") {
                    // A follow-up where nobody spoke (or HA ended before hearing anything).
                    setPhase("idle", null)
                    return
                }
                // Without an answer to play the conversation is over; otherwise it ends when played.
                if (!playingAnswer && phase != "error") {
                    answerToPlay = false
                    main.postDelayed(idleLater, if (phase == "responding") 4000 else 1500)
                }
            }
        }
    }

    override fun state(into: JSONObject) {
        if (!config.voiceEnabled) return
        val words = JSONArray()
        models().forEach { m ->
            words.put(JSONObject().put("id", m.id).put("wake_word", m.wakeWord).put("trained_languages", JSONArray(m.languages)))
        }
        val voice = JSONObject().put("state", phase).put("wake_words", words)
            .put("volume", currentVolume())
        val errors = core.customWakeWords.errors
        if (errors.isNotEmpty()) {
            voice.put("wake_word_errors", JSONArray(errors.map { (id, error) -> JSONObject().put("id", id).put("error", error) }))
        }
        if (micBusy) voice.put("microphone", "busy")
        into.put("voice", voice)
    }

    override fun wakeWordsChanged() {
        // The microphone thread picks up a new or changed model by itself; report the list.
        core.reportSoon()
    }

    private fun answered() {
        answerToPlay = false
        playingAnswer = false
        core.voicePlayed()
        // Listen again when the answer asks something. With "Keep listening" on, the
        // assistant decides: its agent by expecting a reply (continue_conversation; after
        // "thank you" it doesn't), and after a command Home Assistant carried out by itself
        // (no agent to decide) the tablet listens briefly for "and in the bedroom?". Only
        // after real words (a silent room can be heard as "."), at most a few times in a
        // row, and not after an answer that was stopped.
        val asked = continueAfterAnswer && followUps < MAX_FOLLOW_UPS
        val agentWantsMore = if (answeredLocally == false) continueAfterAnswer else true
        val keep = config.voiceFollowUp == true && !stoppedByUser && agentWantsMore && followUps < MAX_KEPT_LISTENING
        if (config.voiceEnabled && Frames.isSpeech(lastHeard) && (asked || keep)) {
            followUps++
            listen(followUp = true)
        } else {
            main.postDelayed(idleLater, 3000)
        }
    }

    private fun cancel() {
        stopRecording()
        stopPlayer()
        setPhase("idle", null)
    }

    /** What was heard (in quotes) above the answer, so both stay on screen. */
    private fun withHeard(answer: String): String? = heardAndAnswer(lastHeard, answer)

    private fun setPhase(phase: String, text: String?) {
        val changed = this.phase != phase
        this.phase = phase
        if (changed) cue(phase)
        core.onVoicePhase(phase, text)
        if (changed) core.reportSoon()
    }

    /**
     * A short tone when the tablet starts listening, and a softer one once it has heard
     * you and works on the answer, so the wait doesn't feel like nothing is happening.
     */
    private fun cue(phase: String) {
        if (!config.voiceEnabled || !config.voiceSounds) return
        val (tone, ms) = when (phase) {
            "listening" -> ToneGenerator.TONE_PROP_BEEP to LISTEN_TONE_MS
            "processing" -> ToneGenerator.TONE_PROP_ACK to THINK_TONE_MS
            else -> return
        }
        if (phase == "listening") muteUntil = SystemClock.elapsedRealtime() + ms + TONE_ECHO_MS
        try {
            val generator = tones ?: ToneGenerator(AudioManager.STREAM_MUSIC, TONE_VOLUME).also { tones = it }
            generator.startTone(tone, ms)
        } catch (e: RuntimeException) {
            Log.w(TAG, "tone failed: ${e.javaClass.simpleName}")
        }
    }

    // ---- Microphone (its own thread) ---------------------------------------------------

    private fun hasMicrophone() =
        ContextCompat.checkSelfPermission(context, Manifest.permission.RECORD_AUDIO) == PackageManager.PERMISSION_GRANTED

    // One microphone thread does both jobs (Android 8 allows one recorder at a time): while
    // the tablet is idle with a wake word chosen it feeds the wake word engine; during a
    // conversation it sends the audio to HA. It runs only while one of them is wanted.

    /** Wake word listening is wanted: Voice on, a wake word chosen, permission, no conversation. */
    private fun wakeWanted() = config.voiceEnabled && config.voiceWakeWord != null && hasMicrophone()

    /** "Stop" is listened for: the setting is on and an answer or announcement plays. */
    private fun stopWanted() = speaking && config.voiceEnabled && config.voiceStopWord && stopModel != null && hasMicrophone()

    /** The wake word interrupts an answer: "Keep listening after an answer" is on and a wake word chosen. */
    private fun bargeInWanted() = speaking && config.voiceFollowUp == true && wakeWanted()

    private fun startRecording() {
        recording = true
        ensureMicrophone()
    }

    private fun stopRecording() {
        recording = false
    }

    /** Start the microphone thread if anything needs it. Main thread. */
    private fun ensureMicrophone() {
        if (recorder?.isAlive == true) return
        if (!recording && !wakeWanted() && !stopWanted()) return
        recorder = Thread({ record() }, "kaptain-voice").apply { start() }
    }

    private fun record() {
        val minBuffer = AudioRecord.getMinBufferSize(SAMPLE_RATE, AudioFormat.CHANNEL_IN_MONO, AudioFormat.ENCODING_PCM_16BIT)
        // 40 ms: HA hears the end of speech sooner than with larger chunks. Sent as binary
        // messages that cost no reply; with an older HA as base64 JSON.
        val chunk = ShortArray(SAMPLE_RATE / 25)
        val record = try {
            @Suppress("MissingPermission")
            AudioRecord(MediaRecorder.AudioSource.VOICE_RECOGNITION, SAMPLE_RATE, AudioFormat.CHANNEL_IN_MONO,
                AudioFormat.ENCODING_PCM_16BIT, maxOf(minBuffer, chunk.size * 4))
        } catch (e: Exception) {
            null
        }
        if (record == null || record.state != AudioRecord.STATE_INITIALIZED) {
            // Usually another app (an assistant's wake word) holds the microphone.
            Log.w(TAG, "microphone unavailable")
            record?.release()
            val wasRecording = recording
            recording = false
            main.post {
                micBusy = true
                core.reportSoon()
                if (wasRecording) {
                    setPhase("error", context.getString(R.string.voice_microphone_busy))
                    main.postDelayed(idleLater, 5000)
                }
            }
            return
        }
        main.post { if (micBusy) { micBusy = false; core.reportSoon() } }
        var detector: MicroWakeWord? = null
        var detectorModel: MicroWakeWord.Model? = null
        var detectorFor: String? = null
        var stopDetector: MicroWakeWord? = null
        var streamStarted = 0L
        try {
            record.startRecording()
            val bytes = ByteArray(chunk.size * 2)
            while (recording || wakeWanted() || stopWanted()) {
                val read = record.read(chunk, 0, chunk.size)
                if (read <= 0) continue
                if (recording) {
                    if (streamStarted == 0L) streamStarted = SystemClock.elapsedRealtime()
                    if (SystemClock.elapsedRealtime() - streamStarted > MAX_RECORD_MS) {
                        recording = false
                        core.voiceAudioEnd()
                        continue
                    }
                    val muted = SystemClock.elapsedRealtime() < muteUntil
                    for (i in 0 until read) {
                        val sample = if (muted) 0 else chunk[i].toInt()
                        bytes[i * 2] = (sample and 0xFF).toByte()
                        bytes[i * 2 + 1] = (sample shr 8 and 0xFF).toByte()
                    }
                    if (!streamOpen) {
                        // HA hasn't taken the conversation yet: keep the audio for it.
                        if (pending.size < MAX_PENDING_CHUNKS) pending.addLast(bytes.copyOf(read * 2))
                        continue
                    }
                    // HA answers an error (or the send fails) once it stops listening: stop then.
                    while (pending.isNotEmpty()) {
                        val early = pending.removeFirst()
                        core.voiceAudio(early, early.size) { ok -> if (!ok) recording = false }
                    }
                    core.voiceAudio(bytes, read * 2) { ok -> if (!ok) recording = false }
                    continue
                }
                pending.clear()
                streamStarted = 0L
                val samples = if (read == chunk.size) chunk else chunk.copyOf(read)
                // The wake word's detector. A custom model can arrive, change or go away
                // while listening, and the sensitivity can change: follow them. While an
                // answer plays the microphone hears the tablet's own voice, so the wake
                // word (which interrupts it) must be one step surer; switching also starts
                // idle listening afresh after the answer, without its last words in mind.
                fun wakeDetector(): MicroWakeWord? {
                    val wanted = config.voiceWakeWord
                    val model = models().firstOrNull { it.id == wanted }
                    val sensitivity = config.voiceWakeSensitivity.let { if (speaking) MicroWakeWord.stricter(it) else it }
                    val key = "$wanted/$sensitivity"
                    if (key != detectorFor || model !== detectorModel) {
                        detector?.close()
                        detector = model?.let { m ->
                            runCatching { m.open(context, sensitivity) }.onFailure { Log.w(TAG, "wake word model failed: ${it.javaClass.simpleName}") }.getOrNull()
                        }
                        detectorFor = key
                        detectorModel = model
                    }
                    return detector
                }
                if (speaking) {
                    // An answer plays: listen for "stop" (on the device; nothing is sent).
                    if (stopWanted()) {
                        val s = stopDetector ?: stopModel?.let { m ->
                            runCatching { m.open(context) }.onFailure { Log.w(TAG, "stop model failed: ${it.javaClass.simpleName}") }.getOrNull()
                        }?.also { stopDetector = it }
                        if (s != null && s.processAudio(samples)) {
                            s.reset()
                            main.post { stopSpeaking() }
                            continue
                        }
                    }
                    // With "Keep listening" on, the wake word interrupts the answer and
                    // starts a new question right away.
                    if (bargeInWanted()) {
                        val d = wakeDetector()
                        if (d != null && d.processAudio(samples)) {
                            d.reset()
                            val heard = detectorModel?.wakeWord
                            streamOpen = false
                            recording = true // Keep the microphone for the question that starts now.
                            main.post { bargeIn(heard) }
                        }
                    }
                    continue
                }
                stopDetector?.reset()
                // Idle: listen for the wake word, but not while an answer shows.
                val d = wakeDetector() ?: continue
                if (d.processAudio(samples) && phase == "idle") {
                    d.reset()
                    val heard = detectorModel?.wakeWord
                    streamOpen = false
                    recording = true // Keep the microphone for the conversation that starts now.
                    main.post { onWakeWord(heard) }
                }
            }
        } catch (e: Exception) {
            Log.w(TAG, "microphone failed: ${e.javaClass.simpleName}")
        } finally {
            recording = false
            detector?.close()
            stopDetector?.close()
            try { record.stop() } catch (_: Exception) {}
            record.release()
            // The wake word may have been turned on or off meanwhile.
            main.postDelayed({ ensureMicrophone() }, 500)
        }
    }

    /** The wake word was heard while an answer played: stop it and start a new question. Main thread. */
    private fun bargeIn(wakeWord: String?) {
        if (!speaking) {
            // The answer ended meanwhile (and a follow-up may be listening already).
            if (phase == "listening") return
            if (phase != "idle" && phase != "responding") { recording = false; return }
        } else {
            Log.i(TAG, "answer interrupted by the wake word")
            val then = afterPlay
            continueAfterAnswer = false // A new question instead of a follow-up.
            stoppedByUser = true
            stopPlayer()
            then?.invoke() // Tells HA the answer is done.
        }
        onWakeWord(wakeWord)
    }

    /** The wake word was heard: start a conversation, sending HA what was said. Main thread. */
    private fun onWakeWord(wakeWord: String?) {
        stopPlayer()
        main.removeCallbacks(idleLater)
        followUps = 0
        continueAfterAnswer = false
        answeredLocally = null
        stoppedByUser = false
        answerToPlay = false
        playingAnswer = false
        lastHeard = ""
        setPhase("listening", null)
        // After a wake word people go straight on ("Capitão, acende a luz"): don't blank
        // the start of the question for the tone. The tone is too short for HA to take it
        // as the start of speech.
        muteUntil = 0L
        core.voiceStart(wakeWord) { ok ->
            streamOpen = ok
            if (!ok) {
                recording = false
                main.post {
                    setPhase("error", context.getString(R.string.voice_unavailable))
                    main.postDelayed(idleLater, 4000)
                }
            }
        }
    }

    // ---- Playback ----------------------------------------------------------------------

    // DefaultLoadControl's buffer sizes are marked unstable API in Media3.
    @androidx.annotation.OptIn(markerClass = [UnstableApi::class])
    /** [onSound] runs once, when the first sound plays (the voice log times the wait until then). */
    private fun play(urls: List<String>, onSound: (() -> Unit)? = null, onDone: () -> Unit) {
        stopPlayer()
        var called = false
        val done = {
            if (!called) {
                called = true
                speaking = false
                afterPlay = null
                onDone()
            }
        }
        afterPlay = done
        speaking = true
        ensureMicrophone() // Listens for "stop" while it plays, when that is on.
        applyVolume(testVolume ?: config.voiceVolume)
        testVolume = null
        val items = urls.mapNotNull { absolute(it) }.map { MediaItem.fromUri(it) }
        if (items.isEmpty()) return done()
        // ExoPlayer starts once a quarter second is buffered; Android's MediaPlayer waits
        // for much more of a streamed answer (often seconds) before it plays anything.
        val exo = try {
            ExoPlayer.Builder(context)
                .setLoadControl(DefaultLoadControl.Builder()
                    .setBufferDurationsMs(START_BUFFER_MS * 4, 30_000, START_BUFFER_MS, START_BUFFER_MS * 2)
                    .build())
                .build()
        } catch (e: RuntimeException) {
            Log.w(TAG, "playback failed: ${e.javaClass.simpleName}")
            return done()
        }
        player = exo
        var finished = false
        fun finish() {
            if (finished) return
            finished = true
            if (player === exo) player = null
            exo.release()
            done()
        }
        exo.setAudioAttributes(AudioAttributes.Builder()
            .setUsage(C.USAGE_ASSISTANT)
            .setContentType(C.AUDIO_CONTENT_TYPE_SPEECH)
            .build(), false)
        var sounded = false
        exo.addListener(object : Player.Listener {
            override fun onIsPlayingChanged(isPlaying: Boolean) {
                if (isPlaying && !sounded && player === exo) {
                    sounded = true
                    onSound?.invoke()
                }
            }

            override fun onPlaybackStateChanged(state: Int) {
                if (state == Player.STATE_ENDED) finish()
            }

            override fun onPlayerError(error: PlaybackException) {
                // Skip what can't be played (a chime that failed to load) and go on.
                Log.w(TAG, "playback failed: ${error.errorCodeName}")
                if (exo.hasNextMediaItem()) {
                    exo.seekToNextMediaItem()
                    exo.prepare()
                    exo.play()
                } else {
                    finish()
                }
            }
        })
        exo.setMediaItems(items)
        exo.prepare()
        exo.play()
    }

    /** Set the volume answers play at (they use the media stream), in percent; null: leave it. */
    private fun applyVolume(percent: Int?) {
        if (percent == null) return
        val max = audio.getStreamMaxVolume(AudioManager.STREAM_MUSIC)
        try {
            audio.setStreamVolume(AudioManager.STREAM_MUSIC, Math.round(percent * max / 100f), 0)
        } catch (e: SecurityException) {
            Log.w(TAG, "volume not changed: ${e.message}")
        }
        core.reportSoon()
    }

    private fun currentVolume(): Int {
        val max = audio.getStreamMaxVolume(AudioManager.STREAM_MUSIC).coerceAtLeast(1)
        return Math.round(audio.getStreamVolume(AudioManager.STREAM_MUSIC) * 100f / max)
    }

    private fun stopPlayer() {
        speaking = false
        val p = player ?: return
        player = null
        try { p.stop() } catch (_: Exception) {}
        p.release()
    }

    /** HA sends paths ("/api/tts_proxy/...") or full URLs. */
    private fun absolute(url: String): String? {
        if (url.isBlank()) return null
        if (url.startsWith("http://") || url.startsWith("https://")) return url
        val base = core.settings.baseUrl ?: return null
        return if (url.startsWith("/")) base + url else "$base/$url"
    }

    companion object {
        /** The card's text: what was heard in quotes, then the answer; null when both are blank. */
        fun heardAndAnswer(heard: String, answer: String): String? = listOfNotNull(
            heard.trim().takeIf { it.isNotEmpty() }?.let { "“$it”" },
            answer.trim().takeIf { it.isNotEmpty() },
        ).joinToString("\n").takeIf { it.isNotEmpty() }

        private const val TAG = "KaptainVoice"
        const val SAMPLE_RATE = 16_000
        private const val MAX_RECORD_MS = 30_000L
        /** Audio kept while HA takes the conversation: at most 5 s of 40 ms chunks. */
        private const val MAX_PENDING_CHUNKS = 125
        private const val MAX_FOLLOW_UPS = 2
        /** Follow-ups in a row with "Keep listening after an answer" on. */
        private const val MAX_KEPT_LISTENING = 10
        /** How much of an answer is buffered before it starts to play. */
        private const val START_BUFFER_MS = 250
        private const val LISTEN_TONE_MS = 120
        private const val THINK_TONE_MS = 80
        /** How long after the tone ends the room may still echo it into the microphone. */
        private const val TONE_ECHO_MS = 60
        private const val TONE_VOLUME = 60
    }
}

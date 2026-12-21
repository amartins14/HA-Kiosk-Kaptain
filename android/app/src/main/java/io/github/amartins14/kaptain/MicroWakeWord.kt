package io.github.amartins14.kaptain

import android.content.Context
import java.io.Closeable
import java.io.File
import java.nio.ByteBuffer
import java.nio.ByteOrder
import org.json.JSONObject

/**
 * Wake word detector: audio features, TensorFlow Lite Micro inference and sliding-window
 * detection in one native engine (cpp/, from the Home Assistant Android app, Apache-2.0;
 * see cpp/NOTICE.md). Audio is 16-bit PCM mono at 16 kHz, fed in order. Not thread-safe.
 */
class MicroWakeWord(
    modelBuffer: ByteBuffer,
    featureStepSizeMs: Int,
    probabilityCutoff: Float,
    slidingWindowSize: Int,
) : Closeable {

    private var handle: Long = 0

    init {
        require(modelBuffer.isDirect) { "model must be a direct buffer" }
        System.loadLibrary("microwakeword")
        handle = nativeCreate(modelBuffer, 16_000, featureStepSizeMs, probabilityCutoff, slidingWindowSize)
        check(handle != 0L) { "wake word engine failed to start" }
    }

    /** True when the wake word was heard in these samples (call [reset] afterwards). */
    fun processAudio(samples: ShortArray): Boolean = handle != 0L && nativeProcessAudio(handle, samples)

    fun reset() {
        if (handle != 0L) nativeReset(handle)
    }

    override fun close() {
        if (handle != 0L) {
            nativeDestroy(handle)
            handle = 0
        }
    }

    /**
     * A wake word model: shipped in assets/wakeword (a .json description and its .tflite),
     * or a custom one added in Home Assistant and downloaded to [file] (see CustomWakeWords).
     */
    class Model(
        val id: String, val wakeWord: String, val languages: List<String>, val cutoff: Float, val stepMs: Int, val window: Int,
        private val folder: String = WAKE_WORDS,
        val file: File? = null,
        /** The custom model file's SHA-256 (hex); null for built-in models. */
        val checksum: String? = null,
    ) {
        /** A detector for this model, as sure before it fires as [sensitivity] asks (see [tuned]). */
        fun open(context: Context, sensitivity: String = "normal"): MicroWakeWord {
            val bytes = file?.readBytes() ?: context.assets.open("$folder/$id.tflite").use { it.readBytes() }
            val buffer = ByteBuffer.allocateDirect(bytes.size).order(ByteOrder.nativeOrder()).put(bytes)
            buffer.rewind()
            val (c, w) = tuned(cutoff, window, sensitivity)
            return MicroWakeWord(buffer, stepMs, c, w)
        }
    }

    companion object {
        const val WAKE_WORDS = "wakeword"
        /** "Stop", heard while an answer plays (ESPHome's stop model); never a wake word. */
        const val STOP_WORDS = "stopword"

        /** Wake sensitivities, most to least easily woken (the setting voice.wake_sensitivity). */
        val SENSITIVITIES = listOf("normal", "low", "lowest")

        /** One step less sensitive than [sensitivity] (the lowest stays lowest). */
        fun stricter(sensitivity: String): String =
            SENSITIVITIES.getOrNull(SENSITIVITIES.indexOf(sensitivity).coerceAtLeast(0) + 1) ?: SENSITIVITIES.last()

        /**
         * The cutoff and sliding window a detector uses for [sensitivity]. Normal: the model's
         * own (or a custom word's chosen cutoff). Low: halfway from the cutoff to certainty,
         * held one step longer; lowest: three quarters of the way, two steps longer. A false
         * wake is usually a brief, half-sure match, so both remove most of them while a
         * clearly spoken wake word still passes.
         */
        fun tuned(cutoff: Float, window: Int, sensitivity: String): Pair<Float, Int> = when (sensitivity) {
            "low" -> (cutoff + (1f - cutoff) * 0.5f) to window + 1
            "lowest" -> (cutoff + (1f - cutoff) * 0.75f) to window + 2
            else -> cutoff to window
        }

        /** The models this app can listen for: the .json descriptions in assets/[folder]. */
        fun models(context: Context, folder: String = WAKE_WORDS): List<Model> = (context.assets.list(folder) ?: emptyArray())
            .filter { it.endsWith(".json") }
            .sorted()
            .mapNotNull { name ->
                runCatching {
                    val json = JSONObject(context.assets.open("$folder/$name").use { it.readBytes().decodeToString() })
                    val micro = json.getJSONObject("micro")
                    val languages = json.optJSONArray("trained_languages")
                    Model(
                        id = name.removeSuffix(".json"),
                        wakeWord = json.getString("wake_word"),
                        languages = (0 until (languages?.length() ?: 0)).map { languages!!.getString(it) },
                        cutoff = micro.getDouble("probability_cutoff").toFloat(),
                        stepMs = micro.getInt("feature_step_size"),
                        window = micro.getInt("sliding_window_size"),
                        folder = folder,
                    )
                }.getOrNull()
            }

        @JvmStatic private external fun nativeCreate(model: ByteBuffer, sampleRate: Int, stepMs: Int, cutoff: Float, window: Int): Long
        @JvmStatic private external fun nativeProcessAudio(handle: Long, samples: ShortArray): Boolean
        @JvmStatic private external fun nativeReset(handle: Long)
        @JvmStatic private external fun nativeDestroy(handle: Long)
    }
}

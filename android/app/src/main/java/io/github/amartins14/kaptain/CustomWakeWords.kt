package io.github.amartins14.kaptain

import android.content.Context
import android.util.Base64
import android.util.Log
import org.json.JSONArray
import org.json.JSONObject
import java.io.File
import java.security.MessageDigest
import java.util.concurrent.CountDownLatch
import java.util.concurrent.Executors
import java.util.concurrent.TimeUnit
import java.util.concurrent.atomic.AtomicReference

/**
 * Custom wake words: microWakeWord models added on the panel's Voice tab (see the
 * integration's wake_words.py). HA sends the list (id, name, settings, checksum); the
 * tablet downloads each model it lacks, checks it, keeps it in its own storage and tries
 * to load it. Only models that load are offered as wake words; the rest are reported with
 * the reason. Models no longer in the list are deleted.
 *
 * Downloads run one at a time on this class's own thread.
 */
class CustomWakeWords(private val context: Context) {

    /** One model as HA lists it. */
    data class Entry(
        val id: String, val wakeWord: String, val languages: List<String>,
        val cutoff: Float, val stepMs: Int, val window: Int, val sha256: String,
    )

    private val dir = File(context.filesDir, "wakeword_custom")
    private val worker = Executors.newSingleThreadExecutor()
    /** The models ready to listen for. */
    @Volatile var models: List<MicroWakeWord.Model> = emptyList()
        private set
    /** Models that could not be downloaded or loaded: id to reason. */
    @Volatile var errors: Map<String, String> = emptyMap()
        private set
    /** Runs (on this class's thread) after [models] or [errors] changed. */
    @Volatile var onChange: (() -> Unit)? = null

    init {
        worker.execute {
            models = stored().mapNotNull { (entry, file) -> if (sha256(file.readBytes()) == entry.sha256) model(entry, file) else null }
            onChange?.invoke()
        }
    }

    /**
     * Make the stored models match HA's [catalog]. [download] asks HA for one model and
     * calls back with the result (or null).
     */
    fun sync(catalog: JSONArray, download: (id: String, done: (JSONObject?) -> Unit) -> Unit) {
        worker.execute {
            try {
                syncNow(catalog, download)
            } catch (e: Exception) {
                Log.w(TAG, "wake word sync failed: ${e.javaClass.simpleName}")
            }
        }
    }

    private fun syncNow(catalog: JSONArray, download: (String, (JSONObject?) -> Unit) -> Unit) {
        val wanted = parseCatalog(catalog)
        dir.mkdirs()
        // Forget what HA no longer lists.
        val keep = wanted.map { it.id }.toSet()
        dir.listFiles()?.forEach { f -> if (f.nameWithoutExtension !in keep) f.delete() }

        val previous = models.associateBy { it.id }
        val ready = mutableListOf<MicroWakeWord.Model>()
        val failed = mutableMapOf<String, String>()
        for (entry in wanted) {
            val file = File(dir, "${entry.id}.tflite")
            if (!file.exists() || sha256(file.readBytes()) != entry.sha256) {
                val bytes = fetch(entry, download)
                if (bytes == null) {
                    failed[entry.id] = "could not be downloaded"
                    continue
                }
                val tmp = File(dir, "${entry.id}.tflite.tmp")
                tmp.writeBytes(bytes)
                if (!tmp.renameTo(file)) {
                    tmp.delete()
                    failed[entry.id] = "could not be saved"
                    continue
                }
            }
            File(dir, "${entry.id}.json").writeText(toJson(entry).toString())
            // Unchanged: keep the same model, so a detector listening with it keeps running.
            val same = previous[entry.id]?.takeIf {
                it.checksum == entry.sha256 && it.cutoff == entry.cutoff && it.stepMs == entry.stepMs && it.window == entry.window
            }
            val model = same ?: model(entry, file)
            if (same == null && !loads(model)) {
                failed[entry.id] = "could not be loaded (not a microWakeWord model this app can run)"
                continue
            }
            ready.add(model)
        }
        models = ready
        errors = failed
        onChange?.invoke()
    }

    private fun fetch(entry: Entry, download: (String, (JSONObject?) -> Unit) -> Unit): ByteArray? {
        val result = AtomicReference<JSONObject?>(null)
        val done = CountDownLatch(1)
        download(entry.id) { reply ->
            result.set(reply)
            done.countDown()
        }
        if (!done.await(DOWNLOAD_SECONDS, TimeUnit.SECONDS)) return null
        val b64 = result.get()?.optJSONObject("result")?.optString("model")?.takeIf { it.isNotEmpty() } ?: return null
        val bytes = try {
            Base64.decode(b64, Base64.DEFAULT)
        } catch (e: IllegalArgumentException) {
            return null
        }
        if (sha256(bytes) != entry.sha256) {
            Log.w(TAG, "wake word ${entry.id}: checksum mismatch")
            return null
        }
        return bytes
    }

    private fun loads(model: MicroWakeWord.Model): Boolean = runCatching { model.open(context).close() }
        .onFailure { Log.w(TAG, "wake word ${model.id} failed to load: ${it.javaClass.simpleName}") }
        .isSuccess

    private fun stored(): List<Pair<Entry, File>> = (dir.listFiles() ?: emptyArray())
        .filter { it.name.endsWith(".json") }
        .sortedBy { it.name }
        .mapNotNull { json ->
            val entry = runCatching { parseEntry(JSONObject(json.readText())) }.getOrNull() ?: return@mapNotNull null
            val file = File(dir, "${entry.id}.tflite")
            if (file.exists()) entry to file else null
        }

    private fun model(entry: Entry, file: File) = MicroWakeWord.Model(
        id = entry.id, wakeWord = entry.wakeWord, languages = entry.languages, cutoff = entry.cutoff,
        stepMs = entry.stepMs, window = entry.window, file = file, checksum = entry.sha256,
    )

    companion object {
        private const val TAG = "KaptainWakeWords"
        private const val DOWNLOAD_SECONDS = 60L
        private val ID = Regex("^[a-z0-9_]{1,40}$")
        private val SHA256 = Regex("^[0-9a-f]{64}$")
        /** At most this many custom models (HA allows 10). */
        private const val MAX = 10

        /** The valid entries of HA's list, in order. */
        fun parseCatalog(catalog: JSONArray): List<Entry> =
            (0 until catalog.length()).mapNotNull { i -> catalog.optJSONObject(i)?.let(::parseEntry) }
                .distinctBy { it.id }
                .take(MAX)

        /** One entry of HA's list, or null when it is not one this app can use. */
        fun parseEntry(json: JSONObject): Entry? {
            val id = json.optString("id").takeIf { ID.matches(it) } ?: return null
            val name = json.optString("wake_word").trim().takeIf { it.isNotEmpty() && it.length <= 64 } ?: return null
            val sha = json.optString("sha256").takeIf { SHA256.matches(it) } ?: return null
            val cutoff = json.optDouble("probability_cutoff", Double.NaN).takeIf { it > 0 && it <= 1 } ?: return null
            val step = json.optInt("feature_step_size", 0).takeIf { it in 5..40 } ?: return null
            val window = json.optInt("sliding_window_size", 0).takeIf { it in 1..100 } ?: return null
            val languages = json.optJSONArray("trained_languages")
                ?.let { arr -> (0 until arr.length()).map { arr.optString(it) }.filter { it.isNotEmpty() } } ?: emptyList()
            return Entry(id, name, languages, cutoff.toFloat(), step, window, sha)
        }

        fun toJson(entry: Entry): JSONObject = JSONObject()
            .put("id", entry.id).put("wake_word", entry.wakeWord).put("trained_languages", JSONArray(entry.languages))
            .put("probability_cutoff", entry.cutoff.toDouble()).put("feature_step_size", entry.stepMs)
            .put("sliding_window_size", entry.window).put("sha256", entry.sha256)

        fun sha256(bytes: ByteArray): String =
            MessageDigest.getInstance("SHA-256").digest(bytes).joinToString("") { "%02x".format(it) }
    }
}

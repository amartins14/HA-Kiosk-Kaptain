package io.github.amartins14.kaptain

import org.json.JSONArray
import org.json.JSONObject
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Test

class CustomWakeWordsTest {

    private val sha = "a".repeat(64)

    private fun entry(id: String = "kaptain") = JSONObject()
        .put("id", id).put("wake_word", "Kaptain").put("trained_languages", JSONArray(listOf("en")))
        .put("probability_cutoff", 0.9).put("feature_step_size", 10).put("sliding_window_size", 5)
        .put("sha256", sha).put("size", 61440).put("default_cutoff", 0.9)

    @Test
    fun readsHaList() {
        val e = CustomWakeWords.parseEntry(entry())!!
        assertEquals("kaptain", e.id)
        assertEquals("Kaptain", e.wakeWord)
        assertEquals(listOf("en"), e.languages)
        assertEquals(0.9f, e.cutoff)
        assertEquals(10, e.stepMs)
        assertEquals(5, e.window)
        // What is stored on the tablet reads back the same.
        assertEquals(e, CustomWakeWords.parseEntry(CustomWakeWords.toJson(e)))
    }

    @Test
    fun skipsEntriesItCannotUse() {
        assertNull(CustomWakeWords.parseEntry(entry("../evil")))
        assertNull(CustomWakeWords.parseEntry(entry().put("sha256", "nope")))
        assertNull(CustomWakeWords.parseEntry(entry().put("probability_cutoff", 1.5)))
        assertNull(CustomWakeWords.parseEntry(entry().put("sliding_window_size", 0)))
        assertNull(CustomWakeWords.parseEntry(entry().put("wake_word", " ")))
        val list = JSONArray().put(entry()).put(entry()).put("junk").put(entry("hey_kaptain"))
        assertEquals(listOf("kaptain", "hey_kaptain"), CustomWakeWords.parseCatalog(list).map { it.id })
    }

    @Test
    fun checksumIsLowercaseHex() {
        assertEquals("e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855", CustomWakeWords.sha256(ByteArray(0)))
    }
}

package io.github.amartins14.kaptain

import org.json.JSONObject
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

class BridgeMessagesTest {

    private val base = "https://ha.example.com:8123"

    @Test
    fun trustsOnlyTheTopDocumentOnTheHaOrigin() {
        assertTrue(BridgeMessages.isTrusted(true, base, base))
        assertTrue(BridgeMessages.isTrusted(true, "https://ha.example.com", "https://ha.example.com:443"))
        assertFalse("same-origin child frame", BridgeMessages.isTrusted(false, base, base))
        assertFalse("other origin", BridgeMessages.isTrusted(true, "https://evil.example.com:8123", base))
        assertFalse("other scheme", BridgeMessages.isTrusted(true, "http://ha.example.com:8123", base))
        assertFalse("other port", BridgeMessages.isTrusted(true, "https://ha.example.com", base))
        assertFalse("sandboxed document", BridgeMessages.isTrusted(true, "null", base))
        assertFalse("no dashboard shown", BridgeMessages.isTrusted(true, base, null))
    }

    @Test
    fun parsesTheFrontendsRequests() {
        val get = BridgeMessages.parse("""{"id":3,"method":"getExternalAuth","payload":"{\"callback\":\"cb\",\"force\":true}"}""")!!
        assertEquals(3, get.id)
        assertEquals(BridgeMessages.Method.GET_AUTH, get.method)
        assertTrue(get.payload.getBoolean("force"))
        val revoke = BridgeMessages.parse("""{"id":4,"method":"revokeExternalAuth","payload":"{\"callback\":\"cb\"}"}""")
        assertEquals(BridgeMessages.Method.REVOKE_AUTH, revoke!!.method)
    }

    @Test
    fun ignoresWhatItDoesNotUnderstand() {
        listOf(null, "", "[]", "{}", """{"id":1,"method":"other","payload":"{}"}""",
            """{"method":"getExternalAuth","payload":"{}"}""", """{"id":1,"method":"getExternalAuth"}""",
            """{"id":1,"method":"getExternalAuth","payload":"x"}""",
        ).forEach { assertNull(it, BridgeMessages.parse(it)) }
    }

    @Test
    fun answersCarryTheRequestId() {
        val ok = JSONObject(BridgeMessages.result(7, true, JSONObject().put("access_token", "t").put("expires_in", 60)))
        assertEquals(7, ok.getInt("id"))
        assertTrue(ok.getBoolean("success"))
        assertEquals("t", ok.getJSONObject("data").getString("access_token"))
        assertFalse(JSONObject(BridgeMessages.result(8, false)).has("data"))
    }

    @Test
    fun busAnswersOnlyConfigGet() {
        val bus = JSONObject(BridgeMessages.busReply(JSONObject("""{"id":1,"type":"config/get"}"""))!!).getJSONObject("bus")
        assertEquals(1, bus.getInt("id"))
        assertEquals("result", bus.getString("type"))
        assertFalse(bus.getJSONObject("result").getBoolean("hasSettingsScreen"))
        assertNull(BridgeMessages.busReply(JSONObject("""{"id":1,"type":"haptic"}""")))
        assertNull(BridgeMessages.busReply(JSONObject("""{"type":"config/get"}""")))
    }
}

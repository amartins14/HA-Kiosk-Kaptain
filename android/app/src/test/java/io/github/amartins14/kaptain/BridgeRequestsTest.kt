package io.github.amartins14.kaptain

import org.json.JSONObject
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test
import java.io.IOException

/** Who gets an answer from the bridge, with the worker and main thread stepped by hand. */
class BridgeRequestsTest {

    private val base = "https://ha.example.com:8123"
    private var shownBase: String? = base
    private var token: () -> Pair<String, Long> = { "secret" to 60L }
    private var tokenRequests = 0
    private var signOuts = 0
    private var sessionsEnded = 0
    private val worker = ArrayDeque<() -> Unit>()
    private val main = ArrayDeque<() -> Unit>()

    private val requests = BridgeRequests(
        trustedBase = { shownBase },
        accessToken = { tokenRequests++; token() },
        signOut = { signOuts++ },
        onSessionEnded = { sessionsEnded++ },
        onMain = { main.add(it) },
        onWorker = { worker.add(it) },
    )

    private fun runWorker() { while (worker.isNotEmpty()) worker.removeFirst()() }
    private fun runMain() { while (main.isNotEmpty()) main.removeFirst()() }

    /** One loaded document, with the answers sent to its own reply channel. */
    private inner class Document(val isMainFrame: Boolean = true, val origin: String = base) {
        val answers = mutableListOf<JSONObject>()
        fun ask(method: String, id: Int = 1) = requests.handle(
            isMainFrame, origin,
            JSONObject().put("id", id).put("method", method).put("payload", """{"callback":"cb"}""").toString(),
        ) { answers.add(JSONObject(it)) }
    }

    @Test
    fun theDashboardGetsItsToken() {
        val page = Document()
        page.ask("getExternalAuth", id = 5)
        runWorker()
        runMain()
        val answer = page.answers.single()
        assertEquals(5, answer.getInt("id"))
        assertTrue(answer.getBoolean("success"))
        assertEquals("secret", answer.getJSONObject("data").getString("access_token"))
        assertEquals(60, answer.getJSONObject("data").getInt("expires_in"))
        assertEquals(0, sessionsEnded)
    }

    @Test
    fun theDashboardCanLogOut() {
        val page = Document()
        page.ask("revokeExternalAuth")
        runWorker()
        runMain()
        assertEquals(1, signOuts)
        assertTrue(page.answers.single().getBoolean("success"))
        assertEquals(1, sessionsEnded)
    }

    @Test
    fun childFramesAndOtherOriginsAreIgnored() {
        val outsiders = listOf(
            Document(isMainFrame = false),
            Document(isMainFrame = false, origin = "https://other.example.com"),
            Document(origin = "https://other.example.com"),
            Document(origin = "null"),
        )
        for (page in outsiders) {
            listOf("getExternalAuth", "revokeExternalAuth").forEach { page.ask(it) }
        }
        assertTrue("nothing may even be queued", worker.isEmpty() && main.isEmpty())
        assertEquals(0, tokenRequests + signOuts + sessionsEnded)
        assertTrue(outsiders.all { it.answers.isEmpty() })
    }

    @Test
    fun nothingIsAnsweredWhileNoDashboardIsShown() {
        shownBase = null
        val page = Document()
        page.ask("getExternalAuth")
        page.ask("revokeExternalAuth")
        assertTrue(worker.isEmpty())
        assertTrue(page.answers.isEmpty())
    }

    @Test
    fun aTokenIsDiscardedWhenTheDashboardIsLeftBeforeTheAnswer() {
        for (next in listOf(null, "https://other.example.com")) {
            shownBase = base
            val page = Document()
            page.ask("getExternalAuth")
            runWorker()        // The token is ready...
            shownBase = next   // ...but the app went to sign-in, or to another HA.
            runMain()
            assertTrue("$next", page.answers.isEmpty())
        }
        assertEquals(2, tokenRequests)
    }

    /** That WebView closes the old document's channel is checked in ExternalAuthBridgeTest. */
    @Test
    fun aReplacementDocumentNeverGetsTheEarlierDocumentsAnswer() {
        val old = Document()
        old.ask("getExternalAuth")
        val new = Document()  // Same address, so the app still shows a trusted dashboard.
        runWorker()
        runMain()
        assertTrue(new.answers.isEmpty())
        assertEquals(1, old.answers.size)

        new.ask("getExternalAuth")
        runWorker()
        runMain()
        assertEquals(1, new.answers.size)
        assertEquals(1, old.answers.size)
    }

    @Test
    fun failuresAreRefusedAndOnlyAnExpiredSessionEndsIt() {
        val page = Document()
        token = { throw IOException("offline") }
        page.ask("getExternalAuth")
        runWorker()
        runMain()
        assertEquals(0, sessionsEnded)
        token = { throw TokenManager.SessionExpired() }
        page.ask("getExternalAuth")
        runWorker()
        runMain()
        assertEquals(1, sessionsEnded)
        assertEquals(2, page.answers.size)
        page.answers.forEach {
            assertFalse(it.getBoolean("success"))
            assertFalse(it.has("data"))
        }
    }
}

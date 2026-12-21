package io.github.amartins14.kaptain

import org.json.JSONObject

/**
 * Decides who the external auth bridge answers, and with what. ExternalAuthBridge connects
 * it to the WebView; there are no Android types here, so plain JVM unit tests cover it.
 */
class BridgeRequests(
    /** The HA address while the dashboard is shown, else null. Called on the main thread. */
    private val trustedBase: () -> String?,
    private val accessToken: (force: Boolean) -> Pair<String, Long>,
    private val signOut: () -> Unit,
    private val onSessionEnded: () -> Unit,
    private val onMain: (() -> Unit) -> Unit,
    private val onWorker: (() -> Unit) -> Unit,
) {
    /** Runs on the main thread. [reply] must reach only the document that sent [message]. */
    fun handle(isMainFrame: Boolean, sourceOrigin: String, message: String?, reply: (String) -> Unit) {
        val base = trustedBase()
        if (!BridgeMessages.isTrusted(isMainFrame, sourceOrigin, base)) return
        val request = BridgeMessages.parse(message) ?: return
        // The dashboard may have been left while the worker was busy: check again.
        val answer = { success: Boolean, data: JSONObject? ->
            onMain { if (trustedBase() == base) reply(BridgeMessages.result(request.id, success, data)) }
        }
        when (request.method) {
            BridgeMessages.Method.GET_AUTH -> onWorker {
                try {
                    val (token, expiresIn) = accessToken(request.payload.optBoolean("force", false))
                    answer(true, JSONObject().put("access_token", token).put("expires_in", expiresIn))
                } catch (e: TokenManager.SessionExpired) {
                    answer(false, null)
                    onMain(onSessionEnded)
                } catch (e: Exception) {
                    answer(false, null)
                }
            }
            BridgeMessages.Method.REVOKE_AUTH -> onWorker {
                // The user chose "Log out" in HA. Respect it: drop the session and return to setup.
                signOut()
                answer(true, null)
                onMain(onSessionEnded)
            }
            BridgeMessages.Method.BUS -> BridgeMessages.busReply(request.payload)?.let(reply)
        }
    }
}

package io.github.amartins14.kaptain

import org.json.JSONObject

/**
 * What the external auth bridge accepts and answers. No Android types, so the rules are
 * covered by plain JVM unit tests. The page's side is assets/external-app.js.
 */
object BridgeMessages {

    enum class Method { GET_AUTH, REVOKE_AUTH, BUS }

    data class Request(val id: Int, val method: Method, val payload: JSONObject)

    /**
     * Only the top document, on exactly the origin of [trustedBase], may use the bridge.
     * [trustedBase] is null while no dashboard is shown (setup and sign-in).
     */
    fun isTrusted(isMainFrame: Boolean, sourceOrigin: String, trustedBase: String?): Boolean =
        isMainFrame && trustedBase != null && HaUrls.sameOrigin(sourceOrigin, trustedBase)

    /** Returns null for anything the bridge does not understand. */
    fun parse(message: String?): Request? = try {
        val json = JSONObject(message ?: "")
        val method = when (json.getString("method")) {
            "getExternalAuth" -> Method.GET_AUTH
            "revokeExternalAuth" -> Method.REVOKE_AUTH
            "externalBus" -> Method.BUS
            else -> null
        }
        method?.let { Request(json.getInt("id"), it, JSONObject(json.getString("payload"))) }
    } catch (e: Exception) {
        null
    }

    fun result(id: Int, success: Boolean, data: JSONObject? = null): String =
        JSONObject().put("id", id).put("success", success).apply { if (data != null) put("data", data) }.toString()

    /** The answer to a message on HA's external bus, or null when it needs none. */
    fun busReply(message: JSONObject): String? {
        if (message.optString("type") != "config/get") return null
        val id = message.optInt("id", -1)
        if (id < 0) return null
        val config = JSONObject()
            .put("hasSettingsScreen", false)
            .put("canWriteTag", false)
            .put("hasExoPlayer", false)
            .put("canCommissionMatter", false)
            .put("canImportThreadCredentials", false)
            .put("hasAssist", false)
        val response = JSONObject()
            .put("id", id)
            .put("type", "result")
            .put("success", true)
            .put("result", config)
        return JSONObject().put("bus", response).toString()
    }
}

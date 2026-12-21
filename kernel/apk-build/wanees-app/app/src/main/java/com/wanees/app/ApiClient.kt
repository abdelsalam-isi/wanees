package com.wanees.app

import org.json.JSONArray
import org.json.JSONObject
import java.io.BufferedReader
import java.io.InputStreamReader
import java.net.HttpURLConnection
import java.net.URL
import java.net.URLEncoder

/**
 * Client for the Wanees device API (wanees/device_api.py on the kernel,
 * mounted on the public webhook door :3102).
 *
 * Contract (proven in apk-build/proofs/run_device_api_proof.py, 15/15):
 *   POST /api/pair/redeem          {code, device_name} -> {ok, token, device_id, user_id}
 *   GET  /api/device/status        Bearer -> {ok, user_id, device_id}
 *   POST /api/device/chat          Bearer {text} -> {ok, task_id, status, reply, cards, wall_ms}
 *   GET  /api/device/cards         Bearer -> {ok, cards:[{id, action, reason, status, ...}]}
 *   POST /api/device/cards/decide  Bearer {card_id, decision} -> {ok, card, execution}
 *   GET  /api/device/memory?q=     Bearer -> {ok, facts:[{key, value}], count}
 *   GET  /health                   -> {ok:true}
 *
 * All calls are synchronous — invoke from a background thread.
 */
class ApiClient(private val baseUrl: String, private val token: String?) {

    data class Result(val status: Int, val json: JSONObject) {
        val ok: Boolean get() = json.optBoolean("ok", false)
        val error: String get() = json.optString("error", "")
    }

    private fun request(
        method: String,
        path: String,
        body: JSONObject? = null,
        readTimeoutMs: Int = 30_000,
    ): Result {
        val url = URL(baseUrl.trimEnd('/') + path)
        val conn = url.openConnection() as HttpURLConnection
        conn.requestMethod = method
        conn.connectTimeout = 15_000
        conn.readTimeout = readTimeoutMs
        conn.setRequestProperty("Accept", "application/json")
        if (!token.isNullOrEmpty()) {
            conn.setRequestProperty("Authorization", "Bearer $token")
        }
        if (body != null) {
            conn.doOutput = true
            conn.setRequestProperty("Content-Type", "application/json")
            conn.outputStream.use { it.write(body.toString().toByteArray(Charsets.UTF_8)) }
        }
        val status = conn.responseCode
        val stream = if (status in 200..299) conn.inputStream else conn.errorStream
        val text = stream?.let {
            BufferedReader(InputStreamReader(it, Charsets.UTF_8)).use { r -> r.readText() }
        } ?: ""
        conn.disconnect()
        val json = try {
            if (text.isBlank()) JSONObject() else JSONObject(text)
        } catch (e: Exception) {
            JSONObject().put("ok", false).put("error", "bad response: ${text.take(120)}")
        }
        return Result(status, json)
    }

    fun health(): Result = request("GET", "/health")

    fun pairRedeem(code: String, deviceName: String): Result =
        request(
            "POST", "/api/pair/redeem",
            JSONObject().put("code", code.trim().uppercase()).put("device_name", deviceName),
        )

    fun deviceStatus(): Result = request("GET", "/api/device/status")

    /** One chat turn. Live turns take ~20s; heavy delegations longer. */
    fun chat(text: String): Result =
        request(
            "POST", "/api/device/chat",
            JSONObject().put("text", text),
            readTimeoutMs = 300_000,
        )

    fun cards(): Result = request("GET", "/api/device/cards")

    fun decide(cardId: String, approved: Boolean): Result =
        request(
            "POST", "/api/device/cards/decide",
            JSONObject()
                .put("card_id", cardId)
                .put("decision", if (approved) "approved" else "denied"),
            readTimeoutMs = 120_000,
        )

    fun memory(query: String): Result {
        val q = URLEncoder.encode(query, "UTF-8")
        return request("GET", "/api/device/memory?q=$q")
    }

    /** Proactive deliveries (Wanees messages first). Claimed once. */
    fun outbox(): Result = request("GET", "/api/device/outbox")

    companion object {
        fun cardsOf(json: JSONObject): JSONArray = json.optJSONArray("cards") ?: JSONArray()
        fun factsOf(json: JSONObject): JSONArray = json.optJSONArray("facts") ?: JSONArray()
    }
}

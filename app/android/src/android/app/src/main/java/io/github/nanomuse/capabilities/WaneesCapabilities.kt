package io.github.nanomuse.capabilities

import android.Manifest
import android.app.AppOpsManager
import android.content.Context
import android.content.pm.PackageManager
import android.os.Build
import androidx.core.content.ContextCompat
import com.openminis.app.accessibility.MinisAccessibilityService
import com.openminis.app.offload.MinisNotificationListenerService
import java.security.MessageDigest
import org.json.JSONArray
import org.json.JSONObject

/**
 * Wanees: what this phone can do for the brain, in one registry.
 *
 * The metadata (Arabic names, parameters, permissions, gating) lives in
 * assets/capabilities.json, the same file the brain's app map is built from;
 * this object loads it, binds each entry to its handler in
 * [WaneesDeviceTools], and answers the hub contract:
 *
 *  - the hello carries `capabilities` with live permission states;
 *  - `call{capabilities}` returns the list again, plus the screens map;
 *  - `call{device_tool}` {tool_id, args, turn_id} runs one tool and answers
 *    `{ok, data}` or `{ok:false, error_ar}` — never silence;
 *  - a gated tool runs only after an approval recorded through
 *    `call{approve}` for that exact tool, args and turn ([Approvals]).
 *
 * A unit test keeps the asset and the handler table in step: every entry
 * has a handler, every handler has an entry, and the screens mirror
 * [io.github.nanomuse.deeplink.WaneesScreens].
 */
object WaneesCapabilities {

    data class Param(val name: String, val type: String, val required: Boolean)

    data class Meta(
        val id: String,
        val nameAr: String,
        val descriptionAr: String,
        val params: List<Param>,
        val permission: String,
        val specialAccess: String?,
        val gated: Boolean,
    )

    data class ScreenMeta(
        val id: String,
        val nameAr: String,
        val deepLink: String,
        val purposeAr: String,
        val mainActions: List<String>,
    )

    /** Single-use approvals for gated tools, bound to tool + args + turn, five minutes each. */
    class Approvals(private val nowMs: () -> Long = { System.currentTimeMillis() }) {
        private val granted = HashMap<String, Long>()

        @Synchronized
        fun record(toolId: String, args: JSONObject, turnId: String) {
            prune()
            granted[key(toolId, args, turnId)] = nowMs() + TTL_MS
        }

        @Synchronized
        fun consume(toolId: String, args: JSONObject, turnId: String): Boolean {
            prune()
            val k = key(toolId, args, turnId)
            val expiry = granted.remove(k) ?: return false
            return nowMs() <= expiry
        }

        private fun prune() {
            val now = nowMs()
            granted.entries.removeIf { it.value < now }
            while (granted.size > 64) granted.remove(granted.keys.first())
        }

        private fun key(toolId: String, args: JSONObject, turnId: String): String {
            val material = toolId + "|" + canonical(args) + "|" + turnId
            return MessageDigest.getInstance("SHA-256").digest(material.toByteArray(Charsets.UTF_8))
                .joinToString("") { "%02x".format(it) }
        }

        companion object {
            const val TTL_MS = 5 * 60 * 1000L

            /** JSON with sorted keys, so the same args always hash the same. */
            fun canonical(value: Any?): String = when (value) {
                null, JSONObject.NULL -> "null"
                is JSONObject -> value.keys().asSequence().sorted()
                    .joinToString(",", "{", "}") { k -> JSONObject.quote(k) + ":" + canonical(value.opt(k)) }
                is JSONArray -> (0 until value.length()).joinToString(",", "[", "]") { canonical(value.opt(it)) }
                is String -> JSONObject.quote(value)
                else -> value.toString()
            }
        }
    }

    val approvals = Approvals()

    private val handlers: Map<String, (Context, JSONObject) -> JSONObject> = mapOf(
        "contacts.list" to WaneesDeviceTools::contactsList,
        "contacts.search" to WaneesDeviceTools::contactsSearch,
        "contacts.create" to WaneesDeviceTools::contactsCreate,
        "calendar.list" to WaneesDeviceTools::calendarList,
        "calendar.create" to WaneesDeviceTools::calendarCreate,
        "alarms.set" to WaneesDeviceTools::alarmsSet,
        "alarms.next" to WaneesDeviceTools::alarmsNext,
        "location.get" to WaneesDeviceTools::locationGet,
        "notifications.list" to WaneesDeviceTools::notificationsList,
        "notifications.post" to WaneesDeviceTools::notificationsPost,
        "sms.list" to WaneesDeviceTools::smsList,
        "sms.send" to WaneesDeviceTools::smsSend,
        "calls.log" to WaneesDeviceTools::callsLog,
        "calls.dial" to WaneesDeviceTools::callsDial,
        "media.list" to WaneesDeviceTools::mediaList,
        "apps.list" to WaneesDeviceTools::appsList,
        "apps.launch" to WaneesDeviceTools::appsLaunch,
        "device.info" to WaneesDeviceTools::deviceInfo,
        "clipboard.get" to WaneesDeviceTools::clipboardGet,
        "clipboard.set" to WaneesDeviceTools::clipboardSet,
        "usage.stats" to WaneesDeviceTools::usageStats,
        "flashlight.set" to WaneesDeviceTools::flashlightSet,
        "vibrate" to WaneesDeviceTools::vibrate,
        "screen.wake" to WaneesDeviceTools::screenWake,
        "screen.capture" to WaneesDeviceTools::screenCapture,
        "tts.speak" to WaneesDeviceTools::ttsSpeak,
        "camera.capture" to WaneesDeviceTools::cameraCapture,
        "open.url" to WaneesDeviceTools::openUrl,
        "screen.open" to WaneesDeviceTools::screenOpen,
        "chat.new" to { c, a -> WaneesDeviceTools.chatAction(c, a, "new_chat") },
        "chat.voice" to { c, a -> WaneesDeviceTools.chatAction(c, a, "voice_chat") },
        "chat.camera" to { c, a -> WaneesDeviceTools.chatAction(c, a, "camera_chat") },
        "files.list" to WaneesDeviceTools::filesList,
        "files.read" to WaneesDeviceTools::filesRead,
        "files.write" to WaneesDeviceTools::filesWrite,
        "browser.read" to ::browserRead,
        "browser.act" to ::browserAct,
        "screen.act" to ::screenAct,
    )

    /** Browser reads run directly; a page-changing action here is refused toward browser.act. */
    private fun browserRead(context: Context, args: JSONObject): JSONObject {
        val action = com.openminis.app.browser.BrowserAction.fromString(args.optString("action"))
            ?: throw WaneesDeviceTools.WaneesToolException("فعل متصفح غير معروف: ${args.optString("action")}")
        if (action in WaneesBrowserHub.mutating) {
            throw WaneesDeviceTools.WaneesToolException("الفعل ده بيغير الصفحة، استخدم browser.act بعد الموافقة")
        }
        return unwrap(kotlinx.coroutines.runBlocking { WaneesBrowserHub.run(context, args, "", approvalChecked = true) })
    }

    /** The dispatch already spent the approval for this exact call. */
    private fun browserAct(context: Context, args: JSONObject): JSONObject =
        unwrap(kotlinx.coroutines.runBlocking { WaneesBrowserHub.run(context, args, "", approvalChecked = true) })

    private fun screenAct(context: Context, args: JSONObject): JSONObject =
        unwrap(WaneesActHub.run(context, args))

    private fun unwrap(result: JSONObject): JSONObject {
        if (!result.optBoolean("ok")) {
            throw WaneesDeviceTools.WaneesToolException(result.optString("error_ar").ifBlank { "مقدرتش أنفذ الفعل" })
        }
        return result.optJSONObject("data") ?: JSONObject(result.toString()).apply { remove("ok") }
    }

    fun handlerIds(): Set<String> = handlers.keys

    // ── the registry file ────────────────────────────────────────────────

    @Volatile private var cachedMetas: List<Meta>? = null
    @Volatile private var cachedScreens: List<ScreenMeta>? = null

    fun metas(context: Context): List<Meta> {
        cachedMetas?.let { return it }
        val json = context.assets.open("capabilities.json").bufferedReader(Charsets.UTF_8).readText()
        return parseMetas(json).also { cachedMetas = it }
    }

    fun screens(context: Context): List<ScreenMeta> {
        cachedScreens?.let { return it }
        val json = context.assets.open("capabilities.json").bufferedReader(Charsets.UTF_8).readText()
        return parseScreens(json).also { cachedScreens = it }
    }

    fun parseMetas(json: String): List<Meta> {
        val arr = JSONObject(json).optJSONArray("capabilities") ?: return emptyList()
        return (0 until arr.length()).mapNotNull { i ->
            val o = arr.optJSONObject(i) ?: return@mapNotNull null
            val params = o.optJSONArray("params")?.let { p ->
                (0 until p.length()).mapNotNull { j ->
                    val po = p.optJSONObject(j) ?: return@mapNotNull null
                    Param(po.optString("name"), po.optString("type", "string"), po.optBoolean("required", false))
                }
            } ?: emptyList()
            Meta(
                id = o.optString("id"),
                nameAr = o.optString("name_ar"),
                descriptionAr = o.optString("description_ar"),
                params = params,
                permission = o.optString("permission", "none"),
                specialAccess = o.optString("special_access").takeIf { it.isNotBlank() },
                gated = o.optBoolean("gated", false),
            )
        }.filter { it.id.isNotBlank() }
    }

    fun parseScreens(json: String): List<ScreenMeta> {
        val arr = JSONObject(json).optJSONArray("screens") ?: return emptyList()
        return (0 until arr.length()).mapNotNull { i ->
            val o = arr.optJSONObject(i) ?: return@mapNotNull null
            val actions = o.optJSONArray("main_actions")?.let { a ->
                (0 until a.length()).map { a.optString(it) }
            } ?: emptyList()
            ScreenMeta(
                id = o.optString("id"),
                nameAr = o.optString("name_ar"),
                deepLink = o.optString("deep_link"),
                purposeAr = o.optString("purpose_ar"),
                mainActions = actions,
            )
        }.filter { it.id.isNotBlank() }
    }

    // ── permission states ────────────────────────────────────────────────

    /** "granted" or "denied", live: runtime permissions and the special accesses alike. */
    fun permissionState(context: Context, meta: Meta): String =
        if (permissionGranted(context, meta)) "granted" else "denied"

    fun permissionGranted(context: Context, meta: Meta): Boolean {
        when (meta.specialAccess) {
            "notification_listener" -> return MinisNotificationListenerService.isEnabled(context)
            "accessibility" -> return MinisAccessibilityService.getInstance() != null
            "usage_stats" -> return usageAccessGranted(context)
        }
        val perm = meta.permission
        if (perm.isBlank() || perm == "none") return true
        if (perm == Manifest.permission.POST_NOTIFICATIONS && Build.VERSION.SDK_INT < 33) return true
        if (perm == Manifest.permission.ACCESS_FINE_LOCATION) {
            return granted(context, Manifest.permission.ACCESS_FINE_LOCATION) ||
                granted(context, Manifest.permission.ACCESS_COARSE_LOCATION)
        }
        if (perm.startsWith("android.permission.READ_MEDIA_") && Build.VERSION.SDK_INT < 33) {
            return granted(context, Manifest.permission.READ_EXTERNAL_STORAGE)
        }
        return granted(context, perm)
    }

    private fun granted(context: Context, permission: String): Boolean =
        ContextCompat.checkSelfPermission(context, permission) == PackageManager.PERMISSION_GRANTED

    private fun usageAccessGranted(context: Context): Boolean {
        val appOps = context.getSystemService(Context.APP_OPS_SERVICE) as AppOpsManager
        val mode = if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.Q) {
            appOps.unsafeCheckOpNoThrow(AppOpsManager.OPSTR_GET_USAGE_STATS, android.os.Process.myUid(), context.packageName)
        } else {
            @Suppress("DEPRECATION") appOps.checkOpNoThrow(AppOpsManager.OPSTR_GET_USAGE_STATS, android.os.Process.myUid(), context.packageName)
        }
        return mode == AppOpsManager.MODE_ALLOWED
    }

    // ── hub payloads ─────────────────────────────────────────────────────

    private fun metaJson(context: Context, meta: Meta): JSONObject {
        val params = JSONArray()
        for (p in meta.params) {
            params.put(JSONObject().put("name", p.name).put("type", p.type).put("required", p.required))
        }
        val o = JSONObject()
            .put("id", meta.id)
            .put("name_ar", meta.nameAr)
            .put("description_ar", meta.descriptionAr)
            .put("params", params)
            .put("permission", meta.permission)
            .put("gated", meta.gated)
            .put("permission_state", permissionState(context, meta))
            // Wanees: the person's tool policy, so the brain knows before asking
            .put("policy", policyOf(meta.id))
        meta.specialAccess?.let { o.put("special_access", it) }
        return o
    }

    /** The hello's `capabilities`: every tool with its live permission state. */
    fun helloJson(context: Context): JSONArray {
        val out = JSONArray()
        for (meta in metas(context)) out.put(metaJson(context, meta))
        return out
    }

    /** The `call{capabilities}` answer: the tools again, plus the screens map. */
    fun capabilitiesJson(context: Context): JSONObject {
        val screens = JSONArray()
        for (s in screens(context)) {
            val actions = JSONArray()
            s.mainActions.forEach { actions.put(it) }
            screens.put(
                JSONObject().put("id", s.id).put("name_ar", s.nameAr).put("deep_link", s.deepLink)
                    .put("purpose_ar", s.purposeAr).put("main_actions", actions),
            )
        }
        return JSONObject().put("ok", true).put("capabilities", helloJson(context)).put("screens", screens)
    }

    // ── dispatch ─────────────────────────────────────────────────────────

    /** Wanees: capability → the offload tool whose settings level governs it. */
    private fun policyTool(toolId: String): String? = when {
        toolId.startsWith("contacts.") -> "contacts"
        toolId.startsWith("calendar.") -> "calendar"
        toolId == "location.get" -> "location"
        toolId.startsWith("clipboard.") -> "clipboard"
        toolId == "media.list" -> "photos"
        toolId.startsWith("alarms.") -> "alarm"
        toolId.startsWith("notifications.") -> "notification"
        toolId == "tts.speak" -> "speak"
        toolId == "device.info" -> "device_info"
        toolId == "screen.act" || toolId == "screen.capture" -> "a11y_cli"
        else -> null
    }

    /** Wanees: the settings policy for a tool: always allowed, ask first, or never. */
    fun policyOf(toolId: String): String {
        val tool = policyTool(toolId) ?: return "bypass"
        return when (com.openminis.app.offload.OffloadPermissionManager.getLevel(tool)) {
            com.openminis.app.offload.OffloadPermissionManager.PermissionLevel.BYPASS -> "bypass"
            com.openminis.app.offload.OffloadPermissionManager.PermissionLevel.ASK_ONCE -> "ask_once"
            com.openminis.app.offload.OffloadPermissionManager.PermissionLevel.NOT_ALLOWED -> "not_allowed"
        }
    }

    fun dispatch(context: Context, toolId: String, args: JSONObject, turnId: String): JSONObject {
        // Wanees: the person's tool policy binds the brain too: never means
        // never, ask-first means the approval card even for read tools
        when (policyOf(toolId)) {
            "not_allowed" -> return JSONObject().put("ok", false)
                .put("error_ar", "الأداة دي مقفولة من إعدادات أذونات الوكيل")
        }
        val askFirst = policyOf(toolId) == "ask_once"
        val effectiveMetas = metas(context).map { meta ->
            if (askFirst && meta.id == toolId && !meta.gated) meta.copy(gated = true) else meta
        }
        val runners = handlers.mapValues { (_, h) -> { a: JSONObject -> h(context, a) } }
        return dispatchCore(
            metas = effectiveMetas,
            handlers = runners,
            approvals = approvals,
            permissionGranted = { meta -> permissionGranted(context, meta) },
            toolId = toolId,
            args = args,
            turnId = turnId,
        )
    }

    /**
     * The contract in one place, pure enough to unit-test: unknown tool,
     * missing data, a denied permission, and a gated tool without its
     * approval all answer honestly in Arabic; a handler that throws answers
     * with its reason. Nothing is silent.
     */
    fun dispatchCore(
        metas: List<Meta>,
        handlers: Map<String, (JSONObject) -> JSONObject>,
        approvals: Approvals,
        permissionGranted: (Meta) -> Boolean,
        toolId: String,
        args: JSONObject,
        turnId: String,
    ): JSONObject {
        fun err(ar: String, extra: JSONObject = JSONObject()): JSONObject =
            JSONObject().put("ok", false).put("error_ar", ar).also { o -> extra.keys().forEach { o.put(it, extra.opt(it)) } }

        val meta = metas.firstOrNull { it.id == toolId }
            ?: return err("أداة غير معروفة: $toolId")
        val handler = handlers[toolId]
            ?: return err("الأداة دي مش مربوطة لسه: ${meta.nameAr}")
        for (p in meta.params) {
            if (!p.required) continue
            val v = args.opt(p.name)
            if (v == null || v == JSONObject.NULL || (v is String && v.isBlank())) {
                return err("ناقص بيانات لتنفيذ ${meta.nameAr}: ${p.name}")
            }
        }
        if (!permissionGranted(meta)) {
            return err("الإذن مش مفعّل لتنفيذ ${meta.nameAr}", JSONObject().put("permission_denied", true))
        }
        if (meta.gated && !approvals.consume(toolId, args, turnId)) {
            return err("محتاج موافقتك الأول قبل: ${meta.nameAr}", JSONObject().put("needs_approval", true))
        }
        return try {
            JSONObject().put("ok", true).put("data", handler(args))
        } catch (e: WaneesDeviceTools.WaneesToolException) {
            err(e.errorAr)
        } catch (e: SecurityException) {
            err("الإذن مش مفعّل لتنفيذ ${meta.nameAr}", JSONObject().put("permission_denied", true))
        } catch (e: Exception) {
            err("حصلت مشكلة وأنا بنفذ ${meta.nameAr}، جرب تاني")
        }
    }
}

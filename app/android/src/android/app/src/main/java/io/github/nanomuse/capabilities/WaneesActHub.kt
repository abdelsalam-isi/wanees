package io.github.nanomuse.capabilities

import android.accessibilityservice.AccessibilityService
import android.content.Context
import android.graphics.Path
import android.os.Build
import android.view.accessibility.AccessibilityNodeInfo
import com.openminis.app.accessibility.MinisAccessibilityService
import io.github.nanomuse.hands.Hands
import java.util.concurrent.atomic.AtomicBoolean
import org.json.JSONArray
import org.json.JSONObject

/**
 * Wanees: the server brain's fingers on this phone, one step at a time.
 * Runs only while the hands switch is on and the accessibility service is
 * enabled, through the gated screen.act capability, and stops the moment
 * the person taps stop. Every refusal says why in plain Arabic.
 */
object WaneesActHub {
    private val stopped = AtomicBoolean(false)

    /** Stop lands here: no further step runs until the next act clears it. */
    fun cancelAll() {
        stopped.set(true)
    }

    fun run(context: Context, args: JSONObject): JSONObject {
        if (!Hands.enabled(context)) {
            return refusal("التحكم في الشاشة مقفول من إعدادات وانيس، شغله من شاشة التحكم في الجهاز")
        }
        val svc = MinisAccessibilityService.getInstance()
            ?: return refusal("خدمة الوصول مش مفعلة على الموبايل")
        stopped.set(false)
        // Wanees: the hands screen shows its stop row while the brain is acting
        Hands.setActive(true)
        val kind = args.optString("kind").trim()
        return try {
            when (kind) {
                "tap" -> tap(svc, args, longPress = false)
                "long_press" -> tap(svc, args, longPress = true)
                "swipe" -> swipe(svc, args)
                "type" -> type(svc, args)
                "enter" -> enter(svc)
                "back" -> global(svc, AccessibilityService.GLOBAL_ACTION_BACK, "رجوع")
                "home" -> global(svc, AccessibilityService.GLOBAL_ACTION_HOME, "الشاشة الرئيسية")
                "recents" -> global(svc, AccessibilityService.GLOBAL_ACTION_RECENTS, "التطبيقات المفتوحة")
                "notifications" -> global(svc, AccessibilityService.GLOBAL_ACTION_NOTIFICATIONS, "الإشعارات")
                "screenshot" -> WaneesDeviceTools.screenCapture(context, args)
                "read_screen" -> readScreen(svc)
                else -> refusal("فعل شاشة غير معروف: $kind")
            }
        } catch (e: WaneesDeviceTools.WaneesToolException) {
            refusal(e.message ?: "مقدرتش أنفذ الفعل")
        } catch (e: Exception) {
            refusal("مقدرتش أنفذ الفعل: ${e.message ?: "خطأ غير معروف"}")
        } finally {
            Hands.setActive(false)
        }
    }

    private fun refusal(reason: String): JSONObject =
        JSONObject().put("ok", false).put("error_ar", reason)

    private fun ok(what: String, extra: JSONObject = JSONObject()): JSONObject =
        JSONObject().put("ok", true).put("data", extra.put("did", what))

    private fun tap(svc: MinisAccessibilityService, args: JSONObject, longPress: Boolean): JSONObject {
        if (stopped.get()) return refusal("اتوقف التحكم بناء على طلبك")
        val x = args.optDouble("x", -1.0).toFloat()
        val y = args.optDouble("y", -1.0).toFloat()
        if (x < 0 || y < 0) return refusal("ناقص مكان اللمس")
        val duration = if (longPress) args.optLong("duration_ms", 600) else 60L
        val path = Path().apply { moveTo(x, y) }
        val done = svc.dispatchSimpleGesture(path, 0, duration)
        return if (done) ok(if (longPress) "ضغطة طويلة" else "لمسة")
        else refusal("اللمسة متنفذتش على الشاشة")
    }

    private fun swipe(svc: MinisAccessibilityService, args: JSONObject): JSONObject {
        if (stopped.get()) return refusal("اتوقف التحكم بناء على طلبك")
        val x = args.optDouble("x", -1.0).toFloat()
        val y = args.optDouble("y", -1.0).toFloat()
        val x2 = args.optDouble("x2", -1.0).toFloat()
        val y2 = args.optDouble("y2", -1.0).toFloat()
        if (x < 0 || y < 0 || x2 < 0 || y2 < 0) return refusal("ناقص بداية السحب أو نهايته")
        val path = Path().apply { moveTo(x, y); lineTo(x2, y2) }
        val done = svc.dispatchSimpleGesture(path, 0, args.optLong("duration_ms", 300))
        return if (done) ok("سحب") else refusal("السحب متنفذش على الشاشة")
    }

    private fun focusedNode(svc: MinisAccessibilityService): AccessibilityNodeInfo? =
        svc.rootNodes().firstNotNullOfOrNull { root ->
            root.findFocus(AccessibilityNodeInfo.FOCUS_INPUT)
        }

    private fun type(svc: MinisAccessibilityService, args: JSONObject): JSONObject {
        if (stopped.get()) return refusal("اتوقف التحكم بناء على طلبك")
        val text = args.optString("text")
        if (text.isEmpty()) return refusal("ناقص النص اللي هيتكتب")
        val node = focusedNode(svc) ?: return refusal("مفيش خانة كتابة مفتوحة على الشاشة")
        return if (svc.setNodeText(node, text)) ok("كتابة النص")
        else refusal("مقدرتش أكتب في الخانة دي")
    }

    private fun enter(svc: MinisAccessibilityService): JSONObject {
        if (stopped.get()) return refusal("اتوقف التحكم بناء على طلبك")
        if (Build.VERSION.SDK_INT < 30) return refusal("زرار الإدخال مش متاح على نسخة الأندرويد دي")
        val node = focusedNode(svc) ?: return refusal("مفيش خانة كتابة مفتوحة على الشاشة")
        return if (node.performAction(AccessibilityNodeInfo.AccessibilityAction.ACTION_IME_ENTER.id)) ok("إدخال")
        else refusal("مقدرتش أضغط إدخال")
    }

    private fun global(svc: MinisAccessibilityService, action: Int, what: String): JSONObject {
        if (stopped.get()) return refusal("اتوقف التحكم بناء على طلبك")
        return if (svc.performGlobalAction(action)) ok(what) else refusal("مقدرتش أنفذ: $what")
    }

    /** What is on the screen, as words the brain can act on. */
    private fun readScreen(svc: MinisAccessibilityService): JSONObject {
        val items = JSONArray()
        val bounds = android.graphics.Rect()
        fun walk(node: AccessibilityNodeInfo, depth: Int) {
            if (depth > 12 || items.length() >= 120) return
            val text = node.text?.toString()?.trim().orEmpty()
            val desc = node.contentDescription?.toString()?.trim().orEmpty()
            if (text.isNotEmpty() || desc.isNotEmpty()) {
                node.getBoundsInScreen(bounds)
                items.put(
                    JSONObject()
                        .put("text", text.ifEmpty { desc })
                        .put("clickable", node.isClickable)
                        .put("x", bounds.centerX()).put("y", bounds.centerY()),
                )
            }
            for (i in 0 until node.childCount) {
                node.getChild(i)?.let { walk(it, depth + 1) }
            }
        }
        svc.rootNodes().forEach { walk(it, 0) }
        val (pkg, _) = svc.foregroundPackage()
        return ok("قراءة الشاشة", JSONObject().put("app", pkg ?: "").put("items", items))
    }
}

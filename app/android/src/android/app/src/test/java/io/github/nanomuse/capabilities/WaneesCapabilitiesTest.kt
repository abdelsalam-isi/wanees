package io.github.nanomuse.capabilities

import io.github.nanomuse.deeplink.WaneesScreens
import java.io.File
import org.json.JSONObject
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

/**
 * Wanees: the brain's contract with this phone, proven without a device:
 * dispatch reaches the handler, a gated tool without its approval is
 * refused, an unknown tool answers honestly, and the shipped registry file
 * and the handler table agree entry for entry.
 */
class WaneesCapabilitiesTest {

    private fun meta(id: String, gated: Boolean = false, params: List<WaneesCapabilities.Param> = emptyList()) =
        WaneesCapabilities.Meta(id, "اسم $id", "وصف $id", params, "none", null, gated)

    private fun dispatch(
        metas: List<WaneesCapabilities.Meta>,
        handlers: Map<String, (JSONObject) -> JSONObject>,
        approvals: WaneesCapabilities.Approvals = WaneesCapabilities.Approvals(),
        granted: Boolean = true,
        toolId: String,
        args: JSONObject = JSONObject(),
        turnId: String = "t1",
    ): JSONObject = WaneesCapabilities.dispatchCore(metas, handlers, approvals, { granted }, toolId, args, turnId)

    @Test
    fun `a known tool reaches its handler and returns its data`() {
        var seen: JSONObject? = null
        val r = dispatch(
            metas = listOf(meta("demo.echo", params = listOf(WaneesCapabilities.Param("text", "string", true)))),
            handlers = mapOf("demo.echo" to { a -> seen = a; JSONObject().put("echo", a.optString("text")) }),
            toolId = "demo.echo",
            args = JSONObject().put("text", "مرحبا"),
        )
        assertTrue(r.optBoolean("ok"))
        assertEquals("مرحبا", r.optJSONObject("data")?.optString("echo"))
        assertEquals("مرحبا", seen?.optString("text"))
    }

    @Test
    fun `an unknown tool answers honestly in Arabic`() {
        val r = dispatch(metas = emptyList(), handlers = emptyMap(), toolId = "nope.tool")
        assertFalse(r.optBoolean("ok"))
        assertTrue(r.optString("error_ar").contains("غير معروفة"))
    }

    @Test
    fun `a gated tool without approval is refused and never runs`() {
        var ran = false
        val r = dispatch(
            metas = listOf(meta("sms.send", gated = true)),
            handlers = mapOf("sms.send" to { _: JSONObject -> ran = true; JSONObject() }),
            toolId = "sms.send",
        )
        assertFalse(r.optBoolean("ok"))
        assertTrue(r.optBoolean("needs_approval"))
        assertFalse(ran)
    }

    @Test
    fun `an approval lets the gated tool run exactly once`() {
        val approvals = WaneesCapabilities.Approvals()
        val args = JSONObject().put("to", "0100").put("text", "سلام")
        approvals.record("sms.send", args, "t9")
        var runs = 0
        val handlers = mapOf("sms.send" to { _: JSONObject -> runs++; JSONObject().put("sent", true) })
        val metas = listOf(meta("sms.send", gated = true))
        val first = dispatch(metas, handlers, approvals, toolId = "sms.send", args = args, turnId = "t9")
        val second = dispatch(metas, handlers, approvals, toolId = "sms.send", args = args, turnId = "t9")
        assertTrue(first.optBoolean("ok"))
        assertFalse(second.optBoolean("ok"))
        assertTrue(second.optBoolean("needs_approval"))
        assertEquals(1, runs)
    }

    @Test
    fun `an approval for different args does not open the gate`() {
        val approvals = WaneesCapabilities.Approvals()
        approvals.record("sms.send", JSONObject().put("to", "0100").put("text", "أ"), "t9")
        val r = dispatch(
            metas = listOf(meta("sms.send", gated = true)),
            handlers = mapOf("sms.send" to { _: JSONObject -> JSONObject() }),
            approvals = approvals,
            toolId = "sms.send",
            args = JSONObject().put("to", "0100").put("text", "ب"),
            turnId = "t9",
        )
        assertFalse(r.optBoolean("ok"))
        assertTrue(r.optBoolean("needs_approval"))
    }

    @Test
    fun `a denied permission refuses before the approval is spent`() {
        val approvals = WaneesCapabilities.Approvals()
        val args = JSONObject()
        approvals.record("sms.send", args, "t9")
        val r = dispatch(
            metas = listOf(meta("sms.send", gated = true)),
            handlers = mapOf("sms.send" to { _: JSONObject -> JSONObject() }),
            approvals = approvals,
            granted = false,
            toolId = "sms.send",
            args = args,
            turnId = "t9",
        )
        assertFalse(r.optBoolean("ok"))
        assertTrue(r.optBoolean("permission_denied"))
        // the approval is still there for when the permission is granted
        assertTrue(approvals.consume("sms.send", args, "t9"))
    }

    @Test
    fun `missing required data is named, and a throwing handler answers with its reason`() {
        val missing = dispatch(
            metas = listOf(meta("demo.echo", params = listOf(WaneesCapabilities.Param("text", "string", true)))),
            handlers = mapOf("demo.echo" to { _: JSONObject -> JSONObject() }),
            toolId = "demo.echo",
        )
        assertFalse(missing.optBoolean("ok"))
        assertTrue(missing.optString("error_ar").contains("text"))

        val thrown = dispatch(
            metas = listOf(meta("demo.boom")),
            handlers = mapOf("demo.boom" to { _: JSONObject -> throw WaneesDeviceTools.WaneesToolException("سبب واضح") }),
            toolId = "demo.boom",
        )
        assertFalse(thrown.optBoolean("ok"))
        assertEquals("سبب واضح", thrown.optString("error_ar"))
    }

    @Test
    fun `the shipped registry and the handler table agree entry for entry`() {
        val asset = File("src/main/assets/capabilities.json")
        assertTrue("capabilities.json must ship in the APK assets", asset.isFile)
        val json = asset.readText(Charsets.UTF_8)
        val metas = WaneesCapabilities.parseMetas(json)
        assertTrue("registry must not be empty", metas.isNotEmpty())
        assertEquals("every registry entry has a handler", metas.map { it.id }.toSet(), WaneesCapabilities.handlerIds())
        for (m in metas) {
            assertTrue("Arabic name for ${m.id}", m.nameAr.isNotBlank())
            assertTrue("Arabic description for ${m.id}", m.descriptionAr.isNotBlank())
            assertTrue("permission for ${m.id}", m.permission.isNotBlank())
        }
        val gated = metas.filter { it.gated }.map { it.id }.toSet()
        assertTrue("sending SMS is gated", "sms.send" in gated)
        assertTrue("dialing is gated", "calls.dial" in gated)
        assertTrue("reading contacts is not gated", "contacts.list" !in gated)
    }

    @Test
    fun `the screens map mirrors the deep-link registry`() {
        val json = File("src/main/assets/capabilities.json").readText(Charsets.UTF_8)
        val screens = WaneesCapabilities.parseScreens(json)
        assertEquals(WaneesScreens.all.map { it.id }.toSet(), screens.map { it.id }.toSet())
        for (s in screens) {
            assertEquals("wanees://screen/${s.id}", s.deepLink)
            assertTrue("Arabic purpose for ${s.id}", s.purposeAr.isNotBlank())
            assertTrue("main actions for ${s.id}", s.mainActions.isNotEmpty())
            assertTrue("deep link resolves for ${s.id}", WaneesScreens.actionFor(s.id) !is com.openminis.app.deeplink.DeepLinkAction.Unknown)
        }
    }
}

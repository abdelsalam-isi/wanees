package io.github.nanomuse.capabilities

import android.content.Context
import com.openminis.app.MinisApp
import com.openminis.app.browser.BrowserAction
import com.openminis.app.browser.BrowserActionInput
import com.openminis.app.browser.BrowserTabPool
import io.github.nanomuse.browser.BrowserHandOver
import java.util.concurrent.ConcurrentHashMap
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.Job
import kotlinx.coroutines.SupervisorJob
import kotlinx.coroutines.async
import kotlinx.coroutines.withTimeoutOrNull
import org.json.JSONObject

/**
 * Wanees: the server brain's browser on this phone. Hub `browser` frames and
 * the browser.read / browser.act capabilities run the same tab pool the
 * in-app agent uses, so the person sees the page, the takeover button really
 * cancels in-flight work, and a hand_over really waits for their Done.
 * Read actions run directly; actions that change the page need the gated
 * approval first (browser.act, exact args, one use).
 */
object WaneesBrowserHub {
    private val scope = CoroutineScope(SupervisorJob() + Dispatchers.Main)
    private val jobs = ConcurrentHashMap.newKeySet<Job>()

    /** The chat's own pool, registered when the chat creates it, so server browsing shows in the sheet. */
    @Volatile var chatPool: BrowserTabPool? = null

    /** Actions that change the page or the browser state: approval first. */
    val mutating: Set<BrowserAction> = setOf(
        BrowserAction.CLICK, BrowserAction.TYPE, BrowserAction.EXECUTE_JS,
        BrowserAction.SET_COOKIES, BrowserAction.SET_USER_AGENT, BrowserAction.SET_VIEWPORT,
        BrowserAction.CLOSE_TAB, BrowserAction.SCROLL_AND_COLLECT,
    )

    fun pool(context: Context): BrowserTabPool =
        chatPool ?: (context.applicationContext as MinisApp).sharedBrowserTabPool

    /** Takeover and stop land here: in-flight server browsing is cancelled, not just unmarked. */
    fun cancelAll() {
        jobs.forEach { it.cancel() }
        jobs.clear()
    }

    suspend fun run(context: Context, args: JSONObject, turnId: String, approvalChecked: Boolean = false): JSONObject {
        val input = BrowserActionInput.parse(args.toString())
            ?: return JSONObject().put("ok", false).put("error_ar", "فعل متصفح غير معروف: ${args.optString("action")}")
        if (input.action in mutating && !approvalChecked &&
            !WaneesCapabilities.approvals.consume("browser.act", args, turnId)
        ) {
            return JSONObject().put("ok", false).put("needs_approval", true)
                .put("error_ar", "الفعل ده بيغير الصفحة ومحتاج موافقة الأول")
        }
        if (input.action == BrowserAction.HAND_OVER) return handOver(context, args)
        val job = scope.async {
            pool(context).execute(input, singleTab = true)
        }
        jobs.add(job)
        return try {
            val result = withTimeoutOrNull(120_000) { job.await() }
                ?: return JSONObject().put("ok", false).put("error_ar", "المتصفح اتأخر في الرد، جرب تاني")
            JSONObject()
                .put("ok", result.success)
                .put("text", result.text.take(20_000))
                .apply {
                    result.pageURL?.let { put("page_url", it) }
                    result.base64Image?.let { put("image_base64", it) }
                    result.imageFilePath?.let { put("image_path", it) }
                    result.fetchedFileName?.let { put("fetched_file", it) }
                    if (!result.success) put("error_ar", result.text.take(500))
                }
        } catch (e: kotlinx.coroutines.CancellationException) {
            JSONObject().put("ok", false).put("error_ar", "اتوقف التصفح بناء على طلبك")
        } catch (e: Exception) {
            JSONObject().put("ok", false).put("error_ar", "المتصفح مقدرش ينفذ الفعل: ${e.message ?: "خطأ غير معروف"}")
        } finally {
            jobs.remove(job)
        }
    }

    /** The page needs the person: notify them and wait for Done in the app. */
    private suspend fun handOver(context: Context, args: JSONObject): JSONObject {
        val reason = args.optString("reason").ifBlank { args.optString("text") }.trim()
            .ifBlank { "الصفحة محتاجة تدخلك" }
        val url = args.optString("url").trim()
        runCatching {
            WaneesDeviceTools.notificationsPost(
                context,
                JSONObject().put("title", "وانيس محتاجك في المتصفح").put("text", reason),
            )
        }
        val done = BrowserHandOver.wait(reason, url)
        return JSONObject().put("ok", true).put("done", done)
            .put("text", if (done) "الشخص خلص وكمل" else "الوقت خلص من غير ما يكمل")
    }
}

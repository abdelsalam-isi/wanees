package io.github.nanomuse.capabilities

import android.content.Context
import com.openminis.app.logging.AppLogger
import io.github.nanomuse.hub.Hub
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.SupervisorJob
import kotlinx.coroutines.launch
import org.json.JSONObject

/**
 * Wanees: what the person edits on the phone reaches the brain. MCP server
 * settings and the system files (SOUL, USER, memory, feed preferences) are
 * pushed to the brain device over the hub file.put action, so the server
 * brain works from the same configuration the phone shows. A push that
 * cannot leave is logged; the next edit tries again.
 */
object WaneesBrainSync {
    private const val TAG = "WaneesBrainSync"
    private val scope = CoroutineScope(SupervisorJob() + Dispatchers.IO)

    /** The brain: the online computer device that accepts files. */
    fun brainDeviceId(context: Context): String? {
        val me = Hub.deviceId(context)
        return Hub.devices.value.firstOrNull {
            it.id != me && it.isComputer && it.online && "file.put" in it.actions
        }?.id
    }

    fun putFileAsync(context: Context, path: String, text: String) {
        val appContext = context.applicationContext
        scope.launch {
            val brain = brainDeviceId(appContext)
            if (brain == null) {
                AppLogger.info(TAG, "no brain device online; $path will sync on the next edit")
                return@launch
            }
            runCatching {
                Hub.call(
                    to = brain,
                    action = "file.put",
                    args = JSONObject().put("path", path).put("data", text).put("force", true),
                    timeoutMs = 60_000L,
                )
            }.onSuccess {
                AppLogger.info(TAG, "synced $path to the brain")
            }.onFailure { e ->
                AppLogger.warning(TAG, "sync of $path failed: ${e.message}")
            }
        }
    }

    fun syncMcpServers(context: Context, serversJson: String) =
        putFileAsync(context, "wanees/mcp-servers.json", serversJson)

    fun syncSystemFile(context: Context, fileName: String, text: String) =
        putFileAsync(context, "wanees/memory/$fileName", text)
}

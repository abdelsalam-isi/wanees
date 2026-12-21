package com.openminis.app.tools

import android.content.Context
import com.openminis.app.data.model.AgentToolDefinition
import com.openminis.app.data.model.AgentToolParam
import com.openminis.app.sandbox.PRootKernel
import io.github.nanomuse.cloud.CloudExecClient
import io.github.nanomuse.sandbox.FeedSandboxScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.runBlocking
import org.json.JSONObject

object FileWriteTool {
    const val NAME = "file_write"

    fun definition(): AgentToolDefinition = AgentToolDefinition(
        name = NAME,
        description = "Write content to a file in the Wanees server workspace. Faster than shell_execute for writing files. Creates the file if it doesn't exist. Use append mode to add to existing files.",
        parameters = mapOf(
            "tool_title" to AgentToolParam("string", "A concise 5-10 word summary of what this tool call does, shown to the user (e.g. 'Create Python statistics script', 'Write configuration file'). Use the same language as the user."),
            "path" to AgentToolParam("string", "Absolute Linux path to write (e.g. /root/test.txt)"),
            "content" to AgentToolParam("string", "The text content to write to the file"),
            "append" to AgentToolParam("boolean", "If true, append to existing file instead of overwriting (default: false)"),
            "create_dirs" to AgentToolParam("boolean", "If true, create parent directories if they don't exist (default: false)"),
        ),
        required = listOf("tool_title", "path", "content"),
        propertyOrdering = listOf("tool_title", "path", "content", "append", "create_dirs"),
    )

    fun execute(argsJson: String, sessionId: String, context: Context): ToolExecutionResult {
        return try {
            val args = JSONObject(argsJson)
            val path = args.optString("path", "")
            val content = args.optString("content", "")
            val append = args.optBoolean("append", false)
            val toolTitle = args.optString("tool_title", NAME)

            if (path.isBlank()) {
                return ToolExecutionResult("Error: 'path' is required", false, toolTitle = toolTitle)
            }

            // nanoMuse: Feed is an app-owned feedback record exposed through a disposable mirror.
            if (FeedSandboxScope.isReadOnlyPath(path)) {
                return ToolExecutionResult(
                    FeedSandboxScope.writeError(path),
                    false,
                    toolTitle = toolTitle,
                )
            }

            // T219: read-only mount guard. Reject before opening so we don't
            // half-create files inside a Locked external mount and surface a
            // friendly hint pointing the user at Settings. Mirrors iOS
            // MountedFolderCoordinator.isLinuxPathUnderReadOnlyMount used by
            // AIChatViewModel.fileWrite (AIChatViewModel.swift:8333-8341).
            if (PRootKernel.isLinuxPathUnderReadOnlyMount(path)) {
                return ToolExecutionResult(
                    "Error: $path is inside a read-only mounted folder and cannot be modified. " +
                        "Toggle writability in Settings → Mount External Folders if this is a mistake.",
                    false, toolTitle = toolTitle,
                )
            }

            // Validate UTF-8
            try {
                content.toByteArray(Charsets.UTF_8)
            } catch (e: Exception) {
                return ToolExecutionResult("Error: Content is not valid UTF-8", false, toolTitle = toolTitle)
            }

            // nanoMuse: Slice 1.8 — the write lands in the server
            // workspace (parent dirs are created there, as before).
            // Mounted-folder paths are served phone-side by the same
            // client call, with the writability guard above.
            CloudExecClient.init(context)
            val bytes = try {
                runBlocking(Dispatchers.IO) {
                    CloudExecClient.writeText(path, sessionId, content, append)
                    CloudExecClient.stat(path, sessionId).size
                }
            } catch (e: CloudExecClient.CloudException) {
                return ToolExecutionResult(cloudError(e, path), false, toolTitle = toolTitle)
            }
            ToolExecutionResult("Wrote to $path ($bytes bytes)", true, toolTitle = toolTitle)
        } catch (e: Exception) {
            ToolExecutionResult("Error writing file: ${e.message}", false)
        }
    }

    private fun cloudError(e: CloudExecClient.CloudException, path: String): String = when (e.code) {
        "read_only" -> "Error: $path is read-only and cannot be modified"
        "blocked" -> "Error: $path is protected and cannot be written"
        "offline", "no_brain", "disconnected" -> "Error: the Wanees server is not reachable right now, so the file was not written. Try again when the connection is back."
        "too_large" -> "Error: content too large to write at once: $path"
        else -> "Error writing file: ${e.message}"
    }
}

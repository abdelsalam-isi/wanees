package com.openminis.app.sandbox

import android.content.Context
import android.util.Log
import io.github.nanomuse.cloud.CloudExecClient
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext

/**
 * Executes shell commands.
 *
 * // nanoMuse: Slice 1.8 cloud-only execution. Commands used to run
 * in the on-phone PRoot sandbox; they now run on the Wanees server
 * through [CloudExecClient] and only the output comes back.
 */
object ShellExecutor {

    private const val TAG = "ShellExecutor"
    private const val DEFAULT_TIMEOUT_MS = 600_000L // 10 minutes
    private const val SESSION_ID = "shell-executor"

    data class ShellResult(
        val output: String,
        val exitCode: Int,
        val durationMs: Long
    )

    /** Kept for callers that inspected the local process; there is none now. */
    @Volatile
    var currentProcess: Process? = null
        private set

    /**
     * Execute a command on the Wanees server.
     *
     * @param context Android context (kept for signature compatibility)
     * @param command Shell command string to execute
     * @param timeout Timeout in milliseconds (default 10 minutes)
     * @param environment Additional environment variables
     * @param lineCallback Called for each line of output (on IO dispatcher)
     * @return ShellResult with combined stdout+stderr, exit code, and duration
     */
    suspend fun execute(
        context: Context,
        command: String,
        timeout: Long = DEFAULT_TIMEOUT_MS,
        environment: Map<String, String> = emptyMap(),
        lineCallback: ((String) -> Unit)? = null
    ): ShellResult = withContext(Dispatchers.IO) {
        CloudExecClient.init(context)
        val startTime = System.currentTimeMillis()
        try {
            val r = CloudExecClient.shell(
                sessionId = SESSION_ID,
                command = command,
                timeoutMs = timeout,
                source = "agent",
                env = environment,
                lineCallback = lineCallback,
            )
            ShellResult(
                output = r.output.trimEnd(),
                exitCode = r.exitCode,
                durationMs = r.durationMs,
            )
        } catch (e: CloudExecClient.CloudException) {
            Log.w(TAG, "cloud shell unavailable: ${e.code}")
            ShellResult(
                output = "[Cloud shell unavailable: ${e.message}]",
                exitCode = 1,
                durationMs = System.currentTimeMillis() - startTime,
            )
        }
    }

    /** Stop the in-flight server command, if any. */
    fun destroyCurrent() {
        CloudExecClient.stopSession(SESSION_ID)
    }
}

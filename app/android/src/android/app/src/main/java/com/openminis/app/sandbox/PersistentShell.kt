package com.openminis.app.sandbox

import android.content.Context
import android.util.Log
import io.github.nanomuse.cloud.CloudExecClient

/**
 * A session's shell.
 *
 * // nanoMuse: Slice 1.8 cloud-only execution. This used to be a
 * long-lived PRoot process on the phone. Nothing runs on the phone
 * any more: each command runs on the Wanees server through
 * [CloudExecClient], and the session's working directory and
 * environment are carried between calls by the client, so callers
 * see the same persistent-shell behaviour (cd sticks, exports stick).
 * Shell state that lived inside the old process (functions, aliases,
 * background jobs) does not carry across commands.
 */
class PersistentShell(
    private val context: Context,
    private val sessionId: String,
    private val sessionBindMounts: Map<String, String>,  // linuxPath -> hostPath
) {

    companion object {
        private const val TAG = "PersistentShell"
    }

    /** The server shell is stateless per call; the session is always usable. */
    val isAlive: Boolean
        get() = true

    /** [diag] Read back the mount this shell was started with (frozen at boot). */
    fun debugBindMount(linuxPath: String): String? = sessionBindMounts[linuxPath]

    /**
     * Ensure the session can run commands. Idempotent.
     * // nanoMuse: the cloud shell needs no local process to start.
     */
    suspend fun ensureStarted() {
        CloudExecClient.init(context)
    }

    /** The last lines the old local shell printed before dying; cloud shells do not die. */
    fun deathTail(): String = ""

    /**
     * Run one command on the server.
     *
     * @return Pair of (combined output, exitCode)
     */
    suspend fun executeCommand(
        command: String,
        timeout: Long = 600_000L,
        lineCallback: ((String) -> Unit)? = null,
        // nanoMuse: who judged this command (see CloudExecClient.shell)
        source: String = "agent",
    ): Pair<String, Int> {
        return try {
            val r = CloudExecClient.shell(
                sessionId = sessionId,
                command = command,
                timeoutMs = timeout,
                source = source,
                lineCallback = lineCallback,
            )
            val out = when (r.status) {
                "blocked" -> r.stderr.ifBlank { r.output }
                "denied" -> "[Not run: approval was not given]"
                "expired" -> "[Not run: the approval card expired]"
                "cancelled" -> r.output + "\n[Stopped]"
                else -> r.output
            }
            out to r.exitCode
        } catch (e: CloudExecClient.CloudException) {
            Log.w(TAG, "cloud shell failed for $sessionId: ${e.code}")
            "[Cloud shell unavailable: ${e.message}]" to 1
        }
    }

    /**
     * Apply a full environment snapshot for this session: keys in
     * [previousKeys] that are absent from [env] are unset.
     * // nanoMuse: the snapshot now travels with each server call.
     */
    suspend fun applyEnvironment(
        env: Map<String, String>,
        previousKeys: Set<String> = emptySet(),
    ) {
        val current = LinkedHashMap(CloudExecClient.sessionEnvSnapshot(sessionId))
        for (k in previousKeys) {
            if (k !in env) current.remove(k)
        }
        current.putAll(env)
        CloudExecClient.setSessionEnv(sessionId, current)
    }

    fun stop() {
        CloudExecClient.stopSession(sessionId)
    }
}

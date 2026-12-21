package io.github.nanomuse.chat

import io.github.nanomuse.cloud.CloudExecClient
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.runBlocking
import java.security.MessageDigest

/**
 * Complete, recoverable tool payloads for [ContextTrimming].
 *
 * Slice 1.8 cloud-only execution: the payloads live in the session's
 * server workspace at [LINUX_BASE], where the agent's file_read can
 * reach them. A path is returned only after the server confirms the
 * write; on failure the caller keeps the full original payload.
 */
class ContextTrimStore(
    private val sessionId: String,
    // Wanees: Slice 1.8 test seam. The defaults talk to the server;
    // unit tests substitute an in-memory fake.
    private val statFn: suspend (String) -> CloudExecClient.StatOutcome? = { path ->
        runCatching { CloudExecClient.stat(path, sessionId) }.getOrNull()
    },
    private val readFn: suspend (String) -> ByteArray? = { path ->
        runCatching { CloudExecClient.readBytes(path, sessionId) }.getOrNull()
    },
    private val writeFn: suspend (String, ByteArray) -> Unit = { path, bytes ->
        CloudExecClient.writeBytes(path, sessionId, bytes)
    },
) {
    companion object {
        const val LINUX_BASE = "/var/minis/offloads/tools"
    }

    /** Returns a sandbox path only after its bytes reached the server. */
    fun write(spill: ContextTrimming.Spill): String? {
        return try {
            val bytes = spill.content.toByteArray(Charsets.UTF_8)
            val hash = MessageDigest.getInstance("SHA-256").digest(bytes)
            val digest = hash.joinToString("") { "%02x".format(it) }
            val extension = if (spill.kind == ContextTrimming.Kind.RESULT) "txt" else "json"
            // Never interpolate tool names, ids or the caller's cache key into a filename.
            val name = "nm-context-${spill.kind.name.lowercase()}-$digest.$extension"
            val linuxPath = "$LINUX_BASE/$name"
            runBlocking(Dispatchers.IO) {
                // Reuse only a verified copy: same size AND same bytes, so an
                // equal-length corruption is detected and replaced.
                val existing = statFn(linuxPath)
                val verified = existing != null && existing.exists &&
                    existing.size == bytes.size.toLong() &&
                    readFn(linuxPath)?.contentEquals(bytes) == true
                if (!verified) {
                    writeFn(linuxPath, bytes)
                }
            }
            linuxPath
        } catch (cancelled: CancellationException) {
            throw cancelled
        } catch (_: Exception) {
            // The caller keeps the full original payload when storage is unavailable.
            null
        }
    }
}

package com.openminis.app.webapp

import android.content.Context
import com.openminis.app.data.db.WebAppShortcutEntity
import com.openminis.app.data.repository.WebAppShortcutRepository
import com.openminis.app.sandbox.PRootKernel
import io.github.nanomuse.cloud.CloudExecClient
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.runBlocking
import java.io.File

/**
 * Resolve a stored web-app shortcut back to a host File the WebView
 * can serve. Returns null if the source no longer exists — caller
 * surfaces a "source missing" UI instead of crashing.
 *
 * // nanoMuse: Slice 1.8 — workspace files live on the Wanees
 * server. Resolving downloads the web app's folder into the app
 * cache (structure preserved) and returns the HTML file inside it.
 * Mounted phone folders still resolve to the phone file directly.
 */
object WebAppPathResolver {

    fun resolve(context: Context, shortcut: WebAppShortcutEntity): File? {
        CloudExecClient.init(context)
        return try {
            when (shortcut.pathScope) {
                WebAppShortcutRepository.SCOPE_SESSION_ATTACHMENT -> resolveSession(context, shortcut)
                WebAppShortcutRepository.SCOPE_SHARED -> resolveCloud(shortcut.htmlPath, null)
                WebAppShortcutRepository.SCOPE_MOUNT ->
                    PRootKernel.resolveHostPath(shortcut.htmlPath)?.takeIf { it.exists() && it.isFile }
                else -> null
            }
        } catch (e: Exception) {
            com.openminis.app.logging.AppLogger.warning(
                "WebAppPathResolver", "resolve failed for ${shortcut.htmlPath}: ${e.message}")
            null
        }
    }

    /** Download the HTML file's server folder and return the HTML inside it. */
    private fun resolveCloud(htmlPath: String, sessionId: String?): File? {
        val linuxPath = if (htmlPath.startsWith("/")) htmlPath else "/var/minis/$htmlPath"
        val dir = linuxPath.substringBeforeLast('/', "/var/minis")
        val name = linuxPath.substringAfterLast('/')
        val hostDir = runBlocking(Dispatchers.IO) {
            CloudExecClient.materializeDir(dir, sessionId)
        }
        return File(hostDir, name).takeIf { it.exists() && it.isFile }
    }

    /**
     * Reverse-resolve a host file path to a `(pathScope, scopeContext,
     * linuxPath)` triple suitable for [WebAppShortcutRepository.create].
     * Walks the bind-mount map (mounted phone folders and the legacy
     * global dirs); returns null if none matches.
     */
    fun inferScope(hostFile: File): Triple<String, String?, String>? {
        val hostAbs = hostFile.absolutePath
        val sorted = PRootKernel.bindMounts.entries.sortedByDescending { it.value.length }
        for ((linuxPrefix, hostBase) in sorted) {
            val baseNorm = hostBase.trimEnd('/')
            if (hostAbs == baseNorm || hostAbs.startsWith("$baseNorm/")) {
                val tail = hostAbs.removePrefix(baseNorm).removePrefix("/")
                val linuxPath = if (tail.isEmpty()) linuxPrefix else "$linuxPrefix/$tail"
                return when {
                    linuxPrefix == "/var/minis/shared" ->
                        Triple(WebAppShortcutRepository.SCOPE_SHARED, null, linuxPath)
                    linuxPrefix.startsWith("/var/minis/mounts/") -> {
                        val mountName = linuxPrefix.removePrefix("/var/minis/mounts/")
                            .substringBefore('/')
                        Triple(WebAppShortcutRepository.SCOPE_MOUNT, mountName, linuxPath)
                    }
                    else -> null
                }
            }
        }
        return null
    }

    /**
     * The same inference from a server Linux path (Slice 1.8 file
     * browser items carry one): shared stays shared, mounts stay
     * mounts, per-session folders become session attachments.
     */
    fun inferScopeForLinuxPath(linuxPath: String, sessionId: String?): Triple<String, String?, String>? {
        return when {
            linuxPath.startsWith("/var/minis/shared/") ->
                Triple(WebAppShortcutRepository.SCOPE_SHARED, null, linuxPath)
            linuxPath.startsWith("/var/minis/mounts/") -> {
                val mountName = linuxPath.removePrefix("/var/minis/mounts/").substringBefore('/')
                Triple(WebAppShortcutRepository.SCOPE_MOUNT, mountName, linuxPath)
            }
            sessionId != null && PER_SESSION_PREFIXES.any { linuxPath.startsWith(it) } ->
                Triple(WebAppShortcutRepository.SCOPE_SESSION_ATTACHMENT, sessionId, linuxPath)
            else -> null
        }
    }

    private val PER_SESSION_PREFIXES = listOf(
        "/var/minis/workspace/", "/var/minis/attachments/",
        "/var/minis/offloads/", "/var/minis/browser/",
    )

    private fun resolveSession(context: Context, shortcut: WebAppShortcutEntity): File? {
        val sessionId = shortcut.scopeContext ?: return null
        if (shortcut.htmlPath.startsWith("/var/minis/")) {
            return resolveCloud(shortcut.htmlPath, sessionId)
        }
        // Relative path — under the session's attachments dir on the server.
        return resolveCloud("/var/minis/attachments/${shortcut.htmlPath}", sessionId)
    }
}

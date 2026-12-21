package io.github.nanomuse.cloud

import android.content.Context
import android.util.Base64
import com.openminis.app.R
import com.openminis.app.data.MountedFoldersStore
import com.openminis.app.logging.AppLogger
import com.openminis.app.sandbox.NativeOffloadRequest
import com.openminis.app.sandbox.NativeOffloadServer
import com.openminis.app.sandbox.PRootKernel
import com.openminis.app.terminal.MinisOpenUrlBroker
import io.github.nanomuse.guard.GuardKind
import io.github.nanomuse.guard.RiskAssessment
import io.github.nanomuse.guard.RiskClass
import io.github.nanomuse.guard.RiskDecision
import io.github.nanomuse.guard.RiskGate
import io.github.nanomuse.guard.RiskRequest
import io.github.nanomuse.hub.Device
import io.github.nanomuse.hub.Hub
import io.github.nanomuse.hub.HubException
import io.github.nanomuse.sandbox.FeedSandboxScope
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.SupervisorJob
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import org.json.JSONArray
import org.json.JSONObject
import java.io.File
import java.security.MessageDigest
import java.util.UUID
import java.util.concurrent.ConcurrentHashMap

/**
 * Wanees Slice 1.8: cloud-only execution. Nothing runs on the phone.
 *
 * Every shell command and file operation the app used to run in the
 * on-phone Linux sandbox now runs on the Wanees server (the brain
 * device on the hub, actions `shell` and `files`) and the results
 * stream back here. The app's Linux paths (/var/minis/...) are kept
 * exactly as they were; the server maps them into the user's server
 * workspace.
 *
 * Two kinds of paths stay phone-side because they are the phone's own
 * data, commanded from the cloud like the other device tools:
 * mounted folders (/var/minis/mounts/...) and the read-only Feed
 * view (/var/minis/feed/...). The android-* and minis-* command line
 * tools are phone capabilities too: they are intercepted here and
 * answered by the same in-process handlers the sandbox used to call,
 * with their own permission gates untouched.
 */
object CloudExecClient {
    private const val TAG = "CloudExec"
    private const val MOUNTS_PREFIX = "/var/minis/mounts"
    private const val OPEN_COMMANDS = "minis-open xdg-open gnome-open kde-open sensible-browser www-browser x-www-browser"
    private const val CHUNK_BYTES = 384 * 1024

    private val scope = CoroutineScope(SupervisorJob() + Dispatchers.IO)
    private val sessionCwd = ConcurrentHashMap<String, String>()
    private val sessionEnv = ConcurrentHashMap<String, MutableMap<String, String>>()
    private val inFlight = ConcurrentHashMap<String, MutableSet<String>>()

    @Volatile
    private var appContext: Context? = null

    /**
     * The chat session most recently active. Image/link rendering
     * resolves per-session paths (attachments, workspace) without
     * knowing the session; the last session that ran a shell or file
     * call is the one whose files are on screen.
     */
    @Volatile
    var lastSessionId: String? = null
        private set

    fun noteActiveSession(sessionId: String?) {
        if (!sessionId.isNullOrBlank()) lastSessionId = sessionId
    }

    private fun effectiveSession(sessionId: String?): String? {
        noteActiveSession(sessionId)
        return sessionId?.takeIf { it.isNotBlank() } ?: lastSessionId
    }

    fun init(context: Context) {
        appContext = context.applicationContext
    }

    private fun context(): Context =
        appContext ?: throw CloudException("not_ready", "CloudExecClient not initialised")

    class CloudException(val code: String, message: String) : Exception(message)

    fun arabicMessage(context: Context, e: Throwable): String = when ((e as? CloudException)?.code) {
        "offline", "disconnected", "no_brain" -> context.getString(R.string.nm_cloud_exec_offline)
        "timeout" -> context.getString(R.string.nm_cloud_exec_timeout)
        "denied" -> context.getString(R.string.nm_cloud_exec_denied)
        "blocked" -> context.getString(R.string.nm_cloud_exec_blocked)
        "not_found" -> context.getString(R.string.nm_cloud_exec_not_found)
        "read_only" -> context.getString(R.string.nm_cloud_exec_read_only)
        "mounts_on_phone" -> context.getString(R.string.nm_cloud_exec_mounts)
        "too_large" -> context.getString(R.string.nm_cloud_exec_too_large)
        else -> context.getString(R.string.nm_cloud_exec_failed)
    }

    // ── the brain device ─────────────────────────────────────────────

    fun brain(): Device? = Hub.devices.value.firstOrNull {
        it.isComputer && it.online && "shell" in it.actions && "files" in it.actions
    }

    fun isAvailable(): Boolean = Hub.isConnected && brain() != null

    private fun requireBrain(): Device = brain()
        ?: throw CloudException("no_brain", "the Wanees server is not reachable")

    // ── shell ────────────────────────────────────────────────────────

    data class ShellOutcome(
        val stdout: String,
        val stderr: String,
        val exitCode: Int,
        val cwd: String?,
        val durationMs: Long,
        val status: String,
        val message: String?,
    ) {
        /** stdout and stderr combined the way the old sandbox presented them. */
        val output: String
            get() = when {
                stderr.isEmpty() -> stdout
                stdout.isEmpty() -> stderr
                stdout.endsWith("\n") -> stdout + stderr
                else -> "$stdout\n$stderr"
            }
    }

    /**
     * Run one command line. [source] tells the server who judged it:
     * "agent_gated" (the phone's RiskGate already approved), "agent"
     * (the server shows its own cards for mutating commands) or
     * "terminal" (the person typed it).
     */
    suspend fun shell(
        sessionId: String,
        command: String,
        timeoutMs: Long = 600_000L,
        source: String = "agent",
        env: Map<String, String> = emptyMap(),
        stdin: String? = null,
        lineCallback: ((String) -> Unit)? = null,
    ): ShellOutcome = withContext(Dispatchers.IO) {
        noteActiveSession(sessionId)
        val start = System.currentTimeMillis()
        val plan = CommandPlan.parse(command)
        if (plan == null) {
            // A shape the local splitter will not touch (subshells and
            // command substitution): the whole line goes to the server.
            return@withContext serverShell(sessionId, command, timeoutMs, source, env, stdin, lineCallback, start)
        }
        var lastExit = 0
        var pipeStdin: String? = stdin
        val out = StringBuilder()
        val err = StringBuilder()
        var cwd = sessionCwd[sessionId]
        for ((index, segment) in plan.segments.withIndex()) {
            if (segment.text.isBlank()) continue
            val joiner = if (index == 0) null else plan.joiners[index - 1]
            if (joiner == "&&" && lastExit != 0) { pipeStdin = null; continue }
            if (joiner == "||" && lastExit == 0) { pipeStdin = null; continue }
            val segEnv = LinkedHashMap(env)
            segEnv.putAll(sessionEnv[sessionId].orEmpty())
            segEnv.putAll(segment.env)
            when (segment.kind) {
                SegmentKind.CD -> {
                    cwd = resolveCwd(cwd, segment.arg.orEmpty())
                    sessionCwd[sessionId] = cwd
                    lastExit = 0
                }
                SegmentKind.EXPORT -> {
                    val store = sessionEnv.getOrPut(sessionId) { ConcurrentHashMap() }
                    store.putAll(segment.env)
                    lastExit = 0
                }
                SegmentKind.LOCAL -> {
                    val r = runLocal(sessionId, segment, segEnv, cwd, source, lineCallback)
                    lastExit = r.exitCode
                    val text = applyRedirect(sessionId, segment, r.output)
                    if (plan.joiners.getOrNull(index) == "|") {
                        pipeStdin = text
                    } else {
                        out.append(text)
                        pipeStdin = null
                    }
                }
                SegmentKind.SERVER -> {
                    val r = serverShell(
                        sessionId, segment.text, timeoutMs, source, segEnv,
                        if (joiner == "|") pipeStdin else null, lineCallback, start,
                    )
                    lastExit = r.exitCode
                    r.cwd?.let { cwd = it; sessionCwd[sessionId] = it }
                    if (plan.joiners.getOrNull(index) == "|") {
                        pipeStdin = r.stdout
                    } else {
                        out.append(r.stdout)
                        err.append(r.stderr)
                        pipeStdin = null
                    }
                    if (r.status != "ok" && r.status != "error") {
                        return@withContext ShellOutcome(
                            out.toString(), err.toString(), r.exitCode, cwd,
                            System.currentTimeMillis() - start, r.status, r.message,
                        )
                    }
                }
            }
        }
        ShellOutcome(
            out.toString(), err.toString(), lastExit, cwd,
            System.currentTimeMillis() - start, if (lastExit == 0) "ok" else "error", null,
        )
    }

    private fun resolveCwd(current: String?, target: String): String {
        val t = target.trim().trim('"', '\'')
        if (t.isEmpty() || t == "~") return "/var/minis/workspace"
        val base = when {
            t.startsWith("/") -> t
            t.startsWith("~/") -> "/root/" + t.removePrefix("~/")
            else -> (current ?: "/var/minis/workspace").trimEnd('/') + "/" + t
        }
        val parts = ArrayDeque<String>()
        for (p in base.split('/')) {
            when (p) {
                "", "." -> Unit
                ".." -> parts.removeLastOrNull()
                else -> parts.addLast(p)
            }
        }
        return "/" + parts.joinToString("/")
    }

    private suspend fun applyRedirect(sessionId: String, segment: Segment, output: String): String {
        val path = segment.redirectPath ?: return output
        val target = resolveCwd(sessionCwd[sessionId], path)
        writeText(target, sessionId, output, append = segment.redirectAppend)
        return ""
    }

    /** One android-* or minis-* phone capability, answered in-process. */
    private fun runLocal(
        sessionId: String,
        segment: Segment,
        env: Map<String, String>,
        cwd: String?,
        source: String,
        lineCallback: ((String) -> Unit)?,
    ): ShellOutcome {
        val name = segment.argv.firstOrNull().orEmpty()
        val start = System.currentTimeMillis()
        if (name in OPEN_COMMANDS.split(' ')) {
            val url = segment.argv.getOrNull(1).orEmpty()
            if (url.isNotBlank()) {
                val linux = when {
                    url.startsWith("/var/minis/") -> "minis://" + url.removePrefix("/var/minis/")
                    else -> url
                }
                runCatching { MinisOpenUrlBroker.offer(linux) }
            }
            return ShellOutcome("", "", 0, cwd, System.currentTimeMillis() - start, "ok", null)
        }
        val requestEnv = LinkedHashMap(env)
        requestEnv["MINIS_CHAT_SESSION_ID"] = sessionId
        val result = NativeOffloadServer.dispatchLocal(
            name,
            NativeOffloadRequest(
                pid = 0,
                argv = segment.argv,
                env = requestEnv,
                cwd = cwd ?: "/var/minis/workspace",
                sessionId = sessionId,
            ),
        )
        if (result.output.isNotEmpty()) {
            result.output.trimEnd('\n').split('\n').forEach { line -> lineCallback?.invoke(line) }
        }
        return ShellOutcome(
            result.output, "", result.exitCode, cwd,
            System.currentTimeMillis() - start, if (result.exitCode == 0) "ok" else "error", null,
        )
    }

    private fun serverShell(
        sessionId: String,
        command: String,
        timeoutMs: Long,
        source: String,
        env: Map<String, String>,
        stdin: String?,
        lineCallback: ((String) -> Unit)?,
        start: Long,
    ): ShellOutcome {
        val brain = requireBrain()
        val callId = "exec-" + UUID.randomUUID().toString().take(12)
        inFlight.getOrPut(sessionId) { ConcurrentHashMap.newKeySet() }.add(callId)
        val lineBuf = StringBuilder()
        fun feed(text: String) {
            if (lineCallback == null) return
            synchronized(lineBuf) {
                lineBuf.append(text)
                while (true) {
                    val idx = lineBuf.indexOf('\n')
                    if (idx < 0) break
                    lineCallback(lineBuf.substring(0, idx).trimEnd('\r'))
                    lineBuf.delete(0, idx + 1)
                }
            }
        }
        try {
            val args = JSONObject()
                .put("command", command)
                .put("session_id", sessionId)
                .put("source", source)
                .put("timeout", (timeoutMs / 1000).coerceIn(1, 900))
                .put("tz", java.util.TimeZone.getDefault().id)
            sessionCwd[sessionId]?.let { args.put("cwd", it) }
            if (env.isNotEmpty()) {
                val envJson = JSONObject()
                env.forEach { (k, v) -> envJson.put(k, v) }
                args.put("env", envJson)
            }
            stdin?.let { args.put("stdin", it) }
            // The hub wait covers a possible approval card (up to 840s)
            // plus the command itself.
            val callTimeout = (timeoutMs + 900_000L).coerceAtMost(1_800_000L)
            val body = Hub.callWithId(callId, brain.id, "shell", args, callTimeout) { event ->
                when (event.optString("stage")) {
                    "stdout", "stderr" -> feed(event.optString("text"))
                    "approval" -> showServerCard(brain, event)
                }
            }
            if (lineCallback != null && lineBuf.isNotEmpty()) lineCallback(lineBuf.toString())
            val status = body.optString("status", "ok")
            val cwd = body.optString("cwd").ifBlank { null }
            cwd?.let { sessionCwd[sessionId] = it }
            return ShellOutcome(
                stdout = body.optString("stdout"),
                stderr = body.optString("stderr"),
                exitCode = body.optInt("exit_code", if (status == "ok") 0 else 1),
                cwd = cwd,
                durationMs = body.optLong("duration_ms", System.currentTimeMillis() - start),
                status = status,
                message = body.optString("message").ifBlank { null },
            )
        } catch (e: HubException) {
            throw CloudException(mapHubCode(e.code), e.message ?: "hub call failed")
        } finally {
            inFlight[sessionId]?.remove(callId)
        }
    }

    /** A server approval card, shown with the usual phone card UI. */
    private fun showServerCard(brain: Device, event: JSONObject) {
        val approvalId = event.optString("approval_id").ifBlank { return }
        val preview = event.optString("preview").ifBlank { event.optString("reason") }
        val request = RiskRequest(
            id = "cloud-card-$approvalId",
            sessionId = "cloud:${brain.id}",
            kind = GuardKind.COMPUTER,
            assessment = RiskAssessment(RiskClass.REMOTE, event.optString("reason"), target = null),
            preview = preview.take(1000),
            pageUrl = brain.name,
            elementText = event.optString("device").ifBlank { brain.name },
            app = null,
            timeoutMs = event.optInt("timeout", 600).coerceIn(30, 840) * 1000L,
        )
        scope.launch {
            val decision = runCatching { RiskGate.ask(request) }.getOrElse { RiskDecision.DENY }
            val args = when (decision) {
                RiskDecision.ALLOW_ONCE, RiskDecision.ALLOW_SESSION, RiskDecision.ALLOW_ALWAYS ->
                    JSONObject().put("allow", true).put("scope", "once")
                RiskDecision.DENY -> JSONObject().put("allow", false)
                RiskDecision.TIMEOUT -> null
            } ?: return@launch
            args.put("approval_id", approvalId)
            runCatching { Hub.call(brain.id, "approve", args, timeoutMs = 30_000L) }
                .onFailure { AppLogger.warning(TAG, "card answer not delivered: ${it.message}") }
        }
        AppLogger.info(TAG, "server card shown: ${preview.take(80)}")
    }

    fun stopSession(sessionId: String) {
        val brain = brain() ?: return
        val ids = inFlight[sessionId]?.toList().orEmpty()
        for (id in ids) {
            scope.launch {
                runCatching { Hub.call(brain.id, "stop", JSONObject().put("call_id", id), timeoutMs = 15_000L) }
            }
        }
    }

    fun sessionDidTerminate(sessionId: String) {
        stopSession(sessionId)
        sessionCwd.remove(sessionId)
        sessionEnv.remove(sessionId)
        inFlight.remove(sessionId)
    }

    fun cwd(sessionId: String): String? = sessionCwd[sessionId]

    fun setCwd(sessionId: String, cwd: String) {
        sessionCwd[sessionId] = cwd
    }

    fun setSessionEnv(sessionId: String, env: Map<String, String>) {
        val store = sessionEnv.getOrPut(sessionId) { ConcurrentHashMap() }
        store.clear()
        store.putAll(env)
    }

    fun sessionEnvSnapshot(sessionId: String): Map<String, String> =
        sessionEnv[sessionId]?.toMap().orEmpty()

    /**
     * Push the app's Feed posts to the server's read-only Feed view,
     * so shell commands there see the same posts file_read sees here.
     * Best effort: a failure leaves the previous server copy in place.
     */
    suspend fun syncFeed(mirror: File) {
        withContext(Dispatchers.IO) {
            runCatching {
                val days = mirror.listFiles().orEmpty().filter { it.isDirectory }
                for (day in days) {
                    filesCall(JSONObject().put("op", "mkdir")
                        .put("path", "/var/minis/feed/${day.name}").put("source", "app_sync"))
                    for (post in day.listFiles().orEmpty().filter { it.isFile }) {
                        filesCall(JSONObject().put("op", "write")
                            .put("path", "/var/minis/feed/${day.name}/${post.name}")
                            .put("content", post.readText()).put("source", "app_sync"))
                    }
                }
            }.onFailure { AppLogger.warning(TAG, "feed sync skipped: ${it.message}") }
        }
    }

    // ── files ────────────────────────────────────────────────────────

    data class FileEntry(
        val name: String,
        val linuxPath: String,
        val isDir: Boolean,
        val size: Long,
        val modifiedMs: Long,
    )

    data class ReadOutcome(
        val content: String?,
        val binary: Boolean,
        val size: Long,
        val totalLines: Int,
        val showingStart: Int,
        val showingEnd: Int,
        val truncated: Boolean,
    )

    data class StatOutcome(val exists: Boolean, val isDir: Boolean, val size: Long, val modifiedMs: Long)

    fun isMountPath(path: String): Boolean =
        path == MOUNTS_PREFIX || path.startsWith("$MOUNTS_PREFIX/")

    fun isFeedPath(path: String): Boolean = FeedSandboxScope.isReadOnlyPath(path)

    private fun filesCall(args: JSONObject): JSONObject {
        val brain = requireBrain()
        val body = try {
            Hub.call(brain.id, "files", args, timeoutMs = 1_200_000L) { event ->
                if (event.optString("stage") == "approval") showServerCard(brain, event)
            }
        } catch (e: HubException) {
            throw CloudException(mapHubCode(e.code), e.message ?: "hub call failed")
        }
        if (body.optString("status") == "error") {
            throw CloudException(
                body.optString("code", "failed"),
                body.optString("error").ifBlank { body.optString("message", "the server refused the file request") },
            )
        }
        return body
    }

    private fun mapHubCode(code: String): String = when (code) {
        "disconnected", "offline" -> "offline"
        "timeout" -> "timeout"
        else -> code
    }

    suspend fun list(path: String, sessionId: String?): List<FileEntry> = withContext(Dispatchers.IO) {
        when {
            isMountPath(path) -> mountList(path)
            isFeedPath(path) -> feedList(path, sessionId)
            else -> {
                val body = filesCall(JSONObject().put("op", "list").put("path", path).put("session_id", effectiveSession(sessionId) ?: ""))
                val entries = body.optJSONArray("entries") ?: JSONArray()
                (0 until entries.length()).map { i ->
                    val e = entries.getJSONObject(i)
                    FileEntry(
                        name = e.optString("name"),
                        linuxPath = path.trimEnd('/') + "/" + e.optString("name"),
                        isDir = e.optBoolean("is_dir"),
                        size = e.optLong("size"),
                        modifiedMs = e.optLong("modified_ms"),
                    )
                }
            }
        }
    }

    suspend fun read(
        path: String,
        sessionId: String?,
        offset: Int = 1,
        lines: Int? = null,
        direction: String = "head",
        maxChars: Int = 2_000_000,
    ): ReadOutcome = withContext(Dispatchers.IO) {
        when {
            isMountPath(path) -> localRead(mountFile(path) ?: throw CloudException("not_found", "$path is not available"), offset, lines, direction, maxChars)
            isFeedPath(path) -> localRead(feedFile(path, sessionId) ?: throw CloudException("not_found", "$path is not in the Feed view"), offset, lines, direction, maxChars)
            else -> {
                val args = JSONObject().put("op", "read").put("path", path)
                    .put("session_id", effectiveSession(sessionId) ?: "").put("offset", offset)
                    .put("direction", direction).put("max_chars", maxChars)
                lines?.let { args.put("lines", it) }
                val body = filesCall(args)
                ReadOutcome(
                    content = if (body.has("content")) body.optString("content") else null,
                    binary = body.optBoolean("binary"),
                    size = body.optLong("size"),
                    totalLines = body.optInt("total_lines"),
                    showingStart = body.optInt("showing_start"),
                    showingEnd = body.optInt("showing_end"),
                    truncated = body.optBoolean("truncated"),
                )
            }
        }
    }

    /** Whole-file text read for app-internal sync callers; throws when absent or binary. */
    suspend fun readText(path: String, sessionId: String?): String =
        read(path, sessionId).content
            ?: throw CloudException("not_found", "$path could not be read as text")

    private fun localRead(file: File, offset: Int, lines: Int?, direction: String, maxChars: Int): ReadOutcome {
        if (!file.isFile) throw CloudException("not_found", "${file.name} is not a file")
        val size = file.length()
        val head = ByteArray(minOf(8192L, size).toInt())
        val read = file.inputStream().use { it.read(head) }
        val binary = read > 0 && head.take(read).any { it == 0.toByte() }
        if (binary) return ReadOutcome(null, true, size, 0, 0, 0, false)
        val all = file.readLines()
        val total = all.size
        val selected = if (direction == "tail") {
            val count = lines ?: total
            all.subList((total - count).coerceAtLeast(0), total)
        } else {
            val start = (offset - 1).coerceIn(0, total)
            val end = if (lines != null) (start + lines).coerceAtMost(total) else total
            all.subList(start, end)
        }
        var content = selected.joinToString("\n")
        var truncated = false
        if (content.length > maxChars) {
            content = if (direction == "tail") content.takeLast(maxChars) else content.take(maxChars)
            truncated = true
        }
        val showStart = if (direction == "tail") total - selected.size + 1 else offset
        return ReadOutcome(content, false, size, total, showStart, showStart + selected.size - 1, truncated)
    }

    suspend fun writeText(path: String, sessionId: String?, content: String, append: Boolean = false) {
        withContext(Dispatchers.IO) {
            when {
                isFeedPath(path) -> throw CloudException("read_only", FeedSandboxScope.writeError(path))
                isMountPath(path) -> {
                    val f = mountFile(path, forWrite = true)
                        ?: throw CloudException("not_found", "$path is not available")
                    f.parentFile?.mkdirs()
                    if (append) f.appendText(content) else f.writeText(content)
                }
                else -> {
                    // Chunk long text so one hub frame stays modest.
                    var first = true
                    var i = 0
                    if (content.isEmpty()) {
                        filesCall(JSONObject().put("op", "write").put("path", path)
                            .put("session_id", effectiveSession(sessionId) ?: "").put("content", "").put("append", append))
                        return@withContext
                    }
                    while (i < content.length) {
                        val chunk = content.substring(i, minOf(i + 400_000, content.length))
                        filesCall(JSONObject().put("op", "write").put("path", path)
                            .put("session_id", effectiveSession(sessionId) ?: "").put("content", chunk)
                            .put("append", append || !first))
                        first = false
                        i += chunk.length
                    }
                }
            }
        }
    }

    suspend fun writeBytes(path: String, sessionId: String?, bytes: ByteArray, append: Boolean = false) {
        withContext(Dispatchers.IO) {
            when {
                isFeedPath(path) -> throw CloudException("read_only", FeedSandboxScope.writeError(path))
                isMountPath(path) -> {
                    val f = mountFile(path, forWrite = true)
                        ?: throw CloudException("not_found", "$path is not available")
                    f.parentFile?.mkdirs()
                    if (append) f.appendBytes(bytes) else f.writeBytes(bytes)
                }
                else -> {
                    var first = true
                    var i = 0
                    if (bytes.isEmpty()) {
                        filesCall(JSONObject().put("op", "write").put("path", path)
                            .put("session_id", effectiveSession(sessionId) ?: "").put("content_b64", "").put("append", append))
                        return@withContext
                    }
                    while (i < bytes.size) {
                        val chunk = bytes.copyOfRange(i, minOf(i + CHUNK_BYTES, bytes.size))
                        filesCall(JSONObject().put("op", "write").put("path", path)
                            .put("session_id", effectiveSession(sessionId) ?: "")
                            .put("content_b64", Base64.encodeToString(chunk, Base64.NO_WRAP))
                            .put("append", append || !first))
                        first = false
                        i += chunk.size
                    }
                }
            }
        }
    }

    /** Returns (occurrences, replaced). */
    suspend fun edit(path: String, sessionId: String?, old: String, new: String, replaceAll: Boolean): Pair<Int, Int> =
        withContext(Dispatchers.IO) {
            when {
                isFeedPath(path) -> throw CloudException("read_only", FeedSandboxScope.writeError(path))
                isMountPath(path) -> {
                    val f = mountFile(path, forWrite = true)
                        ?: throw CloudException("not_found", "$path is not available")
                    if (!f.isFile) throw CloudException("not_found", "$path is not a file")
                    val content = f.readText()
                    var count = 0
                    var from = 0
                    while (true) {
                        val idx = content.indexOf(old, from)
                        if (idx < 0) break
                        count++
                        from = idx + old.length
                    }
                    if (count == 0) return@withContext 0 to 0
                    val updated = if (replaceAll) content.replace(old, new) else content.replaceFirst(old, new)
                    f.writeText(updated)
                    count to if (replaceAll) count else 1
                }
                else -> {
                    val body = filesCall(JSONObject().put("op", "edit").put("path", path)
                        .put("session_id", effectiveSession(sessionId) ?: "").put("old", old).put("new", new)
                        .put("replace_all", replaceAll))
                    body.optInt("occurrences") to body.optInt("replaced")
                }
            }
        }

    suspend fun mkdir(path: String, sessionId: String?) {
        withContext(Dispatchers.IO) {
            when {
                isFeedPath(path) -> throw CloudException("read_only", FeedSandboxScope.writeError(path))
                isMountPath(path) -> (mountFile(path, forWrite = true)
                    ?: throw CloudException("not_found", "$path is not available")).mkdirs()
                else -> filesCall(JSONObject().put("op", "mkdir").put("path", path).put("session_id", effectiveSession(sessionId) ?: ""))
            }
        }
    }

    suspend fun delete(path: String, sessionId: String?, source: String = "terminal") {
        withContext(Dispatchers.IO) {
            when {
                isFeedPath(path) -> throw CloudException("read_only", FeedSandboxScope.writeError(path))
                isMountPath(path) -> {
                    val f = mountFile(path, forWrite = true)
                        ?: throw CloudException("not_found", "$path is not available")
                    if (!f.deleteRecursively()) throw CloudException("failed", "could not delete $path")
                }
                else -> filesCall(JSONObject().put("op", "delete").put("path", path)
                    .put("session_id", effectiveSession(sessionId) ?: "").put("source", source))
            }
        }
    }

    suspend fun stat(path: String, sessionId: String?): StatOutcome = withContext(Dispatchers.IO) {
        when {
            isMountPath(path) -> mountFile(path)?.let {
                StatOutcome(it.exists(), it.isDirectory, if (it.isFile) it.length() else 0L, it.lastModified())
            } ?: StatOutcome(false, false, 0L, 0L)
            isFeedPath(path) -> feedFile(path, sessionId)?.let {
                StatOutcome(it.exists(), it.isDirectory, if (it.isFile) it.length() else 0L, it.lastModified())
            } ?: StatOutcome(false, false, 0L, 0L)
            else -> {
                val body = filesCall(JSONObject().put("op", "stat").put("path", path).put("session_id", effectiveSession(sessionId) ?: ""))
                StatOutcome(
                    body.optBoolean("exists"), body.optBoolean("is_dir"),
                    body.optLong("size"), body.optLong("modified_ms"),
                )
            }
        }
    }

    /** Full bytes of a file (chunked through the server for big files). */
    suspend fun readBytes(path: String, sessionId: String?): ByteArray = withContext(Dispatchers.IO) {
        when {
            isMountPath(path) -> (mountFile(path) ?: throw CloudException("not_found", "$path is not available")).readBytes()
            isFeedPath(path) -> (feedFile(path, sessionId) ?: throw CloudException("not_found", "$path is not in the Feed view")).readBytes()
            else -> {
                val st = stat(path, sessionId)
                if (!st.exists) throw CloudException("not_found", "$path does not exist")
                if (st.size <= 4L * 1024 * 1024) {
                    val body = filesCall(JSONObject().put("op", "read").put("path", path)
                        .put("session_id", effectiveSession(sessionId) ?: "").put("max_chars", 8_000_000))
                    val b64 = body.optString("content_b64")
                    if (b64.isNotEmpty()) return@withContext Base64.decode(b64, Base64.DEFAULT)
                    return@withContext body.optString("content").toByteArray(Charsets.UTF_8)
                }
                // Big file: pull it in dd+base64 chunks over the shell channel.
                val out = java.io.ByteArrayOutputStream()
                var skip = 0L
                val block = 262_144L
                while (skip * block < st.size) {
                    val cmd = "dd if=${shellQuote(path)} bs=$block skip=$skip count=1 status=none 2>/dev/null | base64 -w0"
                    val r = shell(sessionId ?: "files", cmd, timeoutMs = 120_000L, source = "terminal")
                    val b64 = r.stdout.trim()
                    if (b64.isEmpty()) break
                    out.write(Base64.decode(b64, Base64.DEFAULT))
                    skip++
                }
                out.toByteArray()
            }
        }
    }

    private fun shellQuote(s: String): String = "'" + s.replace("'", "'\\''") + "'"

    /** The cache copy of a server file, if one was downloaded already. */
    fun cachedFile(path: String, sessionId: String?): File? {
        val ctx = appContext ?: return null
        val dir = File(ctx.cacheDir, "cloud-files")
        val key = MessageDigest.getInstance("SHA-1")
            .digest(((effectiveSession(sessionId) ?: "") + "|" + path).toByteArray(Charsets.UTF_8))
            .joinToString("") { "%02x".format(it) }
        val name = path.substringAfterLast('/').ifBlank { "file" }
        return File(dir, "$key-$name").takeIf { it.isFile }
    }

    private val _materializedVersion = kotlinx.coroutines.flow.MutableStateFlow(0)

    /** Bumped whenever a server file lands in the cache, so media
     * resolvers that missed can retry on recomposition. */
    val materializedVersion: kotlinx.coroutines.flow.StateFlow<Int> = _materializedVersion

    private val prefetching = ConcurrentHashMap.newKeySet<String>()

    /** Download a server file in the background (media rendering). */
    fun prefetch(path: String, sessionId: String?) {
        if (cachedFile(path, sessionId) != null) return
        val key = (effectiveSession(sessionId) ?: "") + "|" + path
        if (!prefetching.add(key)) return
        scope.launch {
            try {
                materialize(path, sessionId)
            } catch (e: Exception) {
                AppLogger.warning(TAG, "prefetch failed for $path: ${e.message}")
            } finally {
                prefetching.remove(key)
            }
        }
    }

    /** Download a server file into the app cache for preview/share/rendering. */
    suspend fun materialize(path: String, sessionId: String?): File = withContext(Dispatchers.IO) {
        val ctx = context()
        val dir = File(ctx.cacheDir, "cloud-files").apply { mkdirs() }
        val key = MessageDigest.getInstance("SHA-1")
            .digest(((effectiveSession(sessionId) ?: "") + "|" + path).toByteArray(Charsets.UTF_8))
            .joinToString("") { "%02x".format(it) }
        val name = path.substringAfterLast('/').ifBlank { "file" }
        val target = File(dir, "$key-$name")
        val bytes = readBytes(path, sessionId)
        val tmp = File(dir, "$key.part")
        tmp.writeBytes(bytes)
        if (!tmp.renameTo(target)) {
            target.writeBytes(bytes)
            tmp.delete()
        }
        _materializedVersion.value += 1
        target
    }

    /**
     * Download a whole server directory (a web app folder) into the
     * cache, preserving structure. Caps keep one shortcut from
     * pulling an unbounded tree.
     */
    suspend fun materializeDir(linuxDir: String, sessionId: String?): File = withContext(Dispatchers.IO) {
        val ctx = context()
        val key = MessageDigest.getInstance("SHA-1")
            .digest(((effectiveSession(sessionId) ?: "") + "|" + linuxDir).toByteArray(Charsets.UTF_8))
            .joinToString("") { "%02x".format(it) }
        val root = File(ctx.cacheDir, "cloud-webapps/$key").apply { mkdirs() }
        var files = 0
        var bytes = 0L
        val queue = ArrayDeque<Pair<String, File>>()
        queue.addLast(linuxDir to root)
        while (queue.isNotEmpty()) {
            val (dir, hostDir) = queue.removeFirst()
            for (entry in list(dir, sessionId)) {
                if (entry.isDir) {
                    val sub = File(hostDir, entry.name).apply { mkdirs() }
                    queue.addLast(entry.linuxPath to sub)
                } else {
                    if (++files > 300 || bytes + entry.size > 64L * 1024 * 1024) {
                        throw CloudException("too_large", "this web app folder is too large to open")
                    }
                    bytes += entry.size
                    File(hostDir, entry.name).writeBytes(readBytes(entry.linuxPath, sessionId))
                }
            }
        }
        _materializedVersion.value += 1
        root
    }

    suspend fun sysinfo(): JSONObject = withContext(Dispatchers.IO) {
        filesCall(JSONObject().put("op", "sysinfo"))
    }

    suspend fun workspace(action: String, keepUserData: Boolean = true): JSONObject = withContext(Dispatchers.IO) {
        filesCall(JSONObject().put("op", "workspace").put("action", action).put("keep_user_data", keepUserData))
    }

    // ── phone-side paths: mounts and the Feed view ───────────────────

    private fun mountHostPath(path: String): String? {
        val rest = path.removePrefix(MOUNTS_PREFIX).trim('/')
        if (rest.isEmpty()) return null
        val name = rest.substringBefore('/')
        val base = PRootKernel.bindMounts["$MOUNTS_PREFIX/$name"] ?: return null
        val tail = rest.removePrefix(name).trim('/')
        return if (tail.isEmpty()) base else "$base/$tail"
    }

    private fun mountEntry(path: String): MountedFoldersStore.Entry? {
        val rest = path.removePrefix(MOUNTS_PREFIX).trim('/')
        val name = rest.substringBefore('/')
        val store = PRootKernel.mountedFoldersStore ?: return null
        return store.entries.value.firstOrNull { it.name == name }
    }

    private fun mountFile(path: String, forWrite: Boolean = false): File? {
        if (forWrite) {
            val entry = mountEntry(path)
            if (entry != null && !entry.effectiveWritable) {
                throw CloudException("read_only", "$path is inside a read-only mounted folder")
            }
        }
        val host = mountHostPath(path) ?: return null
        return File(host)
    }

    private fun mountList(path: String): List<FileEntry> {
        val rest = path.removePrefix(MOUNTS_PREFIX).trim('/')
        if (rest.isEmpty()) {
            val store = PRootKernel.mountedFoldersStore
            return store?.entries?.value.orEmpty().map {
                FileEntry(it.name, "$MOUNTS_PREFIX/${it.name}", true, 0L, 0L)
            }
        }
        val dir = mountFile(path) ?: throw CloudException("not_found", "$path is not available")
        if (!dir.exists()) throw CloudException("not_found", "$path does not exist")
        if (dir.isFile) return listOf(FileEntry(dir.name, path, false, dir.length(), dir.lastModified()))
        return dir.listFiles().orEmpty()
            .sortedWith(compareBy({ !it.isDirectory }, { it.name.lowercase() }))
            .map { FileEntry(it.name, path.trimEnd('/') + "/" + it.name, it.isDirectory, if (it.isFile) it.length() else 0L, it.lastModified()) }
    }

    private fun feedFile(path: String, sessionId: String?): File? {
        val ctx = context()
        val mirror = FeedSandboxScope.refresh(ctx, sessionId ?: "tools")
        val rest = path.removePrefix(FeedSandboxScope.LINUX_ROOT).trim('/')
        return if (rest.isEmpty()) mirror else File(mirror, rest)
    }

    private fun feedList(path: String, sessionId: String?): List<FileEntry> {
        val f = feedFile(path, sessionId) ?: throw CloudException("not_found", "$path is not in the Feed view")
        if (!f.exists()) throw CloudException("not_found", "$path is not in the Feed view")
        if (f.isFile) return listOf(FileEntry(f.name, path, false, f.length(), f.lastModified()))
        return f.listFiles().orEmpty()
            .sortedWith(compareBy({ !it.isDirectory }, { it.name.lowercase() }))
            .map { FileEntry(it.name, path.trimEnd('/') + "/" + it.name, it.isDirectory, if (it.isFile) it.length() else 0L, it.lastModified()) }
    }

    // ── command line splitting for phone-capability interception ─────

    private enum class SegmentKind { LOCAL, SERVER, CD, EXPORT }

    private data class Segment(
        val text: String,
        val argv: List<String>,
        val env: Map<String, String>,
        val kind: SegmentKind,
        val arg: String? = null,
        val redirectPath: String? = null,
        val redirectAppend: Boolean = false,
    )

    private class CommandPlan(val segments: List<Segment>, val joiners: List<String>) {
        companion object {
            /** Null when the line has shapes we refuse to split. */
            fun parse(command: String): CommandPlan? {
                if (command.contains("$(") || command.contains('`') ||
                    command.contains("<(") || command.contains(">(")
                ) return null
                val (rawSegments, joiners) = splitTopLevel(command) ?: return null
                val segments = ArrayList<Segment>()
                for (raw in rawSegments) {
                    segments.add(classify(raw.trim()) ?: return null)
                }
                if (segments.isEmpty()) return null
                return CommandPlan(segments, joiners)
            }

            private fun splitTopLevel(command: String): Pair<List<String>, List<String>>? {
                val segments = ArrayList<String>()
                val joiners = ArrayList<String>()
                val cur = StringBuilder()
                var i = 0
                var quote: Char? = null
                while (i < command.length) {
                    val c = command[i]
                    if (quote != null) {
                        cur.append(c)
                        if (c == '\\' && quote == '"' && i + 1 < command.length) {
                            cur.append(command[++i])
                        } else if (c == quote) quote = null
                        i++
                        continue
                    }
                    when {
                        c == '\'' || c == '"' -> { quote = c; cur.append(c); i++ }
                        c == '\\' && i + 1 < command.length -> { cur.append(c); cur.append(command[i + 1]); i += 2 }
                        c == '&' && i + 1 < command.length && command[i + 1] == '&' -> {
                            segments.add(cur.toString()); joiners.add("&&"); cur.clear(); i += 2
                        }
                        c == '|' && i + 1 < command.length && command[i + 1] == '|' -> {
                            segments.add(cur.toString()); joiners.add("||"); cur.clear(); i += 2
                        }
                        c == '|' -> { segments.add(cur.toString()); joiners.add("|"); cur.clear(); i++ }
                        c == ';' || c == '\n' -> { segments.add(cur.toString()); joiners.add(";"); cur.clear(); i++ }
                        else -> { cur.append(c); i++ }
                    }
                }
                if (quote != null) return null
                segments.add(cur.toString())
                return segments to joiners
            }

            private fun classify(text: String): Segment? {
                if (text.isBlank()) return Segment(text, emptyList(), emptyMap(), SegmentKind.SERVER)
                // A trailing redirect is peeled off for local commands only.
                var body = text
                var redirectPath: String? = null
                var redirectAppend = false
                val redir = findRedirect(text)
                if (redir != null) {
                    body = text.substring(0, redir.first).trim()
                    redirectAppend = redir.second
                    redirectPath = redir.third
                }
                val tokens = tokenize(body) ?: return null
                if (tokens.isEmpty()) return Segment(text, tokens, emptyMap(), SegmentKind.SERVER)
                val env = LinkedHashMap<String, String>()
                var idx = 0
                while (idx < tokens.size) {
                    val m = ENV_ASSIGN.matchEntire(tokens[idx]) ?: break
                    env[m.groupValues[1]] = m.groupValues[2]
                    idx++
                }
                val rest = tokens.drop(idx)
                if (rest.isEmpty()) return Segment(text, tokens, env, SegmentKind.EXPORT)
                val head = rest[0].substringAfterLast('/')
                // A redirect shape the peel above did not understand
                // (2>, >&1, several targets) is not guessed at: the
                // whole segment goes to the server.
                val hasRedirect = body.contains('>') || body.contains('<')
                return when {
                    head == "cd" && rest.size <= 2 && !hasRedirect ->
                        Segment(text, rest, env, SegmentKind.CD, arg = rest.getOrNull(1) ?: "~")
                    head == "export" && !hasRedirect -> {
                        val exports = LinkedHashMap(env)
                        for (t in rest.drop(1)) ENV_ASSIGN.matchEntire(t)?.let { exports[it.groupValues[1]] = it.groupValues[2] }
                        Segment(text, rest, exports, SegmentKind.EXPORT)
                    }
                    isLocalCommand(head) && (!hasRedirect || redirectPath != null) ->
                        Segment(text, rest, env, SegmentKind.LOCAL, redirectPath = redirectPath, redirectAppend = redirectAppend)
                    else -> Segment(text, tokens, env, SegmentKind.SERVER)
                }
            }

            private val ENV_ASSIGN = Regex("^([A-Za-z_][A-Za-z0-9_]*)=(.*)$", RegexOption.DOT_MATCHES_ALL)

            private fun isLocalCommand(head: String): Boolean {
                if (head == "minis-mcp-cli") return false // runs on the server now
                if (head in OPEN_COMMANDS.split(' ')) return true
                return head in NativeOffloadServer.registeredHandlers
            }

            /** (index of '>', append, path) for a trailing simple redirect. */
            private fun findRedirect(text: String): Triple<Int, Boolean, String>? {
                var quote: Char? = null
                var i = 0
                var found: Triple<Int, Boolean, String>? = null
                while (i < text.length) {
                    val c = text[i]
                    if (quote != null) {
                        if (c == '\\' && quote == '"') i++
                        else if (c == quote) quote = null
                        i++
                        continue
                    }
                    when {
                        c == '\'' || c == '"' -> { quote = c; i++ }
                        c == '\\' -> i += 2
                        c == '>' -> {
                            // 2> and friends are not a simple redirect.
                            if (i > 0 && text[i - 1].isDigit()) { i++; continue }
                            val append = i + 1 < text.length && text[i + 1] == '>'
                            val start = if (append) i + 2 else i + 1
                            val target = text.substring(start).trim()
                            // Only a plain trailing path counts.
                            if (target.isNotEmpty() && !target.contains(' ') &&
                                !target.startsWith("&") && !target.startsWith("(")
                            ) {
                                found = Triple(i, append, target.trim('"', '\''))
                            }
                            i = start
                        }
                        else -> i++
                    }
                }
                return found
            }

            private fun tokenize(text: String): List<String>? {
                val out = ArrayList<String>()
                val cur = StringBuilder()
                var has = false
                var i = 0
                var quote: Char? = null
                while (i < text.length) {
                    val c = text[i]
                    if (quote != null) {
                        if (c == '\\' && quote == '"' && i + 1 < text.length) {
                            cur.append(text[++i])
                        } else if (c == quote) quote = null
                        else cur.append(c)
                        has = true
                        i++
                        continue
                    }
                    when {
                        c == '\'' || c == '"' -> { quote = c; has = true; i++ }
                        c == '\\' && i + 1 < text.length -> { cur.append(text[i + 1]); has = true; i += 2 }
                        c.isWhitespace() -> {
                            if (has) { out.add(cur.toString()); cur.clear(); has = false }
                            i++
                        }
                        else -> { cur.append(c); has = true; i++ }
                    }
                }
                if (quote != null) return null
                if (has) out.add(cur.toString())
                return out
            }
        }
    }
}

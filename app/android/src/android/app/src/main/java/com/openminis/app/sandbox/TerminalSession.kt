package com.openminis.app.sandbox

import android.content.Context
import android.util.Log
import com.openminis.app.R
import io.github.nanomuse.cloud.CloudExecClient
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.SupervisorJob
import kotlinx.coroutines.flow.MutableSharedFlow
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.SharedFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asSharedFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.launch
import kotlinx.coroutines.sync.Mutex
import kotlinx.coroutines.sync.withLock
import java.lang.ref.WeakReference
import java.util.concurrent.CopyOnWriteArrayList

/**
 * Interactive terminal session.
 *
 * // nanoMuse: Slice 1.8 cloud-only execution. This used to spawn a
 * PRoot shell on a real PTY on the phone. Nothing runs on the phone
 * any more: the terminal is a line session against the Wanees
 * server (CloudExecClient, source "terminal"). Typed lines run
 * server-side and output streams back as bytes for the emulator.
 * Line editing is local (echo, backspace, Ctrl-C); full-screen
 * programs (vi, top) and tab completion need a real PTY and do not
 * work in line mode.
 */
class TerminalSession(private val context: Context) {

    companion object {
        private const val TAG = "TerminalSession"
        const val DEFAULT_COLS = 80
        const val DEFAULT_ROWS = 24

        private val liveSessions = CopyOnWriteArrayList<WeakReference<TerminalSession>>()

        /** Broadcast a timezone update to every live terminal. */
        fun broadcastTimezone(tz: String) {
            val dead = mutableListOf<WeakReference<TerminalSession>>()
            for (ref in liveSessions) {
                val s = ref.get()
                if (s == null) { dead.add(ref); continue }
                if (s.isRunning) s.applyTimezone(tz)
            }
            liveSessions.removeAll(dead)
        }

        /** Broadcast the HTTP-proxy env block to every live terminal. */
        fun broadcastProxy(env: Map<String, String>) {
            val dead = mutableListOf<WeakReference<TerminalSession>>()
            for (ref in liveSessions) {
                val s = ref.get()
                if (s == null) { dead.add(ref); continue }
                if (s.isRunning) s.applyEnvMap(env)
            }
            liveSessions.removeAll(dead)
        }
    }

    enum class State { IDLE, BOOTING, RUNNING, STOPPED }

    private val _state = MutableStateFlow(State.IDLE)
    val state: StateFlow<State> = _state.asStateFlow()

    /** Output bytes for the terminal emulator (echo, command output, prompts). */
    private val _outputBytes = MutableSharedFlow<ByteArray>(
        extraBufferCapacity = 64,
        onBufferOverflow = kotlinx.coroutines.channels.BufferOverflow.DROP_OLDEST,
    )
    val outputBytes: SharedFlow<ByteArray> = _outputBytes.asSharedFlow()

    /** Counter bumped on every clearOutput() — lets UI wipe emulator state. */
    private val _clearVersion = MutableStateFlow(0)
    val clearVersion: StateFlow<Int> = _clearVersion.asStateFlow()

    private val scope = CoroutineScope(SupervisorJob() + Dispatchers.IO)
    private val runMutex = Mutex()
    private val lineBuffer = StringBuilder()

    @Volatile private var cols: Int = DEFAULT_COLS
    @Volatile private var rows: Int = DEFAULT_ROWS
    @Volatile private var cloudSessionId: String = "terminal"

    val isRunning: Boolean get() = _state.value == State.RUNNING

    fun start(sessionId: String? = null, initialCols: Int = DEFAULT_COLS, initialRows: Int = DEFAULT_ROWS) {
        if (_state.value == State.RUNNING) return
        _state.value = State.BOOTING
        cols = initialCols
        rows = initialRows
        cloudSessionId = sessionId ?: "terminal"
        CloudExecClient.init(context)
        liveSessions.add(WeakReference(this))
        _state.value = State.RUNNING
        emit(context.getString(R.string.nm_cloud_terminal_banner) + "\r\n")
        emitPrompt()
        Log.i(TAG, "cloud terminal started for $cloudSessionId")
    }

    private fun emit(text: String) {
        _outputBytes.tryEmit(text.toByteArray(Charsets.UTF_8))
    }

    private fun emitPrompt() {
        val cwd = CloudExecClient.cwd(cloudSessionId) ?: "/var/minis/workspace"
        emit("$cwd \$ ")
    }

    /** Send raw bytes (keystrokes, control codes) to the line editor. */
    fun sendRawBytes(bytes: ByteArray) {
        if (!isRunning || bytes.isEmpty()) return
        var i = 0
        while (i < bytes.size) {
            val b = bytes[i]
            when {
                b == 0x03.toByte() -> { // Ctrl-C
                    emit("^C\r\n")
                    lineBuffer.clear()
                    CloudExecClient.stopSession(cloudSessionId)
                    emitPrompt()
                    i++
                }
                b == 0x04.toByte() -> { // Ctrl-D on an empty line ends the session
                    if (lineBuffer.isEmpty()) {
                        emit("\r\n")
                        stop()
                        return
                    }
                    i++
                }
                b == 0x1B.toByte() -> {
                    // Escape sequence (arrows, function keys): line mode
                    // has no history or completion to drive, so skip it.
                    i++
                    while (i < bytes.size && !(bytes[i] in 0x40..0x7E)) i++
                    if (i < bytes.size) i++
                }
                b == '\r'.code.toByte() || b == '\n'.code.toByte() -> {
                    emit("\r\n")
                    val line = lineBuffer.toString()
                    lineBuffer.clear()
                    runLine(line)
                    i++
                    if (b == '\r'.code.toByte() && i < bytes.size && bytes[i] == '\n'.code.toByte()) i++
                }
                b == 0x7F.toByte() || b == 0x08.toByte() -> {
                    if (lineBuffer.isNotEmpty()) {
                        lineBuffer.deleteCharAt(lineBuffer.length - 1)
                        emit("\b \b")
                    }
                    i++
                }
                b < 0x20 -> i++ // other control bytes: ignored in line mode
                else -> {
                    // One UTF-8 sequence (or a plain ASCII byte).
                    val len = when {
                        b >= 0 -> 1
                        b.toInt() and 0xE0 == 0xC0 -> 2
                        b.toInt() and 0xF0 == 0xE0 -> 3
                        else -> 4
                    }
                    val take = minOf(len, bytes.size - i)
                    val text = String(bytes, i, take, Charsets.UTF_8)
                    lineBuffer.append(text)
                    emit(text)
                    i += take
                }
            }
        }
    }

    /** Send a UTF-8 string; line endings collapse to Enter. */
    fun sendText(text: String) {
        if (text.isEmpty()) return
        sendRawBytes(text.replace("\r\n", "\r").replace('\n', '\r').toByteArray(Charsets.UTF_8))
    }

    /** Legacy API — same as [sendText] but appends Enter. */
    @Deprecated("Use sendText / sendRawBytes instead")
    fun sendInput(text: String) {
        sendText(text + "\r")
    }

    /** Ctrl-C: stop the running server command. */
    fun sendInterrupt() {
        sendRawBytes(byteArrayOf(0x03))
    }

    /** Record the window size; the server shell sees it as COLUMNS/LINES. */
    fun setWindowSize(newCols: Int, newRows: Int) {
        if (newCols <= 0 || newRows <= 0) return
        cols = newCols
        rows = newRows
        val env = LinkedHashMap(CloudExecClient.sessionEnvSnapshot(cloudSessionId))
        env["COLUMNS"] = newCols.toString()
        env["LINES"] = newRows.toString()
        CloudExecClient.setSessionEnv(cloudSessionId, env)
    }

    fun stop() {
        CloudExecClient.stopSession(cloudSessionId)
        if (_state.value != State.STOPPED) _state.value = State.STOPPED
        liveSessions.removeAll { it.get() === this || it.get() == null }
    }

    private fun applyTimezone(tz: String) {
        val env = LinkedHashMap(CloudExecClient.sessionEnvSnapshot(cloudSessionId))
        env["TZ"] = tz
        CloudExecClient.setSessionEnv(cloudSessionId, env)
    }

    private fun applyEnvMap(env: Map<String, String>) {
        if (env.isEmpty()) return
        val merged = LinkedHashMap(CloudExecClient.sessionEnvSnapshot(cloudSessionId))
        merged.putAll(env)
        CloudExecClient.setSessionEnv(cloudSessionId, merged)
    }

    /** Signal UI to wipe the emulator. */
    fun clearOutput() {
        _clearVersion.value = _clearVersion.value + 1
    }

    private fun runLine(line: String) {
        if (line.isBlank()) {
            emitPrompt()
            return
        }
        scope.launch {
            runMutex.withLock {
                try {
                    val r = CloudExecClient.shell(
                        sessionId = cloudSessionId,
                        command = line,
                        timeoutMs = 900_000L,
                        source = "terminal",
                        lineCallback = { out -> emit(out + "\r\n") },
                    )
                    if (r.status == "blocked" && r.stderr.isNotBlank()) emit(r.stderr + "\r\n")
                    if (r.status == "cancelled") emit("^C\r\n")
                } catch (e: CloudExecClient.CloudException) {
                    emit(CloudExecClient.arabicMessage(context, e) + "\r\n")
                }
                if (isRunning) emitPrompt()
            }
        }
    }
}

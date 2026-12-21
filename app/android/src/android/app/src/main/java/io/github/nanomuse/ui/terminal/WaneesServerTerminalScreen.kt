package io.github.nanomuse.ui.terminal

import androidx.compose.foundation.background
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.lazy.rememberLazyListState
import androidx.compose.foundation.text.KeyboardActions
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.filled.ArrowBack
import androidx.compose.material.icons.filled.PlayArrow
import androidx.compose.material3.Button
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.collectAsState
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateListOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.text.font.FontFamily
import androidx.compose.ui.text.input.ImeAction
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import com.openminis.app.R
import io.github.nanomuse.hub.Hub
import io.github.nanomuse.ui.muse.MuseTopAppBar
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.Job
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import org.json.JSONObject

/**
 * Wanees: the terminal runs on our server, not in a phone sandbox. Each
 * line goes to the brain device over the hub shell action and its output
 * comes back here. `cd` is tracked locally and sent as the working
 * directory; clear wipes the scrollback; stop ends the wait.
 */
@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun WaneesServerTerminalScreen(
    onBack: () -> Unit,
    initCommand: String? = null,
    sessionId: String? = null,
) {
    val context = LocalContext.current
    val scope = rememberCoroutineScope()
    val devices by Hub.devices.collectAsState()
    val me = remember { Hub.deviceId(context) }
    val server = devices.firstOrNull { it.id != me && it.isComputer && it.online && "shell" in it.actions }
    val lines = remember { mutableStateListOf<String>() }
    var input by remember { mutableStateOf("") }
    var cwd by remember { mutableStateOf("") }
    var running by remember { mutableStateOf<Job?>(null) }
    val listState = rememberLazyListState()

    // Slice 1.8: lines run through CloudExecClient (streaming output,
    // server-tracked cwd, phone-capability commands answered locally).
    val termSession = sessionId ?: "terminal"
    fun run(command: String) {
        val cmd = command.trim()
        if (cmd.isEmpty() || running != null) return
        lines.add("$ $cmd")
        input = ""
        if (cmd == "clear") {
            lines.clear()
            return
        }
        if (server == null && !cmd.startsWith("android-") && !cmd.startsWith("minis-")) {
            lines.add(context.getString(R.string.nm_terminal_no_server))
            return
        }
        running = scope.launch {
            try {
                io.github.nanomuse.cloud.CloudExecClient.init(context)
                val r = io.github.nanomuse.cloud.CloudExecClient.shell(
                    sessionId = termSession,
                    command = cmd,
                    timeoutMs = 900_000L,
                    source = "terminal",
                    lineCallback = { line ->
                        scope.launch(Dispatchers.Main) { lines.add(line) }
                    },
                )
                r.cwd?.let { cwd = it }
                if (r.status == "blocked" && r.stderr.isNotBlank()) {
                    lines.addAll(r.stderr.trimEnd('\n').split('\n'))
                }
                if (r.exitCode != 0) lines.add(context.getString(R.string.nm_terminal_exit, r.exitCode))
                if (r.output.isBlank() && r.exitCode == 0) lines.add(context.getString(R.string.nm_terminal_done))
            } catch (e: Exception) {
                lines.add(io.github.nanomuse.cloud.CloudExecClient.arabicMessage(context, e))
            }
            running = null
        }
    }

    LaunchedEffect(Unit) {
        lines.add(context.getString(R.string.nm_terminal_intro))
        initCommand?.takeIf { it.isNotBlank() }?.let { run(it) }
    }
    LaunchedEffect(lines.size) {
        if (lines.isNotEmpty()) listState.scrollToItem(lines.size - 1)
    }

    Column(Modifier.fillMaxSize().background(Color(0xFF0B0B0F))) {
        MuseTopAppBar(
            title = { Text(stringResource(R.string.nm_terminal_title), color = Color.White) },
            navigationIcon = {
                IconButton(onClick = onBack) {
                    Icon(Icons.AutoMirrored.Filled.ArrowBack, contentDescription = stringResource(R.string.settings_back), tint = Color.White)
                }
            },
        )
        Text(
            text = if (server != null) {
                stringResource(R.string.nm_terminal_on_server, server.name)
            } else {
                stringResource(R.string.nm_terminal_no_server)
            },
            color = Color(0xFFD4AF37),
            fontSize = 13.sp,
            modifier = Modifier.padding(horizontal = 16.dp, vertical = 6.dp),
        )
        LazyColumn(
            state = listState,
            modifier = Modifier.weight(1f).fillMaxWidth().padding(horizontal = 16.dp),
        ) {
            items(lines) { line ->
                Text(
                    text = line,
                    color = Color(0xFFE8E8E8),
                    fontFamily = FontFamily.Monospace,
                    fontSize = 13.sp,
                    lineHeight = 18.sp,
                )
            }
        }
        Row(
            modifier = Modifier.fillMaxWidth().padding(12.dp),
            verticalAlignment = Alignment.CenterVertically,
            horizontalArrangement = Arrangement.spacedBy(8.dp),
        ) {
            OutlinedTextField(
                value = input,
                onValueChange = { input = it },
                placeholder = { Text(stringResource(R.string.nm_terminal_hint), color = Color(0xFF9A9AA3)) },
                singleLine = true,
                enabled = running == null,
                keyboardOptions = KeyboardOptions(imeAction = ImeAction.Send),
                keyboardActions = KeyboardActions(onSend = { run(input) }),
                textStyle = MaterialTheme.typography.bodyMedium.copy(fontFamily = FontFamily.Monospace, color = Color.White),
                modifier = Modifier.weight(1f),
            )
            if (running != null) {
                OutlinedButton(onClick = {
                    io.github.nanomuse.cloud.CloudExecClient.stopSession(termSession)
                    running?.cancel(); running = null
                    lines.add(context.getString(R.string.nm_terminal_stopped))
                }) {
                    Text(stringResource(R.string.nm_terminal_stop))
                }
            } else {
                Button(onClick = { run(input) }, enabled = input.isNotBlank()) {
                    Icon(Icons.Default.PlayArrow, contentDescription = null, modifier = Modifier.size(18.dp))
                    Spacer(Modifier.size(4.dp))
                    Text(stringResource(R.string.nm_terminal_run))
                }
            }
            OutlinedButton(onClick = { lines.clear() }) {
                Text(stringResource(R.string.nm_terminal_clear))
            }
        }
    }
}

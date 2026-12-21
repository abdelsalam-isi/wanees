package com.openminis.app.ui.sandbox

import android.content.Context
import androidx.lifecycle.ViewModel
import androidx.lifecycle.viewModelScope
import com.openminis.app.R
import io.github.nanomuse.cloud.CloudExecClient
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.launch

data class RootfsManagementUiState(
    val isInstalled: Boolean = false,
    val isProcessing: Boolean = false,
    val statusMessage: String = "",
    val resultMessage: String? = null,
    val lastOperationSuccess: Boolean = false,
    val rootfsSize: Long = 0L,
    val rootfsPath: String = "",
    val hasBackup: Boolean = false,
    /** Current install phase + 0..1 progress (null when not installing). */
    val installProgress: Float? = null,
)

/**
 * Workspace management.
 *
 * // nanoMuse: Slice 1.8 — the workspace lives on the Wanees
 * server. This screen keeps its shape (status, size, prepare,
 * reset with backup, restore) but every operation is a server
 * workspace call through [CloudExecClient].
 */
class RootfsManagementViewModel : ViewModel() {

    private val _uiState = MutableStateFlow(RootfsManagementUiState())
    val uiState: StateFlow<RootfsManagementUiState> = _uiState.asStateFlow()

    fun refresh(context: Context) {
        CloudExecClient.init(context)
        _uiState.value = _uiState.value.copy(
            rootfsPath = context.getString(R.string.nm_cloud_ws_location),
        )
        viewModelScope.launch {
            try {
                val status = CloudExecClient.workspace("status")
                val sizes = status.optJSONObject("sizes")
                var total = 0L
                if (sizes != null) {
                    val keys = sizes.keys()
                    while (keys.hasNext()) total += sizes.optLong(keys.next())
                }
                val backups = status.optJSONArray("backups")
                _uiState.value = _uiState.value.copy(
                    isInstalled = status.optBoolean("ready", true),
                    rootfsSize = total,
                    hasBackup = backups != null && backups.length() > 0,
                )
            } catch (e: Exception) {
                _uiState.value = _uiState.value.copy(
                    isInstalled = false,
                    resultMessage = CloudExecClient.arabicMessage(context, e),
                    lastOperationSuccess = false,
                )
            }
        }
    }

    fun install(context: Context) {
        _uiState.value = _uiState.value.copy(
            isProcessing = true,
            statusMessage = context.getString(R.string.nm_cloud_ws_preparing),
            resultMessage = null,
            installProgress = 0f,
        )
        CloudExecClient.init(context)
        viewModelScope.launch {
            try {
                CloudExecClient.workspace("prepare")
                _uiState.value = _uiState.value.copy(
                    isProcessing = false,
                    lastOperationSuccess = true,
                    resultMessage = context.getString(R.string.nm_cloud_ws_ready),
                    installProgress = null,
                )
                refresh(context)
            } catch (e: Exception) {
                _uiState.value = _uiState.value.copy(
                    isProcessing = false,
                    lastOperationSuccess = false,
                    resultMessage = CloudExecClient.arabicMessage(context, e),
                    installProgress = null,
                )
            }
        }
    }

    fun resetRootfs(context: Context, keepUserData: Boolean) {
        _uiState.value = _uiState.value.copy(
            isProcessing = true,
            statusMessage = context.getString(R.string.nm_cloud_ws_resetting),
            resultMessage = null,
            installProgress = 0f,
        )
        CloudExecClient.init(context)
        viewModelScope.launch {
            try {
                val result = CloudExecClient.workspace("reset", keepUserData)
                _uiState.value = _uiState.value.copy(
                    isProcessing = false,
                    lastOperationSuccess = true,
                    hasBackup = !result.isNull("backup") && result.optString("backup").isNotBlank(),
                    resultMessage = context.getString(R.string.nm_cloud_ws_reset_done),
                    installProgress = null,
                )
                refresh(context)
            } catch (e: Exception) {
                _uiState.value = _uiState.value.copy(
                    isProcessing = false,
                    lastOperationSuccess = false,
                    resultMessage = CloudExecClient.arabicMessage(context, e),
                    installProgress = null,
                )
            }
        }
    }

    fun restoreBackup(context: Context) {
        _uiState.value = _uiState.value.copy(
            isProcessing = true,
            statusMessage = context.getString(R.string.nm_cloud_ws_restoring),
            resultMessage = null,
        )
        CloudExecClient.init(context)
        viewModelScope.launch {
            try {
                val result = CloudExecClient.workspace("restore")
                val restored = result.optString("restored").isNotBlank()
                _uiState.value = _uiState.value.copy(
                    isProcessing = false,
                    lastOperationSuccess = restored,
                    hasBackup = restored,
                    resultMessage = context.getString(
                        if (restored) R.string.nm_cloud_ws_restore_done
                        else R.string.nm_cloud_ws_no_backup,
                    ),
                )
                refresh(context)
            } catch (e: Exception) {
                _uiState.value = _uiState.value.copy(
                    isProcessing = false,
                    lastOperationSuccess = false,
                    resultMessage = CloudExecClient.arabicMessage(context, e),
                )
            }
        }
    }
}

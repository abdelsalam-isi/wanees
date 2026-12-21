package com.openminis.app.ui.components

import android.content.Context
import android.content.Intent
import android.net.Uri

/**
 * Wanees: opens a link in the person's browser. This replaces the old
 * in-app-browser launcher file, whose host was never mounted; the helper
 * itself is used across settings, cloud, and reach screens.
 */
fun openExternalUrl(context: Context, url: String) {
    runCatching {
        context.startActivity(
            Intent(Intent.ACTION_VIEW, Uri.parse(url)).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK),
        )
    }
}

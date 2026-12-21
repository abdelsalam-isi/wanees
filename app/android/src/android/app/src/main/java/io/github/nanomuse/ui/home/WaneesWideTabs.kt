package io.github.nanomuse.ui.home

import android.widget.Toast
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.filled.ArrowBack
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.res.stringResource
import androidx.navigation.NavHostController
import com.openminis.app.MinisApp
import com.openminis.app.R
import com.openminis.app.debug.HeadlessChatRunner
import com.openminis.app.ui.navigation.Routes
import com.openminis.app.ui.navigation.safeNavigate
import io.github.nanomuse.goals.GoalFlow
import io.github.nanomuse.home.MainChat
import io.github.nanomuse.ui.feed.FeedTab
import io.github.nanomuse.goals.GoalSessions
import io.github.nanomuse.ui.goals.GoalsTab
import io.github.nanomuse.ui.muse.MuseTopAppBar
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext

/**
 * Wanees: wide windows have no home shell, so Goals and Feed get their own
 * routes. Cards inside messages reach them through the HomeBus fallback in
 * AppNavigation; every callback lands on a real screen or a real chat.
 */
const val ROUTE_GOALS_WIDE = "wanees/goals"
const val ROUTE_FEED_WIDE = "wanees/feed"

@OptIn(ExperimentalMaterial3Api::class)
@Composable
private fun WideHeader(title: String, onBack: () -> Unit) {
    MuseTopAppBar(
        title = { Text(title) },
        navigationIcon = {
            IconButton(onClick = onBack) {
                Icon(Icons.AutoMirrored.Filled.ArrowBack, contentDescription = stringResource(R.string.settings_back))
            }
        },
    )
}

@Composable
fun WaneesGoalsWideScreen(navController: NavHostController, onBack: () -> Unit) {
    val context = LocalContext.current
    val scope = rememberCoroutineScope()
    Column(Modifier.fillMaxSize()) {
        GoalsTab(
            header = { WideHeader(stringResource(R.string.nm_tab_goals), onBack) },
            onStartGoal = { category ->
                scope.launch {
                    val app = context.applicationContext as? MinisApp ?: return@launch
                    val repo = app.chatRepositoryOrNull ?: return@launch
                    val mainId = MainChat.resolve(context, repo)
                    val opener = GoalFlow.startCreation(context, mainId, category)
                    navController.safeNavigate(Routes.chat(mainId))
                    HeadlessChatRunner.prompt(
                        context = app, sessionId = mainId, text = opener,
                        wait = false, timeoutMs = 10 * 60 * 1000L,
                    )
                }
            },
            onOpenSession = { navController.safeNavigate(Routes.chat(it)) },
            onEditRoutine = { navController.safeNavigate(Routes.scheduledTaskEdit(it)) },
            onRoutineRuns = { navController.safeNavigate(Routes.scheduledTaskRuns(it)) },
            onAllRoutines = { navController.safeNavigate(Routes.SCHEDULED_TASKS) },
        )
    }
}

@Composable
fun WaneesFeedWideScreen(navController: NavHostController, onBack: () -> Unit) {
    val context = LocalContext.current
    val scope = rememberCoroutineScope()
    Column(Modifier.fillMaxSize()) {
        FeedTab(
            header = { WideHeader(stringResource(R.string.nm_tab_feed), onBack) },
            onDiscuss = { post ->
                scope.launch {
                    val app = context.applicationContext as? MinisApp ?: return@launch
                    val id = withContext(Dispatchers.IO) {
                        GoalSessions.create(app, post.title.take(40))
                    } ?: run {
                        Toast.makeText(context, R.string.nm_feed_routine_needs_model, Toast.LENGTH_SHORT).show()
                        return@launch
                    }
                    navController.safeNavigate(Routes.chat(id))
                    val opener = context.getString(R.string.nm_feed_discuss_opener, post.title, post.body.take(1200))
                    HeadlessChatRunner.prompt(
                        context = app, sessionId = id, text = opener,
                        wait = false, timeoutMs = 10 * 60 * 1000L,
                    )
                }
            },
            onEditRoutine = { navController.safeNavigate(Routes.scheduledTaskEdit(it)) },
        )
    }
}

package io.github.nanomuse.cloud

import android.content.Context
import com.openminis.app.BuildConfig
import java.io.IOException
import java.util.concurrent.TimeUnit
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.SupervisorJob
import kotlinx.coroutines.launch
import kotlinx.coroutines.sync.Mutex
import kotlinx.coroutines.sync.withLock
import kotlinx.coroutines.withContext
import okhttp3.OkHttpClient
import okhttp3.Request

/**
 * Wanees: finds our relay's current address so sign-in needs no typing.
 *
 * The relay sits behind a tunnel whose public address rotates, so the app
 * cannot carry it as a constant. Instead [NanoMuseCloud.DEFAULT_BASE] is a
 * pointer: a small text file on a stable host whose one line is the relay's
 * address right now. Discovery reads the pointer, asks the address for its
 * `/healthz`, and only then stores it as the cloud base
 * ([NanoMuseCloud.adoptDiscoveredBase]).
 *
 * When discovery runs: at app start ([ensureBaseSoon]) and when the sign-in
 * screen opens ([ensureBase]). A stored base that still answers its health
 * check is kept as is. A stored base that fails is replaced by a fresh
 * discovery, which is how a tunnel rotation heals itself. A server the
 * person picked by hand ("Use a different server") is kept while it
 * answers; when it stops answering, discovery takes over and the settings
 * form can point back by hand.
 *
 * There is no fallback address. When the pointer or the health check fails,
 * the outcome is [Outcome.Unreachable] and the sign-in screen says so with a
 * retry. No nanoMuse cloud address exists in the defaults to fall back to.
 */
object WaneesRelayDiscovery {

    sealed interface Outcome {
        /** A base that answered its health check; [discovered] is true when this run found it. */
        data class Ready(val base: String, val discovered: Boolean) : Outcome

        /** The pointer or the relay did not answer. Nothing was stored. */
        data object Unreachable : Outcome
    }

    private val mutex = Mutex()
    private val scope = CoroutineScope(SupervisorJob() + Dispatchers.IO)

    private val http: OkHttpClient by lazy {
        OkHttpClient.Builder()
            .connectTimeout(10, TimeUnit.SECONDS)
            .readTimeout(10, TimeUnit.SECONDS)
            .build()
    }

    /**
     * Makes sure a working cloud base is stored, discovering ours when the
     * stored one is missing or silent. Serialized: the app-start run and the
     * sign-in screen's run never race.
     */
    suspend fun ensureBase(context: Context): Outcome = mutex.withLock {
        val app = context.applicationContext
        val stored = NanoMuseCloud.storedBase(app)
        if (stored != null && healthy(stored)) return Outcome.Ready(stored, discovered = false)
        val found = withContext(Dispatchers.IO) { discover() } ?: return Outcome.Unreachable
        NanoMuseCloud.adoptDiscoveredBase(app, found)
        Outcome.Ready(found, discovered = true)
    }

    /** App start: the same check in the background; the result heals the hub through the adopt step. */
    fun ensureBaseSoon(context: Context) {
        val app = context.applicationContext
        scope.launch { runCatching { ensureBase(app) } }
    }

    /** The relay address the pointer names right now, health-checked; null when anything fails. */
    private fun discover(): String? {
        val body = fetchPointer() ?: return null
        val url = parsePointer(body) ?: return null
        return if (healthy(url)) url else null
    }

    private fun fetchPointer(): String? = try {
        val req = Request.Builder()
            .url(NanoMuseCloud.DEFAULT_BASE)
            .header("User-Agent", "Wanees-Android/${BuildConfig.VERSION_NAME}")
            .get()
            .build()
        http.newCall(req).execute().use { r ->
            if (!r.isSuccessful) null else r.body?.string()
        }
    } catch (e: IOException) {
        null
    }

    private fun healthy(base: String): Boolean =
        runCatching { RelayAddress.check(base) }.isSuccess

    /**
     * The pointer file's one address: the first non-blank line, held to the
     * same rules as a typed server address (a public https host). Pure, so
     * the rules are tested without a phone.
     */
    fun parsePointer(body: String): String? {
        val line = body.lineSequence().map { it.trim() }.firstOrNull { it.isNotEmpty() } ?: return null
        if (RelayAddress.problem(line) != null) return null
        return RelayAddress.normalize(line)
    }
}

package com.wanees.app

import android.app.Activity
import android.content.Context
import android.content.SharedPreferences
import android.graphics.Color
import android.graphics.Typeface
import android.graphics.drawable.GradientDrawable
import android.os.Bundle
import android.view.Gravity
import android.view.View
import android.view.ViewGroup
import android.widget.Button
import android.widget.EditText
import android.widget.FrameLayout
import android.widget.LinearLayout
import android.widget.ScrollView
import android.widget.TextView
import android.widget.Toast
import org.json.JSONArray
import org.json.JSONObject
import java.net.HttpURLConnection
import java.net.URL
import java.util.concurrent.Executors

/**
 * Wanees — thin phone client of the Wanees kernel hub.
 *
 * One activity, four screens (chat / cards / memory / settings) plus a
 * connect screen for pairing. Talks to wanees/device_api.py over the
 * public tunnel with a pairing bearer token. UI is Arabic (RTL),
 * gold-on-dark (FYG identity), built with platform views only.
 */
class MainActivity : Activity() {

    // ---- palette (FYG gold-on-dark) ----
    private val bg = Color.parseColor("#0B0B0F")
    private val surface = Color.parseColor("#17171F")
    private val surfaceAlt = Color.parseColor("#1F1F2A")
    private val gold = Color.parseColor("#D4AF37")
    private val goldDark = Color.parseColor("#8A6D1F")
    private val textMain = Color.parseColor("#F2EFE6")
    private val textMuted = Color.parseColor("#9A968C")
    private val danger = Color.parseColor("#C0392B")

    private lateinit var prefs: SharedPreferences
    private val executor = Executors.newSingleThreadExecutor()

    private lateinit var root: LinearLayout
    private lateinit var content: FrameLayout
    private lateinit var bottomBar: LinearLayout

    private var chatScroll: ScrollView? = null
    private var chatList: LinearLayout? = null
    private var chatInput: EditText? = null
    private var sendButton: Button? = null
    private var typingView: TextView? = null

    // Proactive polling: Wanees messages first — while the chat screen
    // is visible, poll the outbox + cards every 45s and surface new
    // deliveries/cards without the owner sending anything.
    private val pollHandler = android.os.Handler(android.os.Looper.getMainLooper())
    private var chatVisible = false
    private val pollRunnable = object : Runnable {
        override fun run() {
            if (!chatVisible) return
            pollProactive()
            pollHandler.postDelayed(this, 45_000)
        }
    }

    private fun pollProactive() {
        executor.execute {
            try {
                val res = api().outbox()
                if (res.ok) {
                    val items = res.json.optJSONArray("items")
                    if (items != null && items.length() > 0) {
                        runOnUiThread {
                            for (i in 0 until items.length()) {
                                val text = items.getJSONObject(i).optString("text")
                                if (text.isNotBlank()) addBubble("📬 $text", mine = false)
                            }
                            scrollChatToBottom()
                        }
                    }
                }
                refreshCardsIntoChat()
            } catch (e: Exception) {
                // Tunnel may have rotated: rediscover the server URL so
                // the next poll (and the next manual send) reaches it.
                refreshServerUrlSync()
            }
        }
    }

    private val defaultServer = "https://example-tunnel.invalid"

    // Stable pointer to the CURRENT server URL (the tunnel rotates; the
    // watchdog republishes this file on every rotation). The app reads it
    // at startup and whenever a call fails, so the owner never edits URLs.
    private val discoveryUrl = "https://barnda.onegym.dpdns.org/wanees-url.txt"

    private val serverUrl: String
        get() = prefs.getString("serverUrl", defaultServer) ?: defaultServer
    private val token: String?
        get() = prefs.getString("token", null)

    private fun api(): ApiClient = ApiClient(serverUrl, token)

    private var connectUrlField: EditText? = null

    /** Blocking discovery fetch — call from a background thread only. */
    private fun refreshServerUrlSync(): String? {
        return try {
            val conn = URL("$discoveryUrl?t=${System.currentTimeMillis()}")
                .openConnection() as HttpURLConnection
            conn.connectTimeout = 10_000
            conn.readTimeout = 10_000
            val text = conn.inputStream.bufferedReader(Charsets.UTF_8).readText().trim()
            conn.disconnect()
            if (text.startsWith("https://")) {
                if (text != serverUrl) {
                    prefs.edit().putString("serverUrl", text).apply()
                }
                text
            } else {
                null
            }
        } catch (e: Exception) {
            null
        }
    }

    private fun refreshServerUrlAsync() {
        executor.execute {
            val fresh = refreshServerUrlSync()
            if (fresh != null) {
                runOnUiThread { connectUrlField?.setText(fresh) }
            }
        }
    }

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        prefs = getSharedPreferences("wanees", Context.MODE_PRIVATE)

        root = LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
            setBackgroundColor(bg)
            layoutDirection = View.LAYOUT_DIRECTION_RTL
        }
        root.addView(header())
        content = FrameLayout(this)
        root.addView(
            content,
            LinearLayout.LayoutParams(
                ViewGroup.LayoutParams.MATCH_PARENT, 0, 1f,
            ),
        )
        bottomBar = buildBottomBar()
        root.addView(bottomBar)
        setContentView(root)

        if (token.isNullOrEmpty()) showConnect() else showChat()
        refreshServerUrlAsync()
    }

    // ================= chrome =================

    private fun header(): View {
        val bar = LinearLayout(this).apply {
            orientation = LinearLayout.HORIZONTAL
            gravity = Gravity.CENTER_VERTICAL
            setBackgroundColor(surface)
            setPadding(dp(16), dp(10), dp(16), dp(10))
        }
        val title = TextView(this).apply {
            text = "ونيس"
            textSize = 22f
            setTextColor(gold)
            typeface = Typeface.create(Typeface.DEFAULT, Typeface.BOLD)
        }
        val sub = TextView(this).apply {
            text = "  FYG — Find Your Greatness"
            textSize = 12f
            setTextColor(textMuted)
        }
        bar.addView(title)
        bar.addView(sub)
        return bar
    }

    private fun buildBottomBar(): LinearLayout {
        val bar = LinearLayout(this).apply {
            orientation = LinearLayout.HORIZONTAL
            setBackgroundColor(surface)
            setPadding(dp(6), dp(6), dp(6), dp(6))
        }
        fun nav(label: String, action: () -> Unit): Button =
            Button(this).apply {
                text = label
                textSize = 14f
                setTextColor(textMain)
                background = rounded(surfaceAlt, 10)
                setOnClickListener { action() }
                layoutParams = LinearLayout.LayoutParams(0, dp(48), 1f).apply {
                    setMargins(dp(3), 0, dp(3), 0)
                }
            }
        bar.addView(nav("المحادثة") { showChat() })
        bar.addView(nav("الكروت") { showCards() })
        bar.addView(nav("الذاكرة") { showMemory() })
        bar.addView(nav("الإعدادات") { showSettings() })
        return bar
    }

    private fun setScreen(view: View, showNav: Boolean) {
        content.removeAllViews()
        content.addView(view)
        bottomBar.visibility = if (showNav) View.VISIBLE else View.GONE
        chatVisible = false
        pollHandler.removeCallbacks(pollRunnable)
    }

    // ================= connect =================

    private fun showConnect(message: String? = null) {
        val scroll = ScrollView(this)
        val col = LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
            setPadding(dp(20), dp(24), dp(20), dp(24))
        }
        col.addView(label("اربط تليفونك بونيس", 20f, gold, bold = true))
        col.addView(
            label(
                "اكتب كود الربط اللي وصلك واضغط «اربط الجهاز» — عنوان السيرفر " +
                    "بيتظبط لوحده، مش محتاج تعمل حاجة تانية.",
                14f, textMuted,
            ),
        )
        if (message != null) {
            col.addView(label(message, 14f, danger))
        }
        val urlField = input("رابط السيرفر", serverUrl)
        connectUrlField = urlField
        val nameField = input("اسم الجهاز", "Galaxy S26 Ultra")
        val codeField = input("كود الربط", "")
        col.addView(urlField)
        col.addView(nameField)
        col.addView(codeField)

        val pairBtn = primaryButton("اربط الجهاز")
        pairBtn.setOnClickListener {
            val url = urlField.text.toString().trim()
            val code = codeField.text.toString().trim()
            if (url.isEmpty() || code.isEmpty()) {
                toast("اكتب رابط السيرفر وكود الربط")
                return@setOnClickListener
            }
            pairBtn.isEnabled = false
            pairBtn.text = "بيربط…"
            executor.execute {
                try {
                    // The tunnel rotates: always redeem against the
                    // freshest discovered URL, never a stale field value.
                    val freshUrl = refreshServerUrlSync() ?: url
                    runOnUiThread { urlField.setText(freshUrl) }
                    val res = ApiClient(freshUrl, null)
                        .pairRedeem(code, nameField.text.toString().trim())
                    runOnUiThread {
                        pairBtn.isEnabled = true
                        pairBtn.text = "اربط الجهاز"
                        if (res.ok) {
                            prefs.edit()
                                .putString("serverUrl", freshUrl)
                                .putString("token", res.json.optString("token"))
                                .putString("deviceId", res.json.optString("device_id"))
                                .putString("userId", res.json.optString("user_id"))
                                .apply()
                            toast("اتربط ✅ أهلاً بيك")
                            showChat()
                        } else {
                            toast("الكود غلط أو انتهى — اعمل كود جديد")
                        }
                    }
                } catch (e: Exception) {
                    runOnUiThread {
                        pairBtn.isEnabled = true
                        pairBtn.text = "اربط الجهاز"
                        toast("مفيش اتصال بالسيرفر — اتأكد من الرابط")
                    }
                }
            }
        }
        col.addView(pairBtn)

        col.addView(label("عندك توكن جاهز؟ الصقه هنا:", 14f, textMuted))
        val tokenField = input("التوكن", "")
        col.addView(tokenField)
        val tokenBtn = secondaryButton("استخدم التوكن")
        tokenBtn.setOnClickListener {
            val url = urlField.text.toString().trim()
            val tok = tokenField.text.toString().trim()
            if (url.isEmpty() || tok.isEmpty()) {
                toast("اكتب الرابط والتوكن")
                return@setOnClickListener
            }
            prefs.edit().putString("serverUrl", url).putString("token", tok).apply()
            verifyAndGo()
        }
        col.addView(tokenBtn)

        scroll.addView(col)
        setScreen(scroll, showNav = false)
    }

    private fun verifyAndGo() {
        executor.execute {
            try {
                val res = try {
                    api().deviceStatus()
                } catch (first: Exception) {
                    refreshServerUrlSync()
                    api().deviceStatus()
                }
                runOnUiThread {
                    if (res.ok) {
                        prefs.edit()
                            .putString("deviceId", res.json.optString("device_id"))
                            .putString("userId", res.json.optString("user_id"))
                            .apply()
                        toast("التوكن شغال ✅")
                        showChat()
                    } else {
                        prefs.edit().remove("token").apply()
                        showConnect("التوكن مش مقبول — اربط بكود جديد")
                    }
                }
            } catch (e: Exception) {
                runOnUiThread { showConnect("مفيش اتصال بالسيرفر — اتأكد من الرابط") }
            }
        }
    }

    // ================= chat =================

    private var chatScreenView: View? = null

    private fun showChat() {
        // Build the chat screen once and reuse it, so history and the
        // input draft survive tab switches.
        val col = chatScreenView ?: buildChatScreen().also { chatScreenView = it }
        (col.parent as? ViewGroup)?.removeView(col)
        setScreen(col, showNav = true)
        chatVisible = true
        if (chatList!!.childCount == 0) {
            addBubble("أهلاً عبدالسلام، أنا ونيس. قولّي أعملك إيه؟", mine = false)
        }
        pollProactive()
        pollHandler.removeCallbacks(pollRunnable)
        pollHandler.postDelayed(pollRunnable, 45_000)
        scrollChatToBottom()
    }

    private fun buildChatScreen(): View {
        val col = LinearLayout(this).apply { orientation = LinearLayout.VERTICAL }
        chatScroll = ScrollView(this)
        chatList = LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
            setPadding(dp(12), dp(12), dp(12), dp(12))
        }
        chatScroll!!.addView(chatList)
        col.addView(
            chatScroll,
            LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, 0, 1f),
        )

        val inputRow = LinearLayout(this).apply {
            orientation = LinearLayout.HORIZONTAL
            gravity = Gravity.CENTER_VERTICAL
            setBackgroundColor(surface)
            setPadding(dp(8), dp(8), dp(8), dp(8))
        }
        chatInput = EditText(this).apply {
            hint = "اكتب لونيس…"
            setHintTextColor(textMuted)
            setTextColor(textMain)
            textSize = 16f
            maxLines = 4
            background = rounded(surfaceAlt, 18)
            setPadding(dp(14), dp(10), dp(14), dp(10))
            layoutParams = LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1f)
        }
        sendButton = Button(this).apply {
            text = "ابعت"
            textSize = 15f
            setTextColor(Color.parseColor("#141005"))
            typeface = Typeface.create(Typeface.DEFAULT, Typeface.BOLD)
            background = rounded(gold, 18)
            layoutParams = LinearLayout.LayoutParams(dp(84), dp(48)).apply {
                setMargins(dp(6), 0, 0, 0)
            }
            setOnClickListener { sendChat() }
        }
        inputRow.addView(chatInput)
        inputRow.addView(sendButton)
        col.addView(inputRow)
        return col
    }

    private fun sendChat() {
        val text = chatInput?.text?.toString()?.trim().orEmpty()
        if (text.isEmpty()) return
        chatInput?.setText("")
        addBubble(text, mine = true)
        sendButton?.isEnabled = false
        typingView = addBubble("ونيس بيكتب…", mine = false)
        executor.execute {
            try {
                val res = try {
                    api().chat(text)
                } catch (first: Exception) {
                    // Tunnel may have rotated mid-session: rediscover the
                    // server URL and retry the same message once.
                    refreshServerUrlSync()
                    api().chat(text)
                }
                runOnUiThread {
                    typingView?.let { chatList?.removeView(it) }
                    sendButton?.isEnabled = true
                    when {
                        res.status == 401 -> {
                            prefs.edit().remove("token").apply()
                            showConnect("الجلسة انتهت — اربط الجهاز تاني")
                        }
                        res.ok -> {
                            val reply = res.json.optString("reply")
                            addBubble(
                                if (reply.isBlank()) "(رد فاضي)" else reply,
                                mine = false,
                            )
                            renderCards(ApiClient.cardsOf(res.json), intoChat = true)
                        }
                        else -> addBubble(
                            "حصلت مشكلة (${res.status}): ${res.error.ifBlank { "حاول تاني" }}",
                            mine = false,
                        )
                    }
                    scrollChatToBottom()
                }
            } catch (e: Exception) {
                runOnUiThread {
                    typingView?.let { chatList?.removeView(it) }
                    sendButton?.isEnabled = true
                    addBubble("مفيش اتصال بالسيرفر دلوقتي — حاول تاني كمان شوية.", mine = false)
                    scrollChatToBottom()
                }
            }
        }
    }

    private fun refreshCardsIntoChat() {
        executor.execute {
            try {
                val res = api().cards()
                if (res.ok) {
                    runOnUiThread {
                        // Drop previously rendered card panels first so a
                        // refresh never duplicates them.
                        val list = chatList
                        if (list != null) {
                            val stale = mutableListOf<View>()
                            for (i in 0 until list.childCount) {
                                val child = list.getChildAt(i)
                                if (child.tag == "cardpanel") stale.add(child)
                            }
                            stale.forEach { list.removeView(it) }
                        }
                        renderCards(ApiClient.cardsOf(res.json), intoChat = true)
                        scrollChatToBottom()
                    }
                }
            } catch (e: Exception) {
                // Silent: chat still works; cards screen surfaces errors.
            }
        }
    }

    private fun addBubble(text: String, mine: Boolean): TextView {
        val tv = TextView(this).apply {
            this.text = text
            textSize = 16f
            setTextColor(if (mine) Color.parseColor("#141005") else textMain)
            background = rounded(if (mine) gold else surfaceAlt, 16)
            setPadding(dp(14), dp(10), dp(14), dp(10))
            layoutParams = LinearLayout.LayoutParams(
                ViewGroup.LayoutParams.WRAP_CONTENT,
                ViewGroup.LayoutParams.WRAP_CONTENT,
            ).apply {
                gravity = if (mine) Gravity.END else Gravity.START
                setMargins(dp(4), dp(4), dp(4), dp(4))
            }
        }
        chatList?.addView(tv)
        scrollChatToBottom()
        return tv
    }

    private fun scrollChatToBottom() {
        chatScroll?.post { chatScroll?.fullScroll(View.FOCUS_DOWN) }
    }

    // ================= cards =================

    private fun showCards() {
        val scroll = ScrollView(this)
        val col = LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
            setPadding(dp(16), dp(16), dp(16), dp(16))
        }
        col.addView(label("كروت مستنية موافقتك", 19f, gold, bold = true))
        val holder = LinearLayout(this).apply { orientation = LinearLayout.VERTICAL }
        col.addView(holder)
        holder.addView(label("بيحمّل…", 14f, textMuted))
        scroll.addView(col)
        setScreen(scroll, showNav = true)

        executor.execute {
            try {
                val res = api().cards()
                runOnUiThread {
                    holder.removeAllViews()
                    when {
                        res.status == 401 -> {
                            prefs.edit().remove("token").apply()
                            showConnect("الجلسة انتهت — اربط الجهاز تاني")
                        }
                        res.ok -> {
                            val cards = ApiClient.cardsOf(res.json)
                            if (cards.length() == 0) {
                                holder.addView(label("مفيش كروت مستنية — كله تمام ✅", 15f, textMuted))
                            } else {
                                for (i in 0 until cards.length()) {
                                    holder.addView(cardPanel(cards.getJSONObject(i)) { showCards() })
                                }
                            }
                        }
                        else -> holder.addView(label("مشكلة (${res.status}): ${res.error}", 14f, danger))
                    }
                }
            } catch (e: Exception) {
                runOnUiThread {
                    holder.removeAllViews()
                    holder.addView(label("مفيش اتصال بالسيرفر", 14f, danger))
                }
            }
        }
    }

    private fun renderCards(cards: JSONArray, intoChat: Boolean) {
        if (cards.length() == 0) return
        for (i in 0 until cards.length()) {
            val panel = cardPanel(cards.getJSONObject(i)) { refreshCardsIntoChat() }
            if (intoChat) chatList?.addView(panel)
        }
    }

    private fun cardPanel(card: JSONObject, afterDecide: () -> Unit): View {
        val panel = LinearLayout(this).apply {
            tag = "cardpanel"
            orientation = LinearLayout.VERTICAL
            background = roundedStroke(surface, goldDark, 14)
            setPadding(dp(14), dp(12), dp(14), dp(12))
            layoutParams = LinearLayout.LayoutParams(
                ViewGroup.LayoutParams.MATCH_PARENT,
                ViewGroup.LayoutParams.WRAP_CONTENT,
            ).apply { setMargins(dp(4), dp(6), dp(4), dp(6)) }
        }
        panel.addView(label("محتاج موافقتك قبل ما أكمل", 15f, gold, bold = true))
        val action = card.optString("action")
        val reason = card.optString("reason")
        panel.addView(label(reason.ifBlank { action }, 15f, textMain))
        val args = card.optJSONObject("args")
        if (args != null && args.length() > 0) {
            panel.addView(label(args.toString(), 12f, textMuted))
        }
        val row = LinearLayout(this).apply {
            orientation = LinearLayout.HORIZONTAL
            setPadding(0, dp(8), 0, 0)
        }
        val cardId = card.optString("id")
        val approveBtn = Button(this).apply {
            text = "موافق"
            setTextColor(Color.parseColor("#141005"))
            typeface = Typeface.create(Typeface.DEFAULT, Typeface.BOLD)
            background = rounded(gold, 12)
            layoutParams = LinearLayout.LayoutParams(0, dp(46), 1f)
                .apply { setMargins(0, 0, dp(6), 0) }
        }
        val denyBtn = Button(this).apply {
            text = "لأ"
            setTextColor(textMain)
            background = rounded(danger, 12)
            layoutParams = LinearLayout.LayoutParams(0, dp(46), 1f)
        }
        fun decide(approved: Boolean) {
            approveBtn.isEnabled = false
            denyBtn.isEnabled = false
            executor.execute {
                try {
                    val res = api().decide(cardId, approved)
                    runOnUiThread {
                        if (res.ok) {
                            toast(if (approved) "اتنفذت ✅" else "اترفضت — مفيش حاجة اتعملت")
                            afterDecide()
                        } else {
                            approveBtn.isEnabled = true
                            denyBtn.isEnabled = true
                            toast("مشكلة: ${res.error.ifBlank { res.status.toString() }}")
                        }
                    }
                } catch (e: Exception) {
                    runOnUiThread {
                        approveBtn.isEnabled = true
                        denyBtn.isEnabled = true
                        toast("مفيش اتصال بالسيرفر")
                    }
                }
            }
        }
        approveBtn.setOnClickListener { decide(true) }
        denyBtn.setOnClickListener { decide(false) }
        row.addView(approveBtn)
        row.addView(denyBtn)
        panel.addView(row)
        return panel
    }

    // ================= memory =================

    private fun showMemory() {
        val col = LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
            setPadding(dp(16), dp(16), dp(16), dp(16))
        }
        col.addView(label("اللي ونيس فاكره عنك", 19f, gold, bold = true))
        val searchRow = LinearLayout(this).apply {
            orientation = LinearLayout.HORIZONTAL
            gravity = Gravity.CENTER_VERTICAL
        }
        val searchField = input("دوّر في الذاكرة…", "").apply {
            layoutParams = LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1f)
        }
        val searchBtn = secondaryButton("دوّر").apply {
            layoutParams = LinearLayout.LayoutParams(dp(84), dp(48))
                .apply { setMargins(dp(6), 0, 0, 0) }
        }
        searchRow.addView(searchField)
        searchRow.addView(searchBtn)
        col.addView(searchRow)

        val scroll = ScrollView(this)
        val holder = LinearLayout(this).apply { orientation = LinearLayout.VERTICAL }
        scroll.addView(holder)
        col.addView(
            scroll,
            LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, 0, 1f),
        )
        setScreen(col, showNav = true)

        fun load(query: String) {
            holder.removeAllViews()
            holder.addView(label("بيحمّل…", 14f, textMuted))
            executor.execute {
                try {
                    val res = api().memory(query)
                    runOnUiThread {
                        holder.removeAllViews()
                        when {
                            res.status == 401 -> {
                                prefs.edit().remove("token").apply()
                                showConnect("الجلسة انتهت — اربط الجهاز تاني")
                            }
                            res.ok -> {
                                val facts = ApiClient.factsOf(res.json)
                                holder.addView(
                                    label("إجمالي الحقائق: ${res.json.optInt("count")}", 13f, textMuted),
                                )
                                if (facts.length() == 0) {
                                    holder.addView(label("مفيش حاجة مطابقة", 15f, textMuted))
                                }
                                for (i in 0 until facts.length()) {
                                    val f = facts.getJSONObject(i)
                                    val item = LinearLayout(this).apply {
                                        orientation = LinearLayout.VERTICAL
                                        background = rounded(surface, 12)
                                        setPadding(dp(12), dp(10), dp(12), dp(10))
                                        layoutParams = LinearLayout.LayoutParams(
                                            ViewGroup.LayoutParams.MATCH_PARENT,
                                            ViewGroup.LayoutParams.WRAP_CONTENT,
                                        ).apply { setMargins(0, dp(4), 0, dp(4)) }
                                    }
                                    item.addView(label(f.optString("value"), 15f, textMain))
                                    item.addView(label(f.optString("key"), 11f, textMuted))
                                    holder.addView(item)
                                }
                            }
                            else -> holder.addView(label("مشكلة (${res.status}): ${res.error}", 14f, danger))
                        }
                    }
                } catch (e: Exception) {
                    runOnUiThread {
                        holder.removeAllViews()
                        holder.addView(label("مفيش اتصال بالسيرفر", 14f, danger))
                    }
                }
            }
        }
        searchBtn.setOnClickListener { load(searchField.text.toString().trim()) }
        load("")
    }

    // ================= settings =================

    private fun showSettings() {
        val scroll = ScrollView(this)
        val col = LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
            setPadding(dp(20), dp(20), dp(20), dp(20))
        }
        col.addView(label("الإعدادات", 20f, gold, bold = true))

        col.addView(label("رابط السيرفر (بيتغير لما التونل يلف — حدّثه هنا)", 13f, textMuted))
        val urlField = input("رابط السيرفر", serverUrl)
        col.addView(urlField)
        val saveUrlBtn = secondaryButton("احفظ الرابط")
        saveUrlBtn.setOnClickListener {
            val url = urlField.text.toString().trim()
            if (url.isEmpty()) {
                toast("الرابط فاضي")
                return@setOnClickListener
            }
            prefs.edit().putString("serverUrl", url).apply()
            toast("اتحفظ ✅")
        }
        col.addView(saveUrlBtn)

        val testBtn = secondaryButton("جرّب الاتصال")
        val statusLabel = label("", 14f, textMuted)
        testBtn.setOnClickListener {
            statusLabel.text = "بيجرّب…"
            executor.execute {
                try {
                    val h = api().health()
                    val s = api().deviceStatus()
                    runOnUiThread {
                        statusLabel.text = when {
                            s.ok -> "الاتصال شغال ✅ الجهاز مربوط (${s.json.optString("device_id")})"
                            h.ok -> "السيرفر بيرد بس التوكن مش مقبول — اربط من جديد"
                            else -> "السيرفر مش بيرد — حدّث الرابط"
                        }
                    }
                } catch (e: Exception) {
                    runOnUiThread { statusLabel.text = "مفيش اتصال — حدّث الرابط وحاول تاني" }
                }
            }
        }
        col.addView(testBtn)
        col.addView(statusLabel)

        val tok = token ?: ""
        val masked = if (tok.length > 8) tok.take(4) + "…" + tok.takeLast(4) else "—"
        col.addView(label("التوكن: $masked", 13f, textMuted))
        col.addView(label("الجهاز: ${prefs.getString("deviceId", "—")}", 13f, textMuted))
        col.addView(label("المستخدم: ${prefs.getString("userId", "—")}", 13f, textMuted))

        val unpairBtn = Button(this).apply {
            text = "افصل الجهاز ده"
            setTextColor(textMain)
            background = rounded(danger, 12)
            layoutParams = LinearLayout.LayoutParams(
                ViewGroup.LayoutParams.MATCH_PARENT, dp(48),
            ).apply { setMargins(0, dp(16), 0, 0) }
            setOnClickListener {
                prefs.edit().remove("token").remove("deviceId").remove("userId").apply()
                showConnect("اتفصل الجهاز — اربط بكود جديد لو عاوز تكمل")
            }
        }
        col.addView(unpairBtn)

        col.addView(
            label(
                "ونيس 0.1.0 — نسخة تجربة. المحادثة والكروت والذاكرة شغالين على " +
                    "نفس مخ ونيس اللي على واتساب.",
                12f, textMuted,
            ),
        )
        scroll.addView(col)
        setScreen(scroll, showNav = true)
    }

    // ================= view factories =================

    private fun dp(v: Int): Int = (v * resources.displayMetrics.density).toInt()

    private fun rounded(color: Int, radiusDp: Int): GradientDrawable =
        GradientDrawable().apply {
            shape = GradientDrawable.RECTANGLE
            cornerRadius = dp(radiusDp).toFloat()
            setColor(color)
        }

    private fun roundedStroke(color: Int, stroke: Int, radiusDp: Int): GradientDrawable =
        GradientDrawable().apply {
            shape = GradientDrawable.RECTANGLE
            cornerRadius = dp(radiusDp).toFloat()
            setColor(color)
            setStroke(dp(1), stroke)
        }

    private fun label(text: String, size: Float, color: Int, bold: Boolean = false): TextView =
        TextView(this).apply {
            this.text = text
            textSize = size
            setTextColor(color)
            if (bold) typeface = Typeface.create(Typeface.DEFAULT, Typeface.BOLD)
            setPadding(0, dp(4), 0, dp(4))
        }

    private fun input(hint: String, value: String): EditText =
        EditText(this).apply {
            this.hint = hint
            setText(value)
            setHintTextColor(textMuted)
            setTextColor(textMain)
            textSize = 15f
            background = rounded(surfaceAlt, 12)
            setPadding(dp(14), dp(12), dp(14), dp(12))
            layoutParams = LinearLayout.LayoutParams(
                ViewGroup.LayoutParams.MATCH_PARENT,
                ViewGroup.LayoutParams.WRAP_CONTENT,
            ).apply { setMargins(0, dp(6), 0, dp(6)) }
        }

    private fun primaryButton(text: String): Button =
        Button(this).apply {
            this.text = text
            textSize = 16f
            setTextColor(Color.parseColor("#141005"))
            typeface = Typeface.create(Typeface.DEFAULT, Typeface.BOLD)
            background = rounded(gold, 14)
            layoutParams = LinearLayout.LayoutParams(
                ViewGroup.LayoutParams.MATCH_PARENT, dp(52),
            ).apply { setMargins(0, dp(10), 0, dp(10)) }
        }

    private fun secondaryButton(text: String): Button =
        Button(this).apply {
            this.text = text
            textSize = 15f
            setTextColor(textMain)
            background = rounded(surfaceAlt, 12)
            layoutParams = LinearLayout.LayoutParams(
                ViewGroup.LayoutParams.MATCH_PARENT, dp(48),
            ).apply { setMargins(0, dp(6), 0, dp(6)) }
        }

    private fun toast(msg: String) {
        Toast.makeText(this, msg, Toast.LENGTH_LONG).show()
    }
}

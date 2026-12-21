package io.github.nanomuse.deeplink

import com.openminis.app.deeplink.DeepLinkAction
import com.openminis.app.ui.navigation.Routes
import io.github.nanomuse.ui.home.HomeTab

/**
 * Wanees: the app's main screens by name, for `wanees://screen/<id>` links
 * and for the brain's app map (assets/capabilities.json mirrors this list;
 * a unit test keeps the two in step).
 *
 * A screen is either a home tab or a navigation route. [actionFor] turns an
 * id into the same [DeepLinkAction] the existing link parser produces, so
 * opening a screen by name rides the one navigation path the app already has.
 */
object WaneesScreens {

    data class Screen(
        val id: String,
        val nameAr: String,
        val purposeAr: String,
        val route: String?,
        val tab: HomeTab?,
        val mainActions: List<String>,
    ) {
        val deepLink: String get() = "wanees://screen/$id"
    }

    val all: List<Screen> = listOf(
        Screen("home", "الرئيسية", "الشات الرئيسي مع وانيس", null, HomeTab.CHAT,
            listOf("chat.send", "chat.voice", "chat.attach", "chat.new")),
        Screen("feed", "الخلاصة", "منشورات وملخصات بيجهزها وانيس", null, HomeTab.FEED,
            listOf("feed.open_post", "feed.refresh")),
        Screen("ideas", "الأفكار", "أفكار واقتراحات من وانيس", null, HomeTab.IDEAS,
            listOf("ideas.open", "ideas.use")),
        Screen("goals", "الأهداف", "أهدافك وتقدمك فيها", null, HomeTab.GOALS,
            listOf("goals.add", "goals.open")),
        Screen("library", "المكتبة", "ملفات ومحتوى محفوظ", null, HomeTab.LIBRARY,
            listOf("library.open")),
        Screen("chats", "كل المحادثات", "كل محادثاتك مع وانيس", io.github.nanomuse.ui.home.ROUTE_ALL_CHATS, null,
            listOf("chats.open", "chats.search")),
        Screen("sessions", "الجلسات", "جلسات الشات وملفاتها", Routes.SESSION_LIST, null,
            listOf("sessions.open", "sessions.delete")),
        Screen("settings", "الإعدادات", "إعدادات التطبيق كله", Routes.SETTINGS, null,
            listOf("settings.open_section")),
        Screen("models", "النماذج", "اختيار نموذج الذكاء الاصطناعي", io.github.nanomuse.ui.models.ROUTE_MODELS, null,
            listOf("models.pick", "models.cloud_switch")),
        Screen("providers", "مزودو النماذج", "مفاتيح النماذج الخاصة بيك", Routes.PROVIDER_LIST, null,
            listOf("providers.add", "providers.open")),
        Screen("account", "الحساب", "حسابك في سحابة وانيس واستهلاكك", io.github.nanomuse.ui.cloud.ROUTE_CLOUD_ACCOUNT, null,
            listOf("account.sign_out", "account.sessions", "account.invite")),
        Screen("signin", "تسجيل الدخول", "الدخول بالإيميل وكود التأكيد", io.github.nanomuse.ui.cloud.ROUTE_CLOUD_SIGN_IN, null,
            listOf("signin.send_code", "signin.verify")),
        Screen("hands", "التحكم في الجهاز", "إيدين وانيس على الموبايل والأذونات", io.github.nanomuse.ui.hands.ROUTE_HANDS, null,
            listOf("hands.toggle", "hands.permissions")),
        Screen("computers", "أجهزتي", "أجهزتك التانية المتصلة بوانيس", io.github.nanomuse.ui.reach.ROUTE_COMPUTERS, null,
            listOf("computers.open", "computers.task")),
        Screen("connectors", "الموصلات", "ربط خدمات خارجية بوانيس", io.github.nanomuse.ui.connectors.ROUTE_CONNECTORS, null,
            listOf("connectors.connect", "connectors.open")),
        Screen("coding", "البرمجة", "شغل برمجة بمساعدة وانيس", io.github.nanomuse.ui.coding.ROUTE_CODING, null,
            listOf("coding.open_project")),
        Screen("avatar", "استوديو الصورة", "صورة وشكل وانيس", io.github.nanomuse.ui.avatar.ROUTE_AVATAR_STUDIO, null,
            listOf("avatar.create", "avatar.pick")),
        Screen("profile", "شخصية وانيس", "اسم وانيس وشخصيته", io.github.nanomuse.ui.profile.ROUTE_AGENT_PROFILE, null,
            listOf("profile.edit_name", "profile.edit_soul")),
        Screen("files", "الملفات", "ملفات مساحة شغل وانيس", Routes.FILE_BROWSER, null,
            listOf("files.open", "files.share")),
        Screen("terminal", "الطرفية", "طرفية لينكس على الموبايل", Routes.terminal(), null,
            listOf("terminal.run")),
        Screen("memory", "الذاكرة", "اللي وانيس فاكره عنك", Routes.MEMORY, null,
            listOf("memory.open", "memory.delete")),
        Screen("skills", "المهارات", "مهارات وانيس الإضافية", Routes.SKILLS, null,
            listOf("skills.open", "skills.toggle")),
        Screen("mcp", "تكاملات MCP", "أدوات خارجية بصيغة MCP", Routes.MCP, null,
            listOf("mcp.add", "mcp.toggle")),
        Screen("backup", "النسخ الاحتياطي", "نسخ بياناتك احتياطيا واستعادتها", Routes.BACKUP, null,
            listOf("backup.now", "backup.restore")),
        Screen("storage", "التخزين", "مساحة التخزين وملفات التطبيق", Routes.STORAGE, null,
            listOf("storage.open")),
        Screen("network", "الشبكة", "حالة الشبكة والاتصال", io.github.nanomuse.ui.net.ROUTE_NETWORK, null,
            listOf("network.check")),
        Screen("media_models", "نماذج الصور والفيديو", "نماذج توليد الصور والفيديو", io.github.nanomuse.ui.media.ROUTE_MEDIA_MODELS, null,
            listOf("media_models.pick")),
        Screen("data_controls", "التحكم في البيانات", "بياناتك عند السيرفر وحذفها", io.github.nanomuse.ui.cloud.ROUTE_DATA_CONTROLS, null,
            listOf("data_controls.toggle", "data_controls.delete")),
        Screen("system_files", "ملفات النظام", "ملفات نظام وانيس الداخلية", io.github.nanomuse.ui.sysfiles.ROUTE_SYSTEM_FILES, null,
            listOf("system_files.open")),
    )

    private val byId: Map<String, Screen> = all.associateBy { it.id }

    fun screen(id: String): Screen? = byId[id.trim().lowercase()]

    /** The navigation action for `wanees://screen/<id>`; Unknown for an id the map does not know. */
    fun actionFor(id: String): DeepLinkAction {
        val s = screen(id) ?: return DeepLinkAction.Unknown
        return when {
            s.tab != null -> DeepLinkAction.OpenHomeTab(s.tab)
            s.route != null -> DeepLinkAction.OpenSettingsScreen(s.route)
            else -> DeepLinkAction.Unknown
        }
    }
}

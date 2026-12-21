# Wanees button audit 01 — Chat and home surfaces

Scope audited (all `.kt` files, grep + handler tracing into view models, repositories, hub, navigation):
`com/openminis/app/ui/chat/` (incl. `voice/`), `io/github/nanomuse/ui/chat/`, `io/github/nanomuse/ui/home/`,
`io/github/nanomuse/ui/header/`, `io/github/nanomuse/ui/muse/`.

Path legend for the Handler column: `O/` = `com/openminis/app/ui/chat/`, `N/` = `io/github/nanomuse/ui/`
(e.g. `N/home/SideChatDrawer.kt:166`). Line numbers are handler definition lines in the audited tree.

Classes: **WORKS** = real traced effect · **DEAD** = empty/no-op/unreachable/silently swallowed ·
**SERVER-WIREABLE** = function exists in our stack (relay/kernel hub/device tools) but button not connected ·
**SANDBOX-DEFERRED** = needs the on-phone proot sandbox (off critical path).

Arabic labels resolved from `res/values-ar/strings.xml` + `nm_strings.xml` (all 418 keys used in scope have Arabic).
Hardcoded literals are quoted as-is and marked *(hardcoded)*. Data-driven labels (model/session/device/file names) are marked *(data)*.

Route check: every navigation target below was verified against `AppNavigation.kt` registrations
(`SESSION_LIST`, `CHAT`, `SETTINGS`, `TERMINAL`, `CHAT_FILES`, `FILE_PREVIEW`, `MODEL_GROUPS`, `SCHEDULED_TASKS`,
`SHARED_FOLDERS`, `ROUTE_ALL_CHATS`, `ROUTE_SYSTEM_FILES`, `ROUTE_CODING`, `ROUTE_AGENT_PROFILE`, `ROUTE_NETWORK`,
`ROUTE_CLOUD_ACCOUNT`, `ROUTE_AVATAR_STUDIO`, `SOUL`, `PROVIDER_LIST`, `ADD_PROVIDER_PATTERN`) and the deep-link
parser `DeepLinkHandler.parseSettingsPath`. **No missing routes found.** Both `ChatScreen` hosts
(`NanoMuseHome.kt:444`, `ChatSplitScaffold.kt:875`) wire every callback; the `= {}` defaults in
`ChatScreen.kt:513-530` are never the live wiring.

Out-of-scope components invoked from these surfaces (internal controls belong to other audit areas, invocation traced here):
`SessionAccessMenuItem` (ui/guard), `RiskApprovalHost` (ui/guard), `NamingCard`/`AvatarOptionsCard`/`AvatarShareCard`/
`AvatarConfirmCard`/`AllowanceWaysCard`/`ThumbsRow`/`StopAskCard` (ui/onboarding, ui/avatar, ui/cloud, ui/feedback),
`BrowserSheet`, `UrlPreviewSheet`, `WebPreview*`, `ImageGalleryViewer`, `MinisFullscreenVideoPlayer`,
`SessionEditSheet` (ui/sessions), `UnifiedModelPickerSheet`/`QuickTestSheet` (ui/components), `DeviceConversationPanel`
(ui/cloud), Feed/Ideas/Goals/Library tab bodies. `AssistantMessageView` (`O/ChatAssistantMessageUI.kt:325`) is dead code
with no call site (its own comment at :352/:613 says so); its banner instance is not counted separately.
Markdown task-list `Checkbox(onCheckedChange = null)` (`O/StreamingMarkdownText.kt:1851`) is a disabled display glyph, not a control.

| # | Screen | Control (Arabic label) | Handler file:line | Class | Evidence | Unit-testable |
|---|--------|------------------------|-------------------|-------|----------|---------------|
| 1 | Home bottom bar | المحادثة (Chat tab) | N/home/MuseBottomBar.kt:138 | WORKS | `onSelect(tab)` → `NanoMuseHome.kt:404` sets `tab`; re-tap on Chat from a side chat calls `showMain()` | Yes |
| 2 | Home bottom bar | الخلاصة (Feed tab) | N/home/MuseBottomBar.kt:138 | WORKS | `onSelect(FEED)` → `tab=FEED`, renders `FeedTab` (`NanoMuseHome.kt:516`) | Yes |
| 3 | Home bottom bar | أفكار (Ideas tab) | N/home/MuseBottomBar.kt:138 | WORKS | `onSelect(IDEAS)` → renders `IdeasTab` (`NanoMuseHome.kt:522`) | Yes |
| 4 | Home bottom bar | الأهداف (Goals tab) | N/home/MuseBottomBar.kt:138 | WORKS | `onSelect(GOALS)` → renders `GoalsTab` (`NanoMuseHome.kt:529`) | Yes |
| 5 | Home bottom bar | المكتبة (Library tab) | N/home/MuseBottomBar.kt:138 | WORKS | `onSelect(LIBRARY)` → renders `LibraryTab` (`NanoMuseHome.kt:538`) | Yes |
| 6 | Tab header (Feed/Ideas/Goals/Library) | المحادثات (hamburger) | N/home/NanoMuseHome.kt:634 | WORKS | `onOpenDrawer` → `openDrawer()` opens `ModalNavigationDrawer` (`NanoMuseHome.kt:355`) | Yes |
| 7 | Tab header (Feed) | الخلاصة (Tune) | N/home/NanoMuseHome.kt:642 | WORKS | Sets `FeedUi.settingsOpen.value = true`, opening feed settings in `FeedTab` | Yes |
| 8 | Tab header | المزيد (•••) | N/home/NanoMuseHome.kt:649 | WORKS | `menu = true` opens the header `DropdownMenu` (rows 9-14) | Yes |
| 9 | Tab header menu (Chat tab) | مساعدو البرمجة | N/home/NanoMuseHome.kt:656 | WORKS | `safeNavigate(ROUTE_CODING)`; route registered `AppNavigation.kt:744` | Yes |
| 10 | Tab header menu (Goals) | كل المهام المتكررة | N/home/NanoMuseHome.kt:663 | WORKS | `safeNavigate(Routes.SCHEDULED_TASKS)`; registered `AppNavigation.kt:1634` | Yes |
| 11 | Tab header menu (Library) | المجلدات المشتركة | N/home/NanoMuseHome.kt:669 | WORKS | `safeNavigate(Routes.SHARED_FOLDERS)`; registered `AppNavigation.kt:996` | Yes |
| 12 | Tab header menu (Library) | تصفح ملفات المحادثة | N/home/NanoMuseHome.kt:674 | WORKS | `safeNavigate(Routes.chatFiles(mainSessionId))` → `CHAT_FILES` registered `AppNavigation.kt:1347`; sandbox session file tree read as host files via PRootKernel path mapping (no shell process needed to browse) | Yes |
| 13 | Tab header menu | ملفات النظام | N/home/NanoMuseHome.kt:682 | WORKS | `safeNavigate(ROUTE_SYSTEM_FILES)`; registered `AppNavigation.kt:619` | Yes |
| 14 | Tab header menu | الإعدادات | N/home/NanoMuseHome.kt:686 | WORKS | `safeNavigate(Routes.SETTINGS)`; registered `AppNavigation.kt:814` | Yes |
| 15 | Tab header | مساعدك. دوس عشان تغيّر اسمه أو أيقونته أو شكله. (avatar disc) | N/home/MuseHeader.kt:83 | WORKS | `onAvatarClick` → `safeNavigate(ROUTE_AGENT_PROFILE)` (`NanoMuseHome.kt:508`); registered `AppNavigation.kt:753` | Yes |
| 16 | Tab header | اسم الوكيل (name pill, data) | N/home/MuseHeader.kt:136 | WORKS | `onNameClick ?: onAvatarClick` → agent profile route as row 15 | Yes |
| 17 | Chats drawer | المحادثة الرئيسية | N/home/SideChatDrawer.kt:166 | WORKS | `onOpenMain` → `closeDrawer(); showMain()` (`NanoMuseHome.kt:385`) switches chat session state | Yes |
| 18 | Chats drawer | الأجهزة | N/home/SideChatDrawer.kt:194 | WORKS | `onDevices` → `safeNavigate(ROUTE_CLOUD_ACCOUNT)` (account/devices page); registered `AppNavigation.kt:699` | Yes |
| 19 | Chats drawer | مساعدو البرمجة | N/home/SideChatDrawer.kt:226 | WORKS | Shown only when `codingComputers > 0`; `onCoding` → `safeNavigate(ROUTE_CODING)` | Yes |
| 20 | Chats drawer | محادثة جهاز (device name, data) | N/home/SideChatDrawer.kt:267 | WORKS | `onOpenDeviceChat(id)` → `showDeviceConversation(id)` mounts `DeviceConversationPanel` (hub device chat, `NanoMuseHome.kt:580`) | Partial (hub send needs device) |
| 21 | Chats drawer | كل المحادثات | N/home/SideChatDrawer.kt:306 | WORKS | `onAllChats` → `safeNavigate(ROUTE_ALL_CHATS)` → `SessionListScreen`; registered `AppNavigation.kt:777` | Yes |
| 22 | Chats drawer | عنوان محادثة جانبية (session title, data) | N/home/SideChatDrawer.kt:454 | WORKS | `combinedClickable onClick` → `onOpenSession(session.id)` → `showSession(id)` (`NanoMuseHome.kt:386`) | Yes |
| 23 | Chats drawer | ضغطة مطولة على محادثة جانبية | N/home/SideChatDrawer.kt:454 | WORKS | `onLongClick = { menu = true }` opens row menu (row 24) | Yes |
| 24 | Chats drawer row menu | خلي دي المحادثة الرئيسية | N/home/SideChatDrawer.kt:479 | WORKS | `onSetMain()` → `MainChat.set(context, id); showSession(id)` (`NanoMuseHome.kt:393`) | Yes |
| 25 | Chats drawer | الإعدادات | N/home/SideChatDrawer.kt:371 | WORKS | `onSettings` → `safeNavigate(Routes.SETTINGS)` | Yes |
| 26 | Chats drawer | ملفات النظام | N/home/SideChatDrawer.kt:383 | WORKS | `onSystemFiles` → `safeNavigate(ROUTE_SYSTEM_FILES)` | Yes |
| 27 | Chats drawer | بحث (search field) | N/home/SideChatDrawer.kt:409 | WORKS | `onValueChange = { query = it }`; `query` filters `sideChats` (:132) and `visibleDeviceChats` (:119) live | Yes |
| 28 | Chats drawer | محادثة جانبية جديدة | N/home/SideChatDrawer.kt:425 | WORKS | `onNewChat` → `newChatPickerOpen = true` opens `DeviceChatStartDialog` (rows 29-31) | Yes |
| 29 | New-chat device dialog | على الجهاز ده | N/home/DeviceChatStartDialog.kt:34 | WORKS | `onLocal` → `showSession("__new__<uuid>")` opens a local draft chat (`NanoMuseHome.kt:590`) | Yes |
| 30 | New-chat device dialog | اسم الجهاز (device name, data) | N/home/DeviceChatStartDialog.kt:42 | WORKS | `onDevice(device)` → `DeviceConversations.open(...).create(target)` on IO, success opens device conversation, failure shows toast (`NanoMuseHome.kt:591`); offline devices show مش متصل but stay tappable and fail honestly with toast | Partial (hub create needs network/device) |
| 31 | New-chat device dialog | إلغاء | N/home/DeviceChatStartDialog.kt:57 | WORKS | `onDismiss` → `newChatPickerOpen = false` | Yes |
| 32 | Chat background settings | الافتراضي | N/chat/ChatBackgroundSettings.kt:33 | WORKS | `SettingsChoiceRow onSelect` removes `ChatBackground.KEY` pref; `rememberChatBackground()` recolors chat canvas | Yes |
| 33 | Chat background settings | دافئ | N/chat/ChatBackgroundSettings.kt:33 | WORKS | `onSelect` writes pref `warm`; canvas color updates via pref listener | Yes |
| 34 | Chat background settings | أزرق | N/chat/ChatBackgroundSettings.kt:33 | WORKS | `onSelect` writes pref `blue` | Yes |
| 35 | Chat background settings | أخضر | N/chat/ChatBackgroundSettings.kt:33 | WORKS | `onSelect` writes pref `green` | Yes |
| 36 | Chat background settings | بنفسجي | N/chat/ChatBackgroundSettings.kt:33 | WORKS | `onSelect` writes pref `purple` | Yes |
| 37 | Chat header | مساعدك. دوس عشان تغيّر اسمه أو أيقونته أو شكله. (avatar) | O/ChatScreen.kt:2513 | WORKS | `openAgentProfile(context)` (`N/header/NanoMuseHeader.kt:123`) → `minis://settings/profile` → `DeepLinkHandler:209` → `ROUTE_AGENT_PROFILE` (registered); wide/non-main variant at :2523 same handler | Yes |
| 38 | Chat header (main chat) | اسم الوكيل (name pill, data) | O/ChatScreen.kt:2560 | WORKS | `openAgentProfile(context)` as row 37 | Yes |
| 39 | Chat header (outside home shell) | اسم الوكيل (title capsule, data) | O/ChatScreen.kt:2579 | WORKS | `openSoulSettings(context)` (`N/header/NanoMuseHeader.kt:118`) → `minis://settings/soul` → `Routes.SOUL` (registered `AppNavigation.kt:1533`) | Yes |
| 40 | Chat header | المزوّد/النموذج (model rows, data) | O/ChatScreen.kt:2606 | WORKS | `showModelPicker = true` opens `ModelPickerSheet` (rows 230+) | Yes |
| 41 | Chat header | قوة التفكير (thinking badge, level name) | O/ChatScreen.kt:2772 | WORKS | `showThinkingLevelSheet = true` opens `ThinkingLevelSheet` (`O/ChatScreen.kt:7441`); badge clickable defined :7398 | Yes |
| 42 | Chat header (home shell) | المحادثات (hamburger) | O/ChatScreen.kt:2785 | WORKS | `nmHome.onOpenDrawer` → `openDrawer()` in `NanoMuseHome.kt:466` | Yes |
| 43 | Chat header (standalone) | رجوع | O/ChatScreen.kt:2794 | WORKS | `onBack`: home host `showMain()` if side chat (`NanoMuseHome.kt:451`); split host pane back (`ChatSplitScaffold.kt:890`) | Yes |
| 44 | Chat header (two-pane) | إظهار قائمة الجلسات / إخفاء قائمة الجلسات | O/ChatScreen.kt:2851 | WORKS | `onToggleSidebar` from `ChatSplitScaffold` collapses/expands session list pane | Yes |
| 45 | Chat header | المزيد (•••) | O/ChatScreen.kt:2874 | WORKS | `showChatMenu = true` opens chat menu (rows 46-63); non-home kebab variant :2881 same handler. Menu also hosts external `SessionAccessMenuItem` (ui/guard, other audit area) | Yes |
| 46 | Chat menu | محادثة جديدة | O/ChatScreen.kt:2901 | WORKS | Streaming → stop-confirm dialog (row 68); else `onNewChat()` → device dialog (home) or fresh draft pane (split) | Yes |
| 47 | Chat menu | غيّر اسم المحادثة | O/ChatScreen.kt:2918 | WORKS | `viewModel.loadSessionEntity()` → `SessionEditSheet`; save → `viewModel.updateTitleAndCategory()` (`O/ChatViewModel.kt:3784`) persists title/category | Yes |
| 48 | Chat menu | النموذج | O/ChatScreen.kt:2933 | WORKS | Shown when header model rows hidden; `showModelPicker = true` | Yes |
| 49 | Chat menu | مسح المحادثة | O/ChatScreen.kt:2960 | WORKS | `showClearChatDialog = true` → confirm dialog (row 64) | Yes |
| 50 | Chat menu | فتح الطرفية | O/ChatScreen.kt:2972 | SANDBOX-DEFERRED | `onOpenTerminal()` → `Routes.terminal(sessionId)` → `TerminalScreen`/`TerminalSession` (registered `AppNavigation.kt:1482`) which spawns the on-phone proot shell; needs rootfs sandbox. A server/hub shell exists in our stack but this button is wired only to the proot terminal | Partial (route building yes; shell needs device+sandbox) |
| 51 | Chat menu | فتح المتصفح | O/ChatScreen.kt:2983 | WORKS | `viewModel.toggleBrowserSheet()` (`O/ChatViewModelUiStateExt.kt:90`) opens `BrowserSheet` over the on-phone WebView tab pool (device hands, not proot) | Partial (WebView needs device) |
| 52 | Chat menu | تصفح ملفات المحادثة | O/ChatScreen.kt:2994 | WORKS | `onBrowseChatFiles()` → `Routes.chatFiles(sessionId)` → `CHAT_FILES` (registered); lists sandbox session files as host files | Yes |
| 53 | Chat menu | مهارات الجلسة | O/ChatScreen.kt:3007 | WORKS | Rendered only when `skillRepository != null`; `showSkillsSheet = true` → `SessionSkillsSheet` | Yes |
| 54 | Chat menu | خوادم MCP في الجلسة | O/ChatScreen.kt:3020 | WORKS | Rendered only when `mcpRepository != null`; `showMcpsSheet = true` → `SessionMcpsSheet` | Yes |
| 55 | Chat menu | ذكريات الجلسة | O/ChatScreen.kt:3033 | WORKS | Rendered when memory repo present and session memory on; `viewModel.toggleMemorySheet()` → `SessionMemorySheet` | Yes |
| 56 | Chat menu | استخدام الـ token | O/ChatScreen.kt:3046 | WORKS | `showTokenUsageSheet = true` → `TokenUsageSheet` reading `viewModel` session token stats | Yes |
| 57 | Chat menu | الذاكرة المؤقتة المحسنة (item) | O/ChatScreen.kt:3065 | WORKS | Only for official Anthropic (`showEnhancedCacheToggle`); toggles via `viewModel.setEnhancedCacheEnabled()` (`O/ChatViewModel.kt:1463`), first enable opens billing confirm (row 72) | Yes |
| 58 | Chat menu | الذاكرة المؤقتة المحسنة (switch) | O/ChatScreen.kt:3081 | WORKS | `SettingsSwitch onCheckedChange` → same `setEnhancedCacheEnabled` path as row 57 | Yes |
| 59 | Chat menu | تفعيل الوضع السريع (item) | O/ChatScreen.kt:3110 | WORKS | Only on Responses/Codex path (`showFastModeToggle`); `viewModel.setFastModeEnabled(!fastModeOn)` (`O/ChatViewModel.kt:1478`) persists and adds `service_tier=priority` | Yes |
| 60 | Chat menu | تفعيل الوضع السريع (switch) | O/ChatScreen.kt:3117 | WORKS | `onCheckedChange` → `setFastModeEnabled(it)` | Yes |
| 61 | Chat menu | الضغط التلقائي (item) | O/ChatScreen.kt:3131 | WORKS | `viewModel.setAutoCompactEnabled(!autoCompactOn)` (`O/ChatViewModel.kt:1495`) persists pref consumed by pre-send compact gate | Yes |
| 62 | Chat menu | الضغط التلقائي (switch) | O/ChatScreen.kt:3138 | WORKS | `onCheckedChange` → `setAutoCompactEnabled(it)` | Yes |
| 63 | Chat menu (DEBUG builds only) | إحداث عطل (للتصحيح) | O/ChatScreen.kt:3151 | WORKS | Debug-only (`BuildConfig.DEBUG`); throws `RuntimeException` to verify crash-log generation; absent in release | Yes |
| 64 | Clear-chat dialog | مسح | O/ChatScreen.kt:6925 | DEAD | Confirm calls `viewModel.clearChat()` only `if (viewModel.nmSessionReady)`; while session history is still loading the tap silently does nothing and the dialog stays open with no feedback. Works once ready (`clearChat` wipes messages/history, `O/ChatViewModel.kt:4928`) | Yes |
| 65 | Clear-chat dialog | إلغاء | O/ChatScreen.kt:6919 | WORKS | `MinisAlertDialog` dismiss (`dismissText` default إلغاء, `MinisAlertDialog.kt:39`) → `showClearChatDialog = false` | Yes |
| 66 | Delete-from-here dialog | حذف | O/ChatScreen.kt:6956 | WORKS | `viewModel.deleteFromMessage(targetId)` (`O/ChatViewModel.kt:5432`) truncates this and all later messages | Yes |
| 67 | Delete-from-here dialog | إلغاء | O/ChatScreen.kt:6946 | WORKS | Dismiss → `deleteFromHereTargetId = null` | Yes |
| 68 | New-chat stop dialog | إيقاف ومحادثة جديدة | O/ChatScreen.kt:6972 | WORKS | `viewModel.cancelStream()` then `onNewChat()` | Yes |
| 69 | New-chat stop dialog | إلغاء | O/ChatScreen.kt:6966 | WORKS | Dismiss → stays in current chat | Yes |
| 70 | Enhanced-cache dialog | تفعيل | O/ChatScreen.kt:6988 | WORKS | `viewModel.confirmAndEnableEnhancedCache()` (`O/ChatViewModel.kt:1453`) records ack + enables 1h cache TTL | Yes |
| 71 | Enhanced-cache dialog | إلغاء | O/ChatScreen.kt:6983 | WORKS | Dismiss → toggle stays off | Yes |
| 72 | Context-near-capacity dialog | ضغط وإرسال | O/ChatScreen.kt:6905 | WORKS | `viewModel.compactAndSendPending()` (`O/ChatViewModel.kt:3328`) compacts then sends queued text | Partial (compaction model call) |
| 73 | Context-near-capacity dialog | إرسال على أي حال | O/ChatScreen.kt:6907 | WORKS | `viewModel.sendPendingWithoutCompacting()` sends without compacting | Yes |
| 74 | Context-near-capacity dialog | ضغط وتفعيل الضغط التلقائي | O/ChatScreen.kt:6910 | WORKS | `compactAndSendPending(alsoEnableAutoCompact = true)` compacts, sends, persists auto-compact on. Scrim/back dismiss → `cancelCompactBeforeSend()` restores draft to composer | Partial |
| 75 | Non-text model warning | الاستخدام على أي حال | O/ChatScreen.kt:7213 | WORKS | Applies pending selection via `selectGroup/selectGroupEntry/selectEntry` and closes picker | Yes |
| 76 | Non-text model warning | اختيار نموذج آخر | O/ChatScreen.kt:7202 | WORKS | Dismiss clears `pendingNonTextSelection`, picker stays open | Yes |
| 77 | Message list | ↑ تحميل رسائل أقدم | O/ChatScreen.kt:4427 | WORKS | `viewModel.loadOlderMessages()` (`O/ChatViewModel.kt:616`) widens visible window cap | Yes |
| 78 | Message list | التمرير للرسالة السابقة (up FAB) | O/ChatScreen.kt:4675 | WORKS | Arms `userScrolledAway` and `scrollToPreviousUserTurn` walks back one user turn | Partial (scroll needs UI) |
| 79 | Message list | التمرير للأسفل (down FAB) | O/ChatScreen.kt:4718 | WORKS | Clears `userScrolledAway`, scrolls list to bottom item 0 | Partial |
| 80 | Resume banner | استئناف | O/ChatMiscViews.kt:949 | WORKS | `onResume` → `viewModel.resume()` (`O/ChatViewModel.kt:12056`) restarts interrupted turn + re-pins scroll | Partial |
| 81 | Compact progress | إلغاء | O/ChatIndicators.kt:148 | WORKS | `onCancel` → `viewModel.cancelCompact()` (`O/ChatViewModel.kt:1131`) | Yes |
| 82 | Wait line (typing) | إلغاء | N/chat/NmWaitLine.kt:66 | WORKS | `onCancel` → `viewModel.cancelStream()` (`O/ChatScreen.kt:4362` wiring) | Yes |
| 83 | Error banner | ضغطة مطولة لنسخ الخطأ | O/ChatAssistantMessageUI.kt:465 | WORKS | `combinedClickable onLongClick` copies error text to clipboard; tap `onClick={}` is inert by design (long-press is the action, no button affordance) | Yes |
| 84 | Error banner | إعادة المحاولة | O/ChatAssistantMessageUI.kt:496 | WORKS | `onRetry` → `viewModel.retryLast()` (`O/ChatScreen.kt:4380` wiring) | Yes |
| 85 | Tool pill | عنوان الأداة (tool title, data) | O/ChatAssistantMessageUI.kt:721 | WORKS | Tap → `onOpenDetail(block.id)` → `viewModel.openToolDetail()` opens `ToolDetailSheet` | Yes |
| 86 | Tool pill | ضغطة مطولة على الأداة | O/ChatAssistantMessageUI.kt:723 | WORKS | Long-press opens tool menu when rerun/copy callbacks exist (rows 87-88) | Yes |
| 87 | Tool pill menu | إعادة التشغيل من هنا | O/ChatAssistantMessageUI.kt:815 | WORKS | `onRerunFromHere()` → `viewModel.rerunFromToolBlock()` (`O/ChatViewModel.kt:5082`); hidden while streaming | Yes |
| 88 | Tool pill menu | نسخ تفاصيل الأداة | O/ChatAssistantMessageUI.kt:822 | WORKS | `onCopyDetails()` → `formatToolDetailsForClipboard()` + clipboard + toast (`O/ChatScreen.kt:4284`) | Yes |
| 89 | Tool pill | إيقاف الأداة (red stop square) | O/ChatAssistantMessageUI.kt:542 | WORKS | `onStop` → `viewModel.cancelStream()` (global cancel; no per-tool API exists) | Yes |
| 90 | Tool pill | إعادة المحاولة (wired param, no UI) | O/ChatAssistantMessageUI.kt:830 | DEAD | `ToolCallPill(onRetry)` is wired at `O/ChatScreen.kt:4253` (`retryLast()`) but the pill deliberately renders no retry affordance (comment :830-836); the wired handler is unreachable from this control. Retry remains reachable via rows 84/98 | Yes |
| 91 | Thinking block | رأس التفكير (Deep Thinking header) | O/ChatAssistantMessageUI.kt:908 | WORKS | Tap toggles `expanded`; over hard cap opens full-content dialog instead | Yes |
| 92 | Thinking full-content dialog | حسنًا | O/ChatAssistantMessageUI.kt:1104 | WORKS | `MinisTextButton(onDismiss)` closes dialog (`android.R.string.ok`) | Yes |
| 93 | Info/compact divider | إظهار الملخص الكامل (info icon) | O/ChatMiscViews.kt:598 | WORKS | `showDetail = true` opens `CompactSummarySheet` when detail exists | Yes |
| 94 | Compact summary sheet | نسخ | O/ChatMiscViews.kt:663 | WORKS | Copies summary to clipboard, check glyph for 1.5s | Yes |
| 95 | Compact summary sheet | "Revert Compact" *(hardcoded)* | O/ChatMiscViews.kt:695 | WORKS | Shown only for compact blocks; opens revert confirm (row 96). Title "Compact Summary" also hardcoded English (:660) | Yes |
| 96 | Revert-compact dialog | "Revert" *(hardcoded)* | O/ChatMiscViews.kt:718 | WORKS | Confirm → `onDismiss()` + `onRevert()` → `viewModel.revertCompact()` (`O/ChatViewModel.kt:2512`); cancel dismisses. Dialog title/body hardcoded English (:720) | Yes |
| 97 | User bubble | ضغطة مطولة على الرسالة | O/ChatUserMessageUI.kt:330 | WORKS | `detectTapGestures onLongPress` (haptic) opens bubble menu (rows 98-101) | Yes |
| 98 | User bubble menu | نسخ | O/ChatUserMessageUI.kt:489 | WORKS | `onCopy()` writes message text to clipboard (`O/ChatScreen.kt:4098`) | Yes |
| 99 | User bubble menu | إعادة المحاولة | O/ChatUserMessageUI.kt:499 | WORKS | `onRetry()` → `viewModel.retryFromMessage(id)`; hidden while streaming (caller passes null) | Yes |
| 100 | User bubble menu | تعديل | O/ChatUserMessageUI.kt:508 | WORKS | `onEdit()` → `viewModel` edit prefill into composer + focus; hidden while streaming | Yes |
| 101 | User bubble menu | حذف من هنا | O/ChatUserMessageUI.kt:521 | WORKS | `onDeleteFromHere()` sets target → confirm dialog (row 66); hidden while streaming | Yes |
| 102 | User bubble (queued) | سحب الرسالة المنتظرة | O/ChatUserMessageUI.kt:447 | WORKS | `onWithdraw` → `viewModel.withdrawQueuedMessage(id)` (`O/ChatViewModel.kt:5930`) | Yes |
| 103 | User bubble attachments | صورة مرفقة (image tile) | O/ChatUserMessageUI.kt:584 | WORKS | `previewImageIndex = idx` opens swipeable image gallery dialog | Partial (rendering needs UI) |
| 104 | User bubble attachments | اسم ملف (file tile, data) | O/ChatUserMessageUI.kt:593 | DEAD | Tap → `onPreviewFile(uri, name)` only `if (uri != null)`; chips predating T150 persistence have `uri == null` and the tap silently no-ops (comment :596 "Fall back to no-op"). Normal chips route to `FILE_PREVIEW` via `onPreviewAttachment` | Yes |
| 105 | Image gallery dialog | الخلفية (tap to dismiss) | O/ChatUserMessageUI.kt:694 | WORKS | Background `clickable(onClick = onDismiss)` closes viewer | Yes |
| 106 | Image gallery dialog | إغلاق | O/ChatUserMessageUI.kt:711 | WORKS | `IconButton(onDismiss)` closes viewer; pager swipe between images is `HorizontalPager` state | Yes |
| 107 | Markdown text | رابط (link text, data) | O/StreamingMarkdownText.kt:360 | WORKS | `detectTapGestures` resolves URL annotation → `urlClickHandler` → `ChatLinkResolver.resolve()` (`O/ChatScreen.kt:2284`): deep link dispatch / sandbox file preview (image/video/HTML/file) / external scheme / `UrlPreviewSheet` | Yes |
| 108 | Markdown text | كود مضمّن (inline code, data) | O/StreamingMarkdownText.kt:372 | WORKS | Tap copies snippet to clipboard + haptic + "Copied:" toast (toast text hardcoded English) | Yes |
| 109 | Markdown code block | "Copy code" *(hardcoded cd)* | O/StreamingMarkdownText.kt:1740 | WORKS | Copies `block.code` to clipboard, check state | Yes |
| 110 | Markdown image | صورة (image, data) | O/StreamingMarkdownText.kt:1928 | WORKS | `onTap` → `markdownImageTapHandler` (`O/ChatScreen.kt:2367`) collects conversation images into `ImageGalleryViewer` at tapped index | Partial |
| 111 | Markdown video card | تشغيل الفيديو | O/StreamingMarkdownText.kt:2401 | WORKS | `showPlayer = true` → `MinisFullscreenVideoPlayer`; disabled when file unresolved (`enabled = file != null`) | Partial (playback needs device) |
| 112 | Markdown audio row | تشغيل/إيقاف الصوت | O/StreamingMarkdownText.kt:2498 | WORKS | With player: pause/start `MediaPlayer`; without: `openMdMediaExternally(audio/*)`; play/start failures caught silently (`catch (_: Throwable) {}` :2502) with no user feedback | Partial |
| 113 | Large message | اضغط للتوسيع | O/LargeContentGuard.kt:129 | WORKS | `onExpand()` → `expanded = true` renders full content (`O/LargeContentGuard.kt:295`) | Yes |
| 114 | Large message | التصدير إلى ملف | O/LargeContentGuard.kt:151 | WORKS | `exportLargeContentToFile()` writes file + success/failure toast | Partial (file write) |
| 115 | Markdown table | ضغطة مطولة على الجدول | O/ChatMiscViews.kt:378 | WORKS | `onLongClick` opens table menu (rows 116-117); tap inert by design (`indication = null`, content not a button) | Yes |
| 116 | Table menu | نسخ الجدول | O/ChatMiscViews.kt:431 | WORKS | Copies original markdown slice to clipboard + toast | Yes |
| 117 | Table menu | نسخ صورة الجدول | O/ChatMiscViews.kt:452 | WORKS | Renders `GraphicsLayer` to PNG in cache/share + clipboard/share path with failure toast | Partial (rendering) |
| 118 | Text selection | ضغطة مطولة لتحديد كلمة | O/MinisTextKitGesture.kt:118 | WORKS | Long-press/mouse-drag → `controller.beginSelectionWord()` + drag intent + edge auto-scroll; `onLongPressEngaged` haptic | Partial (gesture needs UI) |
| 119 | Text selection | نقرة لإلغاء التحديد | O/MinisTextKitGesture.kt:172 | WORKS | Tap inside selectable region with active selection → `controller.clearSelection()` | Partial |
| 120 | Text selection | مقبضا التحديد (drag handles) | O/MinisTextKitGesture.kt:727 | WORKS | `detectDragGestures` publishes `DragIntent`; `SelectionDragTracker` extends selection incl. auto-scroll | Partial |
| 121 | Selection toolbar | نسخ | O/MinisTextKitGesture.kt:1103 | WORKS | Copies `selectedPlainText()` + toast + clears selection | Yes |
| 122 | Selection toolbar | نسخ النص كاملًا (parent) | O/MinisTextKitGesture.kt:1298 | WORKS | Opens child menu anchored to button (rows 123-125); parent itself copies nothing by design | Yes |
| 123 | Selection toolbar | النسخ بصيغة Markdown | O/MinisTextKitGesture.kt:1162 | WORKS | `MarkdownClipboard.copyMarkdown()` of owning message source (falls back to selection) + toast | Yes |
| 124 | Selection toolbar | النسخ كنص منسق | O/MinisTextKitGesture.kt:1172 | WORKS | `MarkdownClipboard.copyRichText()` + toast | Yes |
| 125 | Selection toolbar | النسخ كنص عادي | O/MinisTextKitGesture.kt:1184 | WORKS | `MarkdownClipboard.copyPlain()` (rendered text) + toast | Yes |
| 126 | Selection toolbar | قراءة التحديد | O/MinisTextKitGesture.kt:1198 | WORKS | `onReadAloud(text)` → `selectionReader.speak()` (`O/ChatScreen.kt:4497`, `LazyReadAloudPlayer`) | Partial (TTS playback) |
| 127 | Selection toolbar | القراءة من البداية | O/MinisTextKitGesture.kt:1205 | WORKS | `onReadFromStart(source)` speaks whole owning message; hidden while streaming (caller passes null) | Partial |
| 128 | Selection toolbar | القراءة بصوت عال (parent) | O/MinisTextKitGesture.kt:1216 | WORKS | Group parent opening rows 126-127; single child collapses to flat button | Yes |
| 129 | Selection toolbar | إضافة إلى خانة المحادثة | O/MinisTextKitGesture.kt:1229 | WORKS | `onAddToInput` → `viewModel.appendToInputText()` + focus + keyboard (`O/ChatScreen.kt:4488`) | Yes |
| 130 | Selection toolbar | نسخ الجدول | O/MinisTextKitGesture.kt:1236 | WORKS | `tableActions.copyTableMarkdown()` when selection's message has a table | Yes |
| 131 | Selection toolbar | نسخ صورة الجدول | O/MinisTextKitGesture.kt:1240 | WORKS | `tableActions.copyTableImage()` | Partial |
| 132 | Selection toolbar | ⋯ (overflow) | O/MinisTextKitGesture.kt:1381 | WORKS | `overflowOpen = true` opens overflow menu anchored to button | Yes |
| 133 | Selection overflow | عنصر إجراء (action item, data) | O/MinisTextKitGesture.kt:1453 | WORKS | Leaf item → `item.onClick()` (same actions as rows 121-131); parent item expands in place | Yes |
| 134 | Selection overflow | عنصر فرعي (child item, data) | O/MinisTextKitGesture.kt:1475 | WORKS | Child tap → `child.onClick()` + closes menu | Yes |
| 135 | Selection inline submenu | عنصر فرعي (child item, data) | O/MinisTextKitGesture.kt:1337 | WORKS | Child tap → `child.onClick()` + closes submenu | Yes |
| 136 | Selection toolbar buttons (component) | أزرار شريط التحديد | O/MinisTextKitGesture.kt:1543 | WORKS | `MinisToolbarButton` forwards `onClick` (rows 121-132 are its instances) | Yes |
| 137 | Markdown selection toolbar | نسخ | O/MinisMarkdownTextToolbar.kt:324 | WORKS | `state.onCopyRequested?.invoke()` (Compose SelectionContainer copy) + hide; host mounted at `O/ChatScreen.kt:4454` | Yes |
| 138 | Markdown selection toolbar | إضافة إلى خانة المحادثة | O/MinisMarkdownTextToolbar.kt:336 | WORKS | `toolbar.addSelectionToInput()` appends selection to composer; hidden when host wires no callback | Yes |
| 139 | Markdown selection toolbar | قراءة التحديد | O/MinisMarkdownTextToolbar.kt:350 | WORKS | `toolbar.readAloudSelection()` speaks selected substring via TTS | Partial |
| 140 | Markdown selection toolbar | القراءة من البداية | O/MinisMarkdownTextToolbar.kt:364 | WORKS | `toolbar.readFromStart()` speaks whole message | Partial |
| 141 | Markdown selection toolbar | نسخ Markdown كاملا | O/MinisMarkdownTextToolbar.kt:384 | WORKS | `toolbar.copyMarkdown()` copies full message markdown | Yes |
| 142 | Markdown selection toolbar | نسخ النص المنسق كاملا | O/MinisMarkdownTextToolbar.kt:389 | WORKS | `toolbar.copyRichText()` | Yes |
| 143 | Markdown selection toolbar | نسخ النص العادي كاملا | O/MinisMarkdownTextToolbar.kt:398 | WORKS | `toolbar.copyPlainText()` copies rendered text | Yes |
| 144 | Markdown selection toolbar | نسخ الجدول | O/MinisMarkdownTextToolbar.kt:410 | WORKS | `tableActions.copyTableMarkdown()` | Yes |
| 145 | Markdown selection toolbar | نسخ صورة الجدول | O/MinisMarkdownTextToolbar.kt:415 | WORKS | `tableActions.copyTableImage()` | Partial |
| 146 | Goal-created card (in message) | شوفه في الأهداف | N/chat/NanoMuseBlock.kt:122 | DEAD | `HomeBus.showTab(GOALS)` works only when `NanoMuseHome` collects `HomeBus.requests` (compact home shell). In wide windows `ChatSplitScaffoldRoute` hosts chat with no collector, so the tap queues a request nobody consumes and nothing visibly happens. Fix path exists: `HomeBus.openTab(nav, tab)` (`N/home/HomeBus.kt:82`) | Yes |
| 147 | Feed-posted card (in message) | افتح | N/chat/NanoMuseBlock.kt:213 | DEAD | Same as row 146: `HomeBus.showTab(FEED)` uncollected in wide-window split hosting | Yes |
| 148 | Provider-reach card (signed out) | سجل دخولك تاني / افتح المزودين | N/chat/ProviderReachCard.kt:204 | WORKS | Plan → `signInAgain()` → `OwnKeyPresets.deepLink(vendor, signIn=true)` → providers/add preset route; else `minis://settings/providers` → `PROVIDER_LIST` | Yes |
| 149 | Provider-reach card (signed out) | حاول تاني | N/chat/ProviderReachCard.kt:213 | WORKS | `onRetry` → `viewModel.retryLast()` (`O/ChatScreen.kt:4365` wiring) | Yes |
| 150 | Provider-reach card | حاول تاني | N/chat/ProviderReachCard.kt:216 | WORKS | `onRetry` → `retryLast()` | Yes |
| 151 | Provider-reach card | إعدادات الشبكة | N/chat/ProviderReachCard.kt:226 | WORKS | Shown for unreachable/region-blocked; `dispatchDeepLink(minis://settings/network)` → `ROUTE_NETWORK` (registered `AppNavigation.kt:718`) | Yes |
| 152 | Provider-reach card | ضيف مفتاحك الخاص | N/chat/ProviderReachCard.kt:233 | WORKS | Hidden when rate-limited; `OwnKeyPresets.deepLink(firstKeyVendor)` → `providers/add?preset=` → `ADD_PROVIDER_PATTERN` (registered) | Yes |
| 153 | Provider/relay cards | استخدم سحابة ونيس المرة دي | N/chat/ProviderReachCard.kt:93 | WORKS | `CloudThisTimeButton(onRetryOnCloud)` → `viewModel.nmRetryLastOnCloud()` (`O/ChatViewModel.kt:7262`), offered only when `nmOffersCloudRetry()`; one relay turn, slots untouched | Partial (relay call) |
| 154 | Provider-reach card | التفاصيل / اخفي التفاصيل | N/chat/ProviderReachCard.kt:251 | WORKS | `combinedClickable onClick` toggles raw error detail visibility (unreachable kind only) | Yes |
| 155 | Provider-reach card | ضغطة مطولة على التفاصيل | N/chat/ProviderReachCard.kt:262 | WORKS | Long-press copies raw detail via `clipboard.setPlainText`; tap inert by design | Yes |
| 156 | Relay-refusal card | محادثة جديدة | N/chat/RelayRefusalCard.kt:105 | WORKS | `dispatchDeepLink(minis://action/new_chat)` → `DeepLinkAction.NewChat` → fresh draft (`AppNavigation.kt:270`) | Yes |
| 157 | Relay-refusal card | تسجيل الدخول | N/chat/RelayRefusalCard.kt:112 | WORKS | `dispatchDeepLink(minis://settings/cloud)` → `ROUTE_CLOUD_ACCOUNT` | Yes |
| 158 | Relay-refusal card | افتح الإعدادات | N/chat/RelayRefusalCard.kt:116 | WORKS | Same cloud deep link as row 157 (Primary :116, Secondary :120 by refusal kind) | Yes |
| 159 | Relay-refusal card | حاول تاني | N/chat/RelayRefusalCard.kt:122 | WORKS | `onRetry` → `retryLast()` (Primary/Secondary variants by kind :109/:113/:119) | Yes |
| 160 | Continue-ask card | كمّل | N/chat/ContinueAskCard.kt:91 | WORKS | `viewModel.nmContinue(keepGoing = true)` → `resume()` (`O/ChatViewModel.kt:803`) | Yes |
| 161 | Continue-ask card | قف هنا | N/chat/ContinueAskCard.kt:98 | WORKS | `nmContinue(keepGoing = false)` clears ask, turn stays stopped | Yes |
| 162 | Browser hand-over card | افتح الصفحة | N/chat/BrowserHandOverCard.kt:99 | WORKS | `viewModel.openBrowserSheetForUrl(p.url)` (`O/ChatViewModelUiStateExt.kt:107`) opens agent's WebView tab in browser sheet (same cookies) | Partial (WebView) |
| 163 | Browser hand-over card | تم، كمل | N/chat/BrowserHandOverCard.kt:106 | WORKS | `BrowserHandOver.finish()` completes waiting `browser_use hand_over` tool call; agent continues from page | Yes |
| 164 | Browser hand-over banner | تم، كمل | N/chat/BrowserHandOverCard.kt:140 | WORKS | Same `BrowserHandOver.finish()` from browser-sheet banner | Yes |
| 165 | Composer | اكتب رسالة (text field) | O/ChatScreen.kt:5784 | WORKS | `BasicTextField onValueChange` updates input, slash/mention menu state, folds large pastes to `[Pasted#N]` chips, detects Enter-send newline; 300ms post-send IME residue dropped | Yes |
| 166 | Composer | إرسال (IME Send action) | O/ChatScreen.kt:6073 | WORKS | `KeyboardActions.onSend` → `performEnterSend()` (`O/ChatScreen.kt:5751`): slash-intercept or `viewModel.sendMessage()`; newline-insert path :5847 same handler. Guard: silently keeps draft while `!nmSessionReady` (history loading) | Yes |
| 167 | Composer | السحب لأعلى للإرسال (swipe-up gesture) | O/ChatScreen.kt:5309 | WORKS | Vertical drag past arm fraction → `performSendOrEnqueue()` (:5370); empty+keyboard-collapsed release focuses field + shows keyboard (:5378). Capsule shows اترك للإرسال / اترك للإضافة إلى قائمة الانتظار | Partial (gesture needs UI) |
| 168 | Composer | إرفاق (+) | O/ChatScreen.kt:6222 | WORKS | `showAttachMenu = true` opens attach menu (rows 169-172) | Yes |
| 169 | Attach menu (pill) | أوامر | O/ChatScreen.kt:6241 | WORKS | `viewModel.showSlashMenuOverInput()` opens slash menu + focus request | Yes |
| 170 | Attach menu | التقاط صورة | O/ChatScreen.kt:6252 | WORKS | CAMERA permission check → `launchCamera()` or permission launcher (`O/ChatScreen.kt:1080/:1108`); result adds attachment | Partial (camera device) |
| 171 | Attach menu | اختيار صور وفيديوهات | O/ChatScreen.kt:6268 | WORKS | `mediaPickerLauncher.launch(PickVisualMedia ImageAndVideo)` → attachments added | Partial (picker) |
| 172 | Attach menu | إضافة ملف | O/ChatScreen.kt:6280 | WORKS | `filePickerLauncher.launch(*/*)` OpenMultipleDocuments → attachments added (limit toast on truncation) | Partial (picker) |
| 173 | Composer (non-pill) | "/" *(hardcoded glyph)* | O/ChatScreen.kt:6299 | WORKS | Toggles slash menu via `showSlashMenuOverInput`/`dismissSlashMenu` | Yes |
| 174 | Slash menu | "/clear" — مسح كل الرسائل في هذه الجلسة | O/ChatScreen.kt:5003 | WORKS | `executeSlashCommand` → `_clearChatConfirmRequested` → clear dialog (row 64). Titles hardcoded English (`O/ChatViewModel.kt:1798`), subtitles Arabic | Yes |
| 175 | Slash menu | "/compact" — ضغط سجل المحادثة في ملخص | O/ChatScreen.kt:5003 | WORKS | `executeSlashCommand` → `compactAll()` (`O/ChatViewModel.kt:2092`) provider summarization + persisted compact marker | Partial (model call) |
| 176 | Slash menu | "/memory" — الكتابة مفعلة/متوقفة، اضغط للتبديل | O/ChatScreen.kt:5003 | WORKS | `toggleMemoryEnabled()` flips session memory writes, persists via DAO, appends info block (`O/ChatViewModel.kt:1893`) | Yes |
| 177 | Slash menu | "/thinking" — التفكير، اضغط للتبديل | O/ChatScreen.kt:5026 | WORKS | Row tap toggles OFF/MEDIUM via `viewModel.setThinkingLevel()` when model supports reasoning; unsupported models render the row inert with غير مدعوم من النموذج الحالي subtitle (not a control then) | Yes |
| 178 | Slash menu thinking row | إيقاف/منخفض/متوسط/عالٍ/عالٍ جدًا/أقصى/فائق (segments) | O/ChatComposerWidgets.kt:1036 | WORKS | Segment tap → `onSelect(level)` → `setThinkingLevel(level)`; tapping highlighted segment toggles OFF | Yes |
| 179 | Slash menu | "/<skill>" (skill name, data) | O/ChatScreen.kt:5003 | WORKS | Skill rows fill composer with `/<name> ` (prepend over saved text) + focus/keyboard; send injects SKILL.md fragment in agent loop. Only session-enabled skills listed | Yes |
| 180 | Slash menu | "<mcp-server>" (server id, data) | O/ChatViewModelSlashExt.kt:158 | DEAD | MCP rows (`isMcp=true`, `isSkill=false`) hit `executeSlashCommand` else-branch: logs "unrecognized id — no dispatch" (`O/ChatViewModel.kt:1880`), closes menu, restores/clears input. The promised composer fill ("Tapping fills the composer with the server name", SlashExt :152) never happens | Yes |
| 181 | Mention menu | اسم ملف (file entry, data) | O/ChatScreen.kt:5223 | WORKS | `viewModel.selectMention()` inserts `@path` text + caret placement; entries from `FileMentionIndex` over sandbox workspace files (content read at send) | Yes |
| 182 | Chat list (menu open) | نقرة خارج القائمة (dismiss spy) | O/ChatScreen.kt:3867 | WORKS | First finger-down while slash/mention popup open dismisses it (`dismissSlashMenu`/`dismissMentionMenu`) without consuming the gesture | Partial |
| 183 | Composer attachments | معاينة المرفق (chip tap) | O/ChatScreen.kt:5575 | WORKS | Image → `ImageGalleryViewer`; file:// → `onPreviewAttachment` → `FILE_PREVIEW`; content:// → system viewer intent with no-app toast fallback | Partial |
| 184 | Composer attachments | إزالة (chip ×) | O/ChatComposerWidgets.kt:358 | WORKS | `onRemove` → `viewModel.removeAttachment(id)` (`O/ChatViewModelUiStateExt.kt:128`) | Yes |
| 185 | Composer attachments | ضغطة مطولة على مرفق HTML — الإضافة إلى الشاشة الرئيسية | O/ChatScreen.kt:5572 | DEAD | Long-press handler is `if (false && isHtmlAttachment)` (:5572) and its menu is guarded `if (false && ...)` (:5661, TODO webapp-hidden); the الإضافة إلى الشاشة الرئيسية item and `AddToHomeSheet` host (:7306) are unreachable, long-press does nothing | Yes |
| 186 | Composer pasted text | معاينة النص الملصق (chip tap) | O/PastedTextBuffer.kt:394 | WORKS | `showPreview = true` opens `PastedTextPreviewDialog` | Yes |
| 187 | Composer pasted text | إزالة (chip ×) | O/PastedTextBuffer.kt:430 | WORKS | `onRemove` drops pasted buffer entry + marker from composer | Yes |
| 188 | Pasted preview dialog | حسنًا | O/PastedTextBuffer.kt:499 | WORKS | `TextButton(onDismiss)` closes preview | Yes |
| 189 | Composer | نقل إلى… (move capsule) | O/ChatScreen.kt:5460 | WORKS | Shown when share content injected; `showMoveSheet = true` opens `MoveToSessionSheet` | Yes |
| 190 | Move-to sheet | محادثة جديدة | O/MoveToSessionSheet.kt:119 | WORKS | `onSelect("__new__<uuid>")` → stash pending transfer bound to target, clear composer, `onMoveToSession` opens draft with content drained (`O/ChatScreen.kt:6866`) | Yes |
| 191 | Move-to sheet | عنوان جلسة (session row, data) | O/MoveToSessionSheet.kt:154 | WORKS | `onSelect(session.id)` → same stash+move path as row 190 | Yes |
| 192 | Composer (editing) | الخروج من وضع التعديل | O/ChatScreen.kt:6325 | WORKS | `viewModel.cancelEdit()` + clears input, history untouched | Yes |
| 193 | Composer (recording) | رمز اللغة (locale badge, data) | O/ChatScreen.kt:6366 | WORKS | `showLangSheet = true` opens `SpeechLanguagePickerSheet` (row 227) | Yes |
| 194 | Composer | "Voice input" / "Stop recording" / "Switch to keyboard" *(hardcoded cd)* | O/ChatScreen.kt:6752 | WORKS | Mic tap → `triggerVoiceInput()` (`O/ChatScreen.kt:6385`) toggles inline voice panel (enter/exit voice mode, stops capture on exit); hidden in pill when send/stop takes the slot | Partial (mic device) |
| 195 | Composer mic | ضغطة مطولة على الميكروفون | O/ChatScreen.kt:6753 | WORKS | `onLongClick` → `showLangSheet = true` (language picker) | Yes |
| 196 | Composer | إرسال (send arrow) | O/ChatScreen.kt:6818 | WORKS | `performSendOrEnqueue()` (`O/ChatScreen.kt:1740`): slash-intercept, else `viewModel.sendMessage()` → remote-device bridge for @device text, enqueue while streaming, else agent loop (relay/provider). Disabled with no content; silently keeps draft while session history loads (`nmSessionReady` guard) | Yes |
| 197 | Composer | إيقاف (stop square) | O/ChatScreen.kt:6786 | WORKS | Shown streaming with empty composer; `viewModel.cancelStream()` cancels remote bridge/stream job/shell command (`O/ChatViewModel.kt:11698`) | Yes |
| 198 | Composer (voice mode) | قراءة الردود (TTS toggle pill) | O/ChatScreen.kt:6515 | WORKS | Tap cycles `VoiceOutputState`: active→muted→off→on; drives read-replies TTS + speech capsule visibility | Partial (TTS playback) |
| 199 | Floating tool bar | عنوان الأداة (tool title, data) | O/ChatComposerWidgets.kt:888 | WORKS | Tap → `onOpenCurrentDetail()` → `viewModel.openToolDetail()` | Yes |
| 200 | Floating tool bar | السابق | O/ChatComposerWidgets.kt:908 | WORKS | `currentIndex--` pages tool blocks (disabled at first) | Yes |
| 201 | Floating tool bar | التالي | O/ChatComposerWidgets.kt:928 | WORKS | `currentIndex++` pages tool blocks (disabled at last) | Yes |
| 202 | Floating tool bar | صورة مصغرة للأداة (thumbnail) | O/ChatComposerWidgets.kt:966 | WORKS | `ToolPreviewThumbnail onClick` → `onOpenCurrentDetail()` opens tool detail sheet | Yes |
| 203 | Voice panel | توسيع لوحة الصوت / طي لوحة الصوت | O/voice/InlineVoiceInputPanel.kt:482 | WORKS | `persistExpanded(!expanded)` toggles panel size + persists pref | Yes |
| 204 | Voice panel | تصحيح النص بالذكاء الاصطناعي | O/voice/InlineVoiceInputPanel.kt:544 | WORKS | First tap opens consent (rows 205-206); else `runCorrection()` calls correction engine with conversation context, applies result or honest toasts (لا حاجة إلى تصحيحات / فشل التصحيح) | Partial (model call) |
| 205 | Voice correction consent | تفعيل | O/voice/InlineVoiceInputPanel.kt:505 | WORKS | `VoiceCorrectionConsent.setEnabled(true)+setPrompted(true)` then `runCorrection()` | Yes |
| 206 | Voice correction consent | ليس الآن | O/voice/InlineVoiceInputPanel.kt:517 | WORKS | `setPrompted(true)` (storage off) then `runCorrection()` still runs; scrim dismiss leaves prompt unset | Yes |
| 207 | Voice panel | لغة التعرف (globe) | O/voice/InlineVoiceInputPanel.kt:566 | WORKS | `showLanguageMenu = true` opens locale dropdown (row 208) | Yes |
| 208 | Voice panel language menu | اسم لغة (locale name, data) | O/voice/InlineVoiceInputPanel.kt:576 | WORKS | `SpeechRecognitionManager.selectLocale(opt)` switches recognition locale | Partial (engine) |
| 209 | Voice panel (editing) | خروج | O/voice/InlineVoiceInputPanel.kt:707 | WORKS | `onExitEdit` → `leaveEditMode()` exits edit + captures correction-learning pair | Yes |
| 210 | Voice panel (expanded) | اضغط للتحدث (mic) | O/voice/InlineVoiceInputPanel.kt:740 | WORKS | `handleMicTap()`: transcribing→cancel, recording→stop, else mic-permission flow + `startCapture()` (engine routed system/provider) | Partial (mic/STT device) |
| 211 | Voice panel (compact) | اضغط للتحدث (mic) | O/voice/InlineVoiceInputPanel.kt:827 | WORKS | Same `handleMicTap()` as row 210 | Partial |
| 212 | Voice panel | حذف النص المملى (delete key) | O/voice/InlineVoiceInputPanel.kt:1088 | WORKS | Tap deletes one char; hold repeats every 120ms after 450ms (`detectTapGestures onTap/onPress`) | Yes |
| 213 | Voice panel | نموذج الإدخال الصوتي (ASR chip, data) | O/voice/InlineVoiceInputPanel.kt:768 | WORKS | `onOpenSelector` → `VoiceInputPickerSheet` (row 228) | Yes |
| 214 | Voice panel transcript | ضغطتان للتعديل | O/voice/InlineVoiceInputPanel.kt:877 | WORKS | `onDoubleTap` → `onBeginEdit()` cancels capture, snapshots, enters edit mode | Yes |
| 215 | Voice panel transcript | ضغطة مطولة لمسح الكل | O/voice/InlineVoiceInputPanel.kt:879 | WORKS | `onLongPress` → `onClearAll` → `onTranscriptChange("")` clears transcript+composer | Yes |
| 216 | Voice panel transcript (editing) | خانة تحرير النص (text field) | O/voice/InlineVoiceInputPanel.kt:852 | WORKS | `BasicTextField onValueChange` → `setTranscript` mirrors into composer input | Yes |
| 217 | Voice no-engine notice | توسيع لوحة الصوت / طي لوحة الصوت | O/voice/InlineVoiceInputPanel.kt:1218 | WORKS | `onToggleExpanded` → `persistExpanded(!expanded)` | Yes |
| 218 | Voice no-engine notice | إعدادات الجهاز | O/voice/InlineVoiceInputPanel.kt:1253 | WORKS | Opens `android.settings.VOICE_INPUT_SETTINGS`, falls back to system Settings on failure | Partial (system settings) |
| 219 | Voice no-engine notice | مزودو ونيس | O/voice/InlineVoiceInputPanel.kt:1274 | WORKS | `dispatchDeepLink(minis://settings/providers)` → `PROVIDER_LIST` | Yes |
| 220 | Speech capsule (compact) | نقرة للتوسيع (speaker) | O/voice/SpeechPlayerCapsule.kt:402 | WORKS | `onTap` → `expanded = true` shows expanded controls (rows 224-227) | Yes |
| 221 | Speech capsule (compact) | ضغطتان لكتم الصوت | O/voice/SpeechPlayerCapsule.kt:403 | WORKS | `onDoubleTap` → `VoiceOutputState.setMuted(!muted)` | Partial (TTS) |
| 222 | Speech capsule | سحب رأسي لنقل الكبسولة (drag) | O/voice/SpeechPlayerCapsule.kt:309 | WORKS | `detectVerticalDragGestures` moves capsule (clamped), persists offset dp on release via `setCapsuleDragOffsetDp` | Partial (gesture) |
| 223 | Speech capsule (expanded) | نقرة خارج الكبسولة للطي | O/voice/SpeechPlayerCapsule.kt:197 | WORKS | Full-screen tap-catcher → `expanded = false` | Yes |
| 224 | Speech capsule (expanded) | كتم/إلغاء كتم الصوت (speaker) | O/voice/SpeechPlayerCapsule.kt:465 | WORKS | `onMuteToggle` → `VoiceOutputState.setMuted(!muted)`; capsule stays visible | Partial |
| 225 | Speech capsule (expanded) | نموذج الصوت (model chip, data) | O/voice/SpeechPlayerCapsule.kt:474 | WORKS | `onModelTap` → `VoiceOutputPickerSheet` (row 229) | Yes |
| 226 | Speech capsule (expanded) | سرعة القراءة (speed badge, data) | O/voice/SpeechPlayerCapsule.kt:516 | WORKS | `onSpeedTap` → `VoiceOutputState.nextSpeed()` cycles TTS rate | Partial |
| 227 | Speech capsule (expanded) | إغلاق | O/voice/SpeechPlayerCapsule.kt:541 | WORKS | `onClose` → `VoiceOutputState.setEnabled(false)`; read-replies off, capsule hides | Partial |
| 228 | Speech language sheet | اسم لغة (locale row, data) | O/SpeechLanguagePickerSheet.kt:94 | WORKS | `SpeechRecognitionManager.selectLocale(locale)` + dismiss | Partial |
| 229 | Voice input picker | نموذج الإدخال الصوتي (model row, data) | O/voice/VoiceInputPickerSheet.kt:43 | WORKS | `onSelect` writes `ProviderRepository.voiceInputOverrideEntryId`, consumed by `resolveVoiceInputChoice()`; sheet body is external `UnifiedModelPickerSheet` | Yes |
| 230 | Voice output picker | نموذج الإخراج الصوتي (model row, data) | O/voice/VoiceInputPickerSheet.kt:66 | WORKS | `onSelect` writes `voiceOutputOverrideEntryId`, consumed by `resolveVoiceOutputChoice()` | Yes |
| 231 | Model picker | تم | O/ChatModelPickerSheet.kt:454 | WORKS | `onDismiss` closes picker | Yes |
| 232 | Model picker | بحث (search field) | O/ChatModelPickerSheet.kt:475 | WORKS | `onValueChange` filters groups/entries by name+id | Yes |
| 233 | Model picker search | مسح | O/ChatModelPickerSheet.kt:503 | WORKS | `onValueChange("")` clears filter | Yes |
| 234 | Model picker (groups tab) | تعديل | O/ChatModelPickerSheet.kt:583 | WORKS | `onModelGroupsClick` → `onOpenModelGroups()` → `Routes.MODEL_GROUPS` (registered `AppNavigation.kt:1142`) | Yes |
| 235 | Model picker | اسم مجموعة (group row, data) | O/ChatModelPickerSheet.kt:626 | WORKS | `selectGroup(id)` (`O/ChatViewModel.kt:4669`) applies group to session + `ModelSlots.followPick` + toast + dismiss; non-text groups detour to row 75 dialog | Yes |
| 236 | Model picker | توسيع/طي المجموعة (chevron) | O/ChatModelPickerSheet.kt:768 | WORKS | Toggles `expandedGroupIds` membership, revealing member rows | Yes |
| 237 | Model picker | عضو مجموعة (group entry row, data) | O/ChatModelPickerSheet.kt:833 | WORKS | `selectGroupEntry()` (`O/ChatViewModel.kt:4680`) sets session model entry | Yes |
| 238 | Model picker | توسيع/طي المزود (chevron) | O/ChatModelPickerSheet.kt:972 | WORKS | Toggles `expandedInstances`, revealing provider model rows | Yes |
| 239 | Model picker (collapsed provider) | اسم المزود/النموذج (row, data) | O/ChatModelPickerSheet.kt:1016 | WORKS | `selectEntry()` (`O/ChatViewModel.kt:4755`) sets session model | Yes |
| 240 | Model picker | إظهار %d نموذجًا (show N models) | O/ChatModelPickerSheet.kt:1094 | WORKS | Expands instance to full model list | Yes |
| 241 | Model picker | اسم نموذج (entry row, data) | O/ChatModelPickerSheet.kt:1169 | WORKS | `selectEntry()` sets session model + `ModelSlots.followPick` + dismiss | Yes |
| 242 | Model picker | اختبار سريع (bolt) | O/ChatModelPickerSheet.kt:889 | WORKS | `quickTestEntry` opens `QuickTestSheet` (external) which live-tests the model entry and shows result; instances :889/:1062/:1226 | Partial (provider network) |
| 243 | Thinking level sheet | إيقاف/منخفض/متوسط/عالٍ/عالٍ جدًا/أقصى/فائق (row, level name) | O/ChatScreen.kt:7463 | WORKS | `viewModel.setThinkingLevel(level)` + dismiss sheet (`O/ChatScreen.kt:7441` `ThinkingLevelSheet`) | Yes |
| 244 | Tool detail sheet | إغلاق | O/ChatToolDetailUI.kt:337 | WORKS | `onDismiss` → `viewModel.closeToolDetail()` | Yes |
| 245 | Tool detail sheet | "Open in terminal" *(hardcoded cd, shell tools)* | O/ChatToolDetailUI.kt:415 | SANDBOX-DEFERRED | `onOpenTerminalWithCommand(command)` → `Routes.terminal(sessionId, command)` opens proot terminal with command prefilled | Partial (shell needs sandbox) |
| 246 | Tool detail sheet | "Open in session browser" *(hardcoded cd, browser tools)* | O/ChatToolDetailUI.kt:415 | WORKS | `onOpenBrowserForUrl(url)` opens `BrowserSheet` on agent's WebView tab (phone hands) | Partial (WebView) |
| 247 | Tool detail sheet | "Copy" *(hardcoded cd, other tools)* | O/ChatToolDetailUI.kt:415 | WORKS | Copies tool output text to clipboard, check state | Yes |
| 248 | Tool detail sheet | زر الإجراء بدون أمر/رابط/محتوى (empty action tap) | O/ChatToolDetailUI.kt:418 | DEAD | Shell with blank/"Shell command" command, or browser with no URL and empty content: branches fall through with no clipboard write, no toast, no feedback — visible tap does nothing | Yes |
| 249 | Tool detail sheet | نسخ الرابط (URL pill) | O/ChatToolDetailUI.kt:933 | WORKS | Copies URL to clipboard (no toast, but clipboard write happens) | Yes |
| 250 | Tool detail sheet | السابق | O/ChatToolDetailUI.kt:1269 | WORKS | `onPrevious()` pages to previous tool block | Yes |
| 251 | Tool detail sheet | التالي | O/ChatToolDetailUI.kt:1320 | WORKS | `onNext()` pages to next tool block | Yes |
| 252 | Tool detail sheet | "Load more" *(hardcoded)* | O/ChatToolDetailUI.kt:1535 | WORKS | `onLoadMore()` reveals next chunk of truncated output | Yes |
| 253 | Tool detail sheet | "Load all" *(hardcoded)* | O/ChatToolDetailUI.kt:1544 | WORKS | `onLoadAll()` reveals full output | Yes |
| 254 | Tool detail sheet | رابط في المخرجات (URL link, data) | O/ChatToolDetailUI.kt:566 | WORKS | `onUrlClick` → `urlClickHandler` (row 107 path); same handler :1492 | Yes |
| 255 | Tool detail sheet | رابط في نص الأداة (link, data) | O/ChatToolDetailUI.kt:1492 | WORKS | `onUrlClick` → `urlClickHandler` | Yes |
| 256 | Sheets (standard) | إغلاق | O/StandardChatSheet.kt:143 | WORKS | `onDismiss` closes host sheet (token usage/browser/memory/skills/MCP sheets use this shell) | Yes |
| 257 | Session skills sheet | ابحث في المهارات (search field) | O/SessionSkillsSheet.kt:103 | WORKS | `onValueChange` filters skill list | Yes |
| 258 | Session skills sheet | تفعيل الكل | O/SessionSkillsSheet.kt:133 | WORKS | Writes `setSessionOverride(sessionId, skill.id, true)` for every filtered skill; consumed by `SkillRepository.isEnabledForSession` (:214) | Yes |
| 259 | Session skills sheet | تعطيل الكل | O/SessionSkillsSheet.kt:146 | WORKS | Writes `setSessionOverride(..., false)` for every filtered skill | Yes |
| 260 | Session skills sheet | مفتاح مهارة (skill toggle, data) | O/SessionSkillsSheet.kt:179 | WORKS | `SkillRowItem` Switch (external) → `setSessionOverride(sessionId, skill.id, enabled)`; agent loop honors session overrides | Yes |
| 261 | Session MCP sheet | مفتاح خادم MCP (server toggle, data) | O/SessionMcpsSheet.kt:91 | WORKS | `SettingsSwitch onCheckedChange` → `mcpRepository.setSessionOverride()`; consumed by `MCPRepository.isEnabledForSession` (:314) | Yes |
| 262 | Session memory sheet | رجوع / إلغاء التحرير | O/SessionMemorySheet.kt:119 | WORKS | Back chevron: cancels edit in detail mode, else closes sheet | Yes |
| 263 | Session memory sheet | تحرير | O/SessionMemorySheet.kt:274 | WORKS | Enters edit mode for the memory record | Yes |
| 264 | Session memory sheet | حفظ | O/SessionMemorySheet.kt:282 | WORKS | `viewModel.replaceMemoryRecord()` (`O/ChatViewModel.kt:1375`) persists edited memory; auto-file mode saves file | Yes |
| 265 | Session memory sheet | إلغاء الذاكرة (revoke) | O/SessionMemorySheet.kt:287 | WORKS | Opens revoke confirm (row 270) | Yes |
| 266 | Session memory sheet | عنصر ذاكرة تلقائي (auto row, data) | O/SessionMemorySheet.kt:318 | WORKS | Opens auto-file detail mode | Yes |
| 267 | Session memory sheet | سجل أداة (tool record row, data) | O/SessionMemorySheet.kt:335 | WORKS | Opens tool-record detail mode | Yes |
| 268 | Memory detail | خانة تحرير (text field) | O/MemoryDetailScreens.kt:69 | WORKS | `onValueChange` edits draft; same pattern :142 | Yes |
| 269 | Memory detail | إلغاء التحرير | O/SessionMemorySheet.kt:119 | WORKS | Cancels edit, returns to list | Yes |
| 270 | Revoke-memory dialog | إلغاء الذاكرة (confirm) | O/MemoryDetailScreens.kt:260 | WORKS | `viewModel.revokeMemoryRecord()` (`O/ChatViewModel.kt:1314`) removes record + result dialog | Yes |
| 271 | Revoke-memory dialog | إلغاء | O/MemoryDetailScreens.kt:268 | WORKS | Dismiss keeps record | Yes |
| 272 | Memory result dialog | حسنًا | O/MemoryDetailScreens.kt:297 | WORKS | Dismisses result dialog | Yes |
| 273 | Offload permission dialog | السماح في هذه الجلسة | O/OffloadPermissionDialog.kt:92 | WORKS | `OffloadPermissionManager.respondToRequest(id, ALLOW_SESSION)` (`offload/OffloadPermissionManager.kt:403`) unblocks waiting offload call for session | Yes |
| 274 | Offload permission dialog | السماح مرة واحدة | O/OffloadPermissionDialog.kt:99 | WORKS | `respondToRequest(id, ALLOW_ONCE)` | Yes |
| 275 | Offload permission dialog | الرفض في هذه الجلسة | O/OffloadPermissionDialog.kt:106 | WORKS | `respondToRequest(id, DENY_SESSION)` fails the offload call honestly | Yes |
| 276 | Muse components | صف قابل للنقر (MuseRow) | N/muse/MuseChrome.kt:165 | WORKS | Generic `Surface(onClick)` row; no callers inside audited dirs (used by profile/settings surfaces, other audit areas) — handler forwards `onClick` | Yes |
| 277 | Muse components | اعرض المفتاح / اخفي المفتاح (eye toggle) | N/muse/NmSecretEye.kt:21 | WORKS | `onToggle` flips password visibility state at call site | Yes |

## Notes

- **Conditional silent guards (WORKS rows with a loading-state caveat):** Send (row 196) and IME-send (row 166) keep the draft and show no feedback while `!nmSessionReady` (session history still loading); `onPreviewFile` (`O/ChatScreen.kt:4141`) silently does nothing when the previewed file no longer exists on disk. These are transient/file-gone edges, listed here so the fix list can add feedback; they are not counted DEAD because the normal path works. Row 64 (clear-chat confirm) is counted DEAD because the dialog invites the tap during that same window and swallows it.
- **Route check result:** no control navigates to an unregistered route. Unknown `minis://settings/<x>` paths fall back to Settings home by design (`DeepLinkHandler.kt:219`).
- **Sandbox-adjacent but working without proot:** Browse Chat Files (rows 12/52) lists sandbox session files through host file APIs; `@file` mentions (row 181) insert text from a host-side file index. Agent *execution* inside the sandbox is out of this audit's control surface.
- **Hardcoded English labels found (translation gaps, not dead):** slash titles `/clear /compact /memory /thinking` (`O/ChatViewModel.kt:1798-1817`, Arabic subtitles present), "Compact Summary"/"Revert Compact"/"Revert this compact?"/"Revert" (`O/ChatMiscViews.kt:660/695/720/725`), "Load more"/"Load all" (`O/ChatToolDetailUI.kt:1531/1540`), tool-action content descriptions "Open in terminal"/"Open in session browser"/"Copy" (`O/ChatToolDetailUI.kt:455-457`), "Copied: …" toast (`O/StreamingMarkdownText.kt:380`), "Copy code"/"Copied" cds (`O/StreamingMarkdownText.kt:1739`), mic cds "Voice input"/"Stop recording"/"Switch to keyboard" (`O/ChatComposerWidgets.kt:434-435`), "/" slash button glyph.

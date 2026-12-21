# Audit 05 — Browser, Coding, Reach (other devices), Hands UI

Area: `com/openminis/app/ui/browser/` (BrowserSheet, BrowserDownloadsSheet, BrowserHistorySheet,
BrowserSettingsSheet, BrowserWebView, BrowserExternalSchemeHandler),
`io/github/nanomuse/ui/coding/CodingScreen.kt`, `io/github/nanomuse/ui/reach/ComputersScreen.kt`,
`io/github/nanomuse/ui/hands/HandsScreen.kt`. AUDIT ONLY, no code edited.

Handler paths below are relative to `android/src/android/app/src/main/java/` unless a fuller path is
given. Arabic labels resolved from `res/values-ar/strings.xml` and `res/values-ar/nm_strings.xml`;
hardcoded literals are quoted as-is.

## Method and classification rule

Every `Button / IconButton / TextButton / OutlinedButton / MinisTextButton / RadioButton / Switch /
clickable / Surface(onClick) / DropdownMenuItem / KeyboardActions / BackHandler / sheet and dialog
dismiss / WebView touch listener` in the area was found by grep, then each handler was traced into
`BrowserTabPool`, `BrowserUseManager`, `BrowserHistoryStore`, `CodingBridge` + `Hub`,
`Computers`, `Hands`/`HandsOperator`, `AppNavigation.kt`, and the server stack
(`nanomuse/tools/browser.py`, `browser_backends.py`, `nanomuse/phone/link.py`, `operator.py`,
`nanomuse/coding/service.py`) before classifying.

- **WORKS**: handler performs a real action in the current build (navigation to a real screen, hub/API
  call, state change with visible effect, device tool call) without needing the proot sandbox or the
  on-phone agent loop as its entry point.
- **DEAD**: empty/no-op handler, placeholder, or an effect that cannot happen / is invisible.
- **SERVER-WIREABLE**: the handler works today only against the on-phone agent loop or the sandbox
  offload entry (`minis-browser-use`, `nanomuse-hands`), and a named server-side equivalent exists in
  our stack but the Android side is not connected to it (brain on our server, phone is hands).
- **SANDBOX-DEFERRED**: needs the on-phone proot sandbox and no server-side equivalent exists.

Result: **89 controls — 83 WORKS, 2 DEAD, 4 SERVER-WIREABLE, 0 SANDBOX-DEFERRED.** Every
sandbox-entry function in this area has a named server equivalent (browser: `DeviceBackend` /
Playwright; hands: `PhoneLink` operator), so none is purely sandbox-deferred; the four
agent-coupled controls are wireable, not deferred. No handler navigates to a route missing from
`AppNavigation.kt` (verified: `nanomuse/coding`, `nanomuse/computers`, `nanomuse/hands`,
`ROUTE_CLOUD_ACCOUNT`, `Routes.PROVIDER_LIST`, `ROUTE_MODEL_PICK` all have composables;
`AppNavigation.kt:662-752,1080`).

Unit-testable: Yes = effect assertable in a JVM/Compose test with fakes, no device; Partial = logic is
pure but a singleton/Android dependency (Hub object, SharedPreferences, pool fixture) needs a fake,
Robolectric, or refactor; No = needs a real WebView, CookieManager, touch interop, or file opening.

## Table

| # | Screen | Control (Arabic label) | Handler file:line | Class | Evidence | Unit-testable |
|---|---|---|---|---|---|---|
| 1 | BrowserSheet | إعدادات المتصفح (UA icon, leading) | com/openminis/app/ui/browser/BrowserSheet.kt:144 | WORKS | `showSettings = true` opens `BrowserSettingsSheet` (rendered :472-478); icon reflects `tabPool.currentUserAgentProfile` | Yes |
| 2 | BrowserSheet | تبويب جديد (+) | BrowserSheet.kt:169 | WORKS | `scope.launch { tabPool.newTabFromUI() }` → creates tab, selects it, loads blank page, `saveState()` (`BrowserTabPool.kt:959`); disabled at 3 tabs or while agent busy | No |
| 3 | BrowserSheet | تبويب (عنوان الصفحة/النطاق, per tab chip) | BrowserSheet.kt:195 (chip clickable :497) | WORKS | `tabPool.selectTab(tab.id)` sets `_selectedTabId` (`BrowserTabPool.kt:952`); WebView swaps to that tab via `BrowserWebView` update | Partial |
| 4 | BrowserSheet | إغلاق التبويب (× on chip) | BrowserSheet.kt:512 (wired :196) | WORKS | `tabPool.closeTabFromUI(tab.id)` removes tab, reselects first remaining, `saveState()` (`BrowserTabPool.kt:973`); hidden while agent busy | No |
| 5 | BrowserSheet | السجل (history icon) | BrowserSheet.kt:211 | WORKS | `showHistory = true` opens `BrowserHistorySheet` (:457-470); disabled while agent busy | Yes |
| 6 | BrowserSheet | ابحث أو أدخل رابطًا (URL field, typing) | BrowserSheet.kt:247 | WORKS | `urlInput = it` state update; field seeded from selected tab `currentURL`, disabled while agent busy | Yes |
| 7 | BrowserSheet | زر الذهاب Go في لوحة المفاتيح (URL submit) | BrowserSheet.kt:257 | WORKS | `KeyboardActions(onGo)`: `normalizeURLInput` (search terms → Google search, bare domain → `https://`) then `selectedTab.manager.loadURL(normalized)` → `webView.loadUrl` (`BrowserUseManager.kt:1414`), hides keyboard, clears focus; empty input only hides keyboard | No |
| 8 | BrowserSheet | إيقاف (× in URL bar, while loading) | BrowserSheet.kt:281 | WORKS | `selectedTab?.manager?.stopLoading()` → `webView.stopLoading()` + `_isLoading=false` (`BrowserUseManager.kt:1341`) | No |
| 9 | BrowserSheet | رجوع (toolbar back) | BrowserSheet.kt:396 (ToolbarIcon :534) | WORKS | `manager.goBack()` → `webView.goBack()` if `canGoBack` (`BrowserUseManager.kt:1338`); enabled only when `canGoBack && !isAgentBusy` | No |
| 10 | BrowserSheet | للأمام (toolbar forward) | BrowserSheet.kt:402 | WORKS | `manager.goForward()` → `webView.goForward()` if `canGoForward` (`BrowserUseManager.kt:1339`); same enable gating | No |
| 11 | BrowserSheet | التنزيلات (toolbar, with badge) | BrowserSheet.kt:422 | WORKS | `showDownloads = true` opens `BrowserDownloadsSheet` (:449-454); shown only when `downloadEntries` non-empty, badge = `tabPool.downloadBadgeCount` (in-flight + unseen) | Yes |
| 12 | BrowserSheet | إيقاف (toolbar stop, while loading) | BrowserSheet.kt:432 | WORKS | `manager.stopLoading()` as #8; replaces Reload while `isLoading` (second stop affordance beside #8) | No |
| 13 | BrowserSheet | إعادة التحميل (toolbar reload) | BrowserSheet.kt:440 | WORKS | `manager.reload()` → `webView.reload()` (`BrowserUseManager.kt:1340`); disabled while agent busy | No |
| 14 | BrowserSheet / AgentBrowsingOverlay | تولي التحكم (take over) | BrowserSheet.kt:626 (wired :338) | SERVER-WIREABLE | `tabPool.releaseAllTabs()` clears `inUse` on all tabs + `saveState()` (`BrowserTabPool.kt:1068`), so overlay hides and controls re-enable — but `inUse` is only set by the on-phone agent entry (`BrowserTabPool.execute` via `BrowserUseTool` / sandbox CLI `minis-browser-use`, `BrowserUseOffloadHandler.kt:105`) and the tap does not cancel an in-flight agent action. Server equivalent exists: `nanomuse/tools/browser.py` `Browser` takeover/`user_action` + `browser_backends.DeviceBackend` driving the phone WebView via `PhoneLink.browser` (`nanomuse/phone/link.py:302`, `device_request` op `browser`). Android side is not connected: no `DeviceBrowser` handler exists, `Hub.ACTIONS` has no browser action (`Hub.kt:32`), `HubActions` answers `unknown_action` (`HubActions.kt:95`). With the brain on our server the overlay never triggers until that handler is wired | Partial |
| 15 | BrowserSheet / BrowserHandOverBanner | تم، كمل (hand-over Done) | io/github/nanomuse/ui/chat/BrowserHandOverCard.kt:141 (rendered BrowserSheet.kt:344) | SERVER-WIREABLE | `BrowserHandOver.finish()` completes the on-phone waiter (`BrowserHandOver.kt:38`) so the on-phone `browser_use` `hand_over` tool call returns (`nmBrowserHandOver`, `BrowserHandOver.kt:55`). Server equivalent exists: `Browser.hand_over` in `nanomuse/tools/browser.py` with the holds registry (`nanomuse/agent/holds.py`, `HAND_OVER_TIMEOUT_S`) over `DeviceBackend`/`PlaywrightBackend`. The banner's `finish()` completes only the on-phone `CompletableDeferred`, never a server hold, so a server-brain hand-over cannot be completed from this button until wired to the server hold | Yes |
| 16 | BrowserSheet | إغلاق (sheet header ×) | com/openminis/app/ui/chat/StandardChatSheet.kt:143 (wired BrowserSheet.kt:140) | WORKS | `onDismiss` → callers close the sheet (`ChatScreen.kt:7018` `viewModel.dismissBrowserSheet()`, `SessionListScreen.kt:1463` `showBrowserSheet=false`) | Yes |
| 17 | BrowserSheet | إغلاق الورقة بالسحب/اللمس خارجها (sheet dismiss gesture) | StandardChatSheet.kt:65 (wired BrowserSheet.kt:140) | WORKS | `ModalBottomSheet(onDismissRequest = onDismiss)` — drag-down/scrim dismiss reaches the same `onDismiss` as #16 | Yes |
| 18 | BrowserSheet / BrowserWebView | (بدون عنوان — حماية تمرير صفحة الويب) | com/openminis/app/ui/browser/BrowserWebView.kt:46 | WORKS | `webView.setOnTouchListener`: on DOWN/MOVE/POINTER_DOWN calls `requestDisallowInterceptTouchEvent(true)`, on UP/CANCEL `false`, returns `false` (does not consume) — page scrolls without dragging the sheet; complements `webViewScrollGuard` nested-scroll connection (BrowserSheet.kt:133) | No |
| 19 | BrowserSheet / AgentBrowsingOverlay | (بدون عنوان — طبقة حجب لمس فوق الصفحة) | BrowserSheet.kt:590 | DEAD | `.clickable(enabled = false) {}` — empty lambda, disabled. It is a deliberate touch shield over the WebView while the agent browses, not a presented button, but the handler itself performs no action; listed so the exhaustive count is honest | Yes |
| 20 | BrowserDownloadsSheet | مسح (clear finished) | com/openminis/app/ui/browser/BrowserDownloadsSheet.kt:92 | WORKS | `tabPool.clearFinishedDownloads()` drops completed+failed records, keeps in-flight (`BrowserTabPool.kt:364`); button shown only when a finished entry exists | Partial |
| 21 | BrowserDownloadsSheet | إلغاء التنزيل (per downloading row) | BrowserDownloadsSheet.kt:205 (wired :110) | WORKS | `tabPool.cancelDownload(entry.id)` cancels the download job (`BrowserTabPool.kt:346`); cancellation path deletes the partial file and settles the entry | Partial |
| 22 | BrowserDownloadsSheet | فتح (per completed row) | BrowserDownloadsSheet.kt:214 (wired :111) | WORKS | `openDownloadedFile` → `FileProvider` URI + `ACTION_VIEW` chooser (BrowserDownloadsSheet.kt:228). Caveat: failures are silent — missing file returns without feedback, exceptions only `Log.w` (:246), no toast | No |
| 23 | BrowserDownloadsSheet | إغلاق الورقة بالسحب/اللمس خارجها | BrowserDownloadsSheet.kt:72 | WORKS | `ModalBottomSheet(onDismissRequest = onDismiss)` → `showDownloads=false` (BrowserSheet.kt:450); opening the sheet also `markDownloadsSeen()` (:68) zeroing the badge | Yes |
| 24 | BrowserHistorySheet | مسح (header clear) | com/openminis/app/ui/browser/BrowserHistorySheet.kt:88 | WORKS | `showClearConfirm = true` opens the confirm dialog; disabled when history is empty | Yes |
| 25 | BrowserHistorySheet | تم (done) | BrowserHistorySheet.kt:93 | WORKS | `onDismiss` → `showHistory=false` (BrowserSheet.kt:468) | Yes |
| 26 | BrowserHistorySheet | ابحث في السجل (search field) | BrowserHistorySheet.kt:101 | WORKS | `searchQuery = it`; entries recompute via `historyStore.search(query)` (title/url contains, `BrowserHistory.kt:57`) or `groupedByDay()` when blank | Partial |
| 27 | BrowserHistorySheet | (عنوان الصفحة/النطاق — سجل, per entry row) | BrowserHistorySheet.kt:153 (wired BrowserSheet.kt:461) | WORKS | `onNavigate(entry.url)` → creates a tab first if none selected (`tabPool.newTabFromUI()`), then `manager.loadURL(url)`, closes sheet; history rows are recorded on page finish (`BrowserUseManager.kt:390`) | Partial |
| 28 | BrowserHistorySheet | مسح (confirm dialog) | BrowserHistorySheet.kt:199 | WORKS | `historyStore.clear()` empties entries and persists `browser_history.json` (`BrowserHistory.kt:91`), closes dialog; list recomputes to the empty state | Partial |
| 29 | BrowserHistorySheet | إلغاء (confirm dialog) | BrowserHistorySheet.kt:207 | WORKS | `showClearConfirm = false` closes the dialog, history untouched | Yes |
| 30 | BrowserHistorySheet | إغلاق الحوار باللمس خارجه/رجوع النظام | BrowserHistorySheet.kt:195 | WORKS | `AlertDialog(onDismissRequest = { showClearConfirm = false })` | Yes |
| 31 | BrowserHistorySheet | إغلاق الورقة بالسحب/اللمس خارجها | BrowserHistorySheet.kt:65 | WORKS | `ModalBottomSheet(onDismissRequest = onDismiss)` as #25 | Yes |
| 32 | BrowserSettingsSheet | تم (done) | com/openminis/app/ui/browser/BrowserSettingsSheet.kt:150 | WORKS | `onDismiss` → `showSettings=false` (BrowserSheet.kt:475) | Yes |
| 33 | BrowserSettingsSheet | Chrome للهاتف (Android) (UA radio) | BrowserSettingsSheet.kt:179 | WORKS | Sets `selectedProfile`, persists `user_agent_profile`, `tabPool.setUserAgentFromUI(MOBILE_CHROME, null)` → `manager.setUserAgent` on every tab + viewport re-apply (`BrowserTabPool.kt:1052`) | Partial |
| 34 | BrowserSettingsSheet | Chrome لسطح المكتب (Linux) (UA radio) | BrowserSettingsSheet.kt:179 | WORKS | Same handler with `DESKTOP_CHROME` | Partial |
| 35 | BrowserSettingsSheet | مخصص (UA radio) | BrowserSettingsSheet.kt:179 | WORKS | Same handler with `CUSTOM` + current `customUA`; also reveals the custom-UA field and Apply (#36-37) | Partial |
| 36 | BrowserSettingsSheet | نص User-Agent المخصص (field) | BrowserSettingsSheet.kt:204 | WORKS | `customUA = it` and persists `custom_user_agent` on every keystroke; does not change live tabs until Apply (#37) | Partial |
| 37 | BrowserSettingsSheet | تطبيق (custom UA apply) | BrowserSettingsSheet.kt:213 | WORKS | `tabPool.setUserAgentFromUI(CUSTOM, customUA)` applies the typed UA to all tabs as #33 | No |
| 38 | BrowserSettingsSheet | الافتراضي (تلقائي حسب المتصفح) (viewport radio) | BrowserSettingsSheet.kt:506 (handler :241) | WORKS | `viewportMode=DEFAULT`, `tabPool.setGlobalViewport(0,0)` persists and re-applies UA-default viewport with tab reloads (`BrowserTabPool.kt:1120`), clears width/height fields, hides editor | Partial |
| 39 | BrowserSettingsSheet | مخصص (viewport radio) | BrowserSettingsSheet.kt:528 (handler :254) | WORKS | `viewportMode=CUSTOM`, shows editor; if both fields already hold positive numbers, applies them clamped 200-4096 via `setGlobalViewport`. With empty fields it only flips mode + shows editor (visible effect), nothing applied yet | Partial |
| 40 | BrowserSettingsSheet | العرض (width field) | BrowserSettingsSheet.kt:549 (handler :239) | WORKS | `viewportWidthText = digits.take(5)` state update; feeds Apply/presets and the UA-mismatch warning | Yes |
| 41 | BrowserSettingsSheet | الارتفاع (height field) | BrowserSettingsSheet.kt:564 (handler :240) | WORKS | `viewportHeightText = digits.take(5)` as #40 | Yes |
| 42 | BrowserSettingsSheet | تطبيق (viewport apply) | BrowserSettingsSheet.kt:574 (handler :268) | WORKS | With valid positive numbers: clamps to 200-4096, writes fields back, `setGlobalViewport(cw,ch)` persists + reloads tabs. Caveat: with empty/invalid fields the tap is a silent no-op, no error feedback | Partial |
| 43 | BrowserSettingsSheet | "Phone" 412 × 915 (preset chip, hardcoded EN) | BrowserSettingsSheet.kt:614 (handler :282) | WORKS | `Surface(onClick = { onPreset(w,h) })` → sets fields, mode CUSTOM, `setGlobalViewport(412,915)` | Partial |
| 44 | BrowserSettingsSheet | "Phone Pro" 430 × 932 (preset chip, hardcoded EN) | BrowserSettingsSheet.kt:614 | WORKS | As #43 with 430×932 | Partial |
| 45 | BrowserSettingsSheet | "Tablet" 820 × 1180 (preset chip, hardcoded EN) | BrowserSettingsSheet.kt:614 | WORKS | As #43 with 820×1180 | Partial |
| 46 | BrowserSettingsSheet | "Laptop" 1280 × 800 (preset chip, hardcoded EN) | BrowserSettingsSheet.kt:614 | WORKS | As #43 with 1280×800 | Partial |
| 47 | BrowserSettingsSheet | "Desktop" 1440 × 900 (preset chip, hardcoded EN) | BrowserSettingsSheet.kt:614 | WORKS | As #43 with 1440×900 | Partial |
| 48 | BrowserSettingsSheet | "Full HD" 1920 × 1080 (preset chip, hardcoded EN) | BrowserSettingsSheet.kt:614 | WORKS | As #43 with 1920×1080 | Partial |
| 49 | BrowserSettingsSheet | الدقائق (idle timeout field) | BrowserSettingsSheet.kt:307 | WORKS | `idleTimeoutText = digits.take(3)` state update | Yes |
| 50 | BrowserSettingsSheet | تطبيق (idle timeout apply) | BrowserSettingsSheet.kt:319 | WORKS | `tabPool.setIdleTimeoutMinutes(minutes)` clamps to pool min/max, persists `browser_prefs`, takes effect next eviction tick (`BrowserTabPool.kt:241`); field reflects the clamped value back | Partial |
| 51 | BrowserSettingsSheet | التصفية حسب النطاق (cookie filter field) | BrowserSettingsSheet.kt:352 | WORKS | `cookieFilterText = it`; domain list filters `uniqueDomains()` by contains-ignore-case (:346); field shown only when domains exist | Yes |
| 52 | BrowserSettingsSheet | مسح كوكيز %1$s (per-domain delete, trash icon) | BrowserSettingsSheet.kt:383 | DEAD | `CookieManager.setCookie(domain, "")` + `flush()` where `domain` is a bare host from `uniqueDomains()` (`BrowserHistory.kt:87`). An empty value for a scheme-less host does not expire the domain's cookies (deletion needs each cookie re-set with a past expiry against its URL), and nothing triggers recomposition (`domains` is remembered on `hasCookies`/filter), so the row stays and cookies persist — tap has no real or visible effect | No |
| 53 | BrowserSettingsSheet | مسح كل الكوكيز والبيانات (open confirm) | BrowserSettingsSheet.kt:405 | WORKS | `showClearConfirm = true` opens the confirm dialog; enabled only when `CookieManager.hasCookies()` | Partial |
| 54 | BrowserSettingsSheet | مسح (clear-all confirm) | BrowserSettingsSheet.kt:419 | WORKS | `CookieManager.removeAllCookies(null)` + `WebStorage.deleteAllData()`, closes dialog — real cookie/storage wipe (domain rows come from history, so they remain listed, correctly) | No |
| 55 | BrowserSettingsSheet | إلغاء (clear-all dialog) | BrowserSettingsSheet.kt:428 | WORKS | `showClearConfirm = false`, nothing cleared | Yes |
| 56 | BrowserSettingsSheet | إغلاق الحوار باللمس خارجه/رجوع النظام | BrowserSettingsSheet.kt:415 | WORKS | `AlertDialog(onDismissRequest = { showClearConfirm = false })` | Yes |
| 57 | BrowserSettingsSheet | إغلاق الورقة بالسحب/اللمس خارجها | BrowserSettingsSheet.kt:119 | WORKS | `ModalBottomSheet(onDismissRequest = onDismiss)` as #32 | Yes |
| 58 | CodingScreen | رجوع (top bar back) | io/github/nanomuse/ui/coding/CodingScreen.kt:156 | WORKS | `onBack` → `navController.safePopBackStack()` (`AppNavigation.kt:746`); route `nanomuse/coding` exists (:744) | Yes |
| 59 | CodingScreen | تحديث (refresh) | CodingScreen.kt:162 | WORKS | `load()` → `CodingBridge.agents` + `sessions` = hub calls `coding.agents`/`coding.sessions` to the chosen computer (`CodingBridge.kt:52,65`), answered by `nanomuse/coding/service.py:372,380`; failures show `HubErrors.describe` text (:133); disabled while loading, spinner replaces icon | Partial |
| 60 | CodingScreen | الأجهزة (no-computer state row) | CodingScreen.kt:211 | WORKS | `onOpenDevices` → `safeNavigate(ROUTE_CLOUD_ACCOUNT)` (`AppNavigation.kt:747`), route exists (:698); row is a `MuseRow` clickable (`MuseChrome.kt:164`) | Yes |
| 61 | CodingScreen | (اسم الكمبيوتر — اختيار الكمبيوتر) | CodingScreen.kt:223 | WORKS | `if (computers.size > 1) menu = true` opens the computer dropdown; with one computer the tap is a deliberate no-op and no chevron is drawn (`chevron = computers.size > 1`) | Yes |
| 62 | CodingScreen | (اسم الكمبيوتر — عنصر قائمة, per computer) | CodingScreen.kt:227 | WORKS | `DropdownMenuItem onClick { chosenId = c.id; menu = false }`; `LaunchedEffect(computer?.id)` reloads agents/sessions for the new computer | Partial |
| 63 | CodingScreen | إغلاق قائمة الكمبيوترات باللمس خارجها | CodingScreen.kt:225 | WORKS | `DropdownMenu(onDismissRequest = { menu = false })` | Yes |
| 64 | CodingScreen | الكل (All filter chip) | CodingScreen.kt:238 (chip clickable :335) | WORKS | `filter = null` — session list shows all agents' sessions (:279 filter) | Yes |
| 65 | CodingScreen | (اسم المساعد · شغال/متثبت/مش متثبت, per-agent chip) | CodingScreen.kt:245 (chip clickable :335) | WORKS | Toggles `filter` to that agent id (tap again clears); session list filters by `it.agent == filter`; chips include not-installed agents and still filter | Yes |
| 66 | CodingScreen | محادثة جديدة مع %1$s (per installed agent) | CodingScreen.kt:272 | WORKS | `newWith = a` opens `NewConversationDialog` for that agent (:313); rows exist only for `agents.filter { it.installed }` | Yes |
| 67 | CodingScreen | (عنوان الجلسة, per session row) | CodingScreen.kt:295 (row clickable :361) | WORKS | `open = s` swaps to `SessionScreen`, which loads the transcript via hub `coding.session` (`CodingBridge.kt:85`); running sessions show a spinner | Partial |
| 68 | CodingScreen / NewConversationDialog | مجلد المشروع على الكمبيوتر (workspace field) | CodingScreen.kt:412 | WORKS | `workspace = it` state; seeded with the agent's most recent workspace; blank means the computer's default (hint text) | Yes |
| 69 | CodingScreen / NewConversationDialog | (مسار مجلد — اقتراح, per suggestion) | CodingScreen.kt:429 | WORKS | `clickable { workspace = w }` fills the field with a previously used workspace for that agent (up to 5 shown) | Yes |
| 70 | CodingScreen / NewConversationDialog | ابدأ (start) | CodingScreen.kt:442 (handler :317) | WORKS | `onStart(workspace.trim())` closes dialog and opens `SessionScreen` with a fresh `Session(id="")`; the first send creates the remote session via `coding.send` with empty `session_id` | Yes |
| 71 | CodingScreen / NewConversationDialog | إلغاء | CodingScreen.kt:444 | WORKS | `onDismiss` → `newWith = null`, no session opened | Yes |
| 72 | CodingScreen / NewConversationDialog | إغلاق الحوار باللمس خارجه/رجوع النظام | CodingScreen.kt:406 | WORKS | `AlertDialog(onDismissRequest = onDismiss)` as #71 | Yes |
| 73 | CodingScreen / SessionScreen | رجوع (session back) | CodingScreen.kt:534 (handler :145) | WORKS | `onBack = { open = null; load() }` returns to the list and refreshes agents/sessions from the computer | Partial |
| 74 | CodingScreen / SessionScreen | رجوع النظام (system back gesture/button) | CodingScreen.kt:140 | WORKS | `BackHandler { open = null }` while a session is open returns to the list instead of leaving the screen | Yes |
| 75 | CodingScreen / SessionScreen | تحديث (transcript refresh) | CodingScreen.kt:539 | WORKS | `reload()` → `CodingBridge.transcript` hub `coding.session` (`CodingBridge.kt:85`); errors show `HubErrors.describe`; disabled while loading or for a not-yet-started session (`sessionId` blank) | Partial |
| 76 | CodingScreen / SessionScreen Composer | رسالة لـ %1$s… (message field) | CodingScreen.kt:682 (wired :552) | WORKS | `onDraft` updates `draft`; `ImeAction.Default` + maxLines 5 — Enter inserts a newline, sending is the button (#77); non-resumable IDE sessions swap the hint to `nm_coding_continue_new_hint` | Yes |
| 77 | CodingScreen / SessionScreen Composer | إرسال (send) | CodingScreen.kt:709 (handler :498, wired :554) | WORKS | `send()` → `CodingBridge.send` hub `coding.send` with `wait=true`, streaming `started/text/tool` events folded into `LiveRun` (`CodingBridge.kt:97`), 30-min timeout; on finish adopts the returned `session_id` or reloads transcript; failures set `live.status=failed` with visible error text | Partial |
| 78 | CodingScreen / SessionScreen Composer | إيقاف (stop, while running) | CodingScreen.kt:709 (handler :555) | WORKS | Same circular button in running state → `CodingBridge.stop` hub `coding.stop` (`CodingBridge.kt:141`), answered by `nanomuse/coding/service.py:502`. Caveat: wrapped in `runCatching { }` with no failure surface — if the stop call fails, nothing tells the user; success is visible indirectly when the send stream ends as stopped | Partial |
| 79 | ComputersScreen | رجوع (top bar back) | io/github/nanomuse/ui/reach/ComputersScreen.kt:68 (button com/openminis/app/ui/settings/SettingsComponents.kt:105) | WORKS | `SettingsScaffold(onBack)` back arrow → `safePopBackStack()` (`AppNavigation.kt:732`); route `nanomuse/computers` exists (:730) | Yes |
| 80 | ComputersScreen | نزّل ونيس للكمبيوتر (download desktop) | ComputersScreen.kt:102 | WORKS | `openExternalUrl(context, "https://nanomuse.cn/#download")` → `ACTION_VIEW` intent (`InAppBrowserLauncher.kt:35`). Caveat: the URL is the upstream nanoMuse site, not a Wanees-owned download page — rebrand gap, but the button opens a real page | Partial |
| 81 | ComputersScreen | الحساب والأجهزة (account) | ComputersScreen.kt:111 | WORKS | `onOpenAccount` → `safeNavigate(ROUTE_CLOUD_ACCOUNT)` (`AppNavigation.kt:733`), route exists. Note the parameter default is `{}` (`ComputersScreen.kt:58`); the nav wiring passes the real action | Yes |
| 82 | ComputersScreen | (اسم الكمبيوتر — فحص الرد, per computer row) | ComputersScreen.kt:135 | WORKS | Tap sets subtitle to بيتحقق… then `Computers.hubDevices(computersOnly=true)` + `Computers.reachable(c)` = hub `info` call with 15s timeout (`Computers.kt:79,148`), subtitle becomes "%1$s بيرد" or "%1$s مش بيرد…"; offline computers resolve to not-answering (online-only lookup). Row is `SettingsRow` clickable (`SettingsComponents.kt:305`) | Partial |
| 83 | HandsScreen | رجوع (top bar back) | io/github/nanomuse/ui/hands/HandsScreen.kt:71 (button SettingsComponents.kt:105) | WORKS | `SettingsScaffold(onBack)` → `safePopBackStack()` (`AppNavigation.kt:724`); route `nanomuse/hands` exists (:722) | Yes |
| 84 | HandsScreen | خلي المساعد يستخدم الشاشة (switch + row) | HandsScreen.kt:90 (row/switch SettingsComponents.kt:373) | SERVER-WIREABLE | `Hands.setEnabled(context, it)` persists `hands.enabled` (`Hands.kt:40`); row tap toggles the same handler, status subtitle recomputes from `Hands.readiness`. Today the switch gates only the on-phone/sandbox entry: `HandsOffloadHandler.run` refuses when off (`HandsOffloadHandler.kt:69`), reached via the sandbox CLI `nanomuse-hands` registered as a native offload (`MinisApp.kt:561`). Server equivalent exists: `nanomuse/phone/operator.py` + `PhoneLink` `screen`/`act` device requests (`link.py:284,288`). Android is not connected to it: hub actions expose `screen`/`task` but no `act` (`Hub.kt:32`, `HubActions.kt:81-95` → `unknown_action`), and the switch state is not advertised to the server, so a server-brain hands run cannot be gated or driven by this switch until the `act` handler is wired | Partial |
| 85 | HandsScreen | وقّف اللي بيعمله (stop run, while active) | HandsScreen.kt:98 | SERVER-WIREABLE | `Hands.stopCurrent()` → `current?.requestStop(...)` (`Hands.kt:199`); `HandsOperator` sets `Hands.current` for its run (`HandsOperator.kt:137`) and the row shows only while `Hands.active`. That run is started today only via the sandbox CLI entry above. Server equivalents exist: hub `stop` action for tasks (`HubActions.kt:94`) and the `PhoneLink` stop marker (`nanomuse:stop` → `DeviceStopped`, `link.py:269`). This row stops only the local `HandsOperator`; a server-driven `act` run has no Android stop path from here until wired | Partial |
| 86 | HandsScreen | خدمة إمكانية الوصول — ظبط (fix row, when off) | HandsScreen.kt:118 (row wiring :187) | WORKS | `openAccessibilitySettings` → `ACTION_ACCESSIBILITY_SETTINGS` intent, falls back to `ACTION_SETTINGS` on failure (`HandsScreen.kt:198`); readiness re-read on resume (`tick`, :60) so the row flips to جاهز after granting. When already on, `onClick=null` and the row is inert by design | Partial |
| 87 | HandsScreen | العرض فوق التطبيقات التانية — ظبط (fix row, when off) | HandsScreen.kt:126 (row wiring :187) | WORKS | `openOverlaySettings` → `ACTION_MANAGE_OVERLAY_PERMISSION` with `package:` URI, falls back to the generic screen (`HandsScreen.kt:226`); resume re-read as #86 | Partial |
| 88 | HandsScreen | نموذج بيشوف الصور — ظبط (fix row, when no vision model) | HandsScreen.kt:135 (row wiring :187) | WORKS | `onFix = onOpenProviders` → `safeNavigate(Routes.PROVIDER_LIST)` (`AppNavigation.kt:725`), composable exists (:1080); row inert when a screen model already resolves | Yes |
| 89 | HandsScreen | التحكم في الشاشة (screen-model row) | HandsScreen.kt:154 | WORKS | `onOpenHandsModel` → `safeNavigate(modelPickRoute(Slot.HANDS))` (`AppNavigation.kt:726`), `ROUTE_MODEL_PICK` composable exists (:662); subtitle shows the resolved model + why (`Hands.screenModel`, `Hands.kt:136`). Row shown only when vision entries exist | Yes |

## Non-WORKS detail

- **#52 DEAD — per-domain cookie delete** (`BrowserSettingsSheet.kt:383`): the only presented button
  in this area with no real effect. `setCookie(bareHost, "")` cannot expire existing cookies and the
  list never refreshes. Fix direction (not applied, audit only): read cookie names via
  `CookieManager.getCookie(url)` and re-set each with a past expiry against a proper URL, then refresh
  the domain list state.
- **#19 DEAD (inert shield)** (`BrowserSheet.kt:590`): `clickable(enabled=false){}` overlay. Not a
  presented button; counted for exhaustiveness. It is intended to block page interaction while the
  agent browses.
- **#14, #15 SERVER-WIREABLE — browser takeover / hand-over Done**: both complete only on-phone
  agent state (`releaseAllTabs`, `BrowserHandOver.finish`). Server equivalents:
  `nanomuse/tools/browser.py` (`Browser.hand_over`, takeover via `user_action`) over
  `DeviceBackend` (`browser_backends.py:417`, `PhoneLink.browser` device_request) or
  `PlaywrightBackend` server Chromium. Missing Android link: a `device_request` `browser` handler
  (the `DeviceBrowser.kt` named in `browser_backends.py:421` does not exist in the Android tree) —
  hub calls to a `browser` action would fail `unknown_action`.
- **#84, #85 SERVER-WIREABLE — hands switch / stop**: both act on the local `Hands` state whose only
  agent entry today is the sandbox offload CLI `nanomuse-hands` (`HandsOffloadHandler`,
  `MinisApp.kt:561`). Server equivalents: `nanomuse/phone/operator.py` driving `PhoneLink`
  `screen`/`act`, hub `screen`/`task`/`stop` actions (already present), `nanomuse:stop` marker.
  Missing Android link: an `act` device-request handler (accessibility gestures for server-decided
  steps) and advertising hands enabled/readiness to the server.

## Architecture notes (traced, not controls)

- Manual browsing needs no sandbox: `BrowserUseManager` is a native Android `WebView`
  (`loadURL/goBack/goForward/reload/stopLoading`, `BrowserUseManager.kt:1338-1420`), history is a
  local JSON store (`BrowserHistory.kt`), settings act on `browser_prefs` + `CookieManager`. Hence
  #1-13, #20-57 are WORKS under the brain-on-server direction.
- Downloads land in the session workspace `filesDir/minis-sessions/<sid>/workspace`
  (`BrowserTabPool.kt:371`, the sandbox `/var/minis/workspace` mount) so the agent can read them in
  follow-up turns. The download controls (#20-22) work phone-locally; an agent follow-up read of a
  downloaded file depends on sandbox/session sync or the server browser `fetch` equivalent
  (`Browser.fetch`, `DeviceBackend.fetch`) — no control in this area performs that read.
- Agent browser entry points today: `BrowserUseTool` in the on-phone agent loop and the sandbox CLI
  `minis-browser-use` (`BrowserUseOffloadHandler.kt`, registered `MinisApp.kt:577`), both calling
  `BrowserTabPool.execute`. This is what sets `inUse`/`isAgentBusy` behind #14 and the agent-busy
  disabling of #2, #5-7, #9-10, #13.
- Coding is hub-native and sandbox-free: the phone filters hub devices advertising
  `coding.sessions` (`CodingScreen.kt:110`), calls `coding.agents/sessions/session/send/stop`
  through `Hub.call` (`CodingBridge.kt`), answered on the computer by
  `nanomuse/coding/service.py`. Preconditions (computer online, same account, agent installed) fail
  visibly: no-computer card with account hint, `HubErrors.describe` error text, not-installed chips.
- `BrowserExternalSchemeHandler.kt` defines no UI controls. Traced anyway: `route()` is pure
  (JVM-testable), `handle()` dispatches `intent:` via `Intent.parseUri`, other schemes via
  `ACTION_VIEW`, blocks unknown schemes for agent-background navigation with a Toast
  (`external_link_blocked`), and routes own-scheme links to `MainActivity`. It is invoked from
  `BrowserUseManager` `shouldOverrideUrlLoading` for taps on links inside web pages (page content,
  not app controls).
- Non-interactive rows checked and excluded: ComputersScreen empty-state row
  (`ComputersScreen.kt:127`, no `onClick`), HandsScreen Android-version row (:142) and the five
  `RuleRow`s (:162-166, no `onClick`), `NeedRow` in its ok state (`onClick=null`, :187), failed
  download rows (no button, `BrowserDownloadsSheet.kt:220`), the download progress banner and tab
  counter (display only).
- Untranslated hardcoded English visible in the Arabic UI (display text, controls still work):
  viewport section heading "Web Viewport", "Set your own width × height", "Quick Set", preset names
  (#43-48), UA-mismatch banner and resolved-viewport sentences (`BrowserSettingsSheet.kt:490-691`);
  history day headers "Today"/"Yesterday" (`BrowserHistory.kt:65`) and "Results"
  (`BrowserHistorySheet.kt:60`); tab fallback title `"Tab ${id}"` (`BrowserSheet.kt:192`).
- Silent-failure caveats on WORKS controls: #22 download-open (log only), #42 viewport Apply
  (invalid input), #78 coding stop (`runCatching` discards failure). #61 computer selector is a
  no-op with a single computer by design (no chevron drawn). #80 opens the upstream
  `nanomuse.cn` download page rather than a Wanees-owned page.

## Counts

- Total controls inventoried: **89**
- WORKS: **83** (#1-13, #16-18, #20-51, #53-83, #86-89)
- DEAD: **2** (#19 inert shield, #52 per-domain cookie delete)
- SERVER-WIREABLE: **4** (#14 takeover, #15 hand-over Done, #84 hands switch, #85 hands stop)
- SANDBOX-DEFERRED: **0**
- Missing-route flags: **none** — every navigation target exists in `AppNavigation.kt`.

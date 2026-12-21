# Button Audit 06 — Feed, Goals, Ideas, Connectors, Guard, Scheduled, Sessions, Avatar, Net, Components, Markdown, Navigation

App: Wanees (nanoMuse/OpenMinis fork, Kotlin/Compose). Audit only — no code edited.
Date: 2026-12-02. Auditor: subagent session 8c63533b-99e7-4fb9-8dd8-de7ce0fdb9c1.

## Methodology

- Every file in the 12 assigned directories was inventoried (50 Kotlin files), grepped for interactive tokens (`Button`, `IconButton`, `TextButton`, `OutlinedButton`, `FloatingActionButton`, `clickable`, `combinedClickable`, `detectTapGestures`, `detectTransformGestures`, `detectHorizontalDragGestures`, `draggable`, `anchoredDraggable`, `Switch`, `Checkbox`, `RadioButton`, `FilterChip`, `SegmentedButton`, `selectable`, `DropdownMenuItem`, `KeyboardActions`, `onPreviewKeyEvent`, `HorizontalPager`, `BackHandler`, text fields), then each handler was read and traced into view models, stores, hub/cloud calls, or navigation before classifying.
- One row = one handler site. Repeated sites driven by one lambda in a loop (day chips, category tiles, list rows) are one row with the multiplicity noted. Shared pass-through wrappers (`MinisButton` family, `MinisAlertDialog` buttons, `DialogTextField`/`SectionTextField`, `SwipeRowActions` action slot, `AgentAvatar` click slot) are counted once in Components and their call sites are counted separately in their own screens, so nothing is double-counted as two effects.
- Sheet/dialog dismiss affordances (outside tap / swipe / back) are counted as their own row per sheet or dialog, because they are real user gestures with effects.
- Arabic labels were resolved from `res/values-ar/nm_strings.xml` and `res/values-ar/strings.xml` (460 `R.string.*` keys used in these directories; 0 missing in Arabic). Hardcoded literals are quoted as-is. Icon-only controls are labelled with their Arabic meaning.
- Classes: `WORKS` = real action traced to an effect; `DEAD` = empty/TODO/placeholder, stub destination, or a tap that silently does nothing user-visible; `SERVER-WIREABLE` = the function exists in our stack but this control is not connected to it; `SANDBOX-DEFERRED` = needs the on-phone proot sandbox (on-device shell/browser execution), off the critical path.
- Unit-testable: `Yes` = effect logic testable on JVM without a device; `Partial` = logic testable, UI wiring needs a Compose/instrumented test; `No` = needs a device capability (MediaPlayer, WebView, biometric/keyguard, clipboard, gallery, share sheet, system picker, network probe).
- File paths are relative to `android/src/android/app/src/main/java/`.

## Totals

| Class | Count |
|---|---|
| WORKS | 350 |
| DEAD | 5 |
| SERVER-WIREABLE | 1 |
| SANDBOX-DEFERRED | 2 |
| **Total controls** | **358** |

Non-WORKS controls (full detail in the table rows marked with ⚠):

1. **DEAD** — Goal row tap does nothing when the goal has no session: `io/github/nanomuse/ui/goals/GoalsTab.kt:346` `goal.sessionId?.let(onOpenSession)` — a session-less goal row looks tappable (ripple, whole row) but the tap is silently swallowed.
2. **DEAD** — "Deselect all" in session selection mode never deselects: `com/openminis/app/ui/sessions/SessionListScreen.kt:802` always calls `viewModel.selectAll()` even when the label switches to إلغاء اختيار الكل; tapping it with everything selected changes nothing.
3. **DEAD** — `LocalInAppBrowserLauncher` ambient is a no-op and its host is never mounted: `com/openminis/app/ui/components/InAppBrowserLauncher.kt:25` (default `{ _ -> }`); `InAppBrowserHost` (`:54`) has no call site anywhere in the app, so any consumer of the ambient would dead-tap. No audited screen currently consumes it (Markdown links and About use `ACTION_VIEW` directly), so this is dead wiring shipped in the tree, not a live dead tap today.
4. **DEAD (conditional)** — Markdown video tap does nothing when the file cannot be resolved (including remote `http(s)` video URLs): `com/openminis/app/ui/markdown/MarkdownText.kt:807` `file?.let { openMediaExternally(...) }` with no fallback or feedback.
5. **DEAD (conditional)** — Avatar candidate tiles in Loading/Empty state are `selectable` but their click handler is `{}`: `io/github/nanomuse/ui/avatar/AvatarStudioScreen.kt:413` (when-branch `else -> {}`), tile at `:547`.
6. **SERVER-WIREABLE** — Bulk Export in the session selection toolbar is a TODO no-op: `com/openminis/app/ui/sessions/SessionListScreen.kt:1248` `onExport = { /* TODO: export */ }` (wired to the button at `:1740`). Single-session export already works via `ChatExporter.exportToZip` + share chooser, so the function exists in our stack and only the bulk wiring is missing.
7. **SANDBOX-DEFERRED** — Session list overflow → Terminal: `com/openminis/app/ui/sessions/SessionListScreen.kt:856` navigates to `Routes.terminal()` → on-phone PRoot shell.
8. **SANDBOX-DEFERRED** — Session list overflow → Rootfs: `com/openminis/app/ui/sessions/SessionListScreen.kt:866` navigates to `Routes.ROOTFS_MANAGEMENT` → on-phone rootfs management.

## Caveats on WORKS rows (real effect, but worth knowing)

- Feed "Write now" when no model is configured: `FeedFlow.writeNow` returns after a warning log; the generating spinner clears with no message on the empty state (the settings sheet does show a needs-model text). `io/github/nanomuse/ui/feed/FeedTab.kt:385`, `FeedFlow.kt:153`.
- Silent `ACTION_VIEW` failures (no handler installed) on: connector docs/developer links `io/github/nanomuse/ui/connectors/ConnectorsScreen.kt:351` and `:364`; Markdown links `com/openminis/app/ui/markdown/MarkdownText.kt:544`; `openMediaExternally` no-handler catch `MarkdownText.kt:742`.
- Image Save silently does nothing if bitmap loading returns null: `com/openminis/app/ui/components/FullscreenImageViewer.kt:319`, `ImageGalleryViewer.kt:310`.
- Scheduled-task editor Delete deletes immediately with no confirmation dialog (the list screen does confirm): `com/openminis/app/ui/scheduled/ScheduledTaskEditScreen.kt:607`.
- Scheduled model picker: if `providerRepository == null` (safe-mode), tapping the model row sets a flag but no picker renders — silent no-op in that mode only: `ScheduledTaskEditScreen.kt:631`.
- Risk card "remember with lock": if the device reports no secure lock at tap time, the handler confirms without a credential prompt (the pill is hidden when there is no lock, so this is a narrow race): `io/github/nanomuse/ui/guard/RiskApprovalCard.kt:251`.
- `safeNavigate` silently drops a navigation call when the lifecycle is not RESUMED (rapid-tap guard by design): `com/openminis/app/ui/navigation/SafeNavigate.kt`.
- Session-list New-chat FAB long-press opens the group menu only when groups exist; with no groups it is inert but shows no affordance promising otherwise: `SessionListScreen.kt:1564`.
- Markdown images have no tap-to-zoom affordance (display only), unlike the dedicated image viewers. Not a dead button — there is no button — recorded as an observation.

## Full control table

### Feed — `io/github/nanomuse/ui/feed/FeedTab.kt`

| # | Screen | Control (Arabic label) | Handler file:line | Class | Evidence | Unit-testable |
|---|---|---|---|---|---|---|
| 1 | FeedTab / PostInfoSheet | حذف المنشور (حذف) | feed/FeedTab.kt:172 | WORKS | `FeedStore.delete(post)` removes the post from the feed store, then closes the sheet | Yes |
| 2 | FeedTab / PostCard | إعجاب (قلب) | feed/FeedTab.kt:272 | WORKS | `FeedStore.setLiked(post, !liked)` via `onLike`; heart state flips visibly | Yes |
| 3 | FeedTab / PostCard | ناقش | feed/FeedTab.kt:281 | WORKS | `onDiscuss(post)` → `NanoMuseHome.discussPost` creates a session (`GoalSessions.create`), opens it, and sends the post as a prompt (`HeadlessChatRunner.prompt`) | Partial |
| 4 | FeedTab / PostCard | معلومات المنشور (ⓘ) | feed/FeedTab.kt:289 | WORKS | Sets `infoPost = post`, opening the post-info bottom sheet | Partial |
| 5 | FeedTab / IntroCard | تعديل | feed/FeedTab.kt:342 | WORKS | `onEdit` sets `editPrefs = true`, opening the feed settings sheet | Partial |
| 6 | FeedTab / IntroCard | تمام / فهمت | feed/FeedTab.kt:352 | WORKS | `FeedFlow.acknowledgeIntro` writes the intro-acknowledged preference; card disappears | Yes |
| 7 | FeedTab / EmptyState | اكتبها دلوقتي | feed/FeedTab.kt:385 | WORKS | `FeedFlow.generateNow` → `ensureRoutine` → `ScheduledAgentRunner.run(waitForCompletion=true)`; spinner shows while generating (silent no-model edge noted in caveats) | Partial |
| 8 | FeedTab / SettingsSheet | حقل تفضيلات الخلاصة (نص حر) | feed/FeedTab.kt:442 | WORKS | `OutlinedTextField` edits local preferences text, persisted on Save | Partial |
| 9 | FeedTab / SettingsSheet | وقت الروتين (نص قابل للضغط) | feed/FeedTab.kt:467 | WORKS | `onEditRoutine(task.id)` → `NanoMuseHome` navigates to `Routes.scheduledTaskEdit(taskId)` (disabled when no routine exists) | Partial |
| 10 | FeedTab / SettingsSheet | تفعيل الروتين (مفتاح) | feed/FeedTab.kt:470 | WORKS | `FeedFlow.setEnabled` → `ScheduledTaskManager.setEnabled`; routine schedule toggles | Yes |
| 11 | FeedTab / SettingsSheet | اكتبها دلوقتي (صف) | feed/FeedTab.kt:476 | WORKS | `FeedFlow.generateNow(context)` then dismisses the sheet; generation runs through the scheduled runner | Partial |
| 12 | FeedTab / SettingsSheet | حفظ | feed/FeedTab.kt:491 | WORKS | `FeedStore.savePreferences(text)` + `FeedFlow.acknowledgeIntro` + dismiss | Yes |
| 13 | FeedTab / PostInfoSheet | إغلاق الورقة (سحب/خارج/رجوع) | feed/FeedTab.kt:160 | WORKS | `onDismissRequest = { infoPost = null }` closes the info sheet | Partial |
| 14 | FeedTab / SettingsSheet | إغلاق الورقة (سحب/خارج/رجوع) | feed/FeedTab.kt:436 | WORKS | `onDismissRequest = onDismiss` → `FeedUi.settingsOpen.value = false; editPrefs = false` | Partial |

### Goals — `io/github/nanomuse/ui/goals/GoalsTab.kt`

| # | Screen | Control (Arabic label) | Handler file:line | Class | Evidence | Unit-testable |
|---|---|---|---|---|---|---|
| 15 | GoalsTab | + (قسم المتابعة) | goals/GoalsTab.kt:150 | WORKS | `listState.animateScrollToItem(createIndex)` scrolls to the create-goal categories | Partial |
| 16 | GoalsTab | + (قسم الروتينات) | goals/GoalsTab.kt:184 | WORKS | `onEditRoutine(null)` → navigates to `Routes.scheduledTaskEdit(null)` (new routine editor) | Partial |
| 17 | GoalsTab | كل المهام المتكررة | goals/GoalsTab.kt:186 | WORKS | `onAllRoutines` → `Routes.SCHEDULED_TASKS` list screen | Partial |
| 18 | GoalsTab / GoalRow | صف الهدف (ضغط) | goals/GoalsTab.kt:346 | ⚠ DEAD | `goal.sessionId?.let(onOpenSession)` — with no session the tap is silently swallowed; row still shows ripple | Partial |
| 19 | GoalsTab / GoalRow | صف الهدف (ضغط مطوّل) | goals/GoalsTab.kt:345 | WORKS | Long-press sets `menu = true`, opening the goal context menu | Partial |
| 20 | GoalsTab / GoalRow | إتمام الهدف (علامة صح) | goals/GoalsTab.kt:354 | WORKS | `GoalFlow.markDone(context, goal, !done)` disables the backing task, upserts the goal, and can trigger the star prompt | Yes |
| 21 | GoalsTab / GoalRow | ⋮ قائمة الهدف | goals/GoalsTab.kt:395 | WORKS | Opens the goal `DropdownMenu` | Partial |
| 22 | GoalsTab / GoalRow menu | افتح المحادثة | goals/GoalsTab.kt:400 | WORKS | `onOpenSession(goal.sessionId)` opens the goal's chat session | Partial |
| 23 | GoalsTab / GoalRow menu | افحص دلوقتي | goals/GoalsTab.kt:403 | WORKS | `GoalFlow.checkNow` → `ScheduledAgentRunner.run` executes a check run now | Partial |
| 24 | GoalsTab / GoalRow menu | إيقاف مؤقت / استئناف | goals/GoalsTab.kt:409 | WORKS | `GoalFlow.setPaused(context, goal, goal.status != PAUSED)` toggles pause state | Yes |
| 25 | GoalsTab / GoalRow menu | حذف | goals/GoalsTab.kt:414 | WORKS | Sets `confirmDelete = true`, opening the delete confirmation dialog | Partial |
| 26 | GoalsTab / DeleteGoalDialog | حذف (تأكيد) | goals/GoalsTab.kt:425 | WORKS | `GoalFlow.delete(context, goal)` deletes the goal and its backing task | Yes |
| 27 | GoalsTab / DeleteGoalDialog | إلغاء | goals/GoalsTab.kt:429 | WORKS | Closes the dialog without deleting | Partial |
| 28 | GoalsTab / DeleteGoalDialog | إغلاق (خارج/رجوع) | goals/GoalsTab.kt:421 | WORKS | `onDismissRequest = { confirmDelete = false }` | Partial |
| 29 | GoalsTab / GoalRow menu | إغلاق القائمة (خارج) | goals/GoalsTab.kt:398 | WORKS | `onDismissRequest = { menu = false }` | Partial |
| 30 | GoalsTab / RoutineRow | صف الروتين (ضغط) | goals/GoalsTab.kt:451 | WORKS | `onEdit` → `Routes.scheduledTaskEdit(task.id)` | Partial |
| 31 | GoalsTab / RoutineRow | صف الروتين (ضغط مطوّل) | goals/GoalsTab.kt:451 | WORKS | Long-press opens the routine context menu | Partial |
| 32 | GoalsTab / RoutineRow | تفعيل الروتين (مفتاح) | goals/GoalsTab.kt:479 | WORKS | `ScheduledTaskManager.setEnabled(task.id, it)` toggles the schedule | Yes |
| 33 | GoalsTab / RoutineRow | ⋮ قائمة الروتين | goals/GoalsTab.kt:485 | WORKS | Opens the routine `DropdownMenu` | Partial |
| 34 | GoalsTab / RoutineRow menu | تعديل | goals/GoalsTab.kt:489 | WORKS | `onEdit()` → scheduled-task editor for this routine | Partial |
| 35 | GoalsTab / RoutineRow menu | شغّل دلوقتي | goals/GoalsTab.kt:490 | WORKS | `ScheduledAgentRunner.run(waitForCompletion=false)` starts a run immediately | Partial |
| 36 | GoalsTab / RoutineRow menu | مرات التشغيل | goals/GoalsTab.kt:494 | WORKS | `onRuns()` → `Routes.scheduledTaskRuns(task.id)` | Partial |
| 37 | GoalsTab / RoutineRow menu | افتح المحادثة | goals/GoalsTab.kt:496 | WORKS | `onOpenSession(sid)` opens the last run's session | Partial |
| 38 | GoalsTab / RoutineRow menu | حذف | goals/GoalsTab.kt:500 | WORKS | Opens the routine delete confirmation dialog | Partial |
| 39 | GoalsTab / DeleteRoutineDialog | حذف (تأكيد) | goals/GoalsTab.kt:510 | WORKS | `ScheduledTaskManager(context).delete(task.id)` | Yes |
| 40 | GoalsTab / DeleteRoutineDialog | إلغاء | goals/GoalsTab.kt:514 | WORKS | Closes the dialog without deleting | Partial |
| 41 | GoalsTab / DeleteRoutineDialog | إغلاق (خارج/رجوع) | goals/GoalsTab.kt:507 | WORKS | `onDismissRequest = { confirmDelete = false }` | Partial |
| 42 | GoalsTab / RoutineRow menu | إغلاق القائمة (خارج) | goals/GoalsTab.kt:488 | WORKS | `onDismissRequest = { menu = false }` | Partial |
| 43 | GoalsTab / CategoryRow | صف فئة هدف (ضغط) | goals/GoalsTab.kt:536 | WORKS | `onClick` sets `sheetCategory = category`, opening the start-goal sheet | Partial |
| 44 | GoalsTab / CategoryRow | + بدء هدف | goals/GoalsTab.kt:549 | WORKS | Same handler as the row — opens the start-goal sheet for the category | Partial |
| 45 | GoalsTab / StartGoalSheet | ابدأ | goals/GoalsTab.kt:275 | WORKS | `onStartGoal(category)` → `GoalFlow.startCreation` + `sendToMainChat` → `vm.sendMessage` starts the goal conversation | Partial |
| 46 | GoalsTab / StartGoalSheet | إغلاق الورقة (سحب/خارج/رجوع) | goals/GoalsTab.kt:242 | WORKS | `onDismissRequest = { sheetCategory = null }` | Partial |
| 47 | GoalsTab / StarNudge host | بطاقة التقييم (مضيف) | goals/GoalsTab.kt (StarPrompt host wiring) | WORKS | Host wires the star-nudge card's completion callback to the goals flow; card internals live outside this audit area | Partial |

### Ideas — `io/github/nanomuse/ui/ideas/IdeasTab.kt`

| # | Screen | Control (Arabic label) | Handler file:line | Class | Evidence | Unit-testable |
|---|---|---|---|---|---|---|
| 48 | IdeasTab / IdeaRow | صف فكرة (ضغط) | ideas/IdeasTab.kt:190 | WORKS | `onClick` sets `selected = idea`, opening the idea sheet | Partial |
| 49 | IdeasTab / IdeaSheet | الإجراء الرئيسي (ابدأ/أنشئ/أرسل حسب النوع) | ideas/IdeasTab.kt:153 | WORKS | Dispatches by kind: CHAT→`onSendToChat(prompt)` (`vm.sendMessage`), ROUTINE→`onCreateRoutine` (`ScheduledTaskManager.create` + toast + editor), GOAL→`onStartGoal(category, prompt)` | Partial |
| 50 | IdeasTab / IdeaSheet | إرسال للمحادثة (زر ثانوي) | ideas/IdeasTab.kt:172 | WORKS | `onSendToChat(idea.prompt)` sends the idea prompt into the main chat (shown for non-CHAT kinds) | Partial |
| 51 | IdeasTab / IdeaSheet | إغلاق الورقة (سحب/خارج/رجوع) | ideas/IdeasTab.kt (sheet onDismissRequest) | WORKS | Clears `selected`, closing the sheet | Partial |

### Connectors — `io/github/nanomuse/ui/connectors/ConnectorsScreen.kt`

| # | Screen | Control (Arabic label) | Handler file:line | Class | Evidence | Unit-testable |
|---|---|---|---|---|---|---|
| 52 | ConnectorsScreen | رجوع | connectors/ConnectorsScreen.kt:118 | WORKS | `onBack` pops to the previous destination | Partial |
| 53 | ConnectorsScreen | صف المتصلين (N متصل) | connectors/ConnectorsScreen.kt:136 | WORKS | `onOpenMcp` → `Routes.MCP` (registered) | Partial |
| 54 | ConnectorsScreen / ConnectorRow | صف موصّل (ضغط) | connectors/ConnectorsScreen.kt:242 | WORKS | Opens `ConnectorSheet` for that connector | Partial |
| 55 | ConnectorsScreen | صف خدمة خارجية (ضغط) | connectors/ConnectorsScreen.kt:178 | WORKS | Clickable only when a connector exists; opens its sheet (rows without a connector are plain text, no affordance) | Partial |
| 56 | ConnectorsScreen | خوادمك الخاصة | connectors/ConnectorsScreen.kt:208 | WORKS | `onOpenMcp` → `Routes.MCP` | Partial |
| 57 | ConnectorsScreen / ConnectorSheet | التوثيق (رابط) | connectors/ConnectorsScreen.kt:351 | WORKS | `startActivity(ACTION_VIEW, docs)` opens the docs URL in the browser (silent if no browser — caveat) | No |
| 58 | ConnectorsScreen / ConnectorSheet | المطوّر (رابط) | connectors/ConnectorsScreen.kt:364 | WORKS | `startActivity(ACTION_VIEW, dev)` opens the developer URL | No |
| 59 | ConnectorsScreen / ConnectorSheet | نسخ عنوان إعادة التوجيه | connectors/ConnectorsScreen.kt:375 | WORKS | Copies the redirect URI to the clipboard | No |
| 60 | ConnectorsScreen / ConnectorSheet | حقل Client ID | connectors/ConnectorsScreen.kt (sheet text field) | WORKS | Edits the OAuth client id used by `Connectors.connect` (`NeedsClient` branch) | Partial |
| 61 | ConnectorsScreen / ConnectorSheet | حقل Client Secret | connectors/ConnectorsScreen.kt (sheet text field) | WORKS | Edits the OAuth client secret used by the connect flow | Partial |
| 62 | ConnectorsScreen / ConnectorSheet | إظهار/إخفاء السر (عين) | connectors/ConnectorsScreen.kt:404 | WORKS | `SecretEye` toggles `showSecrets`, switching the secret field's visual transformation | Partial |
| 63 | ConnectorsScreen / ConnectorSheet | حقل مفتاح API | connectors/ConnectorsScreen.kt (sheet text field) | WORKS | Edits the API key consumed by the `Key`/`withKey` connect branch | Partial |
| 64 | ConnectorsScreen / ConnectorSheet | إظهار/إخفاء المفتاح (عين) | connectors/ConnectorsScreen.kt:419 | WORKS | `SecretEye` toggles key visibility | Partial |
| 65 | ConnectorsScreen / ConnectorSheet | ربط / تسجيل الدخول | connectors/ConnectorsScreen.kt:451 | WORKS | `Connectors.connect` (`Connectors.kt:64`): None→adds MCP entry; Key→`withKey` writes header/query + `repo.add`; OAuth/Auto→`McpAuthDiscovery.probe` then `MCPOAuthController.authorize` (browser PKCE) → `materialize` writes the Bearer header. Real OAuth/API flow | Partial |
| 66 | ConnectorsScreen / ConnectorSheet | إدارة | connectors/ConnectorsScreen.kt:438 | WORKS | `onOpenMcp` → `Routes.MCP` to manage the connected server | Partial |
| 67 | ConnectorsScreen / ConnectorSheet | قطع الاتصال | connectors/ConnectorsScreen.kt:443 | WORKS | `Connectors.disconnect` (`Connectors.kt:80`) → `repo.delete` + `MCPOAuthStore.purge` | Yes |
| 68 | ConnectorsScreen / ConnectorSheet | إغلاق الورقة (سحب/خارج/رجوع) | connectors/ConnectorsScreen.kt (sheet onDismissRequest) | WORKS | `onDismiss` closes the sheet (cancelled OAuth outcome also lands here with no state change, as expected) | Partial |

### Guard — `io/github/nanomuse/ui/guard/`

| # | Screen | Control (Arabic label) | Handler file:line | Class | Evidence | Unit-testable |
|---|---|---|---|---|---|---|
| 69 | RiskApprovalCard | اسمح مرة واحدة | guard/RiskApprovalCard.kt:186 | WORKS | `RiskGate.decide(request.id, ALLOW_ONCE)` (`RiskGate.kt:131`) resolves the pending gate request | Yes |
| 70 | RiskApprovalCard | اسمح لهذه الجلسة | guard/RiskApprovalCard.kt:193 | WORKS | `RiskGate.decide(..., ALLOW_SESSION)` grants for the session | Yes |
| 71 | RiskApprovalCard | اسمح دائمًا / اسمح للمهمة | guard/RiskApprovalCard.kt:231 | WORKS | `RiskGate.decide(..., ALLOW_ALWAYS)` persists the grant and shows a toast | Yes |
| 72 | RiskApprovalCard | تذكّر مع قفل الجهاز | guard/RiskApprovalCard.kt:251 | WORKS | Launches `DeviceCredential.confirm`/keyguard; only on OK calls `onConfirmed` → decide (no-lock race noted in caveats) | No |
| 73 | RiskApprovalCard | ارفض | guard/RiskApprovalCard.kt:235 | WORKS | `RiskGate.decide(..., DENY)` blocks the action | Yes |
| 74 | RiskApprovalCard / Preview | اعرض الكل / اعرض أقل | guard/RiskApprovalCard.kt:335 | WORKS | Toggles `previewExpanded`; `PreviewLines` recomputes visible lines (pure logic, unit-testable) | Yes |
| 75 | RiskApprovalCard / ElsewhereBanner | شريط "في محادثة تانية" (ضغط) | guard/RiskApprovalCard.kt:370 | WORKS | `onOpenSession(request.sessionId)` jumps to the session that raised the request | Partial |
| 76 | RiskApprovalCard / ElsewhereBanner | عرض | guard/RiskApprovalCard.kt:383 | WORKS | Same `onOpenSession(request.sessionId)` navigation | Partial |
| 77 | RiskApprovalCard / RiskScrim | حاجب اللمس خلف البطاقة | guard/RiskApprovalCard.kt:102 | WORKS | `clickable(enabled=false){}` intentionally blocks touches to the app behind the approval card | Partial |
| 78 | AppAccessGate | فتح القفل | guard/AppAccessGate.kt:91 | WORKS | `rememberAccessAuthenticator` → on success `AppAccess.authenticated` unlocks the app | No |
| 79 | AppAccessGate | زر الرجوع (نظام) | guard/AppAccessGate.kt:84 | WORKS | `BackHandler { moveTaskToBack(true) }` sends the app to background instead of bypassing the gate | No |
| 80 | AppAccessSettings | فتح إعدادات قفل التطبيق | guard/AppAccessGate.kt:107 | WORKS | Sets `show = true`, opening the settings dialog | Partial |
| 81 | AppAccessSettings | تفعيل قفل التطبيق (مربع اختيار) | guard/AppAccessGate.kt:112 | WORKS | Edits local `enabled` state applied on OK | Yes |
| 82 | AppAccessSettings | مهلة القفل (أزرار اختيار) | guard/AppAccessGate.kt:116 | WORKS | Radio site sets local `timeout` seconds applied on OK | Yes |
| 83 | AppAccessSettings | موافق | guard/AppAccessGate.kt:126 | WORKS | Authenticates, then `AppAccess.configure(enabled, timeout)` persists the setting | No |
| 84 | AppAccessSettings | إلغاء | guard/AppAccessGate.kt:130 | WORKS | Closes the dialog without saving | Partial |
| 85 | AppAccessSettings | إغلاق الحوار (خارج/رجوع) | guard/AppAccessGate.kt (dialog onDismissRequest) | WORKS | Closes the dialog without saving | Partial |
| 86 | SessionAccessGate | فتح قفل المحادثة | guard/SessionAccessGate.kt:47 | WORKS | Authenticates, then `SessionAccess.authenticate(sessionId, …)` unlocks the session | No |
| 87 | SessionAccessGate / MenuItem | حماية/إلغاء حماية المحادثة | guard/SessionAccessGate.kt:62 | WORKS | Authenticates, then `protectPersisted`/`unprotect` toggles session protection | No |
| 88 | SessionAccessSettings | فتح إعدادات قفل المحادثة | guard/SessionAccessGate.kt:96 | WORKS | Sets `show = true`, opening the settings dialog | Partial |
| 89 | SessionAccessSettings | مهلة القفل (أزرار اختيار) | guard/SessionAccessGate.kt:100 | WORKS | Radio site sets local `seconds` applied on OK | Yes |
| 90 | SessionAccessSettings | موافق | guard/SessionAccessGate.kt:109 | WORKS | Authenticates, then `configureTimeout` persists the session-lock timeout | No |
| 91 | SessionAccessSettings | إلغاء | guard/SessionAccessGate.kt:113 | WORKS | Closes the dialog without saving | Partial |
| 92 | SessionAccessSettings | إغلاق الحوار (خارج/رجوع) | guard/SessionAccessGate.kt (dialog onDismissRequest) | WORKS | Closes the dialog without saving | Partial |
| 93 | GrantsSection | صف تصريح (ضغط) | guard/GrantsSection.kt:74 | WORKS | Sets `revoking = g`, opening the revoke confirmation (empty-state row at `:49` has no click handler and no chevron — display only, not a control) | Partial |
| 94 | GrantsSection / RevokeDialog | إلغاء التصريح (تأكيد) | guard/GrantsSection.kt:89 | WORKS | `Grants.revoke(g.key)` removes the stored grant | Yes |
| 95 | GrantsSection / RevokeDialog | إلغاء | guard/GrantsSection.kt:91 | WORKS | Closes the dialog without revoking | Partial |
| 96 | GrantsSection / RevokeDialog | إغلاق الحوار (خارج/رجوع) | guard/GrantsSection.kt (dialog onDismissRequest) | WORKS | Closes the dialog without revoking | Partial |
| 97 | BackupResumeActions | استئناف النسخ الاحتياطي | guard/BackupResumeActions.kt:31 | WORKS | Delegates to caller `onResume`, which resumes the interrupted backup export | Partial |
| 98 | BackupResumeActions | تجاهل | guard/BackupResumeActions.kt:32 | WORKS | Opens the discard confirmation dialog | Partial |
| 99 | BackupResumeActions / DiscardDialog | تجاهل (تأكيد) | guard/BackupResumeActions.kt:38 | WORKS | `BackupExporter.discardInterrupted`; failure sets a visible `failed` state | Partial |
| 100 | BackupResumeActions / DiscardDialog | إلغاء | guard/BackupResumeActions.kt:46 | WORKS | Closes the dialog, keeping the interrupted backup | Partial |
| 101 | BackupResumeActions / DiscardDialog | إغلاق الحوار (خارج/رجوع) | guard/BackupResumeActions.kt (dialog onDismissRequest) | WORKS | Closes the dialog, keeping the interrupted backup | Partial |

`PreviewLines.kt` contains no interactive controls (pure string logic; covered by row 74).

### Avatar — `io/github/nanomuse/ui/avatar/`

| # | Screen | Control (Arabic label) | Handler file:line | Class | Evidence | Unit-testable |
|---|---|---|---|---|---|---|
| 102 | AgentAvatar | الصورة الرمزية (ضغط) | avatar/AgentAvatar.kt:210 | WORKS | `clickable` is attached only when `onClick != null`; callers pass profile navigation. `LoopingClip` has no tap control | Partial |
| 103 | AvatarStudioScreen | رجوع | avatar/AvatarStudioScreen.kt (MuseTopBar onBack) | WORKS | `onBack` pops to the previous destination | Partial |
| 104 | AvatarStudioScreen | ⋮ قائمة الاستوديو | avatar/AvatarStudioScreen.kt:186 | WORKS | `Surface(onClick = { menu = true })` opens the overflow menu | Partial |
| 105 | AvatarStudioScreen / menu | الروح (Soul) | avatar/AvatarStudioScreen.kt:192 | WORKS | `onOpenSoul()` → `Routes.SOUL` (registered) | Partial |
| 106 | AvatarStudioScreen / menu | نموذج الصور | avatar/AvatarStudioScreen.kt:193 | WORKS | `onOpenMediaModels()` wired in AppNavigation to `ROUTE_MEDIA_MODELS` (the `{}` default in the signature is overridden at the call site) | Partial |
| 107 | AvatarStudioScreen / menu | مقطعك الخاص | avatar/AvatarStudioScreen.kt:194 | WORKS | `clipChooser.choose()` launches the system video picker (`PickVisualMedia`) | No |
| 108 | AvatarStudioScreen / menu | المقطع الافتراضي | avatar/AvatarStudioScreen.kt:198 | WORKS | `OwnClip.clear()` removes the custom clip, restoring the default | Yes |
| 109 | AvatarStudioScreen / menu | تصدير | avatar/AvatarStudioScreen.kt:205 | WORKS | `exportToGallery()` → `AvatarExport.export` writes to the gallery and toasts the result | No |
| 110 | AvatarStudioScreen / menu | إعادة توليد الحالات | avatar/AvatarStudioScreen.kt:211 | WORKS | `priced(FaceCost.poses()) { AvatarStudio.generateMoods(force = true) }` — cost dialog first, then regeneration | Partial |
| 111 | AvatarStudioScreen / menu | إعادة تعيين | avatar/AvatarStudioScreen.kt:217 | WORKS | `AvatarStudio.reset(context)` clears the avatar state | Yes |
| 112 | AvatarStudioScreen / menu | إغلاق القائمة (خارج) | avatar/AvatarStudioScreen.kt (menu onDismissRequest) | WORKS | Closes the overflow menu | Partial |
| 113 | AvatarStudioScreen | إعادة المحاولة (الحالات) | avatar/AvatarStudioScreen.kt:271 | WORKS | `AvatarStudio.generateMoods(context)` retries mood generation | Partial |
| 114 | AvatarStudioScreen | بلاطة وصف جاهز (موقع ×N) | avatar/AvatarStudioScreen.kt:309 | WORKS | Sets `description` + `style` from the preset | Yes |
| 115 | AvatarStudioScreen | حقل وصف الصورة الرمزية | avatar/AvatarStudioScreen.kt (description OutlinedTextField) | WORKS | Edits the generation prompt text | Partial |
| 116 | AvatarStudioScreen | رقائق الأسلوب (موقع ×N) | avatar/AvatarStudioScreen.kt:347 | WORKS | Sets `style = s` for the next generation | Yes |
| 117 | AvatarStudioScreen | توليد | avatar/AvatarStudioScreen.kt:358 | WORKS | `priced(FaceCost.candidates()) { AvatarStudio.generateCandidates }` → `ImageGen.generate/edit` (OkHttp to the configured provider/relay image endpoint); missing provider surfaces a visible error | Partial |
| 118 | AvatarStudioScreen | تغيير النموذج (صف) | avatar/AvatarStudioScreen.kt:379 | WORKS | `onOpenMediaModels()` → `ROUTE_MEDIA_MODELS` | Partial |
| 119 | AvatarStudioScreen / CandidateTile | بلاطة مرشّح جاهز/فاشل (موقع ×N) | avatar/AvatarStudioScreen.kt:413 | WORKS | Ready → `AvatarStudio.select`; Failed → `retrySlot` (`AvatarStudio.kt:189`) regenerates that slot | Partial |
| 120 | AvatarStudioScreen / CandidateTile | بلاطة مرشّح قيد التحميل/فارغة | avatar/AvatarStudioScreen.kt:413 | ⚠ DEAD | `selectable` tile whose when-branch is `else -> {}` for Loading/Empty — tappable semantics, no effect, no feedback | Partial |
| 121 | AvatarStudioScreen | استخدم هذه | avatar/AvatarStudioScreen.kt:430 | WORKS | `AvatarStudio.adopt` (`AvatarStudio.kt:240`) → `AvatarStore.adopt` + mood generation | Partial |
| 122 | AvatarStudioScreen / OwnClip | اختيار/استبدال مقطع | avatar/AvatarStudioScreen.kt:467 | WORKS | `clipChooser.choose()` → system picker → `OwnClip.import` → preview sheet | No |
| 123 | AvatarStudioScreen / OwnClip | الافتراضي | avatar/AvatarStudioScreen.kt:481 | WORKS | `OwnClip.clear()` removes the custom clip | Yes |
| 124 | AvatarStudioScreen / OwnClip | اختيار لكل حالة (موقع ×N) | avatar/AvatarStudioScreen.kt:502 | WORKS | `clipChooser.choose(state)` picks a clip for that mood state | No |
| 125 | AvatarStudioScreen / OwnClip | إزالة لكل حالة (موقع ×N) | avatar/AvatarStudioScreen.kt:506 | WORKS | `OwnClip.clear(state)` clears that state's clip | Yes |
| 126 | AvatarChatCards / OptionsCard | بلاطة خيار جاهز (موقع ×N) | avatar/AvatarChatCards.kt:190 | WORKS | `clickable(onClick)` → `onPick(i)` delegates to the avatar flow which adopts/regenerates | Partial |
| 127 | AvatarChatCards / OptionsCard | بلاطة خيار فاشل (إعادة) | avatar/AvatarChatCards.kt:189 | WORKS | `clickable(onRetry)` → `retrySlot` (note: in the persisted FenceCard variant tiles are `enabled=false` with `{}` handlers — read-only history card, no live tap target) | Partial |
| 128 | AvatarChatCards / OptionsCard | مرة تانية | avatar/AvatarChatCards.kt:105 | WORKS | `onAgain` regenerates candidates (disabled while loading with none ready) | Partial |
| 129 | AvatarChatCards / OptionsCard | خليها | avatar/AvatarChatCards.kt:111 | WORKS | `onDismiss` keeps the current avatar and closes the card | Partial |
| 130 | AvatarChatCards / ShareCard | مشاركة | avatar/AvatarChatCards.kt:278 | WORKS | Sets `sheet = true`, opening `AvatarShareSheet` | Partial |
| 131 | AvatarChatCards / ShareCard | بعدين | avatar/AvatarChatCards.kt:285 | WORKS | `onDismiss` defers sharing | Partial |
| 132 | AvatarChatCards / ConfirmCard | يلا / كمّل | avatar/AvatarChatCards.kt:312 | WORKS | `onConfirm` proceeds with the priced action | Partial |
| 133 | AvatarChatCards / ConfirmCard | مش دلوقتي | avatar/AvatarChatCards.kt:322 | WORKS | `onDismiss` cancels the priced action | Partial |
| 134 | AvatarShareSheet | بطاقة مشاركة (موقع ×N) | avatar/AvatarShareSheet.kt:123 | WORKS | `selectable` sets `selected = i` (palette choice) | Yes |
| 135 | AvatarShareSheet | مشاركة | avatar/AvatarShareSheet.kt:138 | WORKS | `AvatarShare.share` renders the card and opens the system share sheet | No |
| 136 | AvatarShareSheet | إغلاق الورقة (سحب/خارج/رجوع) | avatar/AvatarShareSheet.kt (sheet onDismissRequest) | WORKS | Closes the share sheet | Partial |
| 137 | FaceCostDialog | كمّل (تأكيد التكلفة) | avatar/FaceCostDialog.kt:60 | WORKS | `onConfirm` runs the priced action; disabled until `FaceCost.estimate` loads, so no blind spend | Partial |
| 138 | FaceCostDialog | مش دلوقتي | avatar/FaceCostDialog.kt:67 | WORKS | `onDismiss` cancels without spending | Partial |
| 139 | FaceCostDialog | إغلاق الحوار (خارج/رجوع) | avatar/FaceCostDialog.kt (dialog onDismissRequest) | WORKS | Cancels without spending | Partial |
| 140 | OwnClipChooser / PreviewSheet | استخدام المقطع | avatar/OwnClipChooser.kt:162 | WORKS | `OwnClip.adopt` applies the imported clip | Yes |
| 141 | OwnClipChooser / PreviewSheet | إلغاء | avatar/OwnClipChooser.kt:180 | WORKS | `cancel` → `OwnClip.discard` drops the import | Yes |
| 142 | OwnClipChooser / PreviewSheet | إغلاق الورقة (سحب/خارج/رجوع) | avatar/OwnClipChooser.kt (sheet onDismissRequest) | WORKS | Same discard path as Cancel | Partial |
| 143 | OwnClipChooser / RefusalDialog | موافق | avatar/OwnClipChooser.kt:200 | WORKS | `message = null` dismisses the refusal explanation | Partial |
| 144 | OwnClipChooser / RefusalDialog | إغلاق الحوار (خارج/رجوع) | avatar/OwnClipChooser.kt (dialog onDismissRequest) | WORKS | Dismisses the refusal dialog | Partial |
| 145 | OwnClipChooser / BusyDialog | حوار تقدّم غير قابل للإغلاق | avatar/OwnClipChooser.kt:114 | WORKS | `onDismissRequest = {}` intentionally blocks dismissal while importing (progress UI, not a dead button) | Partial |

`AvatarSize.kt` contains no interactive control (enum + preference save/observe; its setting UI lives outside this area).

### Net — `io/github/nanomuse/ui/net/NetworkScreen.kt`

| # | Screen | Control (Arabic label) | Handler file:line | Class | Evidence | Unit-testable |
|---|---|---|---|---|---|---|
| 146 | NetworkScreen | رجوع | net/NetworkScreen.kt:112 | WORKS | `onBack` pops to the previous destination | Partial |
| 147 | NetworkScreen | تفعيل البروكسي (صف) | net/NetworkScreen.kt:131 | WORKS | Row tap → `persist(cfg.copy(enabled = !cfg.enabled))` → `OwnProviderProxy.save` | Yes |
| 148 | NetworkScreen | تفعيل البروكسي (مفتاح) | net/NetworkScreen.kt:132 | WORKS | Switch → `persist(cfg.copy(enabled = it))` → `OwnProviderProxy.save` | Yes |
| 149 | NetworkScreen | حقل المضيف | net/NetworkScreen.kt (host field) | WORKS | Every change persists via `OwnProviderProxy.save` | Yes |
| 150 | NetworkScreen | حقل المنفذ | net/NetworkScreen.kt (port field) | WORKS | Digits-only filter, persists on change | Yes |
| 151 | NetworkScreen | حقل اسم المستخدم | net/NetworkScreen.kt (user field) | WORKS | Persists on change | Yes |
| 152 | NetworkScreen | حقل كلمة المرور | net/NetworkScreen.kt (password field) | WORKS | Persists on change (masked input) | Yes |
| 153 | NetworkScreen | اختبار الاتصال | net/NetworkScreen.kt:184 | WORKS | `test()` validates host/port (visible error text), else `OwnProviderProxy.probe` against a test URL and shows ok/fail text | No |

### Scheduled — `com/openminis/app/ui/scheduled/`

| # | Screen | Control (Arabic label) | Handler file:line | Class | Evidence | Unit-testable |
|---|---|---|---|---|---|---|
| 154 | ScheduledTasksScreen | رجوع | scheduled/ScheduledTasksScreen.kt:97 | WORKS | `onBack` pops to the previous destination | Partial |
| 155 | ScheduledTasksScreen | + مهمة جديدة (زر عائم) | scheduled/ScheduledTasksScreen.kt:107 | WORKS | `onEditTask(null)` → `Routes.scheduledTaskEdit(null)` | Partial |
| 156 | ScheduledTasksScreen / TaskRow | صف مهمة (ضغط) | scheduled/ScheduledTasksScreen.kt:125 | WORKS | `onEditTask(task.id)` opens the editor | Partial |
| 157 | ScheduledTasksScreen / TaskRow | صف مهمة (ضغط مطوّل) | scheduled/ScheduledTasksScreen.kt:200 | WORKS | Long-press opens the row `MinisMenu` | Partial |
| 158 | ScheduledTasksScreen / TaskRow | تفعيل المهمة (مفتاح) | scheduled/ScheduledTasksScreen.kt:245 | WORKS | `SettingsSwitch` → `vm.setEnabled` → `ScheduledTaskManager.setEnabled` | Yes |
| 159 | ScheduledTasksScreen / TaskRow menu | تعديل | scheduled/ScheduledTasksScreen.kt:257 | WORKS | `onEdit()` → editor for this task | Partial |
| 160 | ScheduledTasksScreen / TaskRow menu | مرات التشغيل | scheduled/ScheduledTasksScreen.kt:262 | WORKS | `onViewRuns()` → `Routes.scheduledTaskRuns(task.id)` | Partial |
| 161 | ScheduledTasksScreen / TaskRow menu | حذف | scheduled/ScheduledTasksScreen.kt:274 | WORKS | Sets `pendingDelete`, opening the confirmation dialog | Partial |
| 162 | ScheduledTasksScreen / TaskRow menu | إغلاق القائمة (خارج) | scheduled/ScheduledTasksScreen.kt (menu onDismissRequest) | WORKS | Closes the row menu | Partial |
| 163 | ScheduledTasksScreen / DeleteDialog | حذف (تأكيد) | scheduled/ScheduledTasksScreen.kt:142 | WORKS | `vm.delete(task)` removes the scheduled task | Yes |
| 164 | ScheduledTasksScreen / DeleteDialog | إلغاء | scheduled/ScheduledTasksScreen.kt:150 | WORKS | Clears `pendingDelete` without deleting | Partial |
| 165 | ScheduledTasksScreen / DeleteDialog | إغلاق الحوار (خارج/رجوع) | scheduled/ScheduledTasksScreen.kt (dialog onDismissRequest) | WORKS | Clears `pendingDelete` without deleting | Partial |
| 166 | ScheduledTaskEditScreen | رجوع | scheduled/ScheduledTaskEditScreen.kt:220 | WORKS | `onBack` pops without saving | Partial |
| 167 | ScheduledTaskEditScreen | حقل اسم المهمة | scheduled/ScheduledTaskEditScreen.kt:398 | WORKS | Edits the task label state saved on Save | Partial |
| 168 | ScheduledTaskEditScreen | الهدف: جديد/متابعة/إعادة (مقسّم) | scheduled/ScheduledTaskEditScreen.kt:419 | WORKS | `onTargetKindChange(kind)` switches NEW/FOLLOW_UP/RERUN and resets dependent session/message state | Yes |
| 169 | ScheduledTaskEditScreen | اختيار المحادثة (صف) | scheduled/ScheduledTaskEditScreen.kt:429 | WORKS | Opens `SessionPickerDialog` | Partial |
| 170 | ScheduledTaskEditScreen | اختيار الرسالة (صف) | scheduled/ScheduledTaskEditScreen.kt:439 | WORKS | Opens `MessagePickerDialog` (only enabled once a session is chosen) | Partial |
| 171 | ScheduledTaskEditScreen | إدخال الوقت الأساسي | scheduled/ScheduledTaskEditScreen.kt:448 | WORKS | `TimeInput` edits the first scheduled time | Partial |
| 172 | ScheduledTaskEditScreen | صف وقت إضافي (ضغط، موقع ×N) | scheduled/ScheduledTaskEditScreen.kt:464 | WORKS | Opens `TimeOfDayDialog` for that time index | Partial |
| 173 | ScheduledTaskEditScreen | ✕ حذف وقت إضافي (موقع ×N) | scheduled/ScheduledTaskEditScreen.kt:467 | WORKS | Removes that time from the schedule | Yes |
| 174 | ScheduledTaskEditScreen | ضيف وقت تاني | scheduled/ScheduledTaskEditScreen.kt:478 | WORKS | Opens `TimeOfDayDialog` with index −1 (append mode) | Partial |
| 175 | ScheduledTaskEditScreen | التكرار: مرة/يومي/أيام عمل/مخصص (مقسّم) | scheduled/ScheduledTaskEditScreen.kt:509 | WORKS | `onRepeatModeChange(mode)` switches repeat mode | Yes |
| 176 | ScheduledTaskEditScreen | أيام الأسبوع المخصصة (رقائق ×7) | scheduled/ScheduledTaskEditScreen.kt:529 | WORKS | `FilterChip` site toggles the day in `customDays` | Yes |
| 177 | ScheduledTaskEditScreen | تاريخ البدء (صف) | scheduled/ScheduledTaskEditScreen.kt:553 | WORKS | Opens `DateDialog` for the start date | Partial |
| 178 | ScheduledTaskEditScreen | ✕ مسح تاريخ البدء | scheduled/ScheduledTaskEditScreen.kt:752 | WORKS | `PickerRow` clear `IconButton` → `onClear` nulls the start date | Yes |
| 179 | ScheduledTaskEditScreen | تاريخ الانتهاء (صف) | scheduled/ScheduledTaskEditScreen.kt:562 | WORKS | Opens `DateDialog` for the end date | Partial |
| 180 | ScheduledTaskEditScreen | ✕ مسح تاريخ الانتهاء | scheduled/ScheduledTaskEditScreen.kt:752 | WORKS | Clear button nulls the end date | Yes |
| 181 | ScheduledTaskEditScreen | حقل نص المهمة (Prompt) | scheduled/ScheduledTaskEditScreen.kt:571 | WORKS | Edits the prompt state saved on Save | Partial |
| 182 | ScheduledTaskEditScreen | اختيار النموذج (صف) | scheduled/ScheduledTaskEditScreen.kt:591 | WORKS | Opens `ModelPickerSheet` (safe-mode null-repository edge noted in caveats) | Partial |
| 183 | ScheduledTaskEditScreen | ✕ مسح النموذج | scheduled/ScheduledTaskEditScreen.kt:752 | WORKS | Clear button nulls the model binding | Yes |
| 184 | ScheduledTaskEditScreen | شغّل دلوقتي | scheduled/ScheduledTaskEditScreen.kt:597 | WORKS | `vm.runNow(currentTask())` → `ScheduledAgentRunner.run(waitForCompletion=false)`; RUNNING/STARTED/FAILED states shown in dialogs | Partial |
| 185 | ScheduledTaskEditScreen | حفظ | scheduled/ScheduledTaskEditScreen.kt:602 | WORKS | `vm.upsert(task)` + `onBack` persists and leaves | Yes |
| 186 | ScheduledTaskEditScreen | حذف المهمة | scheduled/ScheduledTaskEditScreen.kt:607 | WORKS | `vm.delete` + `onBack` (existing tasks only; no confirmation — caveat) | Yes |
| 187 | ScheduledTaskEditScreen / SessionPicker | صف محادثة (موقع ×N) | scheduled/ScheduledTaskEditScreen.kt:788 | WORKS | `onPick(s.id, s.title)` binds the target session | Partial |
| 188 | ScheduledTaskEditScreen / SessionPicker | إلغاء | scheduled/ScheduledTaskEditScreen.kt:798 | WORKS | `onDismiss` closes without picking (`confirmButton = {}` by design — selection is the action) | Partial |
| 189 | ScheduledTaskEditScreen / SessionPicker | إغلاق الحوار (خارج/رجوع) | scheduled/ScheduledTaskEditScreen.kt:774 | WORKS | `onDismissRequest = onDismiss` | Partial |
| 190 | ScheduledTaskEditScreen / MessagePicker | صف رسالة (موقع ×N) | scheduled/ScheduledTaskEditScreen.kt:827 | WORKS | `onPick(m.id, m.preview)` binds the target message | Partial |
| 191 | ScheduledTaskEditScreen / MessagePicker | إلغاء | scheduled/ScheduledTaskEditScreen.kt:837 | WORKS | Closes without picking | Partial |
| 192 | ScheduledTaskEditScreen / MessagePicker | إغلاق الحوار (خارج/رجوع) | scheduled/ScheduledTaskEditScreen.kt:813 | WORKS | `onDismissRequest = onDismiss` | Partial |
| 193 | ScheduledTaskEditScreen / ModelPicker | اختيار مجموعة/نموذج (ردود النداء) | scheduled/ScheduledTaskEditScreen.kt:679 | WORKS | `onPickModel(json, name)` builds the model-binding JSON and closes the sheet (sheet internals live outside this area) | Yes |
| 194 | ScheduledTaskEditScreen / ModelPicker | إغلاق الورقة | scheduled/ScheduledTaskEditScreen.kt:696 | WORKS | `onDismiss = { showModelPicker = false }` | Partial |
| 195 | ScheduledTaskEditScreen / DateDialog | موافق | scheduled/ScheduledTaskEditScreen.kt:876 | WORKS | Picks `startOfLocalDay(selectedDate)` for start/end | Yes |
| 196 | ScheduledTaskEditScreen / DateDialog | إلغاء | scheduled/ScheduledTaskEditScreen.kt:880 | WORKS | Closes without picking | Partial |
| 197 | ScheduledTaskEditScreen / DateDialog | إغلاق الحوار (خارج/رجوع) | scheduled/ScheduledTaskEditScreen.kt:874 | WORKS | `onDismissRequest = onDismiss` | Partial |
| 198 | ScheduledTaskEditScreen / TimeDialog | موافق | scheduled/ScheduledTaskEditScreen.kt:859 | WORKS | `onPick(state.hour, state.minute)` applies the time | Yes |
| 199 | ScheduledTaskEditScreen / TimeDialog | إلغاء | scheduled/ScheduledTaskEditScreen.kt:864 | WORKS | Closes without applying | Partial |
| 200 | ScheduledTaskEditScreen / TimeDialog | إغلاق الحوار (خارج/رجوع) | scheduled/ScheduledTaskEditScreen.kt:855 | WORKS | `onDismissRequest = onDismiss` | Partial |
| 201 | ScheduledTaskEditScreen / RunNow RUNNING | إغلاق | scheduled/ScheduledTaskEditScreen.kt:296 | WORKS | `vm.clearRunNowState()` dismisses the running dialog | Partial |
| 202 | ScheduledTaskEditScreen / RunNow STARTED | افتح المحادثة | scheduled/ScheduledTaskEditScreen.kt:310 | WORKS | Clears state and `onOpenSession(sid)` opens the run's session | Partial |
| 203 | ScheduledTaskEditScreen / RunNow STARTED | موافق | scheduled/ScheduledTaskEditScreen.kt:314 | WORKS | `vm.clearRunNowState()` | Partial |
| 204 | ScheduledTaskEditScreen / RunNow FAILED | موافق | scheduled/ScheduledTaskEditScreen.kt:332 | WORKS | `vm.clearRunNowState()`; the failure itself is user-visible (ViewModel catches the runner exception into a FAILED state) | Partial |
| 205 | ScheduledTaskEditScreen / RunNow dialogs | إغلاق الحوار (خارج/رجوع) | scheduled/ScheduledTaskEditScreen.kt:286 | WORKS | `onDismissRequest = { vm.clearRunNowState() }` (same pattern at `:304`, `:328`) | Partial |
| 206 | ScheduledTaskRunsScreen | رجوع | scheduled/ScheduledTaskRunsScreen.kt:91 | WORKS | `onBack` pops to the previous destination | Partial |
| 207 | ScheduledTaskRunsScreen / RunRow | صف تشغيل (ضغط) | scheduled/ScheduledTaskRunsScreen.kt:145 | WORKS | Clickable only when `sessionId != null` → `onOpenSession(run.sessionId)`; rows without a session show no tap affordance | Partial |

### Sessions — `com/openminis/app/ui/sessions/`

| # | Screen | Control (Arabic label) | Handler file:line | Class | Evidence | Unit-testable |
|---|---|---|---|---|---|---|
| 208 | SessionListScreen | إلغاء الاختيار | sessions/SessionListScreen.kt:791 | WORKS | `viewModel.clearSelection()` exits selection mode | Yes |
| 209 | SessionListScreen | الإعدادات | sessions/SessionListScreen.kt:795 | WORKS | `onSettingsClick` → `Routes.SETTINGS` | Partial |
| 210 | SessionListScreen | اختيار الكل / إلغاء اختيار الكل | sessions/SessionListScreen.kt:802 | ⚠ DEAD | Handler always calls `viewModel.selectAll()`; when all are selected the label promises deselect but the tap re-selects everything — no visible effect | Yes |
| 211 | SessionListScreen | المهام المجدولة (شارة عدد) | sessions/SessionListScreen.kt:816 | WORKS | `onScheduledTasksClick` → `Routes.SCHEDULED_TASKS` | Partial |
| 212 | SessionListScreen | قائمة الصدفة (⋯) | sessions/SessionListScreen.kt:833 | WORKS | `showOverflowMenu = true` opens the shell menu | Partial |
| 213 | SessionListScreen / ShellMenu | اختيار | sessions/SessionListScreen.kt:844 | WORKS | Enters selection mode (`isSelecting = true`) | Partial |
| 214 | SessionListScreen / ShellMenu | الطرفية (Terminal) | sessions/SessionListScreen.kt:856 | ⚠ SANDBOX-DEFERRED | `onTerminalClick` → `Routes.terminal()` → on-phone PRoot shell screen; needs the proot sandbox, off the critical path | No |
| 215 | SessionListScreen / ShellMenu | نظام الجذر (Rootfs) | sessions/SessionListScreen.kt:866 | ⚠ SANDBOX-DEFERRED | `onRootfsClick` → `Routes.ROOTFS_MANAGEMENT`; on-phone rootfs management | No |
| 216 | SessionListScreen / ShellMenu | افتح المتصفح | sessions/SessionListScreen.kt:877 | WORKS | `browserTabPool.ensureTabForUI()` + `showBrowserSheet = true` opens the phone WebView browser sheet (real browser UI; not proot) | No |
| 217 | SessionListScreen / ShellMenu | إعدادات المتصفح | sessions/SessionListScreen.kt:888 | WORKS | Opens the browser-settings sheet | Partial |
| 218 | SessionListScreen / ShellMenu | إغلاق القائمة (خارج) | sessions/SessionListScreen.kt:838 | WORKS | `onDismissRequest = { showOverflowMenu = false }` | Partial |
| 219 | SessionListScreen / Onboarding | خطوة ١: أضف مزوّد | sessions/SessionListScreen.kt:3080 | WORKS | `onAddProvider()` → `Routes.ADD_PROVIDER`; card is disabled (`clickable(enabled=isEnabled)`) once providers exist — honest lock, not a dead tap | Partial |
| 220 | SessionListScreen / Onboarding | خطوة ٢: اختر النماذج | sessions/SessionListScreen.kt:3093 | WORKS | `onSelectModels()` → `Routes.ONBOARDING_MODELS`; enabled only with providers and no groups | Partial |
| 221 | SessionListScreen / Onboarding | خطوة ٣: ابدأ محادثة | sessions/SessionListScreen.kt:3106 | WORKS | `onStartConversation()` creates/opens a chat; enabled only once groups exist | Partial |
| 222 | SessionListScreen / SessionRow | صف محادثة (ضغط) | sessions/SessionListScreen.kt:1917 | WORKS | `onSessionClickGuarded` collapses a blank search, then `onSessionClick(id)` opens the chat (`Routes.chat` / pane detail) | Partial |
| 223 | SessionListScreen / SessionRow | صف محادثة (ضغط مطوّل) | sessions/SessionListScreen.kt:2727 | WORKS | `detectTapGestures` long-press opens the context menu anchored at the press offset | Partial |
| 224 | SessionListScreen / SessionRow | صف محادثة في وضع الاختيار (ضغط) | sessions/SessionListScreen.kt:1879 | WORKS | `onToggleSelect(session.id)` toggles the selection set | Yes |
| 225 | SessionListScreen / ContextMenu | تثبيت / إلغاء التثبيت | sessions/SessionListScreen.kt:1969 | WORKS | `togglePin` persists the pin state and re-sorts the list | Yes |
| 226 | SessionListScreen / ContextMenu | تصدير (فتح فرعي) | sessions/SessionListScreen.kt:1989 | WORKS | Toggles `showExportSub`, expanding the export formats | Partial |
| 227 | SessionListScreen / ContextMenu | تصدير JSON | sessions/SessionListScreen.kt:1997 | WORKS | `protectedSessionAction { exportSession }` → `ChatExporter.exportToZip` + share chooser; failure shows a toast | Partial |
| 228 | SessionListScreen / ContextMenu | تصدير نص عادي | sessions/SessionListScreen.kt:2004 | WORKS | Same export path with the text format | Partial |
| 229 | SessionListScreen / ContextMenu | تعديل العنوان/الفئة | sessions/SessionListScreen.kt:2013 | WORKS | Opens `SessionEditSheet` for the session | Partial |
| 230 | SessionListScreen / ContextMenu | إعادة توليد العنوان | sessions/SessionListScreen.kt:2024 | WORKS | `protectedSessionAction { regenerateTitle }` runs the LLM title chain in the ViewModel with a fallback title | Partial |
| 231 | SessionListScreen / ContextMenu | نسخ المحادثة | sessions/SessionListScreen.kt:2035 | WORKS | `protectedSessionAction { duplicateSession }` duplicates the session in the ViewModel | Yes |
| 232 | SessionListScreen / ContextMenu | نقل لمجموعة / تغيير المجموعة | sessions/SessionListScreen.kt:2061 | WORKS | `requestGroupPicker` opens `GroupPickerSheet` | Partial |
| 233 | SessionListScreen / ContextMenu | اختيار | sessions/SessionListScreen.kt:2080 | WORKS | `enterSelection` starts selection mode with this session selected | Yes |
| 234 | SessionListScreen / ContextMenu | حذف | sessions/SessionListScreen.kt:2092 | WORKS | Opens the single-delete confirmation dialog | Partial |
| 235 | SessionListScreen / ContextMenu | إغلاق القائمة (خارج) | sessions/SessionListScreen.kt:1963 | WORKS | `onDismissRequest = { showContextMenu = false }` | Partial |
| 236 | SessionListScreen / FolderCard | بطاقة مجموعة (ضغط) | sessions/SessionListScreen.kt:2345 | WORKS | Tap → `toggleFolderCollapsed` accordion expand/collapse (accessibility `onClick` at `:2372` mirrors it) | Partial |
| 237 | SessionListScreen / FolderCard | بطاقة مجموعة (ضغط مطوّل) | sessions/SessionListScreen.kt:2345 | WORKS | Long-press opens the folder menu | Partial |
| 238 | SessionListScreen / FolderMenu | تثبيت / إلغاء التثبيت | sessions/SessionListScreen.kt:2514 | WORKS | `onTogglePin()` persists folder pin state | Yes |
| 239 | SessionListScreen / FolderMenu | إعادة تسمية | sessions/SessionListScreen.kt:2519 | WORKS | Opens the rename dialog | Partial |
| 240 | SessionListScreen / FolderMenu | محادثة جديدة في المجموعة | sessions/SessionListScreen.kt:2526 | WORKS | `createNewSession(groupId = folder.id)` + navigation to the new chat | Partial |
| 241 | SessionListScreen / FolderMenu | حلّ المجموعة | sessions/SessionListScreen.kt:2536 | WORKS | Opens the dissolve confirmation | Partial |
| 242 | SessionListScreen / FolderMenu | حذف المجموعة بمحادثاتها | sessions/SessionListScreen.kt:2552 | WORKS | Opens the delete-with-sessions confirmation | Partial |
| 243 | SessionListScreen / FolderMenu | إغلاق القائمة (خارج) | sessions/SessionListScreen.kt:2489 | WORKS | `onDismissRequest = { menuOpen = false }` | Partial |
| 244 | SessionListScreen / MiniBar | الانتقال لقسم المجموعة | sessions/SessionListScreen.kt:1199 | WORKS | Scrolls the list to the folder header (`headerIdx`) | Partial |
| 245 | SessionListScreen / MiniBar | طيّ الشريط (سهم) | sessions/SessionListScreen.kt:1227 | WORKS | Collapses the mini bar | Partial |
| 246 | SessionListScreen / DualFabRow | محادثة جديدة (زر عائم) | sessions/SessionListScreen.kt:1565 | WORKS | `createNewSession` + `onNewChatGuarded` opens a fresh chat | Partial |
| 247 | SessionListScreen / DualFabRow | محادثة جديدة (ضغط مطوّل) | sessions/SessionListScreen.kt:1564 | WORKS | Opens the new-chat-in-group menu (only when groups exist — caveat) | Partial |
| 248 | SessionListScreen / DualFabRow | سحب زر المحادثة أفقيًا | sessions/SessionListScreen.kt:1536 | WORKS | `detectHorizontalDragGestures` swaps FAB order and persists `fab_swapped` in `ui_prefs` | Partial |
| 249 | SessionListScreen / GroupMenu | مجموعة (موقع ×N) | sessions/SessionListScreen.kt:1583 | WORKS | `createNewSession(groupId = …)` + navigation | Partial |
| 250 | SessionListScreen / GroupMenu | إغلاق القائمة (خارج) | sessions/SessionListScreen.kt:1577 | WORKS | `onDismissRequest = { showGroupMenu = false }` | Partial |
| 251 | SessionListScreen / DualFabRow | بحث (زر عائم) | sessions/SessionListScreen.kt:1601 | WORKS | `onSearchToggle` shows/hides the search field | Partial |
| 252 | SessionListScreen / DualFabRow | سحب زر البحث أفقيًا | sessions/SessionListScreen.kt:1610 | WORKS | Drag swaps FAB order, persisted like row 248 | Partial |
| 253 | SessionListScreen / Search | حقل البحث | sessions/SessionListScreen.kt:1651 | WORKS | `onValueChange` updates the ViewModel query; debounced search filters sessions with snippet highlighting | Yes |
| 254 | SessionListScreen / Search | ✕ إغلاق البحث | sessions/SessionListScreen.kt:1673 | WORKS | `onSearchDismiss` clears the query and closes search (spinner shows while searching) | Partial |
| 255 | SessionListScreen / SelectionToolbar | تصدير | sessions/SessionListScreen.kt:1740 | ⚠ SERVER-WIREABLE | `onExport = { /* TODO: export */ }` at `SessionListScreen.kt:1248` — tapping does nothing. `ChatExporter` already exports single sessions (row 227), so only the bulk wiring is missing | Yes |
| 256 | SessionListScreen / SelectionToolbar | نقل | sessions/SessionListScreen.kt:1756 | WORKS | `requestGroupPickerForSelection` opens the group picker for all selected sessions | Partial |
| 257 | SessionListScreen / SelectionToolbar | حذف | sessions/SessionListScreen.kt:1772 | WORKS | Opens the bulk-delete confirmation | Partial |
| 258 | SessionListScreen / DeleteOneDialog | حذف (تأكيد) | sessions/SessionListScreen.kt:1308 | WORKS | `onConfirm` → `deleteSession` removes the session | Yes |
| 259 | SessionListScreen / DeleteOneDialog | إلغاء/إغلاق | sessions/SessionListScreen.kt:1300 | WORKS | `onDismissRequest` closes without deleting | Partial |
| 260 | SessionListScreen / BulkDeleteDialog | حذف (تأكيد) | sessions/SessionListScreen.kt:1323 | WORKS | `onConfirm` → `deleteSelected` removes all selected sessions | Yes |
| 261 | SessionListScreen / BulkDeleteDialog | إلغاء/إغلاق | sessions/SessionListScreen.kt:1319 | WORKS | Closes without deleting | Partial |
| 262 | SessionListScreen / RenameFolderDialog | حقل اسم المجموعة | sessions/SessionListScreen.kt:1378 | WORKS | Edits the folder name state | Partial |
| 263 | SessionListScreen / RenameFolderDialog | حقل وصف المجموعة | sessions/SessionListScreen.kt:1386 | WORKS | Edits the folder description state | Partial |
| 264 | SessionListScreen / RenameFolderDialog | حفظ | sessions/SessionListScreen.kt:1395 | WORKS | `renameFolder` persists name + description | Yes |
| 265 | SessionListScreen / RenameFolderDialog | إلغاء | sessions/SessionListScreen.kt:1401 | WORKS | Closes without saving | Partial |
| 266 | SessionListScreen / RenameFolderDialog | إغلاق الحوار (خارج/رجوع) | sessions/SessionListScreen.kt:1365 | WORKS | `onDismissRequest = { folderToRename = null }` | Partial |
| 267 | SessionListScreen / DissolveDialog | حلّ (تأكيد) | sessions/SessionListScreen.kt:1417 | WORKS | `dissolveFolder` removes the group, keeping its sessions ungrouped | Yes |
| 268 | SessionListScreen / DissolveDialog | إلغاء/إغلاق | sessions/SessionListScreen.kt:1411 | WORKS | Closes without dissolving | Partial |
| 269 | SessionListScreen / DeleteGroupDialog | حذف (تأكيد) | sessions/SessionListScreen.kt:1433 | WORKS | `deleteFolderWithSessions` deletes the group and its sessions | Yes |
| 270 | SessionListScreen / DeleteGroupDialog | إلغاء/إغلاق | sessions/SessionListScreen.kt:1428 | WORKS | Closes without deleting | Partial |
| 271 | GroupPickerSheet | حقل اسم مجموعة جديدة | sessions/GroupPickerSheet.kt (name field) | WORKS | Edits the new-group name; duplicate detection reacts live | Yes |
| 272 | GroupPickerSheet | حقل وصف المجموعة | sessions/GroupPickerSheet.kt (description field) | WORKS | Edits the new-group description | Partial |
| 273 | GroupPickerSheet | صف "موجودة أصلًا" (مكررة) | sessions/GroupPickerSheet.kt:158 | WORKS | `onChoose(Existing(duplicate.id))` picks the existing group instead | Yes |
| 274 | GroupPickerSheet | صف اقتراح الدمج (ذكاء) | sessions/GroupPickerSheet.kt:191 | WORKS | `onChoose(Existing(merge.folderId))` accepts the merge suggestion | Yes |
| 275 | GroupPickerSheet | اقترح بالذكاء | sessions/GroupPickerSheet.kt:220 | WORKS | `viewModel.suggestGroup()` runs a real LLM call; `parseGroupSuggestion` fills the fields, failure sets a visible retry label | Partial |
| 276 | GroupPickerSheet | إنشاء | sessions/GroupPickerSheet.kt:253 | WORKS | `GroupChoice.Create` creates the group and applies it (disabled on blank/duplicate name) | Yes |
| 277 | GroupPickerSheet | بدون مجموعة | sessions/GroupPickerSheet.kt:287 | WORKS | `RemoveFromGroup` ungroups the session(s) | Yes |
| 278 | GroupPickerSheet | صف مجموعة (موقع ×N) | sessions/GroupPickerSheet.kt:328 | WORKS | `onChoose(Existing(folder.id))` moves the session(s) into that group | Yes |
| 279 | GroupPickerSheet | إغلاق الورقة (سحب/خارج/رجوع) | sessions/SessionListScreen.kt:1346 | WORKS | `onDismiss = { viewModel.dismissGroupPicker() }` | Partial |
| 280 | SessionEditSheet | إلغاء | sessions/SessionListScreen.kt:3242 | WORKS | `onDismiss` closes without saving | Partial |
| 281 | SessionEditSheet | حفظ | sessions/SessionListScreen.kt:3251 | WORKS | `onSave(title.ifBlank { "New Chat" }, selectedCategory)` → `updateTitleAndCategory` | Yes |
| 282 | SessionEditSheet | حقل العنوان | sessions/SessionListScreen.kt:3258 | WORKS | Edits the title state | Partial |
| 283 | SessionEditSheet | بلاطة فئة (موقع ×N) | sessions/SessionListScreen.kt:3291 | WORKS | Toggles `selectedCategory` | Yes |
| 284 | SessionEditSheet | إعادة توليد العنوان | sessions/SessionListScreen.kt:3324 | WORKS | `onRegenerate` wired by the caller to `regenerateTitle` (the `{}` default is only for unwired previews) | Partial |
| 285 | SessionEditSheet | إغلاق الورقة (سحب/خارج/رجوع) | sessions/SessionListScreen.kt:3227 | WORKS | `onDismissRequest = onDismiss` | Partial |
| 286 | SessionListScreen / BrowserSheet host | إغلاق ورقة المتصفح | sessions/SessionListScreen.kt:1463 | WORKS | `onDismiss = { showBrowserSheet = false }` (sheet internals live outside this area) | Partial |
| 287 | SessionListScreen / BrowserSettings host | إغلاق إعدادات المتصفح | sessions/SessionListScreen.kt:1471 | WORKS | `onDismiss = { showBrowserSettings = false }` | Partial |

Note: the `SessionListScreen` callback defaults (`onAddProviderClick = {}`, etc., `SessionListScreen.kt:466`) are wired at both production call sites (AppNavigation `ALL_CHATS` and `ChatSplitScaffoldRoute`), so they are not dead in the shipped app. `SearchHighlight.kt` has no controls (highlight rendering only).

### Components — `com/openminis/app/ui/components/`

Shared wrappers delegate to caller lambdas; the real effect is classified at each call site in the screen sections above. These rows certify the wrapper itself forwards the tap (no swallowed handler).

| # | Screen | Control (Arabic label) | Handler file:line | Class | Evidence | Unit-testable |
|---|---|---|---|---|---|---|
| 288 | DialogTextField | إدخال نص | components/DialogTextField.kt:64 | WORKS | `BasicTextField` forwards `onValueChange` to the caller | Partial |
| 289 | DialogTextField | إجراء لوحة المفاتيح (إرسال/تم) | components/DialogTextField.kt:48 | WORKS | `keyboardActions` passthrough (default `KeyboardActions.Default` = no submit action unless the caller supplies one) | Partial |
| 290 | FullscreenImageViewer | قرص/سحب (تكبير وتحريك) | components/FullscreenImageViewer.kt:207 | WORKS | `detectTransformGestures` drives zoom/pan state | Partial |
| 291 | FullscreenImageViewer | ضغط مزدوج | components/FullscreenImageViewer.kt:219 | WORKS | Double-tap toggles zoom level | Partial |
| 292 | FullscreenImageViewer | ضغط (إظهار/إخفاء الأدوات) | components/FullscreenImageViewer.kt:219 | WORKS | Single tap toggles the chrome (toolbar) visibility | Partial |
| 293 | FullscreenImageViewer | إغلاق | components/FullscreenImageViewer.kt:240 | WORKS | `onDismiss` closes the viewer | Partial |
| 294 | FullscreenImageViewer | نسخ | components/FullscreenImageViewer.kt:288 | WORKS | `copyBitmapToClipboard` copies the image and toasts | No |
| 295 | FullscreenImageViewer | مشاركة | components/FullscreenImageViewer.kt:301 | WORKS | `shareImage` opens the share sheet (dedup flag prevents double-fire) | No |
| 296 | FullscreenImageViewer | حفظ في المعرض | components/FullscreenImageViewer.kt:319 | WORKS | `loadBitmap` + `saveToGallery` + toast (silent only if bitmap load returns null — caveat) | No |
| 297 | FullscreenImageViewer | إغلاق الحوار (رجوع) | components/FullscreenImageViewer.kt:146 | WORKS | `Dialog(onDismissRequest = onDismiss)` | Partial |
| 298 | ImageGalleryViewer | سحب بين الصور | components/ImageGalleryViewer.kt:195 | WORKS | `HorizontalPager` swipe changes the current image | Partial |
| 299 | ImageGalleryViewer | قرص/سحب (تكبير وتحريك) | components/ImageGalleryViewer.kt:361 | WORKS | Per-page `detectTransformGestures` zoom/pan | Partial |
| 300 | ImageGalleryViewer | ضغط مزدوج | components/ImageGalleryViewer.kt:373 | WORKS | Double-tap toggles zoom on the current page | Partial |
| 301 | ImageGalleryViewer | ضغط (إظهار/إخفاء الأدوات) | components/ImageGalleryViewer.kt:373 | WORKS | Single tap toggles chrome | Partial |
| 302 | ImageGalleryViewer | إغلاق | components/ImageGalleryViewer.kt:216 | WORKS | `onDismiss` closes the gallery (empty item list auto-dismisses) | Partial |
| 303 | ImageGalleryViewer | نسخ | components/ImageGalleryViewer.kt:287 | WORKS | `copyBitmapToClipboard` on the current item | No |
| 304 | ImageGalleryViewer | مشاركة | components/ImageGalleryViewer.kt:293 | WORKS | `shareImage` on the current item (dedup flag) | No |
| 305 | ImageGalleryViewer | حفظ في المعرض | components/ImageGalleryViewer.kt:310 | WORKS | `saveToGallery` on the current item + toast (null-bitmap edge — caveat) | No |
| 306 | ImageGalleryViewer | إغلاق الحوار (رجوع) | components/ImageGalleryViewer.kt:152 | WORKS | `Dialog(onDismissRequest = onDismiss)` | Partial |
| 307 | InAppBrowserLauncher | مشغّل المتصفح الداخلي (ambient) | components/InAppBrowserLauncher.kt:25 | ⚠ DEAD | `LocalInAppBrowserLauncher` default is `{ _ -> }` and `InAppBrowserHost` (`:54`) is never mounted anywhere in the app — the http/https preview branch and scheme routing inside the host are unreachable. `openExternalUrl` (`:36`) itself is real and used directly elsewhere; `AboutScreen.kt:99` documents the historical dead tap this caused | Partial |
| 308 | UrlPreviewSheet | إغلاق معاينة الرابط | components/UrlPreviewSheet.kt:26 | WORKS | `holder.destroy()` + `onDismiss` tears down the preview WebView (sheet is invoked directly by Chat/Terminal screens, outside this area) | No |
| 309 | MinisAlertDialog | زر الإلغاء/الإغلاق | components/MinisAlertDialog.kt:94 | WORKS | `MinisTextButton(onClick = onDismiss)` delegates to the caller (compact + stacked layouts at `:94`/`:111`) | Partial |
| 310 | MinisAlertDialog | زر التأكيد | components/MinisAlertDialog.kt:97 | WORKS | Delegates to caller `onConfirm` (`:97`/`:115`) | Partial |
| 311 | MinisAlertDialog | زر محايد (ثالث) | components/MinisAlertDialog.kt:100 | WORKS | Delegates to caller `onNeutral` when present | Partial |
| 312 | MinisAlertDialog | إغلاق الحوار (خارج/رجوع) | components/MinisAlertDialog.kt:54 | WORKS | `Dialog(onDismissRequest = onDismissRequest)` | Partial |
| 313 | MinisButton | زر رئيسي (غلاف) | components/MinisButton.kt:48 | WORKS | Passes `onClick` straight to Material `Button` | Partial |
| 314 | MinisOutlinedButton | زر محدّد (غلاف) | components/MinisButton.kt:75 | WORKS | Passes `onClick` to `OutlinedButton` | Partial |
| 315 | MinisTextButton | زر نصي (غلاف) | components/MinisButton.kt:102 | WORKS | Passes `onClick` to `TextButton` | Partial |
| 316 | MinisSmallButton | زر رئيسي صغير (غلاف) | components/MinisButton.kt:132 | WORKS | Passes `onClick` to `Button` | Partial |
| 317 | MinisSmallOutlinedButton | زر محدّد صغير (غلاف) | components/MinisButton.kt:160 | WORKS | Passes `onClick` to `OutlinedButton` | Partial |
| 318 | MinisSmallTextButton | زر نصي صغير (غلاف) | components/MinisButton.kt:190 | WORKS | Passes `onClick` to `TextButton` | Partial |
| 319 | MinisMenu | إغلاق القائمة (خارج) | components/MinisMenu.kt:121 | WORKS | Container forwards `onDismissRequest` to `DropdownMenu`; menu items are counted at their call sites | Partial |
| 320 | ModelEntryPicker | حقل بحث النماذج | components/ModelEntryPicker.kt:173 | WORKS | Filters the model list as the user types | Yes |
| 321 | ModelEntryPicker | ✕ مسح البحث | components/ModelEntryPicker.kt:192 | WORKS | `searchQuery.value = ""` restores the full list | Yes |
| 322 | ModelEntryPicker | رأس المزوّد (طيّ/فتح) | components/ModelEntryPicker.kt:237 | WORKS | Clickable header toggles the instance's collapsed state | Partial |
| 323 | ModelEntryPicker | صف نموذج أول (اختيار) | components/ModelEntryPicker.kt:280 | WORKS | `onToggleSelection(firstEntry.id)` toggles selection (single-entry layout branch) | Yes |
| 324 | ModelEntryPicker | صف نموذج (اختيار) | components/ModelEntryPicker.kt:329 | WORKS | `onToggleSelection(entry.id)` toggles selection | Yes |
| 325 | ModelEntryPicker | ⚡ اختبار سريع | components/ModelEntryPicker.kt:379 | WORKS | `onQuickTest(entry)` opens the quick-test sheet (hidden for system entries / when no handler supplied) | Partial |
| 326 | QuickTestSheet | إعادة الاختبار | components/QuickTestSheet.kt:188 | WORKS | `runAll` re-runs real provider test calls per capability kind; results render per row | Partial |
| 327 | QuickTestSheet | تم | components/QuickTestSheet.kt:196 | WORKS | `onDismiss` closes the sheet | Partial |
| 328 | QuickTestSheet | تشغيل/إعادة تشغيل الصوت | components/QuickTestSheet.kt:394 | WORKS | `play()` plays the generated audio via MediaPlayer (guarded so a tap while playing is a no-op; replay works after finish) | No |
| 329 | QuickTestSheet | إغلاق الورقة (سحب/خارج/رجوع) | components/QuickTestSheet.kt:166 | WORKS | `ModalBottomSheet(onDismissRequest = onDismiss)` | Partial |
| 330 | SectionDropdown | حقل القائمة المنسدلة (ضغط) | components/SectionDropdown.kt:77 | WORKS | `ExposedDropdownMenuBox` tap toggles the menu (`onExpandedChange`); inner field is read-only display (`onValueChange = {}` by design) | Partial |
| 331 | SectionDropdown | عنصر قائمة (موقع ×N) | components/SectionDropdown.kt:130 | WORKS | `onSelect(item)` + menu closes | Yes |
| 332 | SectionDropdown | إغلاق القائمة (خارج) | components/SectionDropdown.kt:125 | WORKS | `onDismissRequest = { expanded = false }` | Partial |
| 333 | SectionTextField | إدخال نص | components/SectionTextField.kt:142 | WORKS | `BasicTextField` forwards `onValueChange` to the caller | Partial |
| 334 | SectionTextField | إجراء لوحة المفاتيح (إرسال/تم) | components/SectionTextField.kt:60 | WORKS | `keyboardActions` passthrough (default = no submit action) | Partial |
| 335 | SwipeRowActions | سحب الصف لإظهار الإجراءات | components/SwipeRowActions.kt:179 | WORKS | `anchoredDraggable` horizontal reveal with haptic feedback (empty action list renders plain content) | Partial |
| 336 | SwipeRowActions | زر إجراء مكشوف (موقع ×N) | components/SwipeRowActions.kt:143 | WORKS | Animates back to Resting, then `action.onClick()` (caller effect counted at its call site) | Partial |
| 337 | UnifiedModelPickerSheet | تم | components/UnifiedModelPickerSheet.kt:204 | WORKS | `onDismiss` closes the picker | Partial |
| 338 | UnifiedModelPickerSheet | حقل البحث | components/UnifiedModelPickerSheet.kt:217 | WORKS | Filters groups/models as the user types | Yes |
| 339 | UnifiedModelPickerSheet | ✕ مسح البحث | components/UnifiedModelPickerSheet.kt:247 | WORKS | `searchText = ""` | Yes |
| 340 | UnifiedModelPickerSheet | تعديل المجموعات | components/UnifiedModelPickerSheet.kt:293 | WORKS | `onEditGroups` navigates to group management (hidden when the callback is null) | Partial |
| 341 | UnifiedModelPickerSheet | صف مجموعة (اختيار) | components/UnifiedModelPickerSheet.kt:307 | WORKS | `select(null)` binds the group as the model choice | Yes |
| 342 | UnifiedModelPickerSheet | سهم توسيع المجموعة | components/UnifiedModelPickerSheet.kt:402 | WORKS | Toggles `groupExpanded` | Partial |
| 343 | UnifiedModelPickerSheet | صف عضو مجموعة (موقع ×N) | components/UnifiedModelPickerSheet.kt:455 | WORKS | `select(entry.id)` binds that model entry | Yes |
| 344 | UnifiedModelPickerSheet | تلقائي (النظام) | components/UnifiedModelPickerSheet.kt:547 | WORKS | Clears the system voice and selects Auto | Yes |
| 345 | UnifiedModelPickerSheet | صف صوت نظام (موقع ×N) | components/UnifiedModelPickerSheet.kt:620 | WORKS | `VoiceOutputState.setSystemVoice` + `select` | Yes |
| 346 | UnifiedModelPickerSheet | سهم طيّ المزوّد (موقع ×N) | components/UnifiedModelPickerSheet.kt:695 | WORKS | Toggles the instance's collapsed state | Partial |
| 347 | UnifiedModelPickerSheet | صف نموذج (موقع ×N) | components/UnifiedModelPickerSheet.kt:728 | WORKS | `select(entry.id)` binds the model | Yes |
| 348 | UnifiedModelPickerSheet | ⚡ اختبار سريع | components/UnifiedModelPickerSheet.kt:775 | WORKS | `quickTestEntry = entry` opens `QuickTestSheet` | Partial |
| 349 | UnifiedModelPickerSheet | إغلاق الورقة (سحب/خارج/رجوع) | components/UnifiedModelPickerSheet.kt:157 | WORKS | `ModalBottomSheet(onDismissRequest = onDismiss)` | Partial |

`SettingsSection.kt`, `SectionDesign.kt`, and `IosBounceOverscrollEffect.kt` contain no interactive controls (layout/overscroll only).

### Markdown — `com/openminis/app/ui/markdown/`

| # | Screen | Control (Arabic label) | Handler file:line | Class | Evidence | Unit-testable |
|---|---|---|---|---|---|---|
| 350 | MarkdownText / CodeBlock | نسخ الكود | markdown/MarkdownText.kt:233 | WORKS | `setPrimaryClip` copies the code block to the clipboard (real effect, no toast) | No |
| 351 | MarkdownText | رابط (ضغط) | markdown/MarkdownText.kt:533 | WORKS | `LinkAnnotation.Url` listener → `BrowserExternalSchemeHandler.handle(USER_INITIATED)`, else `ACTION_VIEW` (silent if no handler — caveat) | No |
| 352 | MarkdownText / VideoBlock | بطاقة فيديو (ضغط) | markdown/MarkdownText.kt:807 | ⚠ DEAD | `file?.let { openMediaExternally }` — when the file cannot be resolved (including remote `http(s)` video URLs) the tap does nothing with no feedback; local files open via FileProvider chooser (`openMediaExternally`, `:726`) | Partial |
| 353 | MarkdownText / AudioBlock | بطاقة صوت (تشغيل/إيقاف) | markdown/MarkdownText.kt:908 | WORKS | `clickable(enabled = file != null)` toggles MediaPlayer play/pause, or opens externally when no player; disabled state is honest when there is no file | No |

`KaTeXView.kt`, `MarkdownParser.kt`, and `SyntaxHighlighter.kt` contain no interactive controls (offscreen rendering/parsing only). Markdown images render without any tap affordance (observation, not a dead button). Task-list checkboxes are icons only.

### Navigation — `com/openminis/app/ui/navigation/`

| # | Screen | Control (Arabic label) | Handler file:line | Class | Evidence | Unit-testable |
|---|---|---|---|---|---|---|
| 354 | ChatSplitScaffold | فاصل القائمتين (سحب) | navigation/ChatSplitScaffold.kt:657 | WORKS | `draggable` resizes the list pane; width persists on drag stop | Partial |
| 355 | ChatSplitScaffold / NoConversationSelected | إظهار/إخفاء الشريط الجانبي | navigation/ChatSplitScaffold.kt:724 | WORKS | `onToggleSidebar` collapses/expands the list pane in two-pane mode | Partial |
| 356 | ChatSplitScaffold | Ctrl/⌘+N محادثة جديدة | navigation/ChatSplitScaffold.kt:481 | WORKS | `onPreviewKeyEvent` → `openNewDraft()` opens a fresh draft chat | Partial |
| 357 | ChatSplitScaffold | Ctrl/⌘+F بحث | navigation/ChatSplitScaffold.kt:481 | WORKS | `SessionSearchRequest.focusSearch()` opens and focuses session search | Partial |
| 358 | AppNavigation | معالجات الروابط العميقة (Deep links) | navigation/AppNavigation.kt:276 | WORKS | `LaunchedEffect(initialDeepLink)`: OpenTerminal→`Routes.terminal()`, OpenSession→home shell or `Routes.chat()` (single-top, no duplicate), CreateEnvironmentVariable→pending env var + `Routes.ENV_VARS`, OpenSettingsScreen→parser-resolved registered route, OpenPermissionSettings→`Routes.PERMISSIONS`, OpenHomeTab→home shell tab, NewChat/NewVoiceChat/NewCameraChat→draft session + pending chat action. Exception: `OpenHtmlPreview -> {}` at `:329` is an intentional no-op branch because the start destination already mounts into the right chat (see Routes section) | Partial |

`SafeNavigate.kt` has no controls of its own; its RESUMED-lifecycle guard is noted in the caveats.

## Routes inventory

Registered in `com/openminis/app/ui/navigation/AppNavigation.kt` (route constants at `:88`–`:232`; `NavHost` destinations below). Every navigation target used from the audited directories was cross-checked against this inventory — **no unregistered target was found**.

| Route | Registered as | Destination |
|---|---|---|
| `sessions` | composable | Session list (home shell in compact windows) |
| `chat/{sessionId}` | composable | Chat screen / split scaffold |
| `settings` | composable | Settings |
| `providers` | composable | Provider list |
| `add_provider?preset={preset}` | composable | Add provider (preset-prefilled) |
| `provider/{instanceId}` | composable | Provider detail |
| `voice_service/{instanceId}` | composable | Shadow voice service detail |
| `model_groups` | composable | Model groups |
| `model_group/{groupId}` | composable | Model group detail |
| `add_models_to_group`, `add_models_to_agent_loop`, `add_groups_to_agent_loop` | composable | Model/group pickers |
| `agent_loop_models` | composable | **Deprecated stub**: immediately `safePopBackStack()` (`AppNavigation.kt:1213`) — back-compat only; no audited control navigates here |
| `model_entry/{instanceId}/{entryId}` | composable | Model entry detail (ids URL-encoded) |
| `add_custom_model/{instanceId}` | composable | Add custom model |
| `storage`, `session_storage/{sessionId}` | composable | Storage management / per-session storage |
| `backup`, `backup_destinations`, `backup_history/{id}`, `backup_destination_browse`, `restore_browse`, `restore_servers` | composable | Backup & restore flow |
| `rootfs_management`, `mirror_category/{id}` | composable | Rootfs management (sandbox area) |
| `file_browser`, `chat_files/{sessionId}` | composable | File browsers (sandbox-rooted paths) |
| `file_preview` | **dialog** | File preview; renders nothing when `FilePreviewHolder.currentItem == null` (blank-dialog risk if reached without a holder item) |
| `env_vars` | composable | Environment variables |
| `skills`, `skill/{id}`, `skill_file`, `minis_skills_browser` | composable | Skills browser/detail |
| `terminal?initCommand={initCommand}&sessionId={sessionId}` | composable | Terminal (proot shell — sandbox area) |
| `memory`, `memory_file_edit` | composable | Memory browser/editor |
| `mcp` | composable | MCP server management (connectors' Manage target) |
| `soul` | composable | Soul editor (avatar menu target) |
| `permissions`, `shizuku`, `system_permissions` | composable | Permission management |
| `usage_stats`, `logs`, `log_detail` | composable | Usage & logs |
| `appearance`, `background`, `about` | composable | Appearance / background / about |
| `onboarding_models` | composable | Onboarding model picker |
| `mounted_folders`, `mounted_folder/{id}`, `shared_folders`, `shared_folder/{id}` | composable | Folder mounts |
| `scheduled_tasks` | composable | Scheduled tasks list |
| `scheduled_tasks/edit?taskId={taskId}` | composable | Scheduled task editor |
| `scheduled_tasks/runs/{taskId}` | composable | Scheduled task runs |
| `nanomuse/avatar` | composable | Avatar studio |
| `nanomuse/connectors` | composable | Connectors |
| `nanomuse_network` | composable | Network/proxy settings |
| `nanomuse/models`, `nanomuse/model_pick`, `nanomuse/use_it_for`, `nanomuse/media_models` | composable | nanoMuse model screens (avatar Model target = media models) |
| `nanomuse/cloud_sign_in`, `nanomuse/cloud_account`, `nanomuse/data_controls` | composable | Cloud account screens |
| `nanomuse/hands`, `nanomuse/computers`, `nanomuse/coding`, `nanomuse/agent_profile`, `nanomuse/all_chats` | composable | Hands / computers / coding / profile / all-chats |
| `nanomuse/system_files`, `nanomuse/system_file`, `nanomuse/memory_import` | composable | System files / memory import |

Cross-checks and notes:

- Targets used from audited directories — `scheduled_tasks`, `scheduled_tasks/edit`, `scheduled_tasks/runs`, `chat/{id}`, `settings`, `add_provider`, `onboarding_models`, `terminal`, `rootfs_management`, `mcp`, `soul`, `nanomuse/media_models`, `file_preview` — are all registered.
- Deep-link `OpenSettingsScreen` routes come from `DeepLinkHandler.kt`, which only emits `Routes.*` constants and the nanoMuse route constants above; all are registered. Unknown settings paths fall back to `Routes.SETTINGS`.
- `OpenHtmlPreview` (`AppNavigation.kt:329`) is a no-op branch by design: the start-destination logic mounts the NavHost directly into the target chat, so no navigation call is needed. Classified WORKS (row 358), recorded here so it is not mistaken for a dead branch.
- Several destinations (`memory`, `mcp`, `skills`, `env_vars`, `minis_skills_browser`) render nothing if their repository is null (safe-mode blank-screen risk); in normal operation the repositories are provided. Recorded as a conditional caveat, not a dead button.
- `AGENT_LOOP_MODELS` is a registered stub that pops back immediately; no control in the audited directories navigates to it.

## Files with zero interactive controls (verified, not skipped)

- `io/github/nanomuse/ui/guard/PreviewLines.kt` — pure preview-line logic.
- `io/github/nanomuse/ui/avatar/AvatarSize.kt` — size enum + preference persistence.
- `com/openminis/app/ui/components/SettingsSection.kt`, `SectionDesign.kt`, `IosBounceOverscrollEffect.kt` — layout/overscroll only.
- `com/openminis/app/ui/markdown/KaTeXView.kt`, `MarkdownParser.kt`, `SyntaxHighlighter.kt` — rendering/parsing only.
- `com/openminis/app/ui/sessions/SearchHighlight.kt` — highlight rendering only.
- `com/openminis/app/ui/scheduled/ScheduledTasksViewModel.kt`, `com/openminis/app/ui/sessions/SessionListViewModel.kt` — state/logic only (their effects are cited in the rows above).
- `com/openminis/app/ui/navigation/SafeNavigate.kt` — navigation guard helper.

## Summary

- **358 controls audited: 350 WORKS, 5 DEAD, 1 SERVER-WIREABLE, 2 SANDBOX-DEFERRED.**
- The one user-facing dead button on a primary path is the selection-toolbar **Export** (SERVER-WIREABLE — `ChatExporter` exists; only bulk wiring is missing), plus the **Deselect-all** label/handler mismatch in the same selection mode.
- The remaining DEAD items are conditional edges (session-less goal tap, unresolved Markdown video, loading avatar tiles) and one piece of dead wiring (`InAppBrowserHost` never mounted) that no current screen consumes.
- Terminal and Rootfs entries are honestly SANDBOX-DEFERRED (on-phone proot), consistent with the server-brain architecture; the browser sheet is a real phone WebView and works.
- Connectors start a real OAuth/key/open flow (`Connectors.connect` → discovery probe → browser PKCE → Bearer materialization); no connector row is a placeholder.
- All navigation targets from these directories resolve to registered routes; the only stub destination (`agent_loop_models`) is unreachable from audited controls.

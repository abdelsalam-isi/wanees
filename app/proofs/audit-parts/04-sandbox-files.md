# Button audit 04 — Sandbox, terminal, files, media, preview, library

Scope (audit only, no code edited): `com/openminis/app/ui/sandbox/`, `com/openminis/app/ui/terminal/`
(incl. `canvas/` + `emulator/`), `com/openminis/app/ui/preview/`, `com/openminis/app/ui/media/`,
`io/github/nanomuse/ui/media/`, `io/github/nanomuse/ui/sysfiles/`, `io/github/nanomuse/ui/library/`
under `~/workspace/wanees-app/android/src/android/app/src/main/java/`.

Method: grep for Button/IconButton/TextButton/MinisTextButton/Surface(onClick)/clickable/
combinedClickable/selectable/Switch/Slider/DropdownMenuItem/BackHandler/detectTapGestures/
detectVerticalDragGestures/GestureDetector/setOnTouchListener/ActionMode/text-field onValueChange,
then read every handler and traced it into its ViewModel/manager/holder (FileBrowserViewModel,
RootfsManagementViewModel + RootfsManager, MirrorSpeedTestViewModel, TerminalSession/PRootKernel,
WebViewHolder, MediaPlayer/VideoView, MediaModels/ImageGen/VideoGen/AvatarMotion, SystemFiles/
MemoryImport, LibraryIndex) and into AppNavigation.kt call sites. Arabic labels resolved from
`res/values-ar/strings.xml` + `res/values-ar/nm_strings.xml`; hardcoded literals are quoted as-is.
No `KeyboardActions` (onSend/onDone), Checkbox, RadioButton, or FloatingActionButton exists in the
area. Counting: one row per distinct control/handler site; dynamic list rows are counted once with
multiplicity noted, except controls with distinct labels (sort keys, mirror categories, library
segments, terminal keys) which get one row each. Dialog `onDismissRequest` (outside-tap/back) is
folded into the matching Cancel/Close row where the effect is identical.

Classes: WORKS = handler performs a real action (real navigation, API/hub/device call, or state
change with visible effect). DEAD = empty/no-op/TODO/unreachable handler, or a control that can
never render. SERVER-WIREABLE = the function exists in our stack but this control is not connected
to it. SANDBOX-DEFERRED = needs the on-phone proot sandbox and no server-side equivalent exists.

Server-side equivalents used for SERVER-WIREABLE judgments (verified in repo):
- Hub actions over the relay (`/v1/hub`): `shell`, `files`, `file.get`, `file.put`, `open`, `screen`,
  `notify`, `task`/`stop`/`approve` (phone: `io/github/nanomuse/hub/Hub.kt:32`, `HubActions.kt:66,82-85`;
  runtime: `nanomuse/hub/actions.py:41,102,155,178,196`). A server computer exposes one-shot `shell`
  and `files`/`file.get`/`file.put`; there is no hub `file.delete` and no interactive PTY session API.
- Server kernel/runtime tools: shell + workspace files read/write/append/list/search
  (`nanomuse/tools/shell.py`, `nanomuse/tools/files.py`), memory tools (`nanomuse/tools/memory_tools.py`),
  browser tools (`nanomuse/tools/browser.py`); Wanees kernel tool registry
  (`~/workspace/wanees-backend-kernel/kernel/src/tools.ts`).
- Relay API: models (`GET /v1/models`), profile (`PUT /v1/me/profile`, name/face/connectors only),
  blobs (`PUT/GET /v1/blobs/{sha256}`), conversation sync (`/v1/sync/*`) — `cloud/nanomuse_cloud/api.py`.
- Phone-local equivalents that keep a control WORKS: Android intents (share/print/open/install),
  MediaPlayer/VideoView/WebView, clipboard, SharedPreferences consumed on the phone (avatar/media
  generation calls providers/relay directly from the phone; clips are shared via
  `ProfileSync.shareClip`).

Route check (AppNavigation.kt): every navigation target used below exists — `FILE_BROWSER`,
`FILE_PREVIEW` (dialog), `ROOTFS_MANAGEMENT`, `MIRROR_CATEGORY_DETAIL`, `TERMINAL`, `MEMORY`,
`SCHEDULED_TASKS`, `MODEL_GROUPS`, `PROVIDER_LIST`, `nanomuse/system_files`,
`nanomuse/system_file/{key}`, `nanomuse/memory_import`, `nanomuse/media`. No control navigates to a
missing route. Caveat: `FILE_BROWSER` and `FILE_PREVIEW` render empty if `FilePreviewHolder`
(view model / current item) is null, e.g. after process-death restore (AppNavigation.kt:1331,1409).

Totals: 143 controls — WORKS 113, SERVER-WIREABLE 17, SANDBOX-DEFERRED 7, DEAD 6.

File paths in the Handler column are relative to `app/src/main/java/`. Unit-testable means the
effect can be verified in a JVM unit test without a device/emulator (Yes), with fakes/Robolectric/
intent capture (Partial), or only on a device (No: WebView, MediaPlayer/VideoView, PTY, real network).

## Table

| # | Screen | Control (Arabic label) | Handler file:line | Class | Evidence | Unit-testable |
|---|--------|------------------------|-------------------|-------|----------|---------------|
| 1 | FileBrowserScreen (الملفات) | رجوع — system back gesture | com/openminis/app/ui/sandbox/FileBrowserScreen.kt:99 | WORKS | BackHandler → handleBack: `viewModel.goBack()` pops one dir, else `onBack()` pops the screen (FileBrowserViewModel.goBack clamps at entry dir) | Yes |
| 2 | FileBrowserScreen (الملفات) | رجوع — top-bar back button | com/openminis/app/ui/sandbox/FileBrowserScreen.kt:106 | WORKS | IconButton → same handleBack as #1 | Yes |
| 3 | FileBrowserScreen (الملفات) | Breadcrumb segment (path component text, ×N) | com/openminis/app/ui/sandbox/FileBrowserScreen.kt:265 | WORKS | clickable → `viewModel.navigateToPathComponent(index)` reloads listing at that dir (clamped to entry dir) | Yes |
| 4 | FileBrowserScreen (الملفات) | File/folder row tap (file name, ×N) | com/openminis/app/ui/sandbox/FileBrowserScreen.kt:306 (wired :182) | WORKS | combinedClickable onClick → folder: `viewModel.navigateTo(item)`; file: `onPreviewFile(item)` → FILE_PREVIEW dialog (AppNavigation.kt:1337) | Yes |
| 5 | FileBrowserScreen (الملفات) | File row long-press | com/openminis/app/ui/sandbox/FileBrowserScreen.kt:312 | WORKS | onLongClick sets `menuExpanded=true`, context menu renders | Yes |
| 6 | FileBrowserScreen (الملفات) | حذف — row delete icon (files only) | com/openminis/app/ui/sandbox/FileBrowserScreen.kt:367 | WORKS | onDelete sets `deleteTarget=item`, confirmation dialog shows | Yes |
| 7 | FileBrowserScreen (الملفات) | نسخ المسار الكامل — context menu | com/openminis/app/ui/sandbox/FileBrowserScreen.kt:398 (onClick :403) | SERVER-WIREABLE | Copies the PRoot Linux path (`currentLinuxPath`/name, e.g. /var/minis/…) to ClipboardManager + toast; server equivalent is the server workspace path from hub `files` on the server computer, which this never queries | Partial |
| 8 | FileBrowserScreen (الملفات) | الإضافة إلى الشاشة الرئيسية — context menu (HTML only) | com/openminis/app/ui/sandbox/FileBrowserScreen.kt:423 (onClick :428) | DEAD | Guarded by `if (false && isHtml)` (TODO webapp-hidden), item never renders; AddToHomeSheet host at :224 is unreachable from here | No |
| 9 | FileBrowserScreen (الملفات) | المزيد — ⋯ overflow button | com/openminis/app/ui/sandbox/FileBrowserScreen.kt:467 | WORKS | Sets `expanded=true`, MinisMenu renders | Yes |
| 10 | FileBrowserScreen (الملفات) | الاسم — sort by name | com/openminis/app/ui/sandbox/FileBrowserScreen.kt:474 (onClick :488) | WORKS | `viewModel.setSort(key=NAME)` re-sorts cached listing (applySort) | Yes |
| 11 | FileBrowserScreen (الملفات) | تاريخ التعديل — sort by modified | com/openminis/app/ui/sandbox/FileBrowserScreen.kt:474 (onClick :488) | WORKS | `setSort(key=MODIFIED)` | Yes |
| 12 | FileBrowserScreen (الملفات) | الحجم — sort by size | com/openminis/app/ui/sandbox/FileBrowserScreen.kt:474 (onClick :488) | WORKS | `setSort(key=SIZE)` | Yes |
| 13 | FileBrowserScreen (الملفات) | النوع — sort by kind | com/openminis/app/ui/sandbox/FileBrowserScreen.kt:474 (onClick :488) | WORKS | `setSort(key=KIND)` | Yes |
| 14 | FileBrowserScreen (الملفات) | تصاعدي/تنازلي — sort direction toggle | com/openminis/app/ui/sandbox/FileBrowserScreen.kt:495 (onClick :503) | WORKS | `setSort(ascending=!sortAscending)` reverses comparator | Yes |
| 15 | FileBrowserScreen (الملفات) | المجلدات أولًا — folders-first toggle | com/openminis/app/ui/sandbox/FileBrowserScreen.kt:508 (onClick :517) | WORKS | `setSort(foldersFirst=!foldersFirst)` | Yes |
| 16 | FileBrowserScreen (الملفات) | إظهار/إخفاء الملفات المخفية — hidden toggle | com/openminis/app/ui/sandbox/FileBrowserScreen.kt:522 (onClick :535) | WORKS | `viewModel.setShowHidden(...)` persists to SharedPreferences and reloads listing with dotfile filter | Partial |
| 17 | FileBrowserScreen (الملفات) | حذف — delete confirmation | com/openminis/app/ui/sandbox/FileBrowserScreen.kt:207 | SERVER-WIREABLE | `viewModel.deleteItem(item)` deletes the phone-local sandbox file (`File.delete/deleteRecursively`); the file of record lives server-side — equivalent is hub `shell` rm / hub `task` on the server (no hub file.delete action exists) | Partial |
| 18 | FileBrowserScreen (الملفات) | إلغاء — delete cancel (incl. dialog dismiss :203) | com/openminis/app/ui/sandbox/FileBrowserScreen.kt:215 | WORKS | `deleteTarget=null` dismisses dialog, nothing deleted | Yes |
| 19 | FileBrowserScreen (الملفات) | حسنًا — error dialog OK (incl. dismiss :235) | com/openminis/app/ui/sandbox/FileBrowserScreen.kt:239 | WORKS | `viewModel.dismissError()` clears errorMessage; delete/load failures surface here (deleteItem catch sets errorMessage) | Yes |
| 20 | FilePreviewScreen | File name / full path title tap | com/openminis/app/ui/sandbox/FilePreviewScreen.kt:176 | WORKS | Toggles `showFullPath`, title swaps name ↔ absolute path | Yes |
| 21 | FilePreviewScreen | رجوع — back | com/openminis/app/ui/sandbox/FilePreviewScreen.kt:180 | WORKS | onBack → `safePopBackStack()` (AppNavigation.kt:1410) | Yes |
| 22 | FilePreviewScreen | مشاركة — share | com/openminis/app/ui/sandbox/FilePreviewScreen.kt:187 | WORKS | shareFile(): FileProvider URI + ACTION_SEND chooser; failure shows toast (file_share_failed_toast) | Partial |
| 23 | FilePreviewScreen | طباعة — print (html/md/text/json/csv only) | com/openminis/app/ui/sandbox/FilePreviewScreen.kt:198 | WORKS | printFile(): WebView print adapter → PrintManager.print; failure toast | No |
| 24 | FilePreviewScreen | الحفظ في المعرض — save image to gallery | com/openminis/app/ui/sandbox/FilePreviewScreen.kt:204 | DEAD | Unreachable: image files return early to ImageGalleryViewer (:159-168) before the Scaffold/top bar composes, so `item.isImageFile` branch in actions never renders (saveImageToGallery itself is real but dead code here) | No |
| 25 | FilePreviewScreen | حفظ باسم… — save as (non-image) | com/openminis/app/ui/sandbox/FilePreviewScreen.kt:218 (result :119) | WORKS | SAF CreateDocument launcher; result copies bytes via contentResolver, toast تم الحفظ/فشل الحفظ | Partial |
| 26 | FilePreviewScreen (PdfOpenExternalFallback) | الفتح خارجيًا — open PDF externally | com/openminis/app/ui/sandbox/FilePreviewScreen.kt:625 | WORKS | openExternally(): ACTION_VIEW + FileProvider chooser; no-handler case toasts "No app available…" | Partial |
| 27 | FilePreviewScreen (ApkPreview) | تثبيت — install APK | com/openminis/app/ui/sandbox/FilePreviewScreen.kt:950 | WORKS | openExternally(…, application/vnd.android.package-archive) reaches system installer; offered even when manifest parse fails | Partial |
| 28 | FilePreviewScreen (OfficeOpenExternal) | الفتح خارجيًا — open Office file externally | com/openminis/app/ui/sandbox/FilePreviewScreen.kt:1081 | WORKS | openExternally() with MimeTypeMap MIME → chooser | Partial |
| 29 | RootfsManagementScreen (إدارة Rootfs) | رجوع — back | com/openminis/app/ui/sandbox/RootfsManagementScreen.kt:86 | WORKS | onBack → safePopBackStack | Yes |
| 30 | RootfsManagementScreen (إدارة Rootfs) | تصفح الملفات — browse files row | com/openminis/app/ui/sandbox/RootfsManagementScreen.kt:169 | WORKS | onBrowseFiles builds FileBrowserViewModel(rootfsDir) → FILE_BROWSER (AppNavigation.kt:1300) | Yes |
| 31 | RootfsManagementScreen (إدارة Rootfs) | تثبيت Rootfs — install row (not installed only) | com/openminis/app/ui/sandbox/RootfsManagementScreen.kt:190 (onClick :192) | SANDBOX-DEFERRED | `viewModel.install()` → RootfsManager.installIfNeeded() extracts alpine-minirootfs asset into filesDir/alpine-rootfs; provisioning the on-phone proot rootfs has no user-facing server equivalent (server sandbox is admin-provisioned) | Partial |
| 32 | RootfsManagementScreen (إدارة Rootfs) | إعادة ضبط Rootfs — reset row | com/openminis/app/ui/sandbox/RootfsManagementScreen.kt:205 (onClick :207) | WORKS | Sets `showResetDialog=true`, confirmation dialog renders (disabled while processing via clickableListItem) | Yes |
| 33 | RootfsManagementScreen (إدارة Rootfs) | إعادة الضبط مع نسخ بيانات المستخدم احتياطيًا — reset-with-backup row | com/openminis/app/ui/sandbox/RootfsManagementScreen.kt:220 (onClick :222) | WORKS | Sets `showResetBackupDialog=true`, dialog renders | Yes |
| 34 | RootfsManagementScreen (إدارة Rootfs) | استعادة بيانات المستخدم — restore row | com/openminis/app/ui/sandbox/RootfsManagementScreen.kt:238 (onClick :240) | DEAD | Row gated on `state.hasBackup`, which can never become true: RootfsManager.reset() restores /root then `backupDir.deleteRecursively()` before returning it (RootfsManager.kt:197-207), so ViewModel `hasBackup = backup.exists()` is always false and refresh() never sets it; restoreBackup() is unreachable | Partial |
| 35 | RootfsManagementScreen (إدارة Rootfs) | إعادة تعيين — reset confirmation | com/openminis/app/ui/sandbox/RootfsManagementScreen.kt:319 | SANDBOX-DEFERRED | `viewModel.resetRootfs(keepUserData=false)` deletes alpine-rootfs and reinstalls from asset; phone-sandbox only | Partial |
| 36 | RootfsManagementScreen (إدارة Rootfs) | إلغاء — reset cancel (incl. dismiss :315) | com/openminis/app/ui/sandbox/RootfsManagementScreen.kt:327 | WORKS | `showResetDialog=false` | Yes |
| 37 | RootfsManagementScreen (إدارة Rootfs) | إعادة الضبط مع نسخ احتياطي — reset-with-backup confirmation | com/openminis/app/ui/sandbox/RootfsManagementScreen.kt:342 | SANDBOX-DEFERRED | `resetRootfs(keepUserData=true)` backs up /root to cache, reinstalls rootfs, restores /root immediately (backup then deleted — see #34); phone-sandbox only | Partial |
| 38 | RootfsManagementScreen (إدارة Rootfs) | إلغاء — reset-with-backup cancel (incl. dismiss :336) | com/openminis/app/ui/sandbox/RootfsManagementScreen.kt:350 | WORKS | `showResetBackupDialog=false` | Yes |
| 39 | MirrorsSectionView (in RootfsManagementScreen) | اكتشاف المرايا السريعة — detect fastest mirrors row | com/openminis/app/ui/sandbox/MirrorSettingsScreen.kt:511 | SANDBOX-DEFERRED | `MirrorSpeedTestViewModel.runAllTests()` HEAD-probes 20 mirrors (OkHttp) and auto-selects/persists fastest; the selection only feeds applyMirror() writes into alpine-rootfs configs — no relay/hub mirror API exists server-side | Partial |
| 40 | MirrorsSectionView | "Alpine APK" — category row (hardcoded displayName) | com/openminis/app/ui/sandbox/MirrorSettingsScreen.kt:525 (clickable :565) | WORKS | onNavigate(ALPINE) → MIRROR_CATEGORY_DETAIL (AppNavigation.kt:1311) | Yes |
| 41 | MirrorsSectionView | "Python pip" — category row (hardcoded displayName) | com/openminis/app/ui/sandbox/MirrorSettingsScreen.kt:525 (clickable :565) | WORKS | onNavigate(PIP) → MIRROR_CATEGORY_DETAIL | Yes |
| 42 | MirrorsSectionView | "Node.js npm" — category row (hardcoded displayName) | com/openminis/app/ui/sandbox/MirrorSettingsScreen.kt:525 (clickable :565) | WORKS | onNavigate(NPM) → MIRROR_CATEGORY_DETAIL | Yes |
| 43 | MirrorCategoryDetailScreen | رجوع — back | com/openminis/app/ui/sandbox/MirrorSettingsScreen.kt:629 | WORKS | onBack → safePopBackStack | Yes |
| 44 | MirrorCategoryDetailScreen | استخدام مرآة — use-mirror switch | com/openminis/app/ui/sandbox/MirrorSettingsScreen.kt:655 (onCheckedChange :657) | SANDBOX-DEFERRED | `setUseCustom()` persists and applyMirror()/restoreOfficial() rewrite filesDir/alpine-rootfs/{etc/apk/repositories,etc/pip/pip.conf,root/.npmrc}; disabled until a mirror is selected; sandbox-config only, no server equivalent | Partial |
| 45 | MirrorCategoryDetailScreen | Mirror row select (mirror name, hardcoded English, ×20: 10 Alpine + 6 pip + 4 npm) | com/openminis/app/ui/sandbox/MirrorSettingsScreen.kt:768 (call sites :709, :722) | SANDBOX-DEFERRED | `selectMirror()` persists selection and, when useCustom is on, applyMirror() writes the rootfs config; check icon moves visibly but the effect exists only for the phone sandbox | Partial |
| 46 | MirrorCategoryDetailScreen | اختبار السرعة — test speed row | com/openminis/app/ui/sandbox/MirrorSettingsScreen.kt:739 | SANDBOX-DEFERRED | `runTest(category)` HEAD-probes that category's mirrors, results re-sort with latency badges; purpose is choosing the sandbox package mirror — no server equivalent | Partial |
| 47 | TerminalScreen (طرفية ونيس) | إغلاق — close (X) | com/openminis/app/ui/terminal/TerminalScreen.kt:331 (onClick :335) | WORKS | onClose: `terminalSession.stop()` (SIGTERM PTY child) + onBack() pops screen | Partial |
| 48 | TerminalScreen (طرفية ونيس) | مسح — clear (brush) | com/openminis/app/ui/terminal/TerminalScreen.kt:347 (onClick :351) | SERVER-WIREABLE | Sends Ctrl-U (0x15) to PTY + `clearOutput()` + emulator RIS reset; local visual reset works, but killing the shell line needs the shell — equivalent is a server shell session via hub `shell`/`task` (one-shot hub shell has no persistent line to clear) | Partial |
| 49 | TerminalScreen (طرفية ونيس) | إظهار/إخفاء — keyboard toggle | com/openminis/app/ui/terminal/TerminalScreen.kt:406 (onClick :409) | WORKS | Toggles hidden EditText focus via TerminalInputController.requestFocus/clearFocus (IME show/hide), icon swaps | No |
| 50 | TerminalScreen (طرفية ونيس) | "Esc" (hardcoded) | com/openminis/app/ui/terminal/TerminalScreen.kt:411 | SERVER-WIREABLE | onSendRaw(0x1B) → TerminalSession.sendRawBytes → proot PTY (TerminalSession.kt:33, PtyBridge.forkExec `proot /bin/sh -l -i`); equivalent: server shell via hub `shell`/`task` | Partial |
| 51 | TerminalScreen (طرفية ونيس) | "Tab" (hardcoded) | com/openminis/app/ui/terminal/TerminalScreen.kt:412 | SERVER-WIREABLE | onSendRaw(0x09) → PTY; server shell equivalent as #50 | Partial |
| 52 | TerminalScreen (طرفية ونيس) | "⏎" Enter (hardcoded) | com/openminis/app/ui/terminal/TerminalScreen.kt:418 | SERVER-WIREABLE | onSendRaw(0x0D) → PTY; server shell equivalent as #50 | Partial |
| 53 | TerminalScreen (طرفية ونيس) | "Ctrl" modifier toggle (hardcoded) | com/openminis/app/ui/terminal/TerminalScreen.kt:419 | SERVER-WIREABLE | Toggles `ctrlActive` (highlight visible); only effect is translating the next typed letter to a control byte for the PTY in TerminalInputView onInput (TerminalScreen.kt:228) — part of the shell-input path, server equivalent as #50 | Yes |
| 54 | TerminalScreen (طرفية ونيس) | "↑" Arrow up (hardcoded) | com/openminis/app/ui/terminal/TerminalScreen.kt:420 | SERVER-WIREABLE | onArrow('A') sends CSI/SS3 A to PTY; server shell equivalent as #50 | Partial |
| 55 | TerminalScreen (طرفية ونيس) | "↓" Arrow down (hardcoded) | com/openminis/app/ui/terminal/TerminalScreen.kt:421 | SERVER-WIREABLE | onArrow('B') → PTY | Partial |
| 56 | TerminalScreen (طرفية ونيس) | "←" Arrow left (hardcoded) | com/openminis/app/ui/terminal/TerminalScreen.kt:422 | SERVER-WIREABLE | onArrow('D') → PTY | Partial |
| 57 | TerminalScreen (طرفية ونيس) | "→" Arrow right (hardcoded) | com/openminis/app/ui/terminal/TerminalScreen.kt:423 | SERVER-WIREABLE | onArrow('C') → PTY | Partial |
| 58 | TerminalScreen (طرفية ونيس) | "C-c" (hardcoded) | com/openminis/app/ui/terminal/TerminalScreen.kt:424 | SERVER-WIREABLE | onSendRaw(0x03) → PTY (SIGINT via termios); server equivalent: hub `stop` for tasks / shell interrupt | Partial |
| 59 | TerminalScreen (طرفية ونيس) | "C-d" (hardcoded) | com/openminis/app/ui/terminal/TerminalScreen.kt:425 | SERVER-WIREABLE | onSendRaw(0x04) → PTY | Partial |
| 60 | TerminalScreen (طرفية ونيس) | "C-z" (hardcoded) | com/openminis/app/ui/terminal/TerminalScreen.kt:426 | SERVER-WIREABLE | onSendRaw(0x1A) → PTY | Partial |
| 61 | TerminalScreen (TerminalNativeView) | Canvas tap | com/openminis/app/ui/terminal/canvas/TerminalNativeView.kt:185 (wired TerminalScreen.kt:218) | WORKS | onSingleTapUp: cancels active selection, else onTap → inputController.requestFocus() shows IME | No |
| 62 | TerminalScreen (TerminalNativeView) | Canvas long-press (text selection) | com/openminis/app/ui/terminal/canvas/TerminalNativeView.kt:196 (startSelectionAt :226) | WORKS | Word-expands selection, sets emulator selectionRect, haptic + floating ActionMode | No |
| 63 | TerminalScreen (TerminalNativeView) | Canvas scroll drag (scrollback) | com/openminis/app/ui/terminal/canvas/TerminalNativeView.kt:200 | WORKS | onScroll adjusts emulator.scrollOffset by whole rows | Partial |
| 64 | TerminalScreen (TerminalNativeView ActionMode) | نسخ — Copy (android.R.string.copy, system string) | com/openminis/app/ui/terminal/canvas/TerminalNativeView.kt:276 (MENU_COPY :279) | WORKS | Copies emulator.getSelectedText() to ClipboardManager, finishes ActionMode | Partial |
| 65 | TerminalScreen (TerminalNativeView ActionMode) | تحديد الكل — Select all (android.R.string.selectAll, system string) | com/openminis/app/ui/terminal/canvas/TerminalNativeView.kt:291 | WORKS | Sets selectionRect to full viewport | Partial |
| 66 | TerminalScreen (TerminalInputView) | Keyboard input — hidden EditText (typing, Enter, Backspace, arrows, Tab, Esc, Ctrl/Alt combos) | com/openminis/app/ui/terminal/canvas/TerminalInputView.kt:146 (handleKeyEvent :177) | SERVER-WIREABLE | commitText/setComposingText/handleKeyEvent translate keys to bytes → onInput → PTY sendRawBytes (Ctrl-state applied in TerminalScreen.kt:228); equivalent: send command text to server shell via hub `shell`/`task` | Partial |
| 67 | TerminalCanvasView (unused) | Canvas tap (detectTapGestures) | com/openminis/app/ui/terminal/canvas/TerminalCanvasView.kt:148 | DEAD | TerminalCanvasView composable has zero call sites (TerminalScreen uses TerminalNativeViewCompose, TerminalScreen.kt:212); gesture never composed | No |
| 68 | TerminalCanvasView (unused) | Canvas vertical drag scroll + fling | com/openminis/app/ui/terminal/canvas/TerminalCanvasView.kt:127 | DEAD | Same unused composable as #67 | No |
| 69 | WebPreviewBottomSheet | Sheet dismiss (swipe/scrim/system back) | com/openminis/app/ui/preview/WebPreviewBottomSheet.kt:159 | WORKS | ModalBottomSheet onDismissRequest → onDismiss; callers destroy holder (ChatScreen.kt:7245, UrlPreviewSheet.kt:27) | Partial |
| 70 | WebPreviewBottomSheet (WebPreviewToolbar) | إغلاق — close (X) | com/openminis/app/ui/preview/WebPreviewBottomSheet.kt:316 (onClick :319) | WORKS | ToolbarIcon → onClose → onDismiss | Yes |
| 71 | WebPreviewBottomSheet (WebPreviewToolbar) | إيقاف التحميل — stop (only while loading) | com/openminis/app/ui/preview/WebPreviewBottomSheet.kt:345 (onClick :348) | WORKS | `holder.stopLoading()` → WebView.stopLoading() + isLoading=false (WebViewHolder.kt:398) | No |
| 72 | WebPreviewBottomSheet (WebPreviewToolbar) | المزيد — ⋯ overflow | com/openminis/app/ui/preview/WebPreviewBottomSheet.kt:352 (onClick :355) | WORKS | Sets `menuOpen=true`, MinisMenu renders | Yes |
| 73 | WebPreviewBottomSheet (menu) | الفتح في متصفح خارجي — open in external browser | com/openminis/app/ui/preview/WebPreviewBottomSheet.kt:361 (onClick :366) | WORKS | openExternalFromSheet(): ACTION_VIEW; file:// URLs go through FileProvider content URI; failures only logged (AppLogger.warning) with no user-visible message | Partial |
| 74 | WebPreviewBottomSheet (menu) | إعادة التحميل — reload | com/openminis/app/ui/preview/WebPreviewBottomSheet.kt:371 (onClick :376) | WORKS | `holder.reload()` → WebView.reload() | No |
| 75 | WebPreviewBottomSheet (menu) | موقع سطح المكتب/موقع الهاتف — desktop/mobile site toggle | com/openminis/app/ui/preview/WebPreviewBottomSheet.kt:381 (onClick :395) | WORKS | `holder.toggleDesktopMode()` swaps UA/viewport, clears cache, reloads (WebViewHolder.kt:341) | No |
| 76 | WebPreviewBottomSheet (menu) | الفتح بملء الشاشة — open fullscreen | com/openminis/app/ui/preview/WebPreviewBottomSheet.kt:401 (onClick :406) | WORKS | Rendered only when onExpand != null; ChatScreen passes it (detach + htmlPreviewFullscreen=true, same holder, no reload); UrlPreviewSheet path omits it by design | Partial |
| 77 | WebPreviewBottomSheet (menu) | الإضافة إلى الشاشة الرئيسية — pin to home screen | com/openminis/app/ui/preview/WebPreviewBottomSheet.kt:413 (onClick :418) | DEAD | `WEBAPP_PIN_ENTRY_ENABLED=false` (:84) forces onPinToHome=null, item never renders; WebPreviewShortcut.pin() unreachable from UI | No |
| 78 | WebPreviewFullscreenScreen | Back (collapse to sheet / dismiss; incl. Dialog onDismissRequest :128) | com/openminis/app/ui/preview/WebPreviewFullscreenScreen.kt:169 | WORKS | BackHandler → onCollapseToSheet() if present (ChatScreen passes it) else onDismiss() | Partial |
| 79 | WebPreviewFullscreenScreen | WebView tap — show floating toolbar | com/openminis/app/ui/preview/WebPreviewFullscreenScreen.kt:198 | WORKS | ACTION_DOWN sets toolbarVisible=true + interactionTick (resets 4s auto-hide), returns false so WebView still gets input | No |
| 80 | WebPreviewFullscreenScreen (FloatingMenuButton) | المزيد — floating ⋯ button | com/openminis/app/ui/preview/WebPreviewFullscreenScreen.kt:276 | WORKS | Sets `menuOpen=true`, MinisMenu renders | Yes |
| 81 | WebPreviewFullscreenScreen (menu) | الخروج من ملء الشاشة — exit fullscreen | com/openminis/app/ui/preview/WebPreviewFullscreenScreen.kt:292 (onClick :297) | WORKS | Rendered only when onCollapse != null → collapse to sheet, same holder | Partial |
| 82 | WebPreviewFullscreenScreen (menu) | إيقاف التحميل — stop (while loading) | com/openminis/app/ui/preview/WebPreviewFullscreenScreen.kt:304 (onClick :309) | WORKS | `holder.stopLoading()` | No |
| 83 | WebPreviewFullscreenScreen (menu) | إعادة التحميل — reload (not loading) | com/openminis/app/ui/preview/WebPreviewFullscreenScreen.kt:315 (onClick :320) | WORKS | `holder.reload()` | No |
| 84 | WebPreviewFullscreenScreen (menu) | الفتح في متصفح خارجي — open external | com/openminis/app/ui/preview/WebPreviewFullscreenScreen.kt:326 (onClick :331) | WORKS | openExternalFromSheet() shared with #73 (same silent-log failure caveat) | Partial |
| 85 | WebPreviewFullscreenScreen (menu) | إغلاق — close | com/openminis/app/ui/preview/WebPreviewFullscreenScreen.kt:337 (onClick :351) | WORKS | onClose → onDismiss destroys holder (ChatScreen onFullDismiss) | Yes |
| 86 | WebViewHolder (JS alert dialog) | حسنًا — OK (android.R.string.ok, system string) | com/openminis/app/ui/preview/WebViewHolder.kt:201 | WORKS | onJsAlert positive button → result.confirm(); cancel listener cancels (page JS unblocked either way) | No |
| 87 | WebViewHolder (JS confirm dialog) | حسنًا — OK (system string) | com/openminis/app/ui/preview/WebViewHolder.kt:217 | WORKS | result.confirm() returns true to page | No |
| 88 | WebViewHolder (JS confirm dialog) | إلغاء — Cancel (system string) | com/openminis/app/ui/preview/WebViewHolder.kt:218 | WORKS | result.cancel() returns false to page | No |
| 89 | WebViewHolder (JS prompt dialog) | حسنًا — OK (system string; EditText input in dialog) | com/openminis/app/ui/preview/WebViewHolder.kt:249 | WORKS | result.confirm(typed text) returns input to page prompt() | No |
| 90 | WebViewHolder (JS prompt dialog) | إلغاء — Cancel (system string) | com/openminis/app/ui/preview/WebViewHolder.kt:252 | WORKS | result.cancel() returns null to page | No |
| 91 | InlineAudioPlayer | Play/Pause (contentDescription "Play"/"Pause", hardcoded) | com/openminis/app/ui/media/InlineMediaPlayer.kt:156 (onClick :157) | WORKS | MediaPlayer.pause()/start() + isPlaying state; prepare failure replaces controls with error text (:139) so no dead tap in error state | No |
| 92 | InlineAudioPlayer | إيقاف — stop (only while playing) | com/openminis/app/ui/media/InlineMediaPlayer.kt:202 (onClick :203) | WORKS | seekTo(0)+pause, progress/position reset | No |
| 93 | InlineVideoPlayer | Native MediaController (play/pause/seek bar) | com/openminis/app/ui/media/InlineMediaPlayer.kt:261 (setMediaController :263) | WORKS | android.widget.MediaController anchored to VideoView; autoplay on prepared; error listener returns false so VideoView shows its error dialog | No |
| 94 | MinisFullscreenVideoPlayer | Dialog dismiss (back/outside) | com/openminis/app/ui/media/InlineMediaPlayer.kt:318 | WORKS | Dialog onDismissRequest → onDismiss (callers clear previewVideoFile) | Partial |
| 95 | MinisFullscreenVideoPlayer | Video tap — toggle controls | com/openminis/app/ui/media/InlineMediaPlayer.kt:470 | WORKS | clickable (no indication) flips showControls; auto-hide after 3s while playing | No |
| 96 | MinisFullscreenVideoPlayer | Drag down — dismiss gesture | com/openminis/app/ui/media/InlineMediaPlayer.kt:427 | WORKS | detectVerticalDragGestures: past half of 120dp threshold pauses video + onDismiss(), else springs back (dragOffsetPx=0) | No |
| 97 | MinisFullscreenVideoPlayer | إغلاق — close (X) | com/openminis/app/ui/media/InlineMediaPlayer.kt:497 (onClick :500) | WORKS | Pauses VideoView (try/catch) + onDismiss() | No |
| 98 | MinisFullscreenVideoPlayer | مشاركة — share | com/openminis/app/ui/media/InlineMediaPlayer.kt:513 (onClick :516) | WORKS | shareMediaFile(): FileProvider URI + ACTION_SEND chooser; caveat: startActivity failure is swallowed silently (`catch (_: Throwable) {}` :659) and the Uri.fromFile fallback can fail silently on API 24+ | Partial |
| 99 | MinisFullscreenVideoPlayer | Play/Pause ("Play"/"Pause", hardcoded) | com/openminis/app/ui/media/InlineMediaPlayer.kt:535 (onClick :536) | WORKS | VideoView pause()/start() (restarts from 0 at end); caveat: exceptions swallowed silently (`catch (_: Throwable) {}`) | No |
| 100 | MinisFullscreenVideoPlayer | Seek slider | com/openminis/app/ui/media/InlineMediaPlayer.kt:565 (onValueChange :567, finished :571) | WORKS | Drag sets scrubTarget; onValueChangeFinished seekTo(target) + positionMs update | Partial |
| 101 | MediaModelsScreen (نماذج الصور والفيديو) | رجوع — back (SettingsScaffold) | io/github/nanomuse/ui/media/MediaModelsScreen.kt:122 (IconButton com/openminis/app/ui/settings/SettingsComponents.kt:105) | WORKS | onBack → safePopBackStack (AppNavigation.kt:685) | Yes |
| 102 | MediaModelsScreen | Chat model row (group name / لسه مفيش نموذج) | io/github/nanomuse/ui/media/MediaModelsScreen.kt:133 (onClick :138) | WORKS | onOpenModelGroups → MODEL_GROUPS route exists (AppNavigation.kt:687,1142) | Yes |
| 103 | MediaModelsScreen | Image provider choice rows (provider label, ×N eligible) | io/github/nanomuse/ui/media/MediaModelsScreen.kt:161 (onSelect :164) | WORKS | SettingsChoiceRow selectable → sets imageInstance, suggested model, `ImageGen.save()` persists provider+model prefs | Partial |
| 104 | MediaModelsScreen | Image model choice rows (model id, ×N; موصى بيه marks recommended) | io/github/nanomuse/ui/media/MediaModelsScreen.kt:314 (onSelect :317; wired :172,:179) | WORKS | `ImageGen.save(context, inst.id, model)` persists; endpoint consumed by ImageGen.generate/edit + MediaOffloadHandler | Partial |
| 105 | MediaModelsScreen | شوف تاني — recheck image models (empty + non-empty variants) | io/github/nanomuse/ui/media/MediaModelsScreen.kt:336/:345 (onClick :340/:348; wired :180) | WORKS | checkImageModels() → `repo.refreshModels(inst)` in scope; runCatching failure still clears spinner and shows none-found + recheck row | Partial |
| 106 | MediaModelsScreen | اسم نموذج تاني — image model text field | io/github/nanomuse/ui/media/MediaModelsScreen.kt:361 (wired :182) | WORKS | onValueChange saves every keystroke via ImageGen.save (no submit step needed) | Partial |
| 107 | MediaModelsScreen | ضيف مزود — add provider (only when no image provider) | io/github/nanomuse/ui/media/MediaModelsScreen.kt:189 | WORKS | onOpenProviders → PROVIDER_LIST route exists (AppNavigation.kt:1080) | Yes |
| 108 | MediaModelsScreen | مفيش نموذج فيديو — video off choice | io/github/nanomuse/ui/media/MediaModelsScreen.kt:208 (onSelect :211) | WORKS | `MediaModels.saveVideo(context, null, videoModel)` persists VIDEO_OFF | Partial |
| 109 | MediaModelsScreen | Video provider choice rows (provider label, ×N eligible) | io/github/nanomuse/ui/media/MediaModelsScreen.kt:214 (onSelect :217) | WORKS | saveVideo(inst.id, model) persists; LaunchedEffect probes models for the new instance | Partial |
| 110 | MediaModelsScreen | Video model choice rows (model id, ×N) | io/github/nanomuse/ui/media/MediaModelsScreen.kt:314 (onSelect :317; wired :225,:233) | WORKS | `MediaModels.saveVideo(context, inst.id, model)` persists; consumed by VideoGen via MediaModels.videoEndpoint | Partial |
| 111 | MediaModelsScreen | شوف تاني — recheck video models | io/github/nanomuse/ui/media/MediaModelsScreen.kt:336/:345 (onClick :340/:348; wired :234) | WORKS | checkVideoModels() → `MediaModels.checkVideoModels()` probes candidates with VideoGen.probe, caches result; spinner clears on completion | Partial |
| 112 | MediaModelsScreen | اسم نموذج تاني — video model text field | io/github/nanomuse/ui/media/MediaModelsScreen.kt:361 (wired :236) | WORKS | onValueChange → saveVideo every keystroke | Partial |
| 113 | MediaModelsScreen | حرّك الصورة الشخصية بعد التغيير — animate-avatar switch row (row tap + switch) | io/github/nanomuse/ui/media/MediaModelsScreen.kt:241 (onCheckedChange :245) | WORKS | SettingsSwitchRow: row tap toggles via SettingsRow onClick and Switch onCheckedChange both call `MediaModels.setAnimateAvatar()` persisting the pref AvatarMotion.enabled() reads | Partial |
| 114 | MediaModelsScreen | اعمل/اعمل من جديد — make/redo avatar clips row (بيرسم… while running) | io/github/nanomuse/ui/media/MediaModelsScreen.kt:250 (onClick :259) | WORKS | `AvatarMotion.animateAll(force=…)` generates missing mood clips via VideoGen.imageToVideo, writes mp4s, shares via ProfileSync.shareClip; onClick=null while running (intentionally inert, shows progress); caveat: returns false silently (ignored) if videoEndpoint is null (no usable key) or no face file | No |
| 115 | SystemFilesScreen (ملفات النظام) | رجوع — back | io/github/nanomuse/ui/sysfiles/SystemFilesScreens.kt:94 (call :126) | WORKS | MuseRoundButton → onBack → safePopBackStack (AppNavigation.kt:620) | Yes |
| 116 | SystemFilesScreen (ملفات النظام) | المزيد — ⋯ top menu | io/github/nanomuse/ui/sysfiles/SystemFilesScreens.kt:131 | WORKS | Sets `menu=true`, DropdownMenu renders | Yes |
| 117 | SystemFilesScreen (menu) | استورد الذاكرة — import memory | io/github/nanomuse/ui/sysfiles/SystemFilesScreens.kt:133 | WORKS | onImport → ROUTE_MEMORY_IMPORT exists (AppNavigation.kt:642) | Yes |
| 118 | SystemFilesScreen (menu) | افتح الذاكرة — open memory | io/github/nanomuse/ui/sysfiles/SystemFilesScreens.kt:134 | WORKS | onOpenMemory → Routes.MEMORY; MemoryManagementScreen renders (memoryRepository non-null: MinisApp.kt:445, MainActivity.kt:612) | Yes |
| 119 | SystemFilesScreen (ملفات النظام) | غيّر الترتيب — sort toggle (الاسم/اتغيّرت قريب) | io/github/nanomuse/ui/sysfiles/SystemFilesScreens.kt:150 | WORKS | Surface onClick flips `byRecent`; entries re-sort by SystemFiles.lastModified | Yes |
| 120 | SystemFilesScreen (ملفات النظام) | File row tap (SOUL.md/USER.md/GLOBAL.md/feed-preferences.md/HEARTBEAT.md, ×5) | io/github/nanomuse/ui/sysfiles/SystemFilesScreens.kt:188 (wired :163) | WORKS | onOpen(kind) → systemFileRoute → ROUTE_SYSTEM_FILE (AppNavigation.kt:630) | Yes |
| 121 | SystemFilesScreen (FileRow) | المزيد — ⋮ row menu (×5) | io/github/nanomuse/ui/sysfiles/SystemFilesScreens.kt:200 | WORKS | Sets `menu=true`, DropdownMenu renders | Yes |
| 122 | SystemFilesScreen (FileRow menu) | انسخ المحتوى — copy content | io/github/nanomuse/ui/sysfiles/SystemFilesScreens.kt:204 (onClick :206) | WORKS | clipboard.setPlainText(kind.read(context)) + toast اتنسخ + onCopied refresh | Partial |
| 123 | SystemFilesScreen (FileRow menu) | شارك — share | io/github/nanomuse/ui/sysfiles/SystemFilesScreens.kt:213 (onClick :215) | WORKS | ACTION_SEND text/plain chooser with file content; caveat: startActivity wrapped in runCatching with no failure toast | Partial |
| 124 | SystemFileScreen | رجوع — back (exits editing first while editing) | io/github/nanomuse/ui/sysfiles/SystemFilesScreens.kt:94 (call :255) | WORKS | onBack lambda: `if (editing) editing=false else onBack()` — discards draft without confirm while editing, else pops | Yes |
| 125 | SystemFileScreen | عدّل — edit pencil (editable kinds only, hidden while editing) | io/github/nanomuse/ui/sysfiles/SystemFilesScreens.kt:268 | WORKS | Sets draft=content, editing=true, editor + focus request render; HEARTBEAT (editable=false) never shows it, by design | Yes |
| 126 | SystemFileScreen | المزيد — ⋯ top menu | io/github/nanomuse/ui/sysfiles/SystemFilesScreens.kt:278 | WORKS | Sets `menu=true`, DropdownMenu renders | Yes |
| 127 | SystemFileScreen (menu) | انسخ المحتوى — copy content | io/github/nanomuse/ui/sysfiles/SystemFilesScreens.kt:281 (onClick :283) | WORKS | Clipboard + toast اتنسخ | Partial |
| 128 | SystemFileScreen (menu, GLOBAL.md only) | افتح الذاكرة — open memory | io/github/nanomuse/ui/sysfiles/SystemFilesScreens.kt:290 | WORKS | onOpenMemory → Routes.MEMORY (see #118) | Yes |
| 129 | SystemFileScreen (menu, HEARTBEAT.md only) | كل المهام المتكررة — all routines | io/github/nanomuse/ui/sysfiles/SystemFilesScreens.kt:293 | WORKS | onOpenRoutines → Routes.SCHEDULED_TASKS exists (AppNavigation.kt:1634) | Yes |
| 130 | SystemFileScreen (editor) | Markdown editor text field (draft) | io/github/nanomuse/ui/sysfiles/SystemFilesScreens.kt:307 | WORKS | BasicTextField onValueChange updates draft state (persisted only on Save #132) | Yes |
| 131 | SystemFileScreen (editor) | إلغاء — cancel editing | io/github/nanomuse/ui/sysfiles/SystemFilesScreens.kt:338 | WORKS | `editing=false`, draft discarded, rendered view returns | Yes |
| 132 | SystemFileScreen (editor) | احفظ — save | io/github/nanomuse/ui/sysfiles/SystemFilesScreens.kt:340 (onClick :341) | SERVER-WIREABLE | `kind.write(context, draft)` writes the phone-local file (filesDir/minis-global/memory/*.md; FEED via FeedStore; SOUL also SoulStore.refreshCache) + toast اتحفظ; the server brain never receives the body — SOUL save here does not even call ProfileSync.changed() (only SoulStore.save does, and profile sync carries name/face only). Equivalent: hub `file.put` to the server computer / kernel memory tools / relay profile for the name | Partial |
| 133 | MemoryImportScreen (استورد الذاكرة) | رجوع — back | io/github/nanomuse/ui/sysfiles/SystemFilesScreens.kt:94 (call :418) | WORKS | onBack → safePopBackStack | Yes |
| 134 | MemoryImportScreen (استورد الذاكرة) | انسخ الطلب — copy prompt | io/github/nanomuse/ui/sysfiles/SystemFilesScreens.kt:437 | WORKS | Clipboard setPlainText(prompt) + toast اتنسخ | Partial |
| 135 | MemoryImportScreen (استورد الذاكرة) | From text field (من (اختياري)…) | io/github/nanomuse/ui/sysfiles/SystemFilesScreens.kt:458 | WORKS | onValueChange updates `from` state used as import header suffix | Yes |
| 136 | MemoryImportScreen (استورد الذاكرة) | Paste text field (الصق القائمة هنا) | io/github/nanomuse/ui/sysfiles/SystemFilesScreens.kt:468 | WORKS | onValueChange updates `pasted`; enables Append when non-blank | Yes |
| 137 | MemoryImportScreen (استورد الذاكرة) | ضيف للذاكرة — append to memory (disabled while paste blank) | io/github/nanomuse/ui/sysfiles/SystemFilesScreens.kt:475 (onClick :476) | SERVER-WIREABLE | `MemoryImport.append()` appends under ## Imported in phone-local GLOBAL.md, toast اتضافت/مفيش حاجة تتضاف, pops on success; server brain memory is not updated — equivalent: hub `file.put` / kernel memory tools as #132 | Partial |
| 138 | LibraryTab | الأعمال — artifacts segment | io/github/nanomuse/ui/library/LibraryTab.kt:179 (wired :118) | WORKS | onSelect(0) sets segment=0, list filters to LibraryKind.ARTIFACT | Yes |
| 139 | LibraryTab | الوسائط — media segment | io/github/nanomuse/ui/library/LibraryTab.kt:179 (wired :118) | WORKS | onSelect(1) filters to LibraryKind.MEDIA | Yes |
| 140 | LibraryTab | Library row tap (file name, ×N) | io/github/nanomuse/ui/library/LibraryTab.kt:215 (wired :152) | WORKS | onPreview(item) sets FilePreviewHolder.currentItem → FILE_PREVIEW (NanoMuseHome.kt:541) | Yes |
| 141 | LibraryTab | Library row long-press | io/github/nanomuse/ui/library/LibraryTab.kt:215 | WORKS | onLongClick sets `menu=true`, DropdownMenu renders | Yes |
| 142 | LibraryTab (row menu) | شارك — share | io/github/nanomuse/ui/library/LibraryTab.kt:255 (onClick :257) | WORKS | FileProvider ACTION_SEND chooser; failure toasts ما قدرناش نشارك الملف (runCatching.onFailure) | Partial |
| 143 | LibraryTab (row menu) | افتح المحادثة — open chat (session files only) | io/github/nanomuse/ui/library/LibraryTab.kt:271 (onClick :273) | WORKS | onOpenSession(sid) → showSession() switches home to CHAT tab with that session (NanoMuseHome.kt:158); absent for shared-folder entries (sessionId=null), by design | Yes |

## Non-WORKS controls (full list)

### DEAD (6)

1. #8 FileBrowserScreen.kt:423 — الإضافة إلى الشاشة الرئيسية menu item gated by `false && isHtml`; never renders.
2. #24 FilePreviewScreen.kt:204 — الحفظ في المعرض unreachable; images early-return to ImageGalleryViewer before the top bar composes.
3. #34 RootfsManagementScreen.kt:238 — استعادة بيانات المستخدم never renders; `hasBackup` can never be true because RootfsManager.reset() deletes the backup before returning it (RootfsManager.kt:197-207) and refresh() never sets hasBackup.
4. #67 TerminalCanvasView.kt:148 — canvas tap gesture in a composable with zero call sites.
5. #68 TerminalCanvasView.kt:127 — canvas drag-scroll in the same unused composable.
6. #77 WebPreviewBottomSheet.kt:413 — الإضافة إلى الشاشة الرئيسية pin item; `WEBAPP_PIN_ENTRY_ENABLED=false` forces onPinToHome=null.

### SERVER-WIREABLE (17)

- FileBrowser: #7 copy absolute path (FileBrowserScreen.kt:398) — copies PRoot /var/minis path; server equivalent: hub `files` path on server computer. #17 delete confirm (FileBrowserScreen.kt:207) — deletes phone-local file; equivalent: hub `shell` rm / hub `task` (no hub file.delete).
- Terminal: #48 clear (TerminalScreen.kt:347), #50 Esc (:411), #51 Tab (:412), #52 Enter (:418), #53 Ctrl (:419), #54-57 arrows (:420-423), #58 C-c (:424), #59 C-d (:425), #60 C-z (:426), #66 keyboard input (TerminalInputView.kt:146) — all send bytes to the proot PTY (TerminalSession → PtyBridge.forkExec `proot /bin/sh -l -i`); equivalent: server shell via hub `shell`/`task` + hub `stop` for interrupt. Note: hub shell is one-shot (120s timeout), so interactive PTY semantics (vi/top, live signals, resize) need a server PTY session API that does not exist yet in hub actions.
- SystemFiles: #132 save (SystemFilesScreens.kt:340) and #137 memory import append (:475) — write phone-local minis-global files consumed by the phone agent loop; server brain equivalents: hub `file.put`, kernel memory tools, relay `/v1/me/profile` (name only). SOUL body, USER.md, GLOBAL.md and feed preferences have no phone→server sync today (ProfileSync pushes name/face/connectors only; SystemFileScreen SOUL save bypasses ProfileSync.changed()).

### SANDBOX-DEFERRED (7)

- Rootfs: #31 install (RootfsManagementScreen.kt:190), #35 reset confirm (:319), #37 reset-with-backup confirm (:342) — provision/delete/reinstall filesDir/alpine-rootfs from the bundled Alpine asset; no user-facing server equivalent.
- Mirrors: #39 detect fastest (MirrorSettingsScreen.kt:511), #44 use-mirror switch (:655), #45 mirror select (:768), #46 test speed (:739) — latency probing itself runs on the phone network, but every effect (persist + applyMirror/restoreOfficial) writes alpine-rootfs package-manager configs (etc/apk/repositories, etc/pip/pip.conf, root/.npmrc); no relay/hub mirror-configuration API exists.

## Screen-level notes (data sources behind WORKS controls)

- FileBrowserScreen and LibraryTab controls work, but their listings come from phone-local dirs
  (rootfsDir, filesDir/minis-sessions/<id>/workspace, minis-global/shared) resolved through
  PRootKernel bind-mount mapping (resolveHostPath/resolveSessionHostPath are pure path mapping and
  listing is plain java.io.File, so no proot process is needed to render). With the brain on the
  server, agent files are produced server-side; these screens need their data source rewired to hub
  `files`/`file.get` (+ relay blobs for bytes) or they will show only whatever sync materializes
  locally. FilePreviewScreen share/print/save/open-external operate on the local File they are
  handed and work unchanged once bytes are local.
- FilePreviewScreen image files delegate entirely to ImageGalleryViewer
  (com/openminis/app/ui/components/ImageGalleryViewer.kt, outside this audit area); its controls
  were not counted here. The in-area ImagePreview composable is unreachable (early return) and has
  no controls.
- WebPreview surfaces load whatever URL the holder was given, including file:// sandbox HTML
  (WebViewHolder allowFileAccess). Controls work on the WebView; file:// content needs the file
  local (hub `file.get` equivalent) in the server-brain architecture. Page-content link taps are
  handled by WebViewHolder's WebViewClient (GoogleAuthRouter → Custom Tab, BrowserExternalSchemeHandler)
  and were not counted as app controls.
- MediaModelsScreen generation consumers are phone-side today: AvatarStudio (ImageGen.generate/edit),
  AvatarMotion (VideoGen.imageToVideo, clips shared to the account via ProfileSync.shareClip), and
  the sandbox offload MediaOffloadHandler (`nanomuse-media`, registered in MinisApp) which serves the
  proot agent shell. The selection/probe/save controls themselves work (prefs + provider/relay calls);
  agent-requested media generation in the server-brain architecture needs the kernel/server media path
  (hub `task`) instead of the sandbox offload.
- Non-interactive rows deliberately excluded: MediaModelsScreen StatusRow (SettingsRow with no
  onClick, MediaModelsScreen.kt:282) and the "checking…" row (:330); FilePreviewScreen archive/
  metadata ListItems (no clickable); RootfsManagementScreen status/size/path ListItems (no clickable).
  Terminal emulator/AnsiParser/TerminalFonts files contain no interactive controls.
- Silent-failure caveats on otherwise WORKS controls: #73/#84 open-external logs only on failure;
  #98 share and #99 play/pause swallow Throwables; #114 clips row ignores animateAll()==false;
  #123 system-file share has no failure toast; #132 FEED save toasts success even if FeedStore's
  disk write failed (FeedStore.savePreferences catches internally); FileBrowser delete ignores
  File.delete() return value (a failed delete reloads the listing with the item still present and
  no error dialog).

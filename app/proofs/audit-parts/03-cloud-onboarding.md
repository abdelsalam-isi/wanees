# Button audit 03 — Cloud / account, onboarding, feedback (Wanees Android)

Date: 2026-12-02. Auditor: subagent (audit only, no code edited).
Scope directories (under `~/workspace/wanees-app/android/src/android/app/src/main/java/`):
`io/github/nanomuse/ui/cloud/`, `com/openminis/app/ui/onboarding/`, `io/github/nanomuse/ui/onboarding/`, `io/github/nanomuse/ui/feedback/`.

## Method and counting

- Every `Button` / `IconButton` / `TextButton` / `MuseRow` / `MinisButton` / `MinisTextButton` / `Switch` / `clickable` / `Surface(onClick)` / list-row handler / `KeyboardActions` submit / dialog confirm-dismiss-deny control / text field in the scope files was found by grep, then each handler was read and traced into `NanoMuseCloud`, `WaneesRelayDiscovery`, `Hub`/`HubClient`, `ConversationSync`, `DeviceConversations`, `ClientEvents`/`TurnFeedback`, `ProviderRepository`, `Hands`, `FirstConversation`, deep-link handling (`DeepLinkHandler` + `MainActivity.handleDeepLink`) and route registration in `AppNavigation.kt`.
- One table row per distinct handler site. Dynamic lists (sessions, devices, vendors, models, chats, name suggestions, reason pills) are counted once, with multiplicity noted in the control name.
- Two rendered controls are defined outside the scope directories but appear on in-scope screens; they are included and marked `[external def]` so the parent can dedupe across audit parts: `StarNudgeCard` (`io/github/nanomuse/community/StarPrompt.kt`) and `DeviceChatStartDialog` (`io/github/nanomuse/ui/home/DeviceChatStartDialog.kt`).
- Arabic labels were resolved from `res/values-ar/nm_strings.xml` and `res/values-ar/strings.xml` (all 328 keys used by the scope files have an Arabic value). Dynamic values (device names, model names, suggested agent names, vendor names) are noted as literals.
- `MuseRow` (`ui/muse/MuseChrome.kt:153`) and `MinisButton`/`MinisTextButton` (`ui/components/MinisButton.kt:35/89`) forward `onClick`/`enabled` to Material3 controls unchanged; rows below cite the call site.
- Classes: **WORKS** = traced to a real effect. **DEAD** = empty/no-op in a reachable state, unreachable screen, wrong target, or silent swallow with no user-visible effect. **SERVER-WIREABLE** = the stack function exists but this control is not correctly connected to it. **SANDBOX-DEFERRED** = needs the on-phone proot sandbox.
- Unit-testable: **Yes** = JVM unit test (pure logic, state, navigation target, request construction with fakes). **Partial** = needs Compose UI test / emulator or fakeable IO boundary. **No** = needs a real device/system surface (settings intents, clipboard, share sheet, live socket).

## Result summary

- Total controls inventoried: **159**
- **WORKS: 145**
- **DEAD: 13** (rows 75, 91, 118–127, 136)
- **SERVER-WIREABLE: 1** (row 77)
- **SANDBOX-DEFERRED: 0** — nothing in this area needs on-phone proot shell/browser execution. Hands permissions drive the phone through the accessibility service (device tools), and device chats run hub tasks on the target device; neither is the deferred sandbox.

## Route / target verification

- `ROUTE_CLOUD_SIGN_IN` (`nanomuse/cloud/sign-in`), `ROUTE_CLOUD_ACCOUNT` (`nanomuse/cloud/account`), `ROUTE_DATA_CONTROLS` (`nanomuse_data_controls`): registered at `AppNavigation.kt:693/699/711`. Sign-in `onSignedIn` and `onBack` both pop the stack (`:695–696`); from FirstRun the pop returns to the setup flow, which re-derives its stage from `signedIn` — correct.
- `Routes.providerDetail(id)` (`AppNavigation.kt:201`, destination `:1094`), `Routes.MODEL_GROUPS` (`:100`, destination `:1142`), `Routes.ADD_PROVIDER` / `ADD_PROVIDER_PATTERN` (`:93–96`, destination `:1107`), `Routes.SETTINGS` (`:91`, destination `:814`), `Routes.ONBOARDING_MODELS` (`:179`, destination `:1626`): all registered. No in-scope control navigates to an unregistered route.
- Deep links used here all resolve: `minis://settings/providers/add?preset=…[:oauth]` → `DeepLinkHandler.kt:176` → `Routes.addProvider(preset)` → pre-filled `AddProviderScreen` (`AddProviderScreen.kt:102–118`); `minis://settings/devices` → `DeepLinkHandler` `devices` → `ROUTE_CLOUD_ACCOUNT`; dispatch goes through `OwnScheme.intent` → `MainActivity.handleDeepLink` → `nav.navigate(route)` (`MainActivity.kt:761–763`).
- The upstream `OnboardingScreen` (rows 118–127) has **no caller and no route**: grep finds only its definition (plus a doc comment in `RootfsManager.kt`). First run is served by `FirstRunSetupScreen` via `NanoMuseHome.kt:566`. The whole upstream screen is unreachable dead code.

## Full table

Handler paths are file names under the scope base above; `StarPrompt.kt` = `io/github/nanomuse/community/StarPrompt.kt`, `DeviceChatStartDialog.kt` = `io/github/nanomuse/ui/home/DeviceChatStartDialog.kt`.

| # | Screen | Control (Arabic label) | Handler file:line | Class | Evidence | Unit-testable |
|---|---|---|---|---|---|---|
| 1 | CloudSignIn | رجوع (back arrow) | CloudSignInScreen.kt:211 | WORKS | `onBack` → `safePopBackStack()` (`AppNavigation.kt:695`) | Yes (navigation) |
| 2 | CloudSignIn | حاول تاني (relay retry, FAILED state) | CloudSignInScreen.kt:281 | WORKS | `runDiscovery()` → `WaneesRelayDiscovery.ensureBase` (pointer fetch + `/healthz`, stores base only on Ready) | Partial (network fake) |
| 3 | CloudSignIn | بكود (mode tab) | CloudSignInScreen.kt:296 (clickable :632) | WORKS | Sets `byPassword=false`, clears error; code form renders | Yes (state) |
| 4 | CloudSignIn | بكلمة سر (mode tab) | CloudSignInScreen.kt:299 (clickable :632) | WORKS | Sets `byPassword=true`, clears error; password form renders | Yes (state) |
| 5 | CloudSignIn | رقم موبايل من الصين القارية أو بريد إلكتروني (identifier field + IME Send) | CloudSignInScreen.kt:305, submit :317 | WORKS | Typing resets `codeSent`; `onSend`→`sendCode()`→`POST /v1/auth/code`. Caveats: non-mainland numbers are blocked pre-submit (see Flags); in password mode IME is Next (focus move), `onSend` never fires | Partial (API fake; identifier rules pure) |
| 6 | CloudSignIn | كلمة السر (password field + IME Done) | CloudSignInScreen.kt:340, submit :348 | WORKS | `onDone`→`login()`→`POST /v1/auth/login`→`adopt()` provisions provider→`onSignedIn()` | Partial (API fake) |
| 7 | CloudSignIn | اعرض كلمة السر / اخفي كلمة السر (eye) | CloudSignInScreen.kt:350 | WORKS | Toggles `showPassword` → `PasswordVisualTransformation` on/off | Yes (state) |
| 8 | CloudSignIn | نسيت كلمة السر؟ سجّل دخولك بكود | CloudSignInScreen.kt:367 | WORKS | Switches to code mode — code sign-in is the recovery path; password can then be reset under Account | Yes (state) |
| 9 | CloudSignIn | الكود (code field + IME Done) | CloudSignInScreen.kt:371, submit :378 | WORKS | Filters to ≤6 digits; `onDone`→`verify()`→`POST /v1/auth/verify` (identifier+code+invite)→`adopt()`→`onSignedIn()`; errors shown via `NanoMuseCloud.describe` | Partial (API fake) |
| 10 | CloudSignIn | ابعت الكود / ابعت تاني / ابعت تاني بعد %1$d ثانية | CloudSignInScreen.kt:391 | WORKS | `sendCode()`→`POST /v1/auth/code`; sets `codeSent`, 60s countdown disables resend | Partial (API fake) |
| 11 | CloudSignIn | عندك كود دعوة؟ | CloudSignInScreen.kt:413 | WORKS | `inviteOpen=true` reveals invite field | Yes (state) |
| 12 | CloudSignIn | كود الدعوة (اختياري) (invite field) | CloudSignInScreen.kt:417 | WORKS | Uppercases, alphanumeric, ≤8; value sent in `verify` body. IME Done has no `KeyboardActions` (dismisses keyboard only) — verification is via the main button | Yes (input filter pure) |
| 13 | CloudSignIn | استخدم خادم تاني | CloudSignInScreen.kt:438 | WORKS | `serverOpen=true` reveals `RelayServerForm` (auto-open when stored base is not ours) | Yes (state) |
| 14 | CloudSignIn | ابعت الكود / سجّل الدخول (main submit) | CloudSignInScreen.kt:465 | WORKS | `submit()` dispatches sendCode/verify/login; enabled only when relay READY + inputs valid; spinner while verifying | Partial (API fake) |
| 15 | CloudSignIn | اعرف أكتر | CloudSignInScreen.kt:489 | WORKS | `ACTION_VIEW` to `CLOUD_DOC_URL` (github.com/nano-muse/nanoMuse docs/cloud.md) — upstream doc, see Flags | No (browser intent) |
| 16 | CloudSignIn / RelayServerForm | عنوان الوسيط (server URL field + IME Done) | CloudSignInScreen.kt:549, submit :557 | WORKS | `onDone`→`check()`; typing clears status line | Partial (health-check fake) |
| 17 | CloudSignIn / RelayServerForm | اتحقق | CloudSignInScreen.kt:573 | WORKS | `RelayAddress.problem` validation → `NanoMuseCloud.checkRelay` → `GET /healthz`; shows version or unreachable line | Partial (HTTP fake; address rules pure) |
| 18 | CloudSignIn / RelayServerForm | استخدم الخادم ده | CloudSignInScreen.kt:578 | WORKS | `check{ setBaseUrl(url); onServerReady() }` — stored base + sign-in unblocked (READY) only after health check passes | Partial |
| 19 | CloudSignIn / RelayServerForm | رجوع لسحابة ونيس (only for hand-picked server) | CloudSignInScreen.kt:600 | WORKS | `setBaseUrl(null)` + `WaneesRelayDiscovery.ensureBase` rediscovers ours; closes form on Ready, error line on Unreachable | Partial |
| 20 | CloudAccount | رجوع (back arrow) | CloudAccountScreen.kt:165 | WORKS | `onBack` → `safePopBackStack()` (`AppNavigation.kt:701`) | Yes (navigation) |
| 21 | CloudAccount (signed out) | تسجيل الدخول | CloudAccountScreen.kt:200 | WORKS | `onSignIn` → `ROUTE_CLOUD_SIGN_IN` (registered) | Yes (navigation) |
| 22 | CloudAccount (signed out) | السيرفر (row, non-default base only) | CloudAccountScreen.kt:205 | WORKS | `onSignIn`; sign-in screen auto-opens server form when base is not ours (`CloudSignInScreen.kt:118`) | Yes (navigation) |
| 23 | CloudAccount | كلمة السر (row, value موجودة/مش موجودة) | CloudAccountScreen.kt:248 | WORKS | `passwordDialog=true` opens PasswordDialog | Yes (state) |
| 24 | CloudAccount | مسجل دخولك على (devices-count row) | CloudAccountScreen.kt:256 | WORKS | `refresh()` → `GET /v1/me` + sessions + events. Affordance note: `chevron=false`, looks informational but tap refreshes | Partial (API fake) |
| 25 | CloudAccount | السيرفر (row) | CloudAccountScreen.kt:270 | WORKS | `changeServer=true` opens change-server dialog | Yes (state) |
| 26 | CloudAccount | تغيير (server row trailing button) | CloudAccountScreen.kt:266 | WORKS | Same `changeServer=true` | Yes (state) |
| 27 | CloudAccount / StarNudgeCard `[external def]` | عرّف غيرك بونيس | StarPrompt.kt:325 (rendered CloudAccountScreen.kt:296) | WORKS | `StarPrompt.open` → `markStarred` + `openExternalUrl(repo url)`; `onDone` hides card | No (browser intent) |
| 28 | CloudAccount / StarNudgeCard `[external def]` | مش دلوقتي | StarPrompt.kt:331 | WORKS | `onDone` hides card; ask already recorded via `markShown` at composition (`CloudAccountScreen.kt:295`) | Yes (state) |
| 29 | CloudAccount / StarNudgeCard `[external def]` | عملت كده خلاص | StarPrompt.kt:334 | WORKS | `StarPrompt.markStarred` (ledger persisted) + hide | Yes (ledger pure) |
| 30 | CloudAccount | تحديث الرصيد / بيحدث… | CloudAccountScreen.kt:426 | WORKS | `refresh()` → `GET /v1/me`; sessions/events refreshed best-effort (`runCatching` keeps stale lists on failure — main error still shown) | Partial (API fake) |
| 31 | CloudAccount | النهارده (usage tab) | CloudAccountScreen.kt:449 (clickable :987) | WORKS | `showToday=true` re-renders usage-by-kind rows | Yes (state) |
| 32 | CloudAccount | كل الوقت (usage tab) | CloudAccountScreen.kt:450 (clickable :987) | WORKS | `showToday=false`; total rows + by-model section render | Yes (state) |
| 33 | CloudAccount | ساعد في تحسين نماذج الذكاء الاصطناعي بتاعة ونيس (row) | CloudAccountScreen.kt:533 | WORKS | `onOpenDataControls` → `ROUTE_DATA_CONTROLS` (registered) | Yes (navigation) |
| 34 | CloudAccount | تسجيل الخروج (per-session revoke, non-current sessions) | CloudAccountScreen.kt:580 | WORKS | `DELETE /v1/me/sessions/{prefix}` → row removed locally; failure shows `describe` error | Partial (API fake) |
| 35 | CloudAccount | إعدادات المزود | CloudAccountScreen.kt:651 | WORKS | `NanoMuseCloud.instance()?.let{ onOpenProvider(it.id) }` → `Routes.providerDetail` (registered). Instance is guaranteed non-null here: this branch renders only when `isSignedIn`, which itself requires instance+key (`NanoMuseCloud.kt:337`) | Yes (navigation) |
| 36 | CloudAccount | مجموعات النماذج | CloudAccountScreen.kt:654 | WORKS | `onOpenModelGroups` → `Routes.MODEL_GROUPS` (registered) | Yes (navigation) |
| 37 | CloudAccount | تسجيل الخروج من الهاتف ده | CloudAccountScreen.kt:666 | WORKS | `confirm=SIGN_OUT` opens confirm dialog (with Keep-chats question, C12) | Yes (state) |
| 38 | CloudAccount | تسجيل الخروج من كل حتة | CloudAccountScreen.kt:673 | WORKS | `confirm=SIGN_OUT_ALL` opens confirm dialog | Yes (state) |
| 39 | CloudAccount | امسح الحساب | CloudAccountScreen.kt:681 | WORKS | `confirm=DELETE` opens confirm dialog | Yes (state) |
| 40 | CloudAccount / confirm dialog | تسجيل الخروج / حذف (confirm) | CloudAccountScreen.kt:727 | WORKS | SIGN_OUT→`POST /v1/auth/sign-out`+`forgetLocally(keep)`; SIGN_OUT_ALL→`POST /v1/auth/sign-out-all`+forget; DELETE→`POST /v1/auth/delete`+forget(keep=false); then `leave()` clears UI state. Local sign-out proceeds even if the POST fails (`runCatching`, `NanoMuseCloud.kt:845`) — server session may survive offline | Partial (API fake) |
| 41 | CloudAccount / confirm dialog | إلغاء | CloudAccountScreen.kt:751 | WORKS | `confirm=null` dismisses | Yes (state) |
| 42 | CloudAccount / confirm dialog | (dismiss gesture: outside tap / back) | CloudAccountScreen.kt:697 | WORKS | `onDismissRequest` → `confirm=null` | Yes (state) |
| 43 | CloudAccount / confirm dialog | خلي محادثات الحساب ده على الجهاز ده (row) | CloudAccountScreen.kt:817 | WORKS | Row `clickable` toggles `keep`; value passed to sign-out calls (C12 data handling in `AccountData.leave`) | Yes (state) |
| 44 | CloudAccount / confirm dialog | Keep-chats Switch | CloudAccountScreen.kt:829 | WORKS | `onCheckedChange` → `keep` (off by default every time dialog opens) | Yes (state) |
| 45 | CloudAccount / change-server dialog | تسجيل الخروج (confirm) | CloudAccountScreen.kt:770 | WORKS | `signOut(keep)` → `leave()` → `onSignIn()` (sign-in screen with server form) | Partial (API fake) |
| 46 | CloudAccount / change-server dialog | إلغاء | CloudAccountScreen.kt:788 | WORKS | `changeServer=false` | Yes (state) |
| 47 | CloudAccount / change-server dialog | (dismiss gesture) | CloudAccountScreen.kt:759 | WORKS | `onDismissRequest` → `changeServer=false` | Yes (state) |
| 48 | CloudAccount / PasswordDialog | (dismiss gesture) | CloudAccountScreen.kt:872 | WORKS | `onDismissRequest` → `onDismiss` closes dialog | Yes (state) |
| 49 | CloudAccount / PasswordDialog | كلمة السر الحالية (field, only when password set) | CloudAccountScreen.kt:883 | WORKS | Typing state; sent as `current` when non-empty to `POST /v1/auth/password` | Partial |
| 50 | CloudAccount / PasswordDialog | كلمة سر جديدة (8 حروف أو أكتر) (field) | CloudAccountScreen.kt:896 | WORKS | Typing state; `save()` rejects <8 chars with inline error | Yes (validation pure) |
| 51 | CloudAccount / PasswordDialog | اعرض كلمة السر / اخفي كلمة السر (eye) | CloudAccountScreen.kt:904 | WORKS | Toggles `show` for all three password fields | Yes (state) |
| 52 | CloudAccount / PasswordDialog | كرر كلمة السر الجديدة (field) | CloudAccountScreen.kt:917 | WORKS | Typing state; mismatch rejected inline before any call | Yes (validation pure) |
| 53 | CloudAccount / PasswordDialog | شيل كلمة السر (only when password set) | CloudAccountScreen.kt:934 | WORKS | `save(remove=true)` → `POST /v1/auth/password` with empty password → `onSaved(removed)` → notice + refresh | Partial (API fake) |
| 54 | CloudAccount / PasswordDialog | حفظ | CloudAccountScreen.kt:941 | WORKS | `save(remove=false)` → `setPassword` → dialog closes, `hasPassword` updated, saved notice, `refresh()` | Partial (API fake) |
| 55 | CloudAccount / PasswordDialog | إلغاء | CloudAccountScreen.kt:946 | WORKS | `onDismiss` closes dialog, nothing sent | Yes (state) |
| 56 | CloudAccount / InviteCard | نسخ / اتنسخ | CloudAccountScreen.kt:1075 | WORKS | `clipboard.setPlainText(inviteCode)` + `copied` feedback for 1.5s | No (clipboard) |
| 57 | CloudAccount / InviteCard | شارك الرابط | CloudAccountScreen.kt:1082 | WORKS | `ACTION_SEND` chooser with invite text (code + `a.inviteUrl`). Fallback link when relay sends no `inviteUrl` is hardcoded `https://nanomuse.cn/web/?invite=…` — see Flags | No (share sheet) |
| 58 | CloudAccount / CommunityNoticeCard | مجاني ومفتوح المصدر وغير ربحي (title row) | CloudAccountScreen.kt:1131 | WORKS | `openExternalUrl(NOTICE_URL)` → nanomuse.cn notice page (upstream site — see Flags) | No (browser intent) |
| 59 | CloudAccount / CommunityNoticeCard | ادعم ونيس وعرف غيرك بيه | CloudAccountScreen.kt:1153 | WORKS | `openExternalUrl(github.com/nano-muse/nanoMuse)` | No (browser intent) |
| 60 | CloudAccount / CommunityNoticeCard | بلغ عن مشكلة أو اقترح ميزة | CloudAccountScreen.kt:1158 | WORKS | `openExternalUrl(github.com/nano-muse/nanoMuse/issues/new/choose)` | No (browser intent) |
| 61 | AllowanceWaysCard | إضافة %1$s (first vendor) | AllowanceWaysCard.kt:178 | WORKS | `openPreset(first.id)` → `dispatchDeepLink(minis://settings/providers/add?preset=…)` → pre-filled AddProvider form (route verified) | Yes (deep-link construction) |
| 62 | AllowanceWaysCard | هات مفتاح (first vendor) | AllowanceWaysCard.kt:186 | WORKS | `openUrl(first.keyUrl(mainland))` → `ACTION_VIEW` vendor key page. Unguarded: a blank `keyUrl` would silent-no-op (`openUrl` returns on blank); bundled catalogue's region-first vendors (Bailian/OpenRouter) both carry key URLs, and `VendorRow` hides the button when blank | No (browser intent) |
| 63 | AllowanceWaysCard | دليل خطوة بخطوة | AllowanceWaysCard.kt:190 | WORKS | `openUrl(guideUrl)` — relay `ownKeyDocs` → account's → `ways.docs` → `OWN_KEY_DOCS` (nanomuse.cn/own-key) | No (browser intent) |
| 64 | AllowanceWaysCard | مزودين أكتر / مزودين أقل | AllowanceWaysCard.kt:200 | WORKS | `more` toggle expands vendor list from 3 to all (only rendered when >3 vendors) | Yes (state) |
| 65 | AllowanceWaysCard | إضافة (per vendor row) | AllowanceWaysCard.kt:314 | WORKS | `openPreset(v.id)` → pre-filled provider form | Yes (deep-link construction) |
| 66 | AllowanceWaysCard | هات مفتاح (per vendor row) | AllowanceWaysCard.kt:318 | WORKS | `openUrl(v.keyUrl(mainland))`; button hidden when key URL blank (`:317`) | No (browser intent) |
| 67 | AllowanceWaysCard | تسجيل الدخول (per subscription plan row) | AllowanceWaysCard.kt:310 | WORKS | `openPreset(v.id, signIn=true)` → `?preset=<id>:oauth` → form opens on vendor OAuth sign-in (upstream OAuth managers) | Yes (deep-link construction) |
| 68 | AllowanceWaysCard | إضافة %1$s (per local model server) | AllowanceWaysCard.kt:230 | WORKS | `openPreset(v.id)` → pre-filled form for the local server | Yes (deep-link construction) |
| 69 | AllowanceWaysCard | الأجهزة | AllowanceWaysCard.kt:240 | WORKS | `dispatchDeepLink("minis://settings/devices")` → `ROUTE_CLOUD_ACCOUNT` (DevicesSection lives there). Note: tapped from the account page itself it pushes a duplicate account destination (`nav.navigate` without singleTop) — visible but redundant | Yes (deep-link mapping pure) |
| 70 | AllowanceWaysCard | شارك الرابط (invite) | AllowanceWaysCard.kt:248 | WORKS | `ACTION_SEND` chooser with invite code + link (`runCatching` around start) | No (share sheet) |
| 71 | AllowanceWaysCard | انسخ الرابط / اتنسخ | AllowanceWaysCard.kt:259 | WORKS | `clipboard.setPlainText(link)` + copied feedback | No (clipboard) |
| 72 | AllowanceWaysCard | عرّف غيرك بونيس (star row, exhausted only) | AllowanceWaysCard.kt:269 | WORKS | `StarPrompt.open` (mark + open repo) and `starred=true` hides the row | No (browser intent) |
| 73 | AllowanceWaysCard | عملت كده خلاص | AllowanceWaysCard.kt:274 | WORKS | `StarPrompt.markStarred` + hide row | Yes (ledger pure) |
| 74 | DataControls | رجوع (back arrow) | DataControlsScreen.kt:96 | WORKS | `onBack` → `safePopBackStack()` (`AppNavigation.kt:713`) | Yes (navigation) |
| 75 | DataControls | ساعد في تحسين نماذج الذكاء الاصطناعي بتاعة ونيس (row) | DataControlsScreen.kt:116 | DEAD | Handler: `if (signedIn && a != null) flip(!on) else if (!signedIn) onSignIn()`. Reachable dead state: `refresh()` on a 401 returns null (`NanoMuseCloud.kt:812–837`, key revoked / relay reset) → `account=null`, while the remembered `signedIn` stays true → row tap does nothing, no feedback; the initial `runCatching` refresh (`:64`) also swallows the failure so no error is shown | Yes (state logic) |
| 76 | DataControls | Improve Switch | DataControlsScreen.kt:118 | WORKS | `flip(it)` → `POST /v1/me/contribute`; disabled while busy / signed out / account null; success toast + error line | Partial (API fake) |
| 77 | DataControls | سياسة الخصوصية | DataControlsScreen.kt:154 | SERVER-WIREABLE | Opens `a.privacyUrl` when the relay sent one (field exists: `contribute.privacy_url` → `KEY_PRIVACY_URL`), but the built-in fallback `NanoMuseCloud.PRIVACY_URL` is `https://barnda.onegym.dpdns.org/wanees-relay.txt` (`NanoMuseCloud.kt:124`) — the relay-pointer text file, not a privacy page. Works only if our relay populates `privacy_url`; fallback target is wrong | No (browser intent) |
| 78 | DataControls | امسح السجل والمحادثات المحفوظة (row, only when relay holds data) | DataControlsScreen.kt:169 | WORKS | `confirmDelete=true` opens confirm dialog | Yes (state) |
| 79 | DataControls / delete dialog | حذف (confirm) | DataControlsScreen.kt:206 | WORKS | `DELETE /v1/me/samples` → deleted-counts notice + `refresh()`; errors shown | Partial (API fake) |
| 80 | DataControls / delete dialog | إلغاء | DataControlsScreen.kt:225 | WORKS | `confirmDelete=false` | Yes (state) |
| 81 | DataControls / delete dialog | (dismiss gesture) | DataControlsScreen.kt:200 | WORKS | `onDismissRequest` → `confirmDelete=false` | Yes (state) |
| 82 | DevicesSection | تقدر توصله من أجهزتك (row) | DevicesSection.kt:115 | WORKS | `turnOn(!enabled)` → `Hub.setEnabled` → `autoStart`/`stop` (hub socket + foreground service); on Android 13+ turning on requests `POST_NOTIFICATIONS` via activity-result launcher, denial shows hint Toast | No (permission + service) |
| 83 | DevicesSection | Join Switch | DevicesSection.kt:116 | WORKS | Same `turnOn(it)` path as row 82 | No (permission + service) |
| 84 | DevicesSection | خلي الأجهزة التانية تشغل الهاتف ده (row) | DevicesSection.kt:123 | WORKS | `Hub.setRemoteControl` persisted; gates remote actions in `HubActions` (`info` always answers) | Yes (pref + gate logic) |
| 85 | DevicesSection | Remote-control Switch | DevicesSection.kt:124 | WORKS | Same persisted toggle | Yes (pref + gate logic) |
| 86 | DevicesSection | اسم الهاتف ده (name row) | DevicesSection.kt:128 (clickable :214) | WORKS | `editName=true` opens rename dialog | Yes (state) |
| 87 | DevicesSection | Device row — اسأل الجهاز ده (online device, label = device name literal) | DevicesSection.kt:158 | WORKS | `onAsk(d)` → `HomeShell.prefill(nav, "@<name> ")` (`AppNavigation.kt:708`) — chat opens with mention typed. Latent branch: online + `onAsk==null` would no-op, but the sole caller always passes `onAsk` | Partial (navigation/prefill) |
| 88 | DevicesSection | Device row (offline device tap) | DevicesSection.kt:158 | WORKS | `forget=d` opens forget confirm dialog | Yes (state) |
| 89 | DevicesSection | لوحة الويب (row) | DevicesSection.kt:174 | WORKS | `copy(consoleUrl)` → clipboard + "copied" Toast; URL = relay base + `/app/` (`Hub.webConsoleUrl`) | No (clipboard) |
| 90 | DevicesSection | انسخ الرابط | DevicesSection.kt:175 | WORKS | Same `copy()` as row 89 | No (clipboard) |
| 91 | DevicesSection / forget dialog | انساه (confirm) | DevicesSection.kt:186 | DEAD | `Hub.forget(d.id)` → `client?.forget` → `runCatching { send(...) }` (`HubClient.kt:380`); `send` throws when the hub socket is down (`HubClient.kt:307`) and the throw is swallowed. Dialog closes unconditionally (`forget=null`), no local removal, no feedback — device stays listed until a relay `onDevices` frame arrives. Works only while the socket is up | Partial (socket fake) |
| 92 | DevicesSection / forget dialog | إلغاء (system string) | DevicesSection.kt:188 | WORKS | `forget=null` | Yes (state) |
| 93 | DevicesSection / forget dialog | (dismiss gesture) | DevicesSection.kt:182 | WORKS | `onDismissRequest` → `forget=null` | Yes (state) |
| 94 | DevicesSection / rename dialog | (name field, draft) | DevicesSection.kt:197 | WORKS | Typing state, capped at 60 chars | Yes (state) |
| 95 | DevicesSection / rename dialog | موافق (system OK) | DevicesSection.kt:199 | WORKS | `Hub.setName(draft)` → prefs + `client.rename` to hub; row re-reads `Hub.name` | Partial (hub fake) |
| 96 | DevicesSection / rename dialog | إلغاء (system string) | DevicesSection.kt:205 | WORKS | `editName=false`, draft discarded | Yes (state) |
| 97 | DevicesSection / rename dialog | (dismiss gesture) | DevicesSection.kt:195 | WORKS | `onDismissRequest` → `editName=false` | Yes (state) |
| 98 | SyncConversationsCard | مزامنة المحادثات بين أجهزتي (row) | SyncConversationsCard.kt:78 | WORKS | Signed in → `flip(!on)` → `ConversationSync.setEnabled` (relay state write; off = relay deletes synced store, on = `syncSoon` push/pull); signed out → `onSignIn` | Partial (sync engine fake) |
| 99 | SyncConversationsCard | Sync Switch | SyncConversationsCard.kt:79 | WORKS | Same `flip(it)`; disabled while busy / signed out; errors mapped via `describe` (401/unreachable) | Partial |
| 100 | SyncConversationsCard | زامن المحادثات الجانبية كمان (row, only when sync on) | SyncConversationsCard.kt:96 | WORKS | `ConversationSync.setSideChats(!sideChats)` → persisted; turning on triggers full-scope pull then push (`ConversationSync.kt:454`) | Partial |
| 101 | SyncConversationsCard | Side-chats Switch | SyncConversationsCard.kt:97 | WORKS | Same `setSideChats(it)` | Partial |
| 102 | SyncConversationsCard | امسح المحادثات المتزامنة (row, signed in only) | SyncConversationsCard.kt:110 | WORKS | `confirm=true` opens confirm dialog | Yes (state) |
| 103 | SyncConversationsCard / delete dialog | حذف (confirm) | SyncConversationsCard.kt:139 | WORKS | `ConversationSync.deleteSynced` → engine `wipe()` (relay store deleted; switch + local chats stay); notice/error shown | Partial |
| 104 | SyncConversationsCard / delete dialog | إلغاء | SyncConversationsCard.kt:155 | WORKS | `confirm=false` | Yes (state) |
| 105 | SyncConversationsCard / delete dialog | (dismiss gesture) | SyncConversationsCard.kt:133 | WORKS | `onDismissRequest` → `confirm=false` | Yes (state) |
| 106 | DeviceConversationPanel | محادثة على الجهاز ده | DeviceConversationPanel.kt:115 | WORKS | `choosingDevice=true` → `DeviceChatStartDialog` (devices filtered to non-web) | Yes (state) |
| 107 | DeviceConversationPanel | Chat rows (per device chat; label = device + first prompt literal) | DeviceConversationPanel.kt:119 | WORKS | `selected=id` opens the chat dialog; progress polling (`service.refresh` every 2.5s while target online) fills turns/events | Partial (hub fake) |
| 108 | DeviceConversationPanel / start dialog `[external def]` | Device rows (per device; label = device name literal + status) | DeviceChatStartDialog.kt:43 (wired DeviceConversationPanel.kt:126) | WORKS | `onDevice` → `service.create(target)` (validates device still on account) → row saved + selected → chat dialog opens. Note: offline / no-`task.status` devices are still tappable and create a chat whose Send stays disabled (status text in the row says why) | Partial (hub fake) |
| 109 | DeviceConversationPanel / start dialog `[external def]` | إلغاء (system string) | DeviceChatStartDialog.kt:57 | WORKS | `onDismiss` → `choosingDevice=false` | Yes (state) |
| 110 | DeviceConversationPanel / start dialog `[external def]` | (dismiss gesture) | DeviceChatStartDialog.kt:29 | WORKS | `onDismissRequest` → `onDismiss` | Yes (state) |
| 111 | DeviceConversationPanel / chat dialog | اسمح مرة واحدة (per approval event) | DeviceConversationPanel.kt:171 | WORKS | `service.approve(id, approval_id, true)` → `Hub.call(target, "approve", …)`; result surfaces via next `task.status` poll | Partial (hub fake) |
| 112 | DeviceConversationPanel / chat dialog | ارفض (per approval event) | DeviceConversationPanel.kt:171 | WORKS | `service.approve(id, approval_id, false)` → `Hub.call "approve"` | Partial (hub fake) |
| 113 | DeviceConversationPanel / chat dialog | رسالة لـ %1$s… (message field) | DeviceConversationPanel.kt:177 | WORKS | Typing updates `drafts[id]`; debounced autosave `service.saveDraft` (250ms, IO) persists per chat | Partial (store fake) |
| 114 | DeviceConversationPanel / chat dialog | إرسال | DeviceConversationPanel.kt:185 | WORKS | `saveDraft` + `service.send` → `Hub.call(device, "task", stream=true)` (15-min timeout), draft cleared if unchanged. Disabled unless: not sending, no pending turn, non-blank, and (text starts with `@` mention OR device online with `task.status` action and no `context_lost` turn). No on-screen reason when `task.status` is missing — see Flags | Partial (hub fake) |
| 115 | DeviceConversationPanel / chat dialog | إيقاف (only while a turn is pending) | DeviceConversationPanel.kt:200 | WORKS | `service.stop(id)` → `Hub.call(target, "stop", …)`; enabled only while target device online | Partial (hub fake) |
| 116 | DeviceConversationPanel / chat dialog | إلغاء (system string, close) | DeviceConversationPanel.kt:203 | WORKS | `closeChat()` saves draft (IO) then closes (`selected=""`, or `onClose` in route-only mode from `NanoMuseHome.kt:581`) | Partial |
| 117 | DeviceConversationPanel / chat dialog | (dismiss gesture) | DeviceConversationPanel.kt:149 | WORKS | `onDismissRequest` → `closeChat()` (draft saved) | Partial |
| 118 | OnboardingScreen (upstream) / Welcome | ابدأ | OnboardingScreen.kt:95 | DEAD | Handler is real (`onNext` → `step=1`) but the screen is unreachable: no caller, no route (see Route verification). First run uses `FirstRunSetupScreen` instead | Yes (state) |
| 119 | OnboardingScreen (upstream) / ApiKey | Provider type cards ×4 (Anthropic / Gemini / OpenAI / OpenRouter literals) | OnboardingScreen.kt:142 | DEAD | Unreachable screen (row 118). Handler would set `selectedType` and reset key state | Yes (state) |
| 120 | OnboardingScreen (upstream) / ApiKey | مفتاح API لـ %1$s (field) | OnboardingScreen.kt:160 | DEAD | Unreachable screen | Yes (state) |
| 121 | OnboardingScreen (upstream) / ApiKey | حفظ مفتاح API / تم الحفظ | OnboardingScreen.kt:171 | DEAD | Unreachable screen. Handler itself is real (`addInstance` + `saveApiKey` + built-in `addEntry`s) but never composed | Partial (repo fake) |
| 122 | OnboardingScreen (upstream) / ApiKey | تخطي | OnboardingScreen.kt:202 | DEAD | Unreachable screen (`onSkip` = `onComplete`) | Yes (navigation) |
| 123 | OnboardingScreen (upstream) / ApiKey | التالي | OnboardingScreen.kt:205 | DEAD | Unreachable screen (`onNext` → `step=2`, enabled after save) | Yes (state) |
| 124 | OnboardingScreen (upstream) / Models | ابحث في النماذج (field) | OnboardingScreen.kt:254 | DEAD | Unreachable screen | Yes (filter pure) |
| 125 | OnboardingScreen (upstream) / Models | Model rows (per model; label = model name literal) | OnboardingScreen.kt:287 | DEAD | Unreachable screen (toggle ≤3 selection) | Yes (state) |
| 126 | OnboardingScreen (upstream) / Models | تخطي | OnboardingScreen.kt:338 | DEAD | Unreachable screen (`onComplete`) | Yes (navigation) |
| 127 | OnboardingScreen (upstream) / Models | تم (%1$d/3) | OnboardingScreen.kt:342 | DEAD | Unreachable screen (would create "Default Models" group + set default + `onComplete`) | Partial (repo fake) |
| 128 | OnboardingModelSelection | رجوع (back arrow) | OnboardingModelSelectionScreen.kt:97 | WORKS | `onBack` → `safePopBackStack()` (route `ONBOARDING_MODELS`, `AppNavigation.kt:1626`) | Yes (navigation) |
| 129 | OnboardingModelSelection | تخطي | OnboardingModelSelectionScreen.kt:102 | WORKS | `onBack` without creating a group. From FirstRun MODELS this lands back on the MODELS page, whose own skip (row 146) advances — two-step skip, no trap | Yes (navigation) |
| 130 | OnboardingModelSelection | تصفية النماذج (field) | OnboardingModelSelectionScreen.kt:122 | WORKS | Live filter over model display name / id | Yes (filter pure) |
| 131 | OnboardingModelSelection | Model rows (per model; label = model name literal) | OnboardingModelSelectionScreen.kt:173 | WORKS | Toggle selection, max 3, numbered badges; disabled at cap unless already selected | Yes (state) |
| 132 | OnboardingModelSelection | تم (%1$d/3) | OnboardingModelSelectionScreen.kt:221 | WORKS | `addGroup("Default Models")` + sets `defaultPrimaryGroupId` if unset → `onBack`; FirstRun then advances (hasGroups). Disabled with zero selected. Flag: with zero model entries the screen shows a spinner forever (no retry/empty text) — escape is back/skip only; entry refresh (`refreshModels`, `:72`) failures are not surfaced | Partial (repo fake) |
| 133 | FirstRunSetup | الإعدادات (gear) | FirstRunSetup.kt:215 | WORKS | `onSettings` → `Routes.SETTINGS` (registered) | Yes (navigation) |
| 134 | FirstRunSetup / Welcome | سجّل دخولك (مجاناً) | FirstRunSetup.kt:266 (Page button :530) | WORKS | `onSignIn` → `ROUTE_CLOUD_SIGN_IN` (`NanoMuseHome.kt:571`) | Yes (navigation) |
| 135 | FirstRunSetup / Welcome | استخدم مفتاح API بتاعك بدل كده | FirstRunSetup.kt:268 (Page :538) | WORKS | `markSourceChosen` + `onAddProvider` → `Routes.ADD_PROVIDER` (registered). Source is marked chosen before a key exists; backing out without a provider returns to WELCOME (`stage()` first branch), so no trap | Yes (navigation + stage logic pure) |
| 136 | FirstRunSetup / Welcome | اعرف أكتر | FirstRunSetup.kt:270 (Page :554) | DEAD | Opens `PRIVACY_URL` = `NanoMuseCloud.PRIVACY_URL` = `https://barnda.onegym.dpdns.org/wanees-relay.txt` (`NanoMuseCloud.kt:124`) — the relay-pointer text file, not a privacy/learn-more page. Wrong target on the first-run welcome screen | No (browser intent) |
| 137 | FirstRunSetup / Welcome | مجاني ومفتوح المصدر وغير ربحي (notice card) | FirstRunSetup.kt:657 | WORKS | `ACTION_VIEW` to `NOTICE_URL` (nanomuse.cn/#open-source) — upstream site, see Flags | No (browser intent) |
| 138 | FirstRunSetup / Source | استخدم نموذج سحابة ونيس | FirstRunSetup.kt:294 | WORKS | `markSourceChosen` (persisted) → `stage()` advances to MODELS/HANDS/MEET | Yes (stage logic pure) |
| 139 | FirstRunSetup / Source | عندي مفتاح API خاص بيا | FirstRunSetup.kt:296 | WORKS | `markSourceChosen` + `Routes.ADD_PROVIDER` | Yes (navigation) |
| 140 | FirstRunSetup / Password | اعمل كلمة السر | FirstRunSetup.kt:329 | WORKS | Validates ≥8 + match inline → `POST /v1/auth/password` → `onDone` clears fresh-account flag → stage advances; relay errors shown | Partial (API fake; validation pure) |
| 141 | FirstRunSetup / Password | تخطى دلوقتي | FirstRunSetup.kt:346 | WORKS | `onDone` (skip; password settable later under Account, row 54) | Yes (stage logic pure) |
| 142 | FirstRunSetup / Password | كلمة سر جديدة (8 حروف أو أكتر) (field) | FirstRunSetup.kt:349 | WORKS | Typing state; typing clears error | Yes (state) |
| 143 | FirstRunSetup / Password | اعرض كلمة السر / اخفي كلمة السر (eye) | FirstRunSetup.kt:358 | WORKS | Toggles `show` for both fields | Yes (state) |
| 144 | FirstRunSetup / Password | كرر كلمة السر الجديدة (field) | FirstRunSetup.kt:370 | WORKS | Typing state; `isError` while non-empty and ≠ new password | Yes (state) |
| 145 | FirstRunSetup / Models | كمّل | FirstRunSetup.kt:397 | WORKS | `onSelectModels` → `Routes.ONBOARDING_MODELS` (registered) | Yes (navigation) |
| 146 | FirstRunSetup / Models | تخطى دلوقتي | FirstRunSetup.kt:399 | WORKS | `modelsSkipped=true` → HANDS stage. In-memory only (`remember`): relaunch with still no model group re-offers MODELS — skippable again, no trap | Yes (stage logic pure) |
| 147 | FirstRunSetup / Hands | شغّل / كمّل (primary) | FirstRunSetup.kt:427 | WORKS | All granted → `Hands.setEnabled(true)` + `onDone`; else opens the missing permission's settings page (accessibility first, then overlay). Real permission asks via system settings intents | No (system settings) |
| 148 | FirstRunSetup / Hands | تخطى دلوقتي (hidden once all granted) | FirstRunSetup.kt:435 | WORKS | `onDone` → `markHandsGuideSeen` persisted → MEET stage | Yes (stage logic pure) |
| 149 | FirstRunSetup / Hands | خدمة إمكانية الوصول (row, ظبط) | FirstRunSetup.kt:444 (Surface :618) | WORKS | `ACTION_ACCESSIBILITY_SETTINGS` (fallback `ACTION_SETTINGS`); row disabled with شغالة tick once granted; readiness re-read on `ON_RESUME` (`Hands.readiness`: service instance check) | No (system settings) |
| 150 | FirstRunSetup / Hands | العرض فوق التطبيقات التانية (row, ظبط) | FirstRunSetup.kt:453 (Surface :618) | WORKS | `ACTION_MANAGE_OVERLAY_PERMISSION` with package URI; disabled with مسموح tick once `Settings.canDrawOverlays` | No (system settings) |
| 151 | FirstRunSetup / Meet | ابدأ | FirstRunSetup.kt:466 | WORKS | `onStart` → `FirstRunSetup.markDone` (persisted) + `setupDone=true` → HOME phase / first conversation (`NanoMuseHome.kt:575`) | Yes (stage logic pure) |
| 152 | NamingCard | Name rows (per suggestion; label = suggested name literal) | NamingCard.kt:72 (clickable :92) | WORKS | `onPick(name)` → `ChatViewModel.nmPickName` → `FirstConversation.pick` (`applyName`, phase→NAMED) + `sendMessage(name)` as the user's message. Rows disable after a choice (card stays as record) | Partial (view-model fake) |
| 153 | NamingCard | حاجة تانية… | NamingCard.kt:76 (clickable :137) | WORKS | `onCustom` → composer `requestFocus` + keyboard show (`ChatScreen.kt:4315`); typed name flows through `FirstConversation.afterTurn` | No (focus/keyboard) |
| 154 | Feedback / ThumbsRow | رد كويس (thumb up) | FeedbackCards.kt:78 | WORKS | `TurnFeedback.vote("up")` → `ClientEvents.turnFeedback` → batched `POST /v1/events` (`turn.feedback`); re-tap retracts (`"none"`); icon fills + اتسجلت، شكرًا shows. Caveat: signed out, `ClientEvents.add` drops the event (`enabled()` = has API key) — local vote only, see Flags | Yes (vote logic pure; sender fakeable) |
| 155 | Feedback / ThumbsRow | رد مش كويس (thumb down) | FeedbackCards.kt:93 | WORKS | `vote("down")` + opens reason row; re-tap retracts vote and closes reasons. Same signed-out caveat as row 154 | Yes (vote logic pure) |
| 156 | Feedback / ThumbsRow | Reason pills ×5: غلط / مش مفيد / ما كانش المفروض يعمل ده / بطيء أوي / حاجة تانية | FeedbackCards.kt:117 (pill clickable :177) | WORKS | `vote("down", reason, keep=true)` → `turn.feedback` with reason code; closes reasons, shows thanks | Yes (pure) |
| 157 | Feedback / ThumbsRow | تخطي (reasons) | FeedbackCards.kt:123 | WORKS | `asking=false` — down vote already recorded without a reason | Yes (state) |
| 158 | Feedback / StopAskCard | Stop reason pills ×5: كان ماشي غلط / بطيء أوي / غيرت رأيي / كان خلص أصلًا / حاجة تانية | FeedbackCards.kt:158 (pill clickable :177) | WORKS | `TurnFeedback.answerStop(ask, reason)` → `ClientEvents.turnStopped` → `POST /v1/events`; card clears. Same signed-out caveat | Yes (pure) |
| 159 | Feedback / StopAskCard | تخطي | FeedbackCards.kt:160 | WORKS | `answerStop(ask, null)` → `turn.stopped` with `"skipped"`; card clears | Yes (pure) |

## Non-WORKS controls (full list)

| # | Control | Handler | Class | Why |
|---|---|---|---|---|
| 75 | DataControls improve row — ساعد في تحسين نماذج الذكاء الاصطناعي بتاعة ونيس | DataControlsScreen.kt:116 | DEAD | Silent no-op when `signedIn && account==null`; reachable after a 401 refresh (key revoked / relay reset) nulls the account while the remembered `signedIn` stays true. No feedback; the failed refresh is swallowed by `runCatching` (`:64`). The Switch beside it (row 76) is correctly disabled in that state — the row is not. |
| 77 | DataControls privacy link — سياسة الخصوصية | DataControlsScreen.kt:154 | SERVER-WIREABLE | Relay field `privacy_url` exists and is preferred, but the fallback constant `NanoMuseCloud.PRIVACY_URL` (`NanoMuseCloud.kt:124`) points at the relay-pointer `.txt` file. Needs our relay to populate `privacy_url` (or a real Wanees privacy URL constant). |
| 91 | Devices forget confirm — انساه | DevicesSection.kt:186 | DEAD | `Hub.forget` → `runCatching{send}` swallows the disconnected-socket throw; dialog closes, device remains, no feedback. Works only while the hub socket is up. Needs local removal + error surfacing, or disable while disconnected. |
| 118–127 | Entire upstream `OnboardingScreen` (10 controls: ابدأ, provider cards ×4, API-key field, حفظ مفتاح API, تخطي, التالي, search field, model rows, تخطي, تم) | OnboardingScreen.kt:95–342 | DEAD | Screen unreachable: no caller, no NavHost route. Superseded by `FirstRunSetupScreen` + `OnboardingModelSelectionScreen`. Delete the file (and its now-unused strings) or wire it — as-is it is dead weight that still compiles. |
| 136 | FirstRun Welcome learn-more — اعرف أكتر | FirstRunSetup.kt:270 | DEAD | Opens the relay-pointer `.txt` (`PRIVACY_URL`, `NanoMuseCloud.kt:124`) instead of a privacy/learn page, on the first screen a new user sees. Same wrong constant as row 77's fallback. |

## Flags and caveats on WORKS controls (owner attention)

1. **SMS sign-in cannot serve Egyptian numbers (rows 5, 9, 10, 14).** `SignInIdentifier.phoneOutsideMainland` blocks every non-mainland-China number before `POST /v1/auth/code` — a `+20…` number gets the "SMS region" error and a disabled submit; only e-mail + code or e-mail + password work. The Arabic identifier label honestly says "رقم موبايل من الصين القارية أو بريد إلكتروني". This is inherited nanoMuse policy (mainland SMS provider). For Wanees's Egyptian users the phone path is effectively closed until the relay gains an SMS route for +20 (or the guard is relaxed to let the relay decide). The controls work as coded; the product fit is the issue.
2. **Feedback is local-only when signed out (rows 154–159).** `ClientEvents.enabled()` requires a cloud API key; own-key/signed-out users see the thumb fill and "اتسجلت، شكرًا" but nothing reaches the relay (by design: "nothing goes out without an account"). If Wanees wants feedback from own-key users, it needs a signed-out channel (e.g. kernel-side collection) — today it silently drops.
3. **Upstream nanoMuse web targets (rows 15, 57, 58–60, 63, 137).** Learn-more, community notice, GitHub/issue links, own-key guide fallback, and the invite-link fallback (`https://nanomuse.cn/web/?invite=…` when the relay sends no `inviteUrl`) all point at nanoMuse's site/repo, not Wanees's. They open correctly; the branding/destination is upstream. The invite fallback is the riskiest: if our relay does not populate `inviteUrl`, shared links credit nobody.
4. **Device-chat Send can be permanently disabled without a stated reason (row 114).** When the target device lacks the `task.status` hub action, Send never enables and the dialog shows no explanation (the start dialog does label such devices). Also, offline devices remain tappable in the start dialog and create chats that cannot be sent to (row 108).
5. **Model-selection empty state spins forever (row 132).** Zero entries → indefinite spinner, no retry button, `refreshModels` failures swallowed. Back/Skip still escape.
6. **Sign-in server form has no collapse control (rows 13, 16–19).** Once opened (or auto-opened for a non-ours base), `RelayServerForm` stays open; `onClose` fires only on the back-to-ours success path. Sign-in below still works — cosmetic, not dead.
7. **Allowance "الأجهزة" from the account page duplicates the destination (row 69)** and **the devices-count row is a hidden refresh (row 24)** — both work, both are affordance smells.
8. **Local sign-out masks relay failure (row 40).** `signOut` swallows the `POST /v1/auth/sign-out` failure and always forgets locally — correct offline behavior, but the relay session can outlive the local sign-out with no signal to the user.
9. **DataControls stale sign-in state (rows 75–76).** `signedIn` is `remember`ed once; after a 401-driven local sign-out inside `refresh()`, the screen keeps showing signed-in UI (switch off/disabled, sync card signed-in). Fixing row 75 should include re-deriving `signedIn` after refresh.
10. **No SANDBOX-DEFERRED controls in this area.** Hands (rows 147–150) uses accessibility/overlay device tools; device chats (rows 106–117) run hub tasks on the target device under the server-brain model. Nothing here waits on the proot sandbox.

## Files audited (14)

- `io/github/nanomuse/ui/cloud/CloudSignInScreen.kt` (643 lines, incl. `RelayServerForm`, `ModeTab`)
- `io/github/nanomuse/ui/cloud/CloudAccountScreen.kt` (1166 lines, incl. `PasswordDialog`, `KeepChatsRow`, `InviteCard`, `CommunityNoticeCard`, `SegmentTab`)
- `io/github/nanomuse/ui/cloud/AllowanceWaysCard.kt` (351 lines, incl. `VendorRow`, `Way`)
- `io/github/nanomuse/ui/cloud/DataControlsScreen.kt` (229 lines)
- `io/github/nanomuse/ui/cloud/DevicesSection.kt` (243 lines, incl. `NameRow`)
- `io/github/nanomuse/ui/cloud/SyncConversationsCard.kt` (159 lines)
- `io/github/nanomuse/ui/cloud/DeviceConversationPanel.kt` (208 lines)
- `io/github/nanomuse/ui/cloud/DeviceConversationPresentation.kt` (13 lines — label/color helpers only, no controls)
- `com/openminis/app/ui/onboarding/OnboardingScreen.kt` (361 lines — unreachable, rows 118–127)
- `com/openminis/app/ui/onboarding/OnboardingModelSelectionScreen.kt` (241 lines)
- `io/github/nanomuse/ui/onboarding/FirstRunSetup.kt` (687 lines, incl. `Page`, `PermissionRow`, `NoticeCard`)
- `io/github/nanomuse/ui/onboarding/NamingCard.kt` (148 lines)
- `io/github/nanomuse/ui/feedback/FeedbackCards.kt` (202 lines, incl. `ReasonPill`)
- `io/github/nanomuse/ui/feedback/TurnFeedback.kt` (96 lines — no UI controls; traced as the feedback handlers' target)

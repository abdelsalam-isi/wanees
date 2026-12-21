# Slice 1 — Wanees rebrand + device permissions + full Arabic (2026-12-02 ~00:55 EET)

BUILD SUCCESSFUL. Final APK: `apk/wanees-0.1.0-slice1.apk`
(68,183,191 bytes, sha256
579414e591e1bb10e93f281a86e7a3e497c38f69bfaa996ae7dc404a94a8f01a).
Build recipe: `POPULATE_SKIP_SEED=1 python3 populate-maven.py 5`
(logs slice1-build3.log, slice1-build4.log). Backup of pre-slice files:
`backups/pre-slice1/` (real copies).

## Badging proof (aapt2 dump badging)

```
package: name='io.github.wanees.app' versionCode='1' versionName='0.1.0' compileSdkVersion='36'
minSdkVersion:'26'
targetSdkVersion:'35'
application-label:'Wanees'
application-label-ar:'ونيس'
application: label='Wanees' icon='res/mipmap-anydpi-v26/ic_launcher.xml'
native-code: 'arm64-v8a'
locales: ... 'ar' ... (ar present)
```

Resource dump confirms `string/app_name` (ar) = "ونيس", default = "Wanees".

## What changed

- `scripts/rebrand.py` rewritten as the Wanees stage (idempotent, `--check`
  clean, 0 files changed on re-run): APP_ID io.github.wanees.app, NAME Wanees
  with ونيس in values-ar, VERSION 0.1.0 code 1, SYSTEM_SCHEME wanees, FYG
  palette #D4AF37 on #0B0B0F (THEME_MAP, CHAT_MAP, GLOBAL_MAP replacing
  015CFB/58A6FF/0186FB), Soul default name ونيس, links to the relay pointer
  placeholder `https://barnda.onegym.dpdns.org/wanees-relay.txt` with
  `// Wanees: TODO-slice2` markers, cloud DEFAULT_BASE
  `https://wanees-relay.invalid` (unroutable until Slice 2, so no call
  reaches the nanoMuse cloud), Arabic-first defaults, permission set.
  Kotlin package, Gradle namespace and sandbox paths untouched.
- `scripts/gen-android-icons.py` adapted (FYG gold gradient #D4AF37 to
  #F0D98C, tile #0B0B0F in both skins) + new `assets/brand/wanees-mark.svg`
  (W mark). Vectors regenerated; 30 legacy PNGs rendered with PIL
  (Playwright absent; minSdk 26 uses the adaptive vectors anyway).
- 143 files edited by the rebrand run (all locales' strings + Kotlin
  literals), plus 23 Kotlin files where hardcoded English UI text moved to
  string resources, plus new `res/values-ar/strings.xml` and
  `res/values-ar/nm_strings.xml`, plus `res/xml/locales_config.xml` (ar
  added), plus AndroidManifest.xml (scheme + permissions).
- 35 new `nm_` keys for formerly hardcoded UI text (content descriptions,
  browser settings, loading, delete dialogs, storage warning), added to
  every locale (English text outside ar until translated there).

## Grep sweep

`grep nanoMuse|NanoMuse` over `res/values*/strings.xml` and
`res/values*/nm_strings.xml`: clean, except two Arabic strings naming the
on-device folder path `nanoMuse/avatar` (nm_avatar_export_done,
nm_avatar_footer). That path is a real folder name; house rules never rename
sandbox paths, so the literal stays and the rebrand script excludes it.
Code identifiers under `io.github.nanomuse.*` remain, as required.
The MinisSkills catalogue URL (github.com/OpenMinis/MinisSkills) remains as
a functional skills source, not branding.

## Arabic coverage (owner order: Slice 4 pulled into this build)

- Upstream strings: values 1756 keys, values-ar 1756 keys (full overlay,
  same key names).
- nm_ strings: values 1178 keys, values-ar 1178 keys (includes the 35 new
  keys). Counts match exactly.
- Placeholder parity validated programmatically for every string
  (0 mismatches). Arabic plurals carry all six CLDR quantities
  (zero/one/two/few/many/other). Weekdays and name suggestions localized.
- App name ونيس in values-ar. Arabic is the first-launch default
  (LocaleWrap + MainActivity default "ar", picker lists العربية first,
  locales_config declares ar); English stays selectable in Settings.
- Soul default name ونيس; onboarding and welcome copy rewritten in Arabic
  (server brain, phone hands, permission-first).
- Strings kept in English (47 total), all commands, placeholders, format
  patterns or proper nouns: MCP transports and form placeholders, Shizuku
  capability command names, provider format names (Chat Completions,
  Responses API, Azure OpenAI), URL/JSON labels, example URLs and model ids,
  SOUL, HTTP status format, example e-mail and relay hint. No user-facing
  sentence remains in English in resources.
- Hardcoded literals converted: 23 files (chat, settings, browser,
  sessions, sandbox, media). Remaining literals: clipboard labels, the "A"
  font-size glyph sample, and "math: $latex" screen-reader labels (math
  content itself), listed here plainly.
- Numbers stay Western (0-9) in Arabic copy.

## RTL check

- `android:supportsRtl="true"` in the manifest.
- Compose layouts use start/end throughout the main surfaces (chat,
  settings, sessions, onboarding). Search found no hardcoded left/right
  padding; Alignment.TopStart is start-aware and mirrors in RTL.
- Surfaces that stay LTR by nature: terminal and code blocks (code is LTR),
  web pages inside the browser (follow the page), math rendering.
- Not verified on a real device in this slice: visual mirroring of every
  screen. Owner phone proof (Slice 5) covers it.

## Permissions (aapt2 dump permissions, final APK)

73 lines total including the app's own ALARM and
DYNAMIC_RECEIVER_NOT_EXPORTED_PERMISSION. New in this slice, each with a
`<!-- Wanees: -->` manifest comment: READ_SMS, SEND_SMS, RECEIVE_SMS,
RECEIVE_MMS, RECEIVE_WAP_PUSH, READ_CELL_BROADCASTS, CALL_PHONE,
READ_CALL_LOG, WRITE_CALL_LOG, READ_PHONE_STATE, READ_PHONE_NUMBERS,
ANSWER_PHONE_CALLS, MANAGE_OWN_CALLS, PROCESS_OUTGOING_CALLS (maxSdk 28,
deprecated no-op after), GET_ACCOUNTS, READ_MEDIA_VIDEO, READ_MEDIA_AUDIO,
BODY_SENSORS, ACTIVITY_RECOGNITION, HIGH_SAMPLING_RATE_SENSORS,
BLUETOOTH_CONNECT, BLUETOOTH_SCAN, BLUETOOTH_ADVERTISE, BLUETOOTH +
BLUETOOTH_ADMIN (maxSdk 30), NFC, ACCESS_BACKGROUND_LOCATION, VIBRATE,
FLASHLIGHT, SET_WALLPAPER, EXPAND_STATUS_BAR, KILL_BACKGROUND_PROCESSES,
REORDER_TASKS, GET_TASKS, DISABLE_KEYGUARD, TURN_SCREEN_ON,
QUERY_ALL_PACKAGES, PACKAGE_USAGE_STATS. uses-feature required=false added
for telephony, bluetooth, nfc, accelerometer so install never blocks.

Skipped with reason: USE_SIP (needs a SIP stack, not trivial),
MANAGE_ACCOUNTS (removed from modern Android), READ_PROFILE/WRITE_PROFILE
(deprecated), REQUEST_COMPANION_PROFILE_WATCH (companion flows out of
scope).

### Wiring table (new permissions)

| Permission | Status |
|---|---|
| READ_MEDIA_VIDEO, READ_MEDIA_AUDIO | Wired: PhotosOffloadHandler reads MediaStore video/audio |
| QUERY_ALL_PACKAGES | Wired: HandsApps queries launchable apps. Play restricts this; sideload keeps it |
| READ_SMS, SEND_SMS, RECEIVE_SMS, RECEIVE_MMS, RECEIVE_WAP_PUSH, READ_CELL_BROADCASTS | Declared only: no SMS tool exists yet |
| CALL_PHONE, READ_CALL_LOG, WRITE_CALL_LOG, READ_PHONE_STATE, READ_PHONE_NUMBERS, ANSWER_PHONE_CALLS, MANAGE_OWN_CALLS, PROCESS_OUTGOING_CALLS | Declared only: no call tool exists yet |
| GET_ACCOUNTS | Declared only |
| BODY_SENSORS, ACTIVITY_RECOGNITION, HIGH_SAMPLING_RATE_SENSORS | Declared only: HealthManager is a Health Connect stub |
| BLUETOOTH_CONNECT/SCAN/ADVERTISE (+legacy), NFC | Declared only |
| ACCESS_BACKGROUND_LOCATION | Declared only: LocationOffloadHandler uses foreground location |
| VIBRATE, FLASHLIGHT, SET_WALLPAPER, EXPAND_STATUS_BAR, KILL_BACKGROUND_PROCESSES, REORDER_TASKS, GET_TASKS, DISABLE_KEYGUARD, TURN_SCREEN_ON | Declared only |
| PACKAGE_USAGE_STATS | Declared only: needs the Settings special-access grant screen when wired |

Pre-existing wiring kept: READ/WRITE_CONTACTS (ContactsOffloadHandler),
READ/WRITE_CALENDAR (CalendarOffloadHandler), fine/coarse location
(LocationOffloadHandler), media images (PhotosOffloadHandler).
Notification listener: MinisNotificationListenerService already exists and
stays (BIND_NOTIFICATION_LISTENER_SERVICE is its service permission).
Accessibility: MinisAccessibilityService already exists upstream; nothing
added in this slice. Owner Phase 1 is the Play-safe set, so any change to
the accessibility surface stays deferred and is reported here as-is.

## Left unverified (labeled)

- No on-device run in this slice: install, Arabic first launch, RTL visuals
  and permission prompts are proven at build/resource level only. Owner
  phone proof on the S26 Ultra is Slice 5.
- Cloud sign-in cannot work until Slice 2 replaces the placeholder relay
  base. The app builds and opens; account flows wait for our relay.
- iOS tree untouched (still nanoMuse identity); Android only in this slice.
- The W mark is new simple geometry in FYG colours; final brand art can
  replace assets/brand/wanees-mark.svg without code changes.

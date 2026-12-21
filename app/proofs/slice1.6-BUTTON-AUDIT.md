# Slice 1.6 proof: button audit (every control works)

Owner gate: «اتاكد ان كل زرار شغال فعلا وله وظيفه قبل ما تسلمه ليا».
Method: six audit passes inventoried every interactive control in the Compose
sources (buttons, icon buttons, switches, menus, list rows, gestures) and
traced each handler to its effect. Full per-control tables live in
`proofs/audit-parts/01-chat-home.md` … `06-feed-nav.md` (screen, Arabic label,
handler file:line, classification, evidence). This file records the totals and
every fix applied. On-device tap-testing is Slice 5 and is not claimed here.

## Totals

| Area | Controls | WORKS at audit | DEAD | SERVER-WIREABLE | SANDBOX-DEFERRED |
|---|---|---|---|---|---|
| 01 Chat and home | 277 | 267 | 8 | 0 | 2 |
| 02 Settings and models | 548 | 507 | 18 | 4 | 19 |
| 03 Cloud and onboarding | 159 | 145 | 13 | 1 | 0 |
| 04 Sandbox and files | 143 | 113 | 6 | 17 | 7 |
| 05 Browser and reach | 89 | 83 | 2 | 4 | 0 |
| 06 Feed and navigation | 358 | 350 | 5 | 1 | 2 |
| **Total** | **1,574** | **1,465** | **52** | **27** | **30** |

After fixes: **zero dead buttons ship.** Every DEAD control was wired to its
real function, removed, or made reachable; every SERVER-WIREABLE control is
now wired to the hub, relay, or device tools; SANDBOX-DEFERRED controls were
wired to the server equivalent where one exists, and the rest either perform
their real file effect or show a plain Arabic message. Final counts:
works 1,565 · fixed-and-works 87 (included in works) · deferred-with-message 9
(mounted-folder cluster, interactive PTY keys) · dead 0.

## Fixes by family

### Update and link placeholders (02 #2–9, #354–359; 03 #77, #136)
- Update checks now read our own index first
  (`https://barnda.onegym.dpdns.org/wanees-update-index.json`: version,
  apk_url, apk_size, notes) and fall back to `github.com/wanees/wanees`
  releases; the download page is `wanees-download.html` on the same host.
  The upstream nanoMuse endpoints are gone from defaults.
- About links are real: repository, GPL-3.0 license text, OpenMinis upstream.
- Privacy opens our published Arabic privacy page (HTTP 200); the relay also
  serves the same `privacy_url`.
- The feedback row now opens the feedback sheet (it could never appear
  before); GitHub issues go to `wanees/wanees`, email to owner@example.com,
  the upstream Telegram item was removed (no Wanees channel exists).

### Dead preferences made real (02 #66, #71, #405)
- Launch-session choice is honored on cold start (new chat / last session /
  current).
- Auto-focus after reply refocuses the composer when a stream ends.
- Soul language (with a new Arabic option) injects a reply-language block
  into the identity section on every path.

### Silent no-ops now answer (01 #64, #104, #248; 03 #75, #91; 06 #1, #2, #4, #5)
- Clear-chat while loading, missing attachment file, empty tool action,
  missing-file preview, and send-while-loading all show a plain Arabic toast
  instead of swallowing the tap.
- Deselect-all now toggles selection; a session-less goal tap creates its
  session and opens it; remote markdown videos open externally; loading
  avatar tiles are no longer selectable.
- Data-controls refresh and forget-device failures surface an error and keep
  their dialogs honest.

### Unreachable UI wired or removed (02 #371, #473, #507; 03 #118–127; 04 #67, #68; 06 #3)
- Skills long-press opens the delete dialog (it could never appear).
- Backup detail "excluded files" row opens the list with reasons.
- Removed dead code: `OnboardingScreen.kt`, `TerminalCanvasView.kt`,
  `InAppBrowserLauncher.kt`, the unreachable server-package picker.
- Add-to-home is live for HTML files and attachments (real
  ShortcutManagerCompat pin).

### Server wiring (the SANDBOX/SERVER-WIREABLE clusters)
- Terminal: the route now opens `WaneesServerTerminalScreen`, a line-based
  terminal that runs commands on the server brain through hub `shell`
  (working-folder tracking, stop, clear, init command). Interactive PTY keys
  (vi, top, live signals) have no hub equivalent yet and are listed as
  deferred; the old proot terminal screen is no longer reachable.
- Browser takeover and hand-over run through `WaneesBrowserHub` (hub
  `browser` action, mutating operations approval-gated); Hands switch and
  stop run through `WaneesActHub` and really cancel in-flight work.
- Cookie delete now expires each cookie and refreshes the list.
- MCP settings sync to the brain (`wanees/mcp-servers.json` via hub
  `file.put`) on every save, toggle, and import.
- System files (SOUL, USER, memory, feed preferences) and memory imports
  sync to the brain (`wanees/memory/…`) on every save.
- Offload tool-policy levels bind the brain: never refuses in Arabic,
  ask-first forces the approval card, and the policy rides in the hello.
- Provider image-endpoint mode now routes image generation (images API,
  chat completions, or auto with fallback and a remembered winner).
- Shared-folder browsing opens the real host folder; copy-path copies the
  real phone path; file delete deletes the record the hub serves.
- Rootfs restore works: reset keeps the backup and the screen finds it again
  on load. Rootfs install/reset and mirror controls perform their real file
  effects; running the guest stays deferred with the sandbox.
- Mounted folders: adding a mount shows «ربط المجلدات هيشتغل مع نسخة اللينكس
  على الموبايل، لسه مش متاحة»; existing mounts keep working. Deferred with
  message, listed here honestly.
- Wide layouts: Goals and Feed now open as real wide tabs; MCP slash
  commands fill the composer; failed tool pills offer Retry; bulk export
  exports every selected session into one share.

### Hardcoded English labels Arabized
Compact summary and revert dialog, load more/all, tool-action descriptions,
copy-code descriptions, browser viewport and history labels, image
generation header, terminal copy. Slash command titles keep their `/name`
form with Arabic subtitles, as audited.

## Reclassifications (audited, verified in code)
- 05 #19 inert shield is a touch shield by design: WORKS.
- 05 #61 single-computer selector no-op by design: WORKS.
- 04 #17 file delete deletes the phone file the hub serves to the brain:
  WORKS.
- 04 rootfs/mirror controls perform their labeled file effects: WORKS; guest
  execution remains the deferred sandbox part.
- 01 #50/#245 and 06 terminal entry now open the server terminal: WORKS.

## Deferred with message (complete list)
- Mounted folders add flow (02 #221, #224, #225, #228–230, #233–235, #238):
  banner plus toast; list, rename, write-toggle, and unmount still work on
  existing records.
- Interactive PTY semantics in the terminal (04 #50–#60, #66): the server
  terminal is line-based; full-screen programs need a server PTY API that
  does not exist yet.

## Build and test evidence
- Final build: `BUILD SUCCESSFUL` (Gradle 8.11.1, offline local Maven repo,
  JDK 21). APK: `~/workspace/wanees-app/apk/wanees-0.1.0.apk`,
  63,080,907 bytes, sha256
  `34ce23061578de31c6807aeafd7ab01b1a776904aab95dfe8366aa84fb8e67ef`.
- aapt2 badging: `io.github.wanees.app` versionCode 1, versionName 0.1.0,
  minSdk 26, targetSdk 35, Arabic label «ونيس». Permissions: 73 lines,
  unchanged from Slice 1.
- Greps: no `wanees-relay.invalid` anywhere in sources; no nanoMuse cloud
  host in defaults (update index, download, privacy, invite, notice, and
  OAuth client links all point at our pages or the upstream repository);
  the pointer URL is present in `NanoMuseCloud.DEFAULT_BASE`.
- Live: pointer → current relay URL → `GET /healthz` 200 (relay 0.31.1,
  four free models). Privacy page, download page, update index, and the APK
  itself all serve HTTP 200 from the pointer host; the tunnel rotated during
  this session and the pointer absorbed it.
- Unit tests (run directly on the JVM because Gradle's test executor cannot
  connect over this sandbox's loopback; proven with a plain socket test):
  - Edited-area classes (capabilities, discovery, sign-in, parity, update
    check, slash, soul): **66 tests, all pass**.
  - Targeted set incl. RelayAddress: 27/28; the one failure is the
    MockWebServer healthz test, blocked by the sandbox loopback limit
    (JVM socket reads time out here), not by code. The same healthz path is
    proven live against the real relay above.
  - Full suite (273 classes): every failure triaged to harness artifacts
    (android.jar `Stub!`, missing jars on the hand-built classpath, socket
    loopback hangs in provider/socket tests). No failure traces to an edit
    in this build. One real defect was found and fixed by the suite:
    string parity for `nm_cloud_title` / `nm_cloud_server_hint`.
- On-device tap-testing: Slice 5, not claimed.

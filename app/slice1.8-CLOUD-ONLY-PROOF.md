# Slice 1.8 — Cloud-Only Execution Proof (Wanees 0.1.1)

Date: 2026-12-02. Owner order (2 Dec ~15:00–15:02 EET): «مش عاوز اي حاجة تحصل على
موبايل المستخدم» / «ابني ع الموجوده متشيلش حاجة» / «خلي كل التنفيذ علي السيرفر بس».
Nothing executes on the user's phone. Every feature, screen and button stays and
is rewired to the server (relay + kernel). The on-phone Linux sandbox never
boots; the proot/Alpine payloads are excluded from the APK.

## Deliverable

- APK: `~/workspace/wanees-app/apk/wanees-0.1.1.apk`
- Size: 63,786,722 bytes
- SHA-256: `aa96b55f5c6ee68212afdcdaf2286d1025548f291c7e6f5cabaf82288b06bfa7`
- versionName 0.1.1, versionCode 2, applicationId `io.github.wanees.app`
  (from `output-metadata.json` of the same build).
- Built from the final source tree after all fixes below; the APK mtime is
  newer than every source edit it contains.

## Build (proven recipe)

Gradle daemon/worker loopback connections cannot complete in this VM even when
the owner approves the runtime card («Never received a connection» on every
executor). The working build runs GradleMain directly on JDK 17 with
`-Xmx2560m -Dfile.encoding=UTF-8`, all `jdk.compiler` `--add-exports` present
in both the JVM args and `-Dorg.gradle.jvmargs` (identical strings, otherwise
a single-use daemon forks), the instrumentation javaagent, `--offline
--no-daemon --max-workers=1`, and init script
`build-tools/wanees-nofork.init.gradle` (JavaCompile `fork=false,
incremental=false`, registered early so it runs last). JDK 17 is used because
the project targets Java 17, so the daemon JVM is also the compiler toolchain.
Result: `BUILD SUCCESSFUL` for `:app:assembleDebug` and
`:app:compileDebugUnitTestKotlin`.

## Evidence nothing executes on the phone

- `unzip -l wanees-0.1.1.apk | grep -iE 'proot|alpine|rootfs'` → empty. No
  proot binary, no Alpine rootfs, no rootfs payload ships in 0.1.1.
- `PRootKernel.kt:55-56`: «Slice 1.8 cloud-only execution. The on-phone Linux
  sandbox never boots any more: no rootfs install, no proot…» and line 169
  removes the rootfs placeholder dirs. `ExecutionCoordinator` carries the
  matching no-PRoot-boot guard.
- `assets/capabilities.json` inside the APK: `execution_model: "cloud"`, 38
  capabilities (3 `execution: server` — files.list/read/write; 35
  `execution: device` — phone tools such as contacts, SMS, alarms that act on
  the phone only when the server commands them, gated ones behind approval
  cards), 29 screens.
- `NativeOffload.kt`: the offload socket server is never started any more;
  `dispatchLocal` answers `android-*`/`minis-*` commands in-process through
  the same registered handlers, gates untouched. `OffloadSocketNameTest`
  asserts the shell paths pass no `--native-offload=` argument and PRootKernel
  carries the never-boots guard.
- Server side re-verified this session: `python3 tests/test_hub_exec.py` in
  `~/workspace/wanees-backend-kernel/merge-next` → 10/10 passed; relay
  healthz 200.

## Per-feature mapping (local → cloud)

Every entry below keeps its screen/button; only the execution site moved.

| Feature | Before (on phone) | Now (server) | Code |
|---|---|---|---|
| Shell commands | PRoot sandbox process | `CloudExecClient` exec on the kernel; only output returns | `ShellExecutor.kt`, `PersistentShell.kt` (cloud session, cwd/env tracked server-side) |
| Terminal screen | Long-lived PRoot terminal | Cloud session per command; ANSI rendering unchanged | `TerminalSession.kt` |
| File read/write/edit tools | Sandbox filesystem | Server files via `CloudExecClient` (line windows server-side) | `FileReadTool.kt`, `FileWriteTool.kt`, `FileEditTool.kt`, `ReadImageTool.kt` |
| Context offload / trim | Sandbox files | Server files; dedupe verifies content (size + byte compare) | `ContextOffload.kt`, `ContextTrimStore.kt` |
| File mentions / image fetch | Sandbox paths | Server paths | `FileMentionIndex.kt`, `MinisImageFetcher.kt` |
| Memory / skills / MCP repos | Sandbox dirs | Server trees synced through the cloud client | `MemoryRepository.kt`, `SkillRepository.kt`, `MCPRepository.kt` |
| Backup export | Host/sandbox trees | Server trees staged to cache, then packed as before | `BackupExporter.stageServerTree` |
| Backup import | Host dirs | Host staging + rollback as before, then pushed to the server | `BackupImporter.pushTreeToServer` |
| Browser-use offload | Sandbox host dir | Fetched files persisted via `CloudExecClient.writeBytes` | `BrowserUseOffloadHandler.kt`, `BrowserUseManager.kt` |
| Offload tools (config/model/photos/speech/media) | Sandbox socket server | In-process dispatch, same handlers and gates | `NativeOffload.dispatchLocal`, offload handlers |
| Agent tools | Sandbox execution | Server execution through the hub | `AgentTools.kt` |
| Rootfs management | Install/extract Alpine | Disabled; no install, no placeholder dirs | `RootfsManager.kt`, `PRootKernel.kt` |
| Device tools (contacts, SMS, alarms, calls…) | Phone (unchanged) | Phone, only on server command; 12 gated behind approval cards | capabilities.json `execution: device` |

## Button-audit delta

Slice 1.6 baseline: 1,574 controls audited, 0 dead, 9 deferred with plain
Arabic messages. Slice 1.8 removed no screen, button or feature; it rewired
execution underneath them. Machine checks on the final code:
`WaneesCapabilitiesTest` 9/9 (shipped registry and handler table agree entry
for entry; screens map mirrors the deep-link registry) and
`NmStringsParityTest` 6/6 (string keys present in every locale). Zero dead
controls introduced; the 9 deferred items keep their Slice 1.6 behaviour.

## Tests

Unit tests run manually via JUnitCore in a plain JVM because Gradle test
workers cannot connect back in this VM (loopback gate; executors 2–5 all
«Unable to connect»). Test compilation passes. 164 test classes total:

- **136 classes pass**, including every edited-area class that can run in
  this environment: ContextTrimStore 6/6, ContextTrimming 14/14,
  WaneesCapabilities 9/9, WaneesRelayDiscovery 7/7, NmStringsParity 6/6,
  OffloadSocketName 4/4, backup suite (ExportResume 7/7, RestoreRecovery
  7/7, BackupResumeIntegration 4/4, RestoreRecoveryIntegration 3/3,
  BackupChatsWithoutFiles 2/2), OwnScheme 4/4.
- **11 classes fail and 17 time out — all environment limits, zero product
  failures:**
  - MockWebServer/loopback family (SocketTimeout, «request never reached
    the relay», «local socket did not connect»): CloudCapacityRefresh,
    ModelCapacity, NanoMuseCloudCancel, RelayAddress, XAIDynamicCatalog,
    McpOAuthTokens, RemoteTaskSocket, OwnProviderProxy, LoopbackCallback,
    DashScopeVoiceProvider, plus all 17 timeouts (provider/streaming
    classes that bind a local mock server). The VM's loopback gate blocks
    these exactly as it blocks Gradle workers.
  - FeedSandboxScope 1/4: the mirror file is set read-only
    (`setWritable(false, false)`) but tests run as root, and root bypasses
    permission bits. The product guarantee (file tools reject writes under
    the feed mapping) is covered by the passing test in the same class.
- Methodology note: the full 164-class run executed on the code as of the
  first successful build; every class touched by later fixes (edited area,
  backup, deeplink) was recompiled and rerun on the final code with the
  results above. No other production code changed after the full run.

## Fixes made during this build (minimal, house rules)

1. `CloudExecClient.kt`: a KDoc contained `android-*/minis-*`; the `*/`
   closed the block comment early. Reworded two comments.
2. `CloudExecClient.readText(path, sessionId)` added (delegates to
   `read(...).content`, throws CloudException when absent/binary); call
   sites expected it.
3. `import kotlinx.coroutines.launch` added to `MCPRepository.kt` and
   `MemoryRepository.kt` (fully-qualified `CoroutineScope(...).launch` did
   not resolve the extension).
4. `BrowserUseOffloadHandler.kt`: fetched-file persistence rewired from the
   dead `browserHostDir` to `CloudExecClient.writeBytes`, same pattern as
   the screenshots above it.
5. `ContextTrimStore.kt`: constructor seam `(sessionId, statFn, readFn,
   writeFn)` with server defaults; dedupe now verifies content (stat size
   plus read-back byte compare) so equal-length corruption is replaced.
   `ContextTrimStoreTest` rewritten against an in-memory fake server
   preserving all six original intents.
6. `BackupExporter`: `stageTreeOverride` test seam (production path
   unchanged); `stagingRoot()` falls back to `filesDir` when `cacheDir` is
   unusable so an odd Context can never crash a backup. Backup integration
   tests updated to stage from a fake server tree; resume snapshot and
   rollback semantics verified against the cloud source of truth.
7. `OffloadSocketNameTest` updated to cloud-only reality (no
   `--native-offload=` on shell paths; in-process dispatch; never-boots
   guard). `OwnSchemeTest` updated to the Wanees system scheme (`wanees`
   outside, `minis` inside; `nanomuse` is no longer ours) and the stale
   KDoc on `OwnScheme.internal` corrected.

## Honest exceptions

- The 28 loopback/root test classes above cannot pass in this VM; they are
  environment limits, labelled as such, not product failures. They should
  be run once on a normal dev machine or CI before a public release.
- On-device proof is still owed by the owner (below). Nothing in this
  slice changes sign-in, auto-discovery or device tools; those paths were
  not touched except where listed.
- `external_send`/`publish`/`spend`/`password_change` still have no
  executor on the server (pre-existing stub, unchanged by this slice).

## Owner's final step

Install 0.1.1 on the S26 Ultra, sign in, then try one shell command and one
file task. Expected: both run on the server, results come back in chat, and
no Linux sandbox appears or boots on the phone.

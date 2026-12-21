# Slice 1.8 — build finish runbook (blocked on one approval tap)

State verified 2026-12-02 ~14:15 UTC:
- Server side DONE and re-verified: `python3 tests/test_hub_exec.py` in
  `~/workspace/wanees-backend-kernel/merge-next` → 10/10 passed; hub service
  running; relay healthz 200.
- App rewiring DONE in `~/workspace/wanees-app/android/src/android`:
  CloudExecClient.kt + WaneesServerTerminalScreen.kt (new files),
  ExecutionCoordinator "no PRoot boot", PRootKernel cloud-only, PersistentShell
  rewritten as a cloud session, capabilities.json (38 capabilities: 3 server
  execution + 35 device tools; 29 screens), nm_strings in all locales,
  versionName 0.1.1 / versionCode 2.
- APK payload exclusions in app/build.gradle.kts: proot-aarch64,
  alpine-minirootfs.tar(.gz), libproot-loader.so, libproot-loader32.so.
- Write probe passed (EPERM gate open at probe time).

## The blocker
Gradle 8.11.1 forks a single-use daemon even with --no-daemon (JVM settings
honouring), and the client→daemon loopback TCP connection needs the owner's
approval card ("Direct connection to ::ffff:127.0.0.1", port rotates each
run). Three build attempts (13:45, 13:55, 14:00 UTC) plus one debug run all
died when the card expired unanswered. Two loopback cards and one Gmail card
were stacked pending at 14:00 UTC, which may have hidden the right one.

## Finish steps (owner taps approve on the local-connection card as the build starts)
1. Build:
   cd ~/workspace/wanees-app/android/src/android
   export JAVA_HOME=~/workspace/tools/jdk-21 ANDROID_HOME=~/workspace/tools/android-sdk ANDROID_SDK_ROOT=~/workspace/tools/android-sdk GRADLE_USER_HOME=~/workspace/tools/gradle-home GRADLE_OPTS="-Xmx2560m -Dfile.encoding=UTF-8"
   ~/workspace/tools/gradle-8.11.1/bin/gradle :app:assembleDebug --offline --no-daemon --max-workers=1 --console=plain -Dorg.gradle.jvmargs="-Xmx2560m -Dfile.encoding=UTF-8"
   (Owner: approve the "Direct connection to ::ffff:127.0.0.1" card immediately; fix compile errors if any, house rules apply.)
2. Unit tests:
   ~/workspace/tools/gradle-8.11.1/bin/gradle :app:testDebugUnitTest --tests 'io.github.nanomuse.*' --tests 'com.openminis.app.provider.*' --tests 'com.openminis.app.sandbox.*' --offline --no-daemon --console=plain
   (Known MockWebServer loopback failure from Slice 1.6 is a sandbox limit; label it.)
3. Copy APK: app/build/outputs/apk/debug/app-debug.apk → ~/workspace/wanees-app/apk/wanees-0.1.1.apk; record size + sha256.
4. Verify APK: unzip -l | grep -iE 'proot|alpine|rootfs' must be empty; check output-metadata.json shows 0.1.1/code 2.
5. Write ~/workspace/wanees-app/slice1.8-CLOUD-ONLY-PROOF.md (per-feature mapping, no-on-phone-execution evidence, button-audit delta, build+test results, honest exceptions).
6. Owner final step: install 0.1.1, sign in, run one shell command + one file task.

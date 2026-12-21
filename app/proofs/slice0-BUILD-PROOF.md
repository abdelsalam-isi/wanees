# Slice 0 — stock build proof (2026-12-01 ~23:58 EET)

BUILD SUCCESSFUL. `app-debug.apk` 60M at
`android/src/android/app/build/outputs/apk/debug/app-debug.apk`.
aapt2 badging: package io.github.nanomuse.app, versionCode 52, versionName
1.0.9, compileSdk 36, minSdk 26, targetSdk 35.

## What it took (environment facts, do not re-litigate)

- VM JVM cannot reach Maven hosts (egress proxy resets Java TLS; curl/Go
  work). All Gradle deps (~1,300 artifacts) fetched by
  `populate-maven.py` into local file repo `~/workspace/tools/local-maven`
  (curl). settings.gradle.kts: local repo first (// Wanees: markers).
- Gradle 8.11.1 direct binary (wrapper download fails from Java); JDK 21;
  NDK r27c; CMake 3.22.1; build-tools 34+35; platform 36.
- rclone.aar built with gomobile (GOSUMDB=off + go mod download warm-up).
- Gradle 8.11.1 masks resolution failures as an NPE
  (ModuleVersionResolveException.getMessage) — real causes found via
  `--debug` greps + `:app:dependencies` FAILED lines. Configs that matter:
  debugRuntime/Compile/UnitTest classpaths + ksp + kotlinCompilerClasspath
  + kspPluginClasspath + kotlinCompilerPluginClasspath.
- flatDir rclone module fails offline in detached (KSP) configs →
  converted to `implementation(files("libs/rclone.aar"))` (// Wanees:).
- Kotlin compile OOM at 1536m daemon heap; separate-daemon churn under
  memory pressure. Winning config: Gradle -Xmx2560m +
  kotlin.compiler.execution.strategy=in-process, --max-workers=1.
- Detached build processes die on service restarts; relaunch with
  POPULATE_SKIP_SEED=1 (seed walk is the slow part; downloads persist).
- Server-brain build: no proot/alpine payload assets (owner decision);
  jniLibs ship libproot-loader.so only. APK installs; sandbox features
  stay off until payload added on owner's word.

## Next

Slice 1 rebrand (owner approved via collaborator 1 Dec ~22:47):
io.github.wanees.app, ونيس/Wanees, v0.1.0 code 1, wanees:// scheme,
FYG palette #D4AF37 on #0B0B0F, Soul default name ونيس, our links,
gen icons, rebuild + badging proof.

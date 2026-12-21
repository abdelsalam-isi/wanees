# Wanees Android app — build

Minimal native Kotlin client of the Wanees kernel hub (device API in
`merge-next/wanees/device_api.py`). No AndroidX/Compose/OkHttp: HTTP via
`HttpURLConnection`, JSON via `org.json` — the only dependency is the
Kotlin stdlib.

## Requirements

- JDK 17
- Android SDK with platform `android-35` and build-tools `35.0.0`
  (`compileSdk = 35`, `minSdk = 26`, `targetSdk = 35`)
- Gradle 8.9+ on PATH, or generate the wrapper (below)
- On this VM, dependency downloads go through the egress proxy —
  `gradle.properties` already carries the proxy systemProps.

> Toolchain provisioning was blocked in the authoring run (see the
> coordinator report); the steps below assume the toolchain exists.

## Build the debug APK (sideloadable)

```sh
cd ~/workspace/wanees-backend-kernel/apk-build/wanees-app

# one-time: generate the wrapper jar (needs a system Gradle 8.9+)
gradle wrapper --gradle-version 8.9

# build
./gradlew assembleDebug

# verify
APK=app/build/outputs/apk/debug/app-debug.apk
$ANDROID_HOME/build-tools/35.0.0/apksigner verify --verbose "$APK"
$ANDROID_HOME/build-tools/35.0.0/aapt dump badging "$APK" | head -5
ls -lh "$APK"

# deliver
mkdir -p ~/workspace/wanees-backend-kernel/apk
cp "$APK" ~/workspace/wanees-backend-kernel/apk/wanees-0.1.0.apk
```

Expected badging: `package: name='com.wanees.app' versionCode='1'
versionName='0.1.0'`, launchable activity `com.wanees.app.MainActivity`.

## Before building: server URL

`MainActivity.defaultServer` is prefilled with the tunnel URL at
authoring time (`https://example-tunnel.invalid`). The
localhost.run hostname rotates — re-read the current one from
`~/workspace/wanees-backend-kernel/merge/data/ingress-watchdog.json`
(`tunnel_url`) and update `defaultServer` if it changed. The owner can
also edit the URL in the app's Settings screen after any rotation.

## Server side (must be live for the app to work)

The app talks to the device API mounted on the webhook door (:3102):

- `merge-next/wanees/device_api.py` (new) — bearer-authenticated handlers
- `merge-next/whatsapp/webhook_server.py` — additive `/api/device/*`
  and `/api/pair/redeem` routes; WhatsApp `/webhook` untouched

These ride the merge-next flip. Staging proof (17/17 PASS, real HTTP):
`apk-build/proofs/run_device_api_proof.py` →
`apk-build/proofs/evidence-device-api.json`.

Pairing: owner creates a code from the dashboard (`POST /api/pair/start`,
owner session) and reads the 8-char code to the phone; the app redeems
it once for a bearer token (revocable per device from the dashboard).

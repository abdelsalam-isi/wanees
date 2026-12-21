#!/bin/bash
set -euo pipefail
export https_proxy=http://198.19.0.1:3128 http_proxy=http://198.19.0.1:3128
export NO_PROXY=localhost,127.0.0.1 no_proxy=localhost,127.0.0.1
export JAVA_HOME="$HOME/workspace/tools/jdk-17"
export ANDROID_HOME="$HOME/workspace/tools/android-sdk"
export PATH="$JAVA_HOME/bin:$HOME/workspace/tools/gradle-8.9/bin:$PATH"
export GRADLE_USER_HOME="$HOME/workspace/tools/gradle-home"
mkdir -p "$GRADLE_USER_HOME"
cd "$HOME/workspace/wanees-backend-kernel/apk-build/wanees-app"
# Refresh the prefilled server URL from the live watchdog state (tunnel rotates).
TUNNEL_URL=$(python3 -c "import json; print(json.load(open('$HOME/workspace/wanees-backend-kernel/merge-next/data/ingress-watchdog.json'))['tunnel_url'])")
sed -i "s|private val defaultServer = \".*\"|private val defaultServer = \"$TUNNEL_URL\"|" app/src/main/java/com/wanees/app/MainActivity.kt
echo "defaultServer -> $TUNNEL_URL"
gradle wrapper --gradle-version 8.9 --no-daemon
./gradlew assembleDebug --console=plain --no-daemon
APK=app/build/outputs/apk/debug/app-debug.apk
echo "=== Verify ==="
"$ANDROID_HOME/build-tools/35.0.0/apksigner" verify --verbose "$APK"
"$ANDROID_HOME/build-tools/35.0.0/aapt" dump badging "$APK" | head -5
ls -lh "$APK"
mkdir -p "$HOME/workspace/wanees-backend-kernel/apk"
cp "$APK" "$HOME/workspace/wanees-backend-kernel/apk/wanees-0.1.0.apk"
echo "APK_DONE"

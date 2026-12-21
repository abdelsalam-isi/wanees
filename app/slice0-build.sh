#!/bin/bash
# Slice 0': rclone.aar + stock assembleDebug (arm64, server-brain build:
# no on-phone proot payload). Clean logs: versions/sizes only.
set -euo pipefail
export https_proxy=http://198.19.0.1:3128 http_proxy=http://198.19.0.1:3128
export NO_PROXY=localhost,127.0.0.1 no_proxy=localhost,127.0.0.1
TOOLS="$HOME/workspace/tools"
export JAVA_HOME="$TOOLS/jdk-21"
export ANDROID_HOME="$TOOLS/android-sdk"
export ANDROID_SDK_ROOT="$ANDROID_HOME"
export ANDROID_NDK_HOME="$ANDROID_HOME/ndk/27.2.12479018"
export GOROOT="$TOOLS/go"
export GOPATH="$TOOLS/gopath"
export PATH="$JAVA_HOME/bin:$GOROOT/bin:$GOPATH/bin:$PATH"
export GRADLE_USER_HOME="$TOOLS/gradle-home"
export GRADLE_OPTS="-Djava.net.preferIPv4Stack=true -Dhttp.proxyHost=198.19.0.1 -Dhttp.proxyPort=3128 -Dhttps.proxyHost=198.19.0.1 -Dhttps.proxyPort=3128 -Dhttp.nonProxyHosts=localhost|127.0.0.1 -Dhttps.nonProxyHosts=localhost|127.0.0.1"
export GOSUMDB=off GOFLAGS=-mod=mod
APP="$HOME/workspace/wanees-app"
mkdir -p "$GOPATH/bin"

echo "=== gomobile ==="
if [ ! -x "$GOPATH/bin/gomobile" ]; then
  go install golang.org/x/mobile/cmd/gomobile@latest
  go install golang.org/x/mobile/cmd/gobind@latest
  gomobile init
fi
gomobile version 2>/dev/null || echo "gomobile present"

echo "=== rclone.aar ==="
if [ ! -f "$APP/android/src/android/app/libs/rclone.aar" ]; then
  (cd "$APP/android" && bash deps/build_rclone_android.sh)
  mkdir -p "$APP/android/src/android/app/libs"
  cp "$APP/android/deps/build/rclone/rclone.aar" "$APP/android/src/android/app/libs/rclone.aar"
fi
ls -lh "$APP/android/src/android/app/libs/rclone.aar"

echo "=== gradle assembleDebug ==="
cd "$APP/android/src/android"
"$TOOLS/gradle-8.11.1/bin/gradle" :app:assembleDebug --console=plain --no-daemon \
  -Dorg.gradle.jvmargs="-Xmx1536m -Djava.net.preferIPv4Stack=true -Dfile.encoding=UTF-8" \
  -Pkotlin.daemon.jvmargs="-Xmx1536m" \
  --max-workers=1 2>&1 | tail -30

echo "=== verify ==="
APK="$APP/android/src/android/app/build/outputs/apk/debug/app-debug.apk"
ls -lh "$APK"
"$ANDROID_HOME/build-tools/35.0.0/aapt" dump badging "$APK" | head -8
"$ANDROID_HOME/build-tools/35.0.0/apksigner" verify "$APK" && echo "signature OK"
echo "SLICE0_DONE"

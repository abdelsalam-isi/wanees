#!/bin/bash
set -euo pipefail
export https_proxy=http://198.19.0.1:3128 http_proxy=http://198.19.0.1:3128
TOOLS="$HOME/workspace/tools"
mkdir -p "$TOOLS"
cd "$TOOLS"

echo "=== JDK 17 (Temurin) ==="
if [ ! -x "$TOOLS/jdk-17/bin/java" ]; then
  curl -sL -o jdk17.tar.gz "https://api.adoptium.net/v3/binary/latest/17/ga/linux/x64/jdk/hotspot/normal/eclipse"
  mkdir -p jdk-17 && tar -xzf jdk17.tar.gz -C jdk-17 --strip-components=1
fi
export JAVA_HOME="$TOOLS/jdk-17"
export PATH="$JAVA_HOME/bin:$PATH"
java -version

echo "=== Gradle 8.9 ==="
if [ ! -x "$TOOLS/gradle-8.9/bin/gradle" ]; then
  curl -sL -o gradle-8.9-bin.zip "https://services.gradle.org/distributions/gradle-8.9-bin.zip"
  unzip -q gradle-8.9-bin.zip
fi
export PATH="$TOOLS/gradle-8.9/bin:$PATH"
gradle --version | head -5

echo "=== Android cmdline-tools + SDK 35 ==="
export ANDROID_HOME="$TOOLS/android-sdk"
mkdir -p "$ANDROID_HOME/cmdline-tools"
if [ ! -x "$ANDROID_HOME/cmdline-tools/latest/bin/sdkmanager" ]; then
  curl -sL -o cmdtools.zip "https://dl.google.com/android/repository/commandlinetools-linux-11076708_latest.zip"
  unzip -q cmdtools.zip -d "$ANDROID_HOME/cmdline-tools/"
  mv "$ANDROID_HOME/cmdline-tools/cmdline-tools" "$ANDROID_HOME/cmdline-tools/latest"
fi
SDKMANAGER="$ANDROID_HOME/cmdline-tools/latest/bin/sdkmanager"
yes | "$SDKMANAGER" --proxy=http --proxy_host=198.19.0.1 --proxy_port=3128 --licenses >/dev/null 2>&1 || true
"$SDKMANAGER" --proxy=http --proxy_host=198.19.0.1 --proxy_port=3128 "platforms;android-35" "build-tools;35.0.0" "platform-tools"

echo "=== Build APK ==="
cd "$HOME/workspace/wanees-backend-kernel/apk-build/wanees-app"
gradle wrapper --gradle-version 8.9
./gradlew assembleDebug

APK=app/build/outputs/apk/debug/app-debug.apk
echo "=== Verify ==="
"$ANDROID_HOME/build-tools/35.0.0/apksigner" verify --verbose "$APK"
"$ANDROID_HOME/build-tools/35.0.0/aapt" dump badging "$APK" | head -5
ls -lh "$APK"
mkdir -p "$HOME/workspace/wanees-backend-kernel/apk"
cp "$APK" "$HOME/workspace/wanees-backend-kernel/apk/wanees-0.1.0.apk"
echo "APK_DONE $HOME/workspace/wanees-backend-kernel/apk/wanees-0.1.0.apk"

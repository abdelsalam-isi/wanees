#!/bin/bash
set -euo pipefail
export https_proxy=http://198.19.0.1:3128 http_proxy=http://198.19.0.1:3128
TOOLS="$HOME/workspace/tools"
export ANDROID_HOME="$TOOLS/android-sdk"
cd "$TOOLS"

echo "=== platform-35 direct zip ==="
if [ ! -f "$ANDROID_HOME/platforms/android-35/android.jar" ]; then
  curl -sL -o platform-35.zip "https://dl.google.com/android/repository/platform-35_r02.zip"
  rm -rf /tmp/plat35 && mkdir -p /tmp/plat35 && unzip -q platform-35.zip -d /tmp/plat35
  SRC=$(find /tmp/plat35 -maxdepth 2 -name android.jar | head -1 | xargs dirname)
  mkdir -p "$ANDROID_HOME/platforms/android-35"
  cp -a "$SRC"/. "$ANDROID_HOME/platforms/android-35"/
fi
ls -lh "$ANDROID_HOME/platforms/android-35/android.jar"

echo "=== build-tools 35 direct zip ==="
if [ ! -x "$ANDROID_HOME/build-tools/35.0.0/aapt" ]; then
  curl -sL -o build-tools-35.zip "https://dl.google.com/android/repository/build-tools_r35_linux.zip"
  rm -rf /tmp/bt35 && mkdir -p /tmp/bt35 && unzip -q build-tools-35.zip -d /tmp/bt35
  SRC=$(find /tmp/bt35 -maxdepth 2 -name aapt | head -1 | xargs dirname)
  mkdir -p "$ANDROID_HOME/build-tools/35.0.0"
  cp -a "$SRC"/. "$ANDROID_HOME/build-tools/35.0.0"/
fi
ls -lh "$ANDROID_HOME/build-tools/35.0.0/aapt"

echo "=== licenses ==="
mkdir -p "$ANDROID_HOME/licenses"
printf '\n8933bad161af4178b1185d1a37fbf41ea5269c55\nd56f5187479451eabf01fb78af6dfcb131a6481e\n24333f8a63b6825ea9c5514f83c2829b004d1fee\n' > "$ANDROID_HOME/licenses/android-sdk-license"
printf '\n84831b9409646a918e30573bab4c9c91346d8abd\n' > "$ANDROID_HOME/licenses/android-sdk-preview-license"
echo "SDK_DONE"

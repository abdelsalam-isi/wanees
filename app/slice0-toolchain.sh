#!/bin/bash
# Slice 0a: toolchain installs (direct zips via proxy). Clean logs: versions only.
set -euo pipefail
export https_proxy=http://198.19.0.1:3128 http_proxy=http://198.19.0.1:3128
export NO_PROXY=localhost,127.0.0.1 no_proxy=localhost,127.0.0.1
TOOLS="$HOME/workspace/tools"
SDK="$TOOLS/android-sdk"
cd "$TOOLS"

echo "=== JDK 21 ==="
if [ ! -x "$TOOLS/jdk-21/bin/java" ]; then
  curl -sL -o jdk21.tar.gz "https://api.adoptium.net/v3/binary/latest/21/ga/linux/x64/jdk/hotspot/normal/eclipse"
  mkdir -p jdk-21 && tar xzf jdk21.tar.gz -C jdk-21 --strip-components=1
fi
"$TOOLS/jdk-21/bin/java" -version 2>&1 | head -1

echo "=== Go ==="
if [ ! -x "$TOOLS/go/bin/go" ]; then
  curl -sL -o go.tar.gz "https://go.dev/dl/go1.25.3.linux-amd64.tar.gz"
  tar xzf go.tar.gz
fi
"$TOOLS/go/bin/go" version

echo "=== NDK r27c ==="
if [ ! -d "$SDK/ndk/27.2.12479018" ]; then
  curl -sL -o ndk.zip "https://dl.google.com/android/repository/android-ndk-r27c-linux.zip"
  mkdir -p "$SDK/ndk"
  unzip -q ndk.zip -d "$SDK/ndk-tmp"
  mv "$SDK/ndk-tmp/android-ndk-r27c" "$SDK/ndk/27.2.12479018"
  rmdir "$SDK/ndk-tmp"
fi
ls "$SDK/ndk/27.2.12479018" | head -3

echo "=== CMake 3.22.1 ==="
if [ ! -d "$SDK/cmake/3.22.1" ]; then
  curl -sL -o cmake.zip "https://dl.google.com/android/repository/cmake-3.22.1-linux.zip"
  mkdir -p "$SDK/cmake/3.22.1"
  unzip -q cmake.zip -d "$SDK/cmake/3.22.1"
fi
ls "$SDK/cmake/3.22.1" | head -3

echo "=== Platform 36 ==="
if [ ! -d "$SDK/platforms/android-36" ]; then
  curl -sL -o platform-36.zip "https://dl.google.com/android/repository/platform-36_r02.zip"
  mkdir -p "$SDK/platforms"
  unzip -q platform-36.zip -d "$SDK/platforms-tmp"
  mv "$SDK/platforms-tmp/android-36" "$SDK/platforms/android-36" 2>/dev/null || mv "$SDK/platforms-tmp/"*/ "$SDK/platforms/android-36"
  rmdir "$SDK/platforms-tmp" 2>/dev/null || true
fi
ls "$SDK/platforms/android-36/android.jar"

echo "=== SDK licenses ==="
mkdir -p "$SDK/licenses"
printf '\n8933bad161af4178b1185d1a37fbf41ea5269c55\nd56f5187479451eabf01fb78af6dfcb131a6481e\n24333f8a63b6825ea9c5514f83c2829b004d1fee\n' > "$SDK/licenses/android-sdk-license"
printf '\n84831b9409646a918e30573bab4c9c91346d8abd\n' > "$SDK/licenses/android-sdk-preview-license"

echo "TOOLCHAIN_DONE"

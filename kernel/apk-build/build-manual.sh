#!/bin/bash
# Manual APK pipeline (no Gradle daemon): aapt2 + kotlinc + d8 + apksigner.
set -euo pipefail
export https_proxy=http://198.19.0.1:3128 http_proxy=http://198.19.0.1:3128
export NO_PROXY=localhost,127.0.0.1 no_proxy=localhost,127.0.0.1
TOOLS="$HOME/workspace/tools"
export JAVA_HOME="$TOOLS/jdk-17"
export PATH="$JAVA_HOME/bin:$PATH"
ANDROID_JAR="$TOOLS/android-sdk/platforms/android-35/android.jar"
BT="$TOOLS/android-sdk/build-tools/35.0.0"
APP="$HOME/workspace/wanees-backend-kernel/apk-build/wanees-app"
B="$APP/manual-build"
mkdir -p "$B/gen" "$B/classes" "$B/dex"

echo "=== Kotlin compiler ==="
if [ ! -x "$TOOLS/kotlinc/bin/kotlinc" ]; then
  curl -sL -o "$TOOLS/kotlin-compiler-2.1.0.zip" \
    "https://github.com/JetBrains/kotlin/releases/download/v2.1.0/kotlin-compiler-2.1.0.zip"
  unzip -q "$TOOLS/kotlin-compiler-2.1.0.zip" -d "$TOOLS/"
fi
"$TOOLS/kotlinc/bin/kotlinc" -version

echo "=== Refresh server URL ==="
TUNNEL_URL=$(python3 -c "import json; print(json.load(open('$HOME/workspace/wanees-backend-kernel/merge-next/data/ingress-watchdog.json'))['tunnel_url'])")
sed -i "s|private val defaultServer = \".*\"|private val defaultServer = \"$TUNNEL_URL\"|" "$APP/app/src/main/java/com/wanees/app/MainActivity.kt"
echo "defaultServer -> $TUNNEL_URL"

echo "=== Manifest (package/version for aapt2) ==="
python3 - <<PYEOF
src = open("$APP/app/src/main/AndroidManifest.xml", encoding="utf-8").read()
src = src.replace('<manifest xmlns:android="http://schemas.android.com/apk/res/android">',
 '<manifest xmlns:android="http://schemas.android.com/apk/res/android" package="com.wanees.app" android:versionCode="1" android:versionName="0.1.0">\n    <uses-sdk android:minSdkVersion="26" android:targetSdkVersion="35" />')
open("$B/AndroidManifest.xml", "w", encoding="utf-8").write(src)
PYEOF

echo "=== aapt2 compile + link (R.java) ==="
"$BT/aapt2" compile --dir "$APP/app/src/main/res" -o "$B/compiled.zip"
"$BT/aapt2" link -o "$B/resources.apk" -I "$ANDROID_JAR" \
  --manifest "$B/AndroidManifest.xml" --java "$B/gen" "$B/compiled.zip"

echo "=== Compile R.java + Kotlin ==="
javac -cp "$ANDROID_JAR" -d "$B/classes" $(find "$B/gen" -name '*.java')
"$TOOLS/kotlinc/bin/kotlinc" "$APP/app/src/main/java/com/wanees/app/MainActivity.kt" \
  "$APP/app/src/main/java/com/wanees/app/ApiClient.kt" \
  -cp "$ANDROID_JAR:$B/classes" -d "$B/classes"

echo "=== d8 dex ==="
"$BT/d8" --output "$B/dex" --lib "$ANDROID_JAR" \
  $(find "$B/classes" -name '*.class') "$TOOLS/kotlinc/lib/kotlin-stdlib.jar"

echo "=== Final APK ==="
"$BT/aapt2" link -o "$B/unsigned.apk" -I "$ANDROID_JAR" \
  --manifest "$B/AndroidManifest.xml" "$B/compiled.zip"
(cd "$B/dex" && zip -q "$B/unsigned.apk" classes.dex)
"$BT/zipalign" -f 4 "$B/unsigned.apk" "$B/aligned.apk"
if [ ! -f "$TOOLS/debug.keystore" ]; then
  keytool -genkeypair -keystore "$TOOLS/debug.keystore" -alias androiddebugkey \
    -keyalg RSA -keysize 2048 -validity 10000 \
    -dname "CN=Android Debug,O=Android,C=US" -storepass android -keypass android
fi
mkdir -p "$HOME/workspace/wanees-backend-kernel/apk"
"$BT/apksigner" sign --ks "$TOOLS/debug.keystore" --ks-pass pass:android \
  --out "$HOME/workspace/wanees-backend-kernel/apk/wanees-0.1.0.apk" "$B/aligned.apk"

echo "=== Verify ==="
"$BT/apksigner" verify --verbose "$HOME/workspace/wanees-backend-kernel/apk/wanees-0.1.0.apk"
"$BT/aapt" dump badging "$HOME/workspace/wanees-backend-kernel/apk/wanees-0.1.0.apk" | head -6
ls -lh "$HOME/workspace/wanees-backend-kernel/apk/wanees-0.1.0.apk"
echo "APK_DONE"

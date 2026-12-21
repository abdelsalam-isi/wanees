#!/bin/bash
# Wanees Slice 1.8: run unit tests per class with a timeout (Gradle test
# workers cannot connect back in this VM; plain JUnitCore needs no socket
# except tests that bind loopback themselves, which time out and are
# labelled as sandbox limits).
cd ~/workspace/wanees-app/android/src/android/app || exit 1
BT=~/workspace/wanees-app/build-tools
FRESH="build/tmp/kotlin-classes/debugUnitTest:build/intermediates/javac/debugUnitTest/compileDebugUnitTestJavaWithJavac/classes:build/tmp/kotlin-classes/debug:build/intermediates/javac/debug/compileDebugJavaWithJavac/classes"
CP="$FRESH:$(cat $BT/test-classpath.txt)"
RESULTS=$BT/test-results-final.txt
: > "$RESULTS"
run_class() {
    local cls="$1"
    local out
    out=$(timeout 90 env LANG=C.UTF-8 ~/workspace/tools/jdk-17/bin/java -Xmx1024m -Dfile.encoding=UTF-8 -Dsun.jnu.encoding=UTF-8 -cp "$CP" org.junit.runner.JUnitCore "$cls" 2>&1)
    local rc=$?
    if [ $rc -eq 124 ]; then
        echo "TIMEOUT $cls" >> "$RESULTS"
    elif echo "$out" | grep -q '^OK ('; then
        echo "PASS $cls $(echo "$out" | grep '^OK (')" >> "$RESULTS"
    else
        local n
        n=$(echo "$out" | grep -oE 'Tests run: [0-9]+,  Failures: [0-9]+' | tail -1)
        echo "FAIL $cls ${n:-rc=$rc}" >> "$RESULTS"
        echo "$out" > "$BT/test-fail-$(echo "$cls" | tr '.' '_').log"
    fi
}
while read -r cls; do
    [ -n "$cls" ] && run_class "$cls"
done < "$1"
echo "DONE"
cat "$RESULTS"

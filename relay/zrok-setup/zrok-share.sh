#!/bin/bash
# Wanees relay zrok share launcher (systemd ExecStart).
# Tries the v2 name-selection syntaxes in order; the reserved name is
# wanees-relay in the public namespace. Stays in the foreground.
set -u
export HOME=/home/hatch/workspace/wanees-relay/zrok-setup/zrok-home
export HTTPS_PROXY=http://127.0.0.1:8899 HTTP_PROXY=http://127.0.0.1:8899
export https_proxy=http://127.0.0.1:8899 http_proxy=http://127.0.0.1:8899
export SSL_CERT_FILE=/home/hatch/workspace/wanees-relay/zrok-setup/certs/bundle.pem
ZROK=/home/hatch/workspace/tools/zrok
LOG=/home/hatch/workspace/wanees-relay/data/zrok-share.log
mkdir -p "$(dirname "$LOG")" "$HOME"
echo "$(date -u +%FT%TZ) starting zrok share (name wanees-relay)" >> "$LOG"
# Probe which name-selection form the controller accepts by attempting
# the share; exit code 2 = refused input (bad selection) -> try next.
for SEL in "wanees-relay" "public:wanees-relay"; do
  echo "$(date -u +%FT%TZ) trying name-selection: $SEL" >> "$LOG"
  OUT=$(mktemp)
  "$ZROK" share public http://127.0.0.1:3201 --headless -n "$SEL" 2>&1 | tee -a "$LOG" > "$OUT"
  rc=${PIPESTATUS[0]}
  if [ "$rc" = "2" ]; then
    # Abrupt death (VM wipe) leaves the old share registered server-side,
    # blocking the reserved name. Release that stale share once, then
    # retry this selection. Only the share id named in this exact error
    # for our reserved name is deleted.
    STALE=$(sed -n "s/.*is in use by share '\([^']*\)'.*/\1/p" "$OUT" | head -1)
    if [ -n "$STALE" ]; then
      echo "$(date -u +%FT%TZ) releasing stale share $STALE blocking name wanees-relay" >> "$LOG"
      "$ZROK" delete share "$STALE" >> "$LOG" 2>&1
      "$ZROK" share public http://127.0.0.1:3201 --headless -n "$SEL" >> "$LOG" 2>&1
      rc=$?
    fi
  fi
  rm -f "$OUT"
  echo "$(date -u +%FT%TZ) share exited rc=$rc (selection $SEL)" >> "$LOG"
  [ "$rc" = "2" ] || exit "$rc"
done
exit 2

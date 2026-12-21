#!/bin/bash
# Wanees rollback: merge-next -> live merged build (merge/). 2026-12-01.
# Syncs merge-next/data back to merge/data first (owner continuity for
# anything written while merge-next was live), then restores merge
# pointers + units. merge-next tree is preserved untouched as evidence.
set -u
ROOT="$HOME/workspace/wanees-backend-kernel"
MERGE="$ROOT/merge"; NEXT="$ROOT/merge-next"; V1="$ROOT/v1"
BK="$ROOT/pre-rollback-backup-20261201"
step() { echo "=== $* ==="; }
fail() { echo "ROLLBACK FAILED: $*"; exit 1; }

step "1. backup merge-next live state"
mkdir -p "$BK/next-data" "$BK/merge-data-before"
rsync -a "$NEXT/data/" "$BK/next-data/" || fail "backup next data"
rsync -a "$MERGE/data/" "$BK/merge-data-before/" || fail "backup merge data"
cp "$V1/ingress-watchdog.sh" "$BK/v1-ingress-watchdog.sh.next" || true

step "2. stop units"
systemctl stop wanees-webhook wanees-telegram wanees-dashboard || fail "stop units"
sleep 2

step "3. sync state back merge-next/data -> merge/data"
rsync -a --delete "$NEXT/data/" "$MERGE/data/" || fail "state sync back"
rm -f "$MERGE/data/memory_vectors.json"

step "4. restore watchdog pointer to merge"
sed -i 's|^V1="\$HOME/workspace/wanees-backend-kernel/merge-next"|V1="$HOME/workspace/wanees-backend-kernel/merge"|' "$V1/ingress-watchdog.sh"
grep -n '^V1=' "$V1/ingress-watchdog.sh"

step "5. install merge units + start"
cp "$MERGE/systemd/wanees-webhook.service" "$MERGE/systemd/wanees-telegram.service" "$MERGE/systemd/wanees-dashboard.service" /etc/systemd/system/
systemctl daemon-reload || fail "daemon-reload"
systemctl start wanees-webhook wanees-telegram wanees-dashboard || fail "start units"

step "6. wait for health"
ok=false
for i in $(seq 1 20); do
  W=$(curl -s -m 3 -o /dev/null -w "%{http_code}" http://127.0.0.1:3102/health 2>/dev/null || echo 000)
  D=$(curl -s -m 3 -o /dev/null -w "%{http_code}" http://127.0.0.1:3101/login 2>/dev/null || echo 000)
  echo "try $i: webhook=$W dashboard=$D"
  if [ "$W" = "200" ] && [ "$D" = "200" ]; then ok=true; break; fi
  sleep 3
done
$ok || fail "rollback health checks did not pass"
systemctl is-active wanees-webhook wanees-telegram wanees-dashboard
echo "ROLLBACK DONE — live on merge/"

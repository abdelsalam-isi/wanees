#!/bin/bash
# Wanees live switch: v1 thin slice -> merged build. 2026-12-01.
# Rollback: restore pre-switch-backup-20261201/v1-ingress-watchdog.sh.orig
# over v1/ingress-watchdog.sh, stop units, let watchdog reinstall v1 units
# from v1/systemd/ (untouched), start v1 units. v1/data is never written.
set -u
ROOT="$HOME/workspace/wanees-backend-kernel"
V1="$ROOT/v1"; MERGE="$ROOT/merge"; BK="$ROOT/pre-switch-backup-20261201"
step() { echo "=== $* ==="; }

step "1. stop v1 units"
systemctl stop wanees-webhook wanees-telegram wanees-dashboard || { echo "STOP FAILED"; exit 1; }
sleep 2
pgrep -f "v1/whatsapp/webhook_server.py|v1/telegram/poll_server.py" && echo "WARNING: v1 processes still alive" || echo "v1 processes stopped"

step "2. migrate live state v1/data -> merge/data"
python3 - "$V1" "$MERGE" <<'PYEOF'
import sqlite3, sys, pathlib
v1, merge = pathlib.Path(sys.argv[1]), pathlib.Path(sys.argv[2])
for db in ("memory.db", "outbox.db", "scheduler.db"):
    src = sqlite3.connect(f"file:{v1}/data/{db}?mode=ro", uri=True)
    dst = sqlite3.connect(f"{merge}/data/{db}")
    src.backup(dst)
    dst.close(); src.close()
    print(f"sqlite backup: {db}")
PYEOF
cp "$V1/data/approvals/cards.json" "$MERGE/data/approvals/cards.json"
cp -a "$V1/data/audit/." "$MERGE/data/audit/"
cp -a "$V1/data/delegate/." "$MERGE/data/delegate/"
cp -a "$V1/data/delivered/." "$MERGE/data/delivered/"
cp -a "$V1/data/workspaces/." "$MERGE/data/workspaces/"
cp -a "$V1/data/study/." "$MERGE/data/study/"
cp "$V1/data/doors.json" "$MERGE/data/doors.json"
cp "$V1/data/webhook.log" "$MERGE/data/webhook.log"
cp "$V1/data/meter.jsonl" "$MERGE/data/meter.jsonl"
cat "$BK/merge-data-staging/meter.jsonl" >> "$MERGE/data/meter.jsonl"
cp "$V1/data/ingress-watchdog.json" "$MERGE/data/ingress-watchdog.json"
cp "$V1/data/ingress-watchdog-register.json" "$MERGE/data/ingress-watchdog-register.json"
cp "$V1"/data/localhost-run-tunnel*.log "$MERGE/data/" 2>/dev/null || true
rm -f "$MERGE/data/memory_vectors.json"
echo "state migrated; memory_vectors.json removed (derived, rebuilds on capture)"
python3 -c "
import sqlite3
con = sqlite3.connect('file:$MERGE/data/memory.db?mode=ro', uri=True)
print('merge memory.db facts:', con.execute('SELECT COUNT(*) FROM facts').fetchone()[0],
      'memory_log:', con.execute('SELECT COUNT(*) FROM memory_log').fetchone()[0])
con.close()
import json
cards = json.load(open('$MERGE/data/approvals/cards.json'))
pend = [c['id'] for c in cards.values() if c.get('status') == 'pending']
print('cards migrated:', len(cards), 'pending:', pend)
"

step "3. flip watchdog to merge (cron entry v1/ingress-watchdog.sh, V1 var)"
sed -i 's|^V1="\$HOME/workspace/wanees-backend-kernel/v1"|V1="$HOME/workspace/wanees-backend-kernel/merge"|' "$V1/ingress-watchdog.sh"
grep -n '^V1=' "$V1/ingress-watchdog.sh"

step "4. install merge units + start"
cp "$MERGE/systemd/wanees-webhook.service" "$MERGE/systemd/wanees-telegram.service" "$MERGE/systemd/wanees-dashboard.service" /etc/systemd/system/
systemctl daemon-reload || { echo "DAEMON-RELOAD FAILED"; exit 1; }
systemctl start wanees-webhook wanees-telegram wanees-dashboard || { echo "START FAILED"; exit 1; }

step "5. wait for health"
for i in $(seq 1 20); do
  W=$(curl -s -m 3 -o /dev/null -w "%{http_code}" http://127.0.0.1:3102/health 2>/dev/null || echo 000)
  D=$(curl -s -m 3 -o /dev/null -w "%{http_code}" http://127.0.0.1:3101/login 2>/dev/null || echo 000)
  echo "try $i: webhook=$W dashboard=$D"
  [ "$W" = "200" ] && [ "$D" = "200" ] && break
  sleep 3
done
systemctl is-active wanees-webhook wanees-telegram wanees-dashboard
pgrep -af "merge/whatsapp/webhook_server.py|merge/telegram/poll_server.py|dashboard.server" | grep -v pgrep || true
echo "SWITCH SCRIPT DONE"

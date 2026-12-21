#!/bin/bash
# Wanees flip: live merged build (merge/) -> next batch (merge-next/). 2026-12-01.
# Rollback: proofs/rollback-to-merge-20261201.sh (restores merge pointers +
# units; syncs merge-next/data back to merge/data for owner continuity).
# merge/ code is never edited by this script; only its data is READ for
# migration. No credential value is printed.
set -u
ROOT="$HOME/workspace/wanees-backend-kernel"
MERGE="$ROOT/merge"; NEXT="$ROOT/merge-next"; V1="$ROOT/v1"
BK="$ROOT/pre-next-backup-20261201"
step() { echo "=== $* ==="; }
fail() { echo "FLIP FAILED: $*"; exit 1; }

step "0. preflight: live merge healthy"
W=$(curl -s -m 5 -o /dev/null -w "%{http_code}" http://127.0.0.1:3102/health || echo 000)
D=$(curl -s -m 5 -o /dev/null -w "%{http_code}" http://127.0.0.1:3101/login || echo 000)
echo "webhook=$W dashboard=$D"
[ "$W" = "200" ] && [ "$D" = "200" ] || fail "live merge not healthy pre-flip"

step "1. backup live merge state + pointers"
mkdir -p "$BK/merge-data" "$BK/merge-systemd" "$BK/etc-systemd" "$BK/next-data-staging" "$BK/next-systemd-original"
rsync -a "$MERGE/data/" "$BK/merge-data/" || fail "backup merge data"
cp -a "$MERGE/systemd/." "$BK/merge-systemd/"
cp /etc/systemd/system/wanees-webhook.service /etc/systemd/system/wanees-telegram.service /etc/systemd/system/wanees-dashboard.service "$BK/etc-systemd/" 2>/dev/null || true
cp "$V1/ingress-watchdog.sh" "$BK/v1-ingress-watchdog.sh.orig"
rsync -a "$NEXT/data/" "$BK/next-data-staging/" || fail "backup next staging data"
cp -a "$NEXT/systemd/." "$BK/next-systemd-original/"
echo "backup done: $BK"

step "2. stop units"
systemctl stop wanees-webhook wanees-telegram wanees-dashboard || fail "stop units"
sleep 2
pgrep -f "merge/whatsapp/webhook_server.py|merge/telegram/poll_server.py" && echo "WARNING: merge processes still alive" || echo "merge processes stopped"

step "3. migrate live state merge/data -> merge-next/data (owner continuity)"
rsync -a --delete "$MERGE/data/" "$NEXT/data/" || fail "state migration"
rm -f "$NEXT/data/memory_vectors.json"
python3 - <<PYEOF
import sqlite3, json, pathlib
nxt = pathlib.Path("$NEXT")
con = sqlite3.connect(f"file:{nxt}/data/memory.db?mode=ro", uri=True)
print("next memory.db facts:", con.execute("SELECT COUNT(*) FROM facts").fetchone()[0],
      "memory_log:", con.execute("SELECT COUNT(*) FROM memory_log").fetchone()[0])
con.close()
cards = json.loads((nxt / "data/approvals/cards.json").read_text())
pend = [c["id"] for c in cards.values() if c.get("status") == "pending"]
print("cards migrated:", len(cards), "pending:", pend)
PYEOF

step "4. env: live .env -> merge-next/.env (+ Gemini key when GEMINI_ENV_FILE set)"
cp "$MERGE/.env" "$NEXT/.env"; chmod 600 "$NEXT/.env"
if [ -n "${GEMINI_ENV_FILE:-}" ] && [ -f "$GEMINI_ENV_FILE" ]; then
  python3 - "$GEMINI_ENV_FILE" "$NEXT/.env" <<'PYEOF'
import sys, pathlib
src = pathlib.Path(sys.argv[1]); dst = pathlib.Path(sys.argv[2])
val = ""
for line in src.read_text(errors="ignore").splitlines():
    s = line.strip()
    if s.startswith("GEMINI_API_KEY="):
        val = s.split("=", 1)[1].strip()
lines = [l for l in dst.read_text().splitlines() if not l.startswith("GEMINI_API_KEY=")]
if val:
    lines.append("GEMINI_API_KEY=" + val)
    dst.write_text("\n".join(lines) + "\n")
    print("GEMINI_API_KEY wired into merge-next/.env (value not printed)")
else:
    print("GEMINI_ENV_FILE had no GEMINI_API_KEY value — skipped")
PYEOF
  chmod 600 "$NEXT/.env"
fi
python3 - <<PYEOF
import pathlib
names = sorted({l.split("=",1)[0].strip() for l in pathlib.Path("$NEXT/.env").read_text().splitlines() if "=" in l and not l.strip().startswith("#")})
print("merge-next/.env names:", names)
PYEOF

step "5. rewrite merge-next unit + script paths merge -> merge-next"
python3 - <<PYEOF
import pathlib, re
nxt = pathlib.Path("$NEXT")
for f in list((nxt / "systemd").glob("*.service")) + [nxt / "ingress-watchdog.sh", nxt / "ingress-supervisor.sh", nxt / "register-webhook.sh"]:
    t = f.read_text()
    t2 = re.sub(r"wanees-backend-kernel/merge(?=/|\"|\s|$)", "wanees-backend-kernel/merge-next", t)
    if t2 != t:
        f.write_text(t2); print("rewrote", f.name)
PYEOF
grep -n "merge-next" "$NEXT/systemd/wanees-webhook.service" | head -5

step "6. flip watchdog pointer (cron entry v1/ingress-watchdog.sh)"
sed -i 's|^V1="\$HOME/workspace/wanees-backend-kernel/merge"|V1="$HOME/workspace/wanees-backend-kernel/merge-next"|' "$V1/ingress-watchdog.sh"
grep -n '^V1=' "$V1/ingress-watchdog.sh" "$NEXT/ingress-watchdog.sh"
grep -q 'public_probe' "$V1/ingress-watchdog.sh" || fail "watchdog public probe block (2b) lost"

step "7. install merge-next units + start"
cp "$NEXT/systemd/wanees-webhook.service" "$NEXT/systemd/wanees-telegram.service" "$NEXT/systemd/wanees-dashboard.service" /etc/systemd/system/
systemctl daemon-reload || fail "daemon-reload"
systemctl start wanees-webhook wanees-telegram wanees-dashboard || fail "start units"

step "8. wait for health"
ok=false
for i in $(seq 1 20); do
  W=$(curl -s -m 3 -o /dev/null -w "%{http_code}" http://127.0.0.1:3102/health 2>/dev/null || echo 000)
  D=$(curl -s -m 3 -o /dev/null -w "%{http_code}" http://127.0.0.1:3101/login 2>/dev/null || echo 000)
  echo "try $i: webhook=$W dashboard=$D"
  if [ "$W" = "200" ] && [ "$D" = "200" ]; then ok=true; break; fi
  sleep 3
done
$ok || fail "health checks did not pass — run rollback"
systemctl is-active wanees-webhook wanees-telegram wanees-dashboard
pgrep -af "merge-next/whatsapp/webhook_server.py|merge-next/telegram/poll_server.py|dashboard.server" | grep -v pgrep || true
echo "FLIP SCRIPT DONE"

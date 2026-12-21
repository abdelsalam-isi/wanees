#!/bin/bash
# Keep the Wanees cloud relay alive and its public pointer in sync.
# Usage: relay-watchdog.sh [--dry-run]
# Mirror of the WhatsApp ingress watchdog pattern, fully separate files:
# 0. Single-instance lock (flock).
# 1. Ensures the wanees-relay systemd unit exists (reinstalls after a VM
#    replacement wipes /etc) and the relay answers locally on
#    127.0.0.1:3201/healthz — restarts it (systemd first, detached
#    fallback) BEFORE touching the tunnel. Never reports in_sync while
#    the relay behind the tunnel is dead.
# 2. Ensures the relay tunnel via relay-supervisor.sh and PROBES IT
#    PUBLICLY ($TUNNEL_URL/healthz); a server-side-dead tunnel with a
#    healthy local relay gets its ssh killed and restarted once.
# 3. Publishes the tunnel URL to the discovery pointer
#    barnda.onegym.dpdns.org/wanees-relay.txt on the gym case when it
#    changed (best-effort; retries next run). No Meta step: the WhatsApp
#    callback belongs to the 3102 tunnel and is never touched here.
# Never prints or stores any credential value.
set -u
RELAY_HOME="/home/hatch/workspace/wanees-relay"
STATE="$RELAY_HOME/data/relay-watchdog.json"
LOCKFILE="$RELAY_HOME/data/relay-watchdog.lock"
SVC_TMP="$RELAY_HOME/data/relay-services.json"
PUBLISHED_FILE="$RELAY_HOME/data/wanees-relay-published.txt"
URL_FILE="$RELAY_HOME/data/relay-tunnel-url.txt"
DRY_RUN=false
[ "${1:-}" = "--dry-run" ] && DRY_RUN=true
ts() { date -u +%Y-%m-%dT%H:%M:%SZ; }
STARTED=$(ts)
TUNNEL_URL=""
PUBLISHED=""

exec 9>"$LOCKFILE"
flock -n 9 || { echo "relay watchdog already running — skipping"; exit 0; }

UNITS="wanees-relay wanees-zrok-reframe wanees-relay-zrok"
SYSTEMD_OK=false
command -v systemctl >/dev/null 2>&1 && systemctl is-system-running >/dev/null 2>&1 && SYSTEMD_OK=true
echo '{}' > "$SVC_TMP"

record_service() { # name status action detail
  python3 - "$SVC_TMP" "$1" "$2" "$3" "$4" <<'PYEOF'
import json, sys
_, tmp, name, status, action, detail = sys.argv
try:
    data = json.load(open(tmp))
except Exception:
    data = {}
data[name] = {"status": status, "action": action, "detail": detail}
json.dump(data, open(tmp, "w"))
PYEOF
}

write_state() { # status action
  python3 - "$STATE" "$STARTED" "$(ts)" "$TUNNEL_URL" "$PUBLISHED" "$1" "$2" "$SVC_TMP" <<'PYEOF'
import json, sys
_, out, started, finished, url, published, status, action, svc_file = sys.argv
try:
    services = json.load(open(svc_file))
except Exception:
    services = {}
rec = {"step": "relay-watchdog", "started_utc": started, "finished_utc": finished,
       "tunnel_url": url, "pointer_file": "wanees-relay.txt",
       "published_url": published, "status": status, "action": action,
       "services": services,
       "notes": ["No credential values are stored in this file."]}
json.dump(rec, open(out, "w"), indent=2)
print("wrote", out)
PYEOF
}

ensure_units() {
  local changed=false u
  for u in $UNITS; do
    if [ ! -f "$RELAY_HOME/systemd/$u.service" ]; then echo "canonical unit missing: $u.service"; continue; fi
    if [ ! -f "/etc/systemd/system/$u.service" ] || ! cmp -s "$RELAY_HOME/systemd/$u.service" "/etc/systemd/system/$u.service"; then
      cp "$RELAY_HOME/systemd/$u.service" "/etc/systemd/system/$u.service" || { echo "failed to install $u.service"; return 1; }
      changed=true
      echo "installed unit $u.service"
    fi
  done
  if $changed; then systemctl daemon-reload || return 1; fi
  for u in $UNITS; do
    systemctl is-enabled --quiet "$u" 2>/dev/null || systemctl enable --quiet "$u" 2>/dev/null || true
  done
  return 0
}

start_via_systemd() { # unit
  $SYSTEMD_OK || return 1
  systemctl reset-failed "$1" 2>/dev/null || true
  systemctl start "$1" 2>/dev/null || return 1
  return 0
}

relay_code() { local c; c=$(curl -s -m 5 -o /dev/null -w "%{http_code}" http://127.0.0.1:3201/healthz 2>/dev/null) || c="000"; echo "${c:-000}"; }
relay_up() { [ "$(relay_code)" = "200" ]; }

wait_until() { # timeout-secs check-function
  local end=$((SECONDS + $1)) fn=$2
  while [ "$SECONDS" -lt "$end" ]; do
    if "$fn"; then return 0; fi
    sleep 2
  done
  "$fn"
}

ensure_relay() {
  local pid
  if relay_up; then
    pid=$(pgrep -f "nanomuse_cloud.*3201" | head -1)
    record_service relay ok none "pid=${pid:-unknown} /healthz=200"
    echo "relay ok pid=${pid:-unknown}"
    return 0
  fi
  echo "relay down — restarting"
  if start_via_systemd wanees-relay && wait_until 30 relay_up; then
    pid=$(pgrep -f "nanomuse_cloud.*3201" | head -1)
    record_service relay restarted systemd "pid=${pid:-unknown} /healthz=200"
    echo "relay restarted via systemd pid=${pid:-unknown}"
    return 0
  fi
  echo "systemd start failed — direct fallback"
  systemctl stop wanees-relay 2>/dev/null || true
  (cd "$RELAY_HOME" && setsid nohup /bin/bash "$RELAY_HOME/run-relay.sh" >> "$RELAY_HOME/data/relay-server.log" 2>&1 < /dev/null &) 9>&-
  if wait_until 60 relay_up; then
    pid=$(pgrep -f "nanomuse_cloud.*3201" | head -1)
    record_service relay restarted direct "pid=${pid:-unknown} /healthz=200"
    echo "relay restarted directly pid=${pid:-unknown}"
    return 0
  fi
  record_service relay failed none "/healthz=$(relay_code)"
  echo "relay restart FAILED /healthz=$(relay_code)"
  return 1
}

ensure_units || echo "WARNING: unit install failed — continuing with direct starts"
RELAY_OK=true
ensure_relay || RELAY_OK=false
if ! $RELAY_OK; then
  write_state "relay_down" "relay restart failed — tunnel not touched"
  echo "RELAY DOWN — cannot proceed to tunnel sync"
  exit 1
fi

# --- zrok primary (stable reserved share), localhost.run fallback ---
public_code() { local c; c=$(curl -s -m 10 -o /dev/null -w "%{http_code}" "$1/healthz" 2>/dev/null) || c="000"; echo "${c:-000}"; }
ZROK_URL=$(cat "$RELAY_HOME/data/zrok-url.txt" 2>/dev/null || echo "")
USE_ZROK=false
if [ -n "$ZROK_URL" ]; then
  ZPUB=$(public_code "$ZROK_URL")
  if [ "$ZPUB" != "200" ]; then sleep 3; ZPUB=$(public_code "$ZROK_URL"); fi
  if [ "$ZPUB" = "200" ]; then
    USE_ZROK=true
    TUNNEL_URL="$ZROK_URL"
    printf '%s' "$TUNNEL_URL" > "$URL_FILE"
    echo "zrok primary ok url=$ZROK_URL"
    record_service tunnel ok zrok "public /healthz=200 $ZROK_URL"
  else
    echo "zrok probe=$ZPUB — restarting zrok share, falling back to localhost.run"
    systemctl restart wanees-relay-zrok 2>/dev/null || true
    record_service tunnel degraded zrok "probe=$ZPUB, fallback localhost.run"
  fi
fi
if ! $USE_ZROK; then
# --- tunnel ---
SUP_OUT=$("$RELAY_HOME/relay-supervisor.sh" 2>&1) || { echo "supervisor failed: $SUP_OUT"; write_state "tunnel_down" "supervisor failed"; exit 1; }
echo "$SUP_OUT"
TUNNEL_URL=$(echo "$SUP_OUT" | grep -oE "https://[a-z0-9]+\.app\.lhr\.life" | tail -1)
[ -n "$TUNNEL_URL" ] || { echo "no tunnel URL found"; write_state "tunnel_down" "no tunnel URL"; exit 1; }
printf '%s' "$TUNNEL_URL" > "$URL_FILE"

# --- public end-to-end probe ---
public_code() { local c; c=$(curl -s -m 10 -o /dev/null -w "%{http_code}" "$1/healthz" 2>/dev/null) || c="000"; echo "${c:-000}"; }
PUB=$(public_code "$TUNNEL_URL")
if [ "$PUB" != "200" ]; then sleep 3; PUB=$(public_code "$TUNNEL_URL"); fi
echo "public_probe=$PUB url=$TUNNEL_URL"
if [ "$PUB" != "200" ] && relay_up; then
  if $DRY_RUN; then
    echo "public probe failed (dry run — would restart tunnel)"
    write_state "tunnel_down" "public probe $PUB (dry run, no restart)"
    exit 1
  fi
  echo "public probe failed ($PUB) with healthy local relay — restarting tunnel"
  SSH_PID=$(pgrep -f "^ssh .*-R 80:127\.0\.0\.1:3201 nokey@localhost\.run" | head -1)
  [ -n "$SSH_PID" ] && kill "$SSH_PID" 2>/dev/null
  sleep 2
  SUP_OUT=$("$RELAY_HOME/relay-supervisor.sh" 2>&1) || { echo "supervisor failed after tunnel restart: $SUP_OUT"; write_state "tunnel_down" "supervisor failed after public-probe restart"; exit 1; }
  echo "$SUP_OUT"
  TUNNEL_URL=$(echo "$SUP_OUT" | grep -oE "https://[a-z0-9]+\.app\.lhr\.life" | tail -1)
  [ -n "$TUNNEL_URL" ] || { echo "no tunnel URL after restart"; write_state "tunnel_down" "no tunnel URL after public-probe restart"; exit 1; }
  printf '%s' "$TUNNEL_URL" > "$URL_FILE"
  PUB=$(public_code "$TUNNEL_URL")
  if [ "$PUB" != "200" ]; then sleep 3; PUB=$(public_code "$TUNNEL_URL"); fi
  echo "public_probe_after_restart=$PUB url=$TUNNEL_URL"
  [ "$PUB" = "200" ] || { write_state "tunnel_down" "public probe still $PUB after tunnel restart"; exit 1; }
fi

fi

# --- pointer publish (best-effort) ---
PUBLISHED=$(cat "$PUBLISHED_FILE" 2>/dev/null || echo "")
if [ "$TUNNEL_URL" != "$PUBLISHED" ]; then
  if $DRY_RUN; then
    echo "would publish pointer: $TUNNEL_URL (dry run)"
    write_state "would_publish" "dry-run only"
    exit 0
  fi
  printf '%s\n' "$TUNNEL_URL" > /tmp/wanees-relay.txt
  # Barnda v3 (VM) serves the same pointer after the swap — keep its copy current too.
  cp /tmp/wanees-relay.txt /home/hatch/workspace/barnda/v3-live/public/wanees-relay.txt 2>/dev/null || true
  cp /tmp/wanees-relay.txt /home/hatch/workspace/barnda/v3-live/.next/standalone/public/wanees-relay.txt 2>/dev/null || true
  if scp -q -o ProxyCommand="/home/hatch/workspace/tools/cloudflared access ssh --hostname ssh.onegym.dpdns.org" -o UserKnownHostsFile=/home/hatch/.ssh/known_hosts -i /home/hatch/.ssh/id_ed25519 -o ConnectTimeout=25 /tmp/wanees-relay.txt "Rayan1@ssh.onegym.dpdns.org:E:/og/barnda/public/wanees-relay.txt" 2>/dev/null; then
    printf '%s' "$TUNNEL_URL" > "$PUBLISHED_FILE"
    PUBLISHED="$TUNNEL_URL"
    echo "pointer published: $TUNNEL_URL"
  else
    echo "pointer publish FAILED (will retry next run)"
    write_state "pointer_failed" "scp to gym case failed"
    exit 1
  fi
fi

# Self-heal the Barnda v3 pointer copies on EVERY run: a single failed cp
# above must not leave v3 serving a stale pointer until the next rotation.
# Writes to both the test dir (v3-live) and the staged swap dir (v3-swap)
# so the pointer stays current before and after the swap.
ensure_v3_pointer() { # filename url
  local name="$1" url="$2" d cur i
  for d in /home/hatch/workspace/barnda/v3-live/public /home/hatch/workspace/barnda/v3-live/.next/standalone/public /home/hatch/workspace/barnda/v3-swap/public /home/hatch/workspace/barnda/v3-swap/.next/standalone/public; do
    [ -d "$d" ] || continue
    cur=$(cat "$d/$name" 2>/dev/null || echo "")
    if [ "$cur" != "$url" ]; then
      for i in 1 2 3; do
        printf '%s\n' "$url" > "$d/$name" 2>/dev/null && [ "$(cat "$d/$name" 2>/dev/null)" = "$url" ] && break
        sleep 1
      done
      if [ "$(cat "$d/$name" 2>/dev/null)" = "$url" ]; then echo "v3 pointer synced: $d/$name"; else echo "v3 pointer sync FAILED: $d/$name"; fi
    fi
  done
}
[ -n "$TUNNEL_URL" ] && ensure_v3_pointer "wanees-relay.txt" "$TUNNEL_URL"

write_state "in_sync" "none"
echo "IN SYNC — relay healthy, tunnel public, pointer current"
exit 0

#!/bin/bash
# Keep the Wanees stack alive and Meta's WhatsApp webhook callback in sync.
# Usage: ingress-watchdog.sh [--dry-run]
# 0. Single-instance lock (flock) — an overlapping cron run skips silently.
# 1. Ensures the systemd units exist (reinstalls them after a VM replacement
#    wipes /etc) and that the webhook server, Telegram poller and dashboard
#    are running — restarts any dead one (systemd first, detached fallback)
#    BEFORE touching the tunnel or Meta. Never reports in_sync while the
#    webhook server behind the tunnel is dead.
# 2. Ensures the tunnel is up via ingress-supervisor.sh and reads its URL.
# 3. Reads the registered callback from Meta (app token, by name only).
# 4. If in sync: records state and exits 0. If different: re-registers via
#    register-webhook.sh (unless --dry-run) and re-checks.
# Never prints or stores any credential value.
set -u
V1="$HOME/workspace/wanees-backend-kernel/merge"
STATE="$V1/data/ingress-watchdog.json"
LOCKFILE="$V1/data/ingress-watchdog.lock"
SVC_TMP="$V1/data/ingress-services.json"
DRY_RUN=false
[ "${1:-}" = "--dry-run" ] && DRY_RUN=true
ts() { date -u +%Y-%m-%dT%H:%M:%SZ; }
STARTED=$(ts)
TUNNEL_URL=""
DESIRED=""
REGISTERED=""

exec 9>"$LOCKFILE"
flock -n 9 || { echo "watchdog already running — skipping"; exit 0; }

UNITS="wanees-webhook wanees-telegram wanees-dashboard"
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
  python3 - "$STATE" "$STARTED" "$(ts)" "$TUNNEL_URL" "$DESIRED" "$REGISTERED" "$1" "$2" "$SVC_TMP" <<'PYEOF'
import json, sys
_, out, started, finished, url, desired, registered, status, action, svc_file = sys.argv
try:
    services = json.load(open(svc_file))
except Exception:
    services = {}
rec = {"step": "ingress-watchdog", "started_utc": started, "finished_utc": finished,
       "tunnel_url": url, "desired_callback": desired, "registered_callback": registered,
       "status": status, "action": action, "services": services,
       "notes": ["No credential values are stored in this file."]}
json.dump(rec, open(out, "w"), indent=2)
print("wrote", out)
PYEOF
}

ensure_units() {
  local changed=false u
  for u in $UNITS; do
    if [ ! -f "$V1/systemd/$u.service" ]; then echo "canonical unit missing: $u.service"; continue; fi
    if [ ! -f "/etc/systemd/system/$u.service" ] || ! cmp -s "$V1/systemd/$u.service" "/etc/systemd/system/$u.service"; then
      cp "$V1/systemd/$u.service" "/etc/systemd/system/$u.service" || { echo "failed to install $u.service"; return 1; }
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

webhook_code() { local c; c=$(curl -s -m 5 -o /dev/null -w "%{http_code}" http://127.0.0.1:3102/health 2>/dev/null) || c="000"; echo "${c:-000}"; }
dashboard_code() { local c; c=$(curl -s -m 5 -o /dev/null -w "%{http_code}" http://127.0.0.1:3101/login 2>/dev/null) || c="000"; echo "${c:-000}"; }
webhook_up() { [ "$(webhook_code)" = "200" ]; }
dashboard_up() { [ "$(dashboard_code)" = "200" ]; }
poller_up() { pgrep -f "telegram/poll_server.py" >/dev/null 2>&1; }

wait_until() { # timeout-secs check-function
  local end=$((SECONDS + $1)) fn=$2
  while [ "$SECONDS" -lt "$end" ]; do
    if "$fn"; then return 0; fi
    sleep 2
  done
  "$fn"
}

start_direct() { # logfile cmd...
  local log=$1; shift
  (cd "$V1" && setsid nohup "$@" >> "$log" 2>&1 < /dev/null &)
}

ensure_webhook() {
  local code pid
  if webhook_up; then
    pid=$(pgrep -f "whatsapp/webhook_server.py" | head -1)
    record_service webhook ok none "pid=${pid:-unknown} /health=200"
    return 0
  fi
  code=$(webhook_code)
  echo "webhook DOWN (/health=$code) — restarting"
  if start_via_systemd wanees-webhook && wait_until 24 webhook_up; then
    pid=$(pgrep -f "whatsapp/webhook_server.py" | head -1)
    record_service webhook restarted systemd "pid=${pid:-unknown} /health=200"
    return 0
  fi
  systemctl stop wanees-webhook 2>/dev/null || true
  start_direct data/webhook-server.log python3 whatsapp/webhook_server.py
  if wait_until 24 webhook_up; then
    pid=$(pgrep -f "whatsapp/webhook_server.py" | head -1)
    record_service webhook restarted direct "pid=${pid:-unknown} /health=200"
    return 0
  fi
  code=$(webhook_code)
  record_service webhook failed none "/health=$code after restart attempts"
  return 1
}

ensure_poller() {
  local pid
  if poller_up; then
    pid=$(pgrep -f "telegram/poll_server.py" | head -1)
    record_service telegram ok none "pid=${pid:-unknown}"
    return 0
  fi
  echo "telegram poller DOWN — restarting"
  if start_via_systemd wanees-telegram && wait_until 20 poller_up; then
    pid=$(pgrep -f "telegram/poll_server.py" | head -1)
    record_service telegram restarted systemd "pid=${pid:-unknown}"
    return 0
  fi
  systemctl stop wanees-telegram 2>/dev/null || true
  start_direct data/telegram-poll.log python3 telegram/poll_server.py
  if wait_until 20 poller_up; then
    pid=$(pgrep -f "telegram/poll_server.py" | head -1)
    record_service telegram restarted direct "pid=${pid:-unknown}"
    return 0
  fi
  record_service telegram failed none "no poll_server.py process after restart attempts"
  return 1
}

ensure_dashboard() {
  local code
  if dashboard_up; then
    record_service dashboard ok none "/login=200"
    return 0
  fi
  code=$(dashboard_code)
  echo "dashboard DOWN (/login=$code) — restarting"
  if start_via_systemd wanees-dashboard && wait_until 24 dashboard_up; then
    record_service dashboard restarted systemd "/login=200"
    return 0
  fi
  systemctl stop wanees-dashboard 2>/dev/null || true
  start_direct data/dashboard-server.log python3 -m dashboard.server
  if wait_until 24 dashboard_up; then
    record_service dashboard restarted direct "/login=200"
    return 0
  fi
  code=$(dashboard_code)
  record_service dashboard failed none "/login=$code after restart attempts"
  return 1
}

# --- 1. services first: never report in_sync with a dead webhook ---
ensure_units || echo "WARNING: unit install failed — continuing with direct starts"
WEBHOOK_OK=true
ensure_webhook || WEBHOOK_OK=false
POLLER_OK=true
ensure_poller || POLLER_OK=false
DASH_OK=true
ensure_dashboard || DASH_OK=false

if ! $WEBHOOK_OK; then
  write_state "webhook_down" "webhook restart failed — Meta not touched"
  echo "WEBHOOK DOWN — cannot proceed to Meta sync"
  exit 1
fi
DEGRADED=false
$POLLER_OK || DEGRADED=true
$DASH_OK || DEGRADED=true

# --- 2. tunnel ---
SUP_OUT=$("$V1/ingress-supervisor.sh" 2>&1) || { echo "supervisor failed: $SUP_OUT"; write_state "tunnel_down" "supervisor failed"; exit 1; }
echo "$SUP_OUT"
TUNNEL_URL=$(echo "$SUP_OUT" | grep -oE "https://[a-z0-9]+\.app\.lhr\.life" | tail -1)
[ -n "$TUNNEL_URL" ] || { echo "no tunnel URL found"; write_state "tunnel_down" "no tunnel URL"; exit 1; }
DESIRED="$TUNNEL_URL/webhook"

# --- 3. Meta callback ---
set -a; . "$V1/.env"; set +a
APP_ID="2005159533520877"
APP_TOKEN="$APP_ID|$WHATSAPP_CLOUD_APP_SECRET"
GRAPH="https://graph.facebook.com/v21.0"
SUBS=$(curl -s -m 60 -G "$GRAPH/$APP_ID/subscriptions" --data-urlencode "access_token=$APP_TOKEN")
REGISTERED=$(echo "$SUBS" | python3 -c "import json,sys; d=json.load(sys.stdin); print(d.get('data',[{}])[0].get('callback_url',''))" 2>/dev/null)
echo "tunnel_url=$TUNNEL_URL"
echo "registered_callback=$REGISTERED"

if [ "$REGISTERED" = "$DESIRED" ]; then
  if $DEGRADED; then
    write_state "degraded" "none — a non-webhook service is down"
    echo "IN SYNC (degraded: a service is down)"
  else
    write_state "in_sync" "none"
    echo "IN SYNC — nothing to do"
  fi
  exit 0
fi
if $DRY_RUN; then
  write_state "would_reregister" "dry-run only"
  echo "WOULD re-register: $REGISTERED -> $DESIRED (dry run, no POST made)"
  exit 0
fi
echo "OUT OF SYNC — re-registering via register-webhook.sh"
"$V1/register-webhook.sh" "$TUNNEL_URL" "$V1/data/ingress-watchdog-register.json" || { echo "re-register FAILED"; write_state "reregister_failed" "register-webhook.sh failed"; exit 1; }
REGISTERED="$DESIRED"
if $DEGRADED; then
  write_state "degraded" "register-webhook.sh — a non-webhook service is down"
else
  write_state "reregistered" "register-webhook.sh"
fi
echo "RE-REGISTERED — callback now $DESIRED"
exit 0

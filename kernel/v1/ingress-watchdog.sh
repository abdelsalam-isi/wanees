#!/bin/bash
# Keep the Wanees stack alive and Meta's WhatsApp webhook callback in sync.
# Usage: ingress-watchdog.sh [--dry-run]
# 0. Single-instance lock (flock) — an overlapping cron run skips silently.
# 1. Ensures the systemd units exist (reinstalls them after a VM replacement
#    wipes /etc) and that the webhook server, Telegram poller and dashboard
#    are running — restarts any dead one (systemd first, detached fallback)
#    BEFORE touching the tunnel or Meta. Never reports in_sync while the
#    webhook server behind the tunnel is dead.
# 2. Ensures the tunnel is up via ingress-supervisor.sh, reads its URL, and
#    PROBES IT PUBLICLY ($TUNNEL_URL/health): a localhost.run tunnel can die
#    server-side while the local ssh process stays alive (502 'no tunnel',
#    seen 2026-12-01) — process existence alone is a blind spot. A failed
#    public probe with a healthy local webhook kills the stale ssh and
#    starts a fresh tunnel before the Meta step.
# 3. Reads the registered callback from Meta (app token, by name only).
# 4. If in sync: records state and exits 0. If different: re-registers via
#    register-webhook.sh (unless --dry-run) and re-checks.
# Never prints or stores any credential value.
set -u
V1="$HOME/workspace/wanees-backend-kernel/merge-next"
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

# Boot marker (added 2026-12-10 root-cause fix): record the kernel boot_id
# in persistent home so every VM replacement is provable from the log with
# a timestamp, instead of inferred from simultaneous service death.
BOOT_ID=$(cat /proc/sys/kernel/random/boot_id 2>/dev/null || echo unknown)
BOOT_MARKER="$V1/data/boot-id.marker"
PREV_BOOT=""
[ -f "$BOOT_MARKER" ] && PREV_BOOT=$(cat "$BOOT_MARKER" 2>/dev/null)
if [ "$BOOT_ID" != "$PREV_BOOT" ]; then
  echo "VM REPLACEMENT detected: boot_id ${PREV_BOOT:-none} -> $BOOT_ID at $STARTED (vm uptime $(cut -d. -f1 /proc/uptime 2>/dev/null)s) — services/tunnel from the old VM are gone; recovering"
  echo "$BOOT_ID" > "$BOOT_MARKER" 2>/dev/null || true
fi

UNITS="wanees-webhook wanees-telegram wanees-dashboard wanees-hub"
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
  (cd "$V1" && setsid -f nohup "$@" >> "$log" 2>&1 < /dev/null 9>&-)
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

# Slice 3: the hub brain (kernel joins the relay hub as the computer
# device). Liveness = process present; the brain reconnects itself on
# tunnel rotations, so a running process is left to its own backoff.
hub_up() { pgrep -f "python3 -m wanees[.]hub_service" >/dev/null 2>&1; }

ensure_hub() {
  local pid
  if hub_up; then
    pid=$(pgrep -f "python3 -m wanees[.]hub_service" | head -1)
    record_service hub ok none "pid=${pid:-unknown}"
    return 0
  fi
  echo "hub brain DOWN — restarting"
  if start_via_systemd wanees-hub && wait_until 20 hub_up; then
    pid=$(pgrep -f "python3 -m wanees[.]hub_service" | head -1)
    record_service hub restarted systemd "pid=${pid:-unknown}"
    return 0
  fi
  systemctl stop wanees-hub 2>/dev/null || true
  start_direct data/hub.log python3 -m wanees.hub_service
  if wait_until 20 hub_up; then
    pid=$(pgrep -f "python3 -m wanees[.]hub_service" | head -1)
    record_service hub restarted direct "pid=${pid:-unknown}"
    return 0
  fi
  record_service hub failed none "hub brain not running after restart attempts"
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
HUB_OK=true
ensure_hub || HUB_OK=false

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

# --- 2b. public end-to-end probe: the tunnel must actually serve OUR webhook ---
# HTTP 200 alone is not enough: on 2026-12-03 a rotated localhost.run domain
# served a FOREIGN service (200 on /health, 404 on /webhook, BTC prices at /),
# so the probe must verify the health body is ours ({"ok": true, "door":
# "whatsapp"}). A 200 with a foreign body returns "misroute" and is treated
# like a dead tunnel; Meta is only ever registered after the body check
# passes, so the callback can never be pointed at a stranger's server.
public_code() {
  local out code body
  out=$(curl -s -m 10 -w $'\n%{http_code}' "$1/health" 2>/dev/null) || { echo "000"; return; }
  code="${out##*$'\n'}"
  body="${out%$'\n'*}"
  if [ "$code" = "200" ]; then
    case "$body" in
      *'"door"'*'"whatsapp"'*) echo "200" ;;
      *) echo "misroute" ;;
    esac
  else
    echo "${code:-000}"
  fi
}
PUB=$(public_code "$TUNNEL_URL")
if [ "$PUB" != "200" ]; then sleep 3; PUB=$(public_code "$TUNNEL_URL"); fi
echo "public_probe=$PUB url=$TUNNEL_URL"
ATTEMPT=0
while [ "$PUB" != "200" ] && [ "$(webhook_code)" = "200" ] && [ "$ATTEMPT" -lt 3 ]; do
  # Local webhook healthy but the public path is dead or misrouted: the
  # tunnel died server-side while ssh stayed alive, or the domain landed on
  # a foreign service. Restart the tunnel for a fresh domain (up to 3 tries).
  ATTEMPT=$((ATTEMPT+1))
  if $DRY_RUN; then
    echo "public probe failed (dry run — would restart tunnel)"
    write_state "tunnel_down" "public probe $PUB (dry run, no restart)"
    exit 1
  fi
  echo "public probe failed ($PUB) with healthy local webhook — restarting tunnel (attempt $ATTEMPT/3)"
  SSH_PID=$(pgrep -f "^ssh .*-R 80:127\.0\.0\.1:3102 nokey@localhost\.run" | head -1)
  [ -n "$SSH_PID" ] && kill "$SSH_PID" 2>/dev/null
  sleep 2
  SUP_OUT=$("$V1/ingress-supervisor.sh" 2>&1) || { echo "supervisor failed after tunnel restart: $SUP_OUT"; write_state "tunnel_down" "supervisor failed after public-probe restart"; exit 1; }
  echo "$SUP_OUT"
  TUNNEL_URL=$(echo "$SUP_OUT" | grep -oE "https://[a-z0-9]+\.app\.lhr\.life" | tail -1)
  [ -n "$TUNNEL_URL" ] || { echo "no tunnel URL after restart"; write_state "tunnel_down" "no tunnel URL after public-probe restart"; exit 1; }
  PUB=$(public_code "$TUNNEL_URL")
  if [ "$PUB" != "200" ]; then sleep 3; PUB=$(public_code "$TUNNEL_URL"); fi
  echo "public_probe_after_restart=$PUB url=$TUNNEL_URL attempt=$ATTEMPT"
done
if [ "$PUB" != "200" ] && [ "$(webhook_code)" = "200" ]; then
  write_state "tunnel_down" "public probe still $PUB after $ATTEMPT tunnel restarts"
  exit 1
fi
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

# Publish the current tunnel URL to the stable discovery pointer the
# phone app reads (barnda.onegym.dpdns.org/wanees-url.txt on the gym
# case). Best-effort: never fail the watchdog over the pointer.
PUBLISHED_FILE="$V1/data/wanees-url-published.txt"
LAST_PUBLISHED=$(cat "$PUBLISHED_FILE" 2>/dev/null || echo "")
if [ -n "$TUNNEL_URL" ] && [ "$TUNNEL_URL" != "$LAST_PUBLISHED" ]; then
  printf '%s\n' "$TUNNEL_URL" > /tmp/wanees-url.txt
  if scp -q -o ProxyCommand="/home/hatch/workspace/tools/cloudflared access ssh --hostname ssh.onegym.dpdns.org" -o UserKnownHostsFile=/home/hatch/.ssh/known_hosts -i /home/hatch/.ssh/id_ed25519 -o ConnectTimeout=25 /tmp/wanees-url.txt "Rayan1@ssh.onegym.dpdns.org:E:/og/barnda/public/wanees-url.txt" 2>/dev/null; then
    printf '%s' "$TUNNEL_URL" > "$PUBLISHED_FILE"
    echo "pointer published: $TUNNEL_URL"
  else
    echo "pointer publish FAILED (will retry next run)"
  fi
fi

# Keep the Barnda v3 pointer copies current on EVERY run (self-healing):
# after the swap, v3 serves wanees-url.txt, so its copies must never go
# stale. Writes to both the test dir (v3-live) and the staged swap dir
# (v3-swap), verifying by read-back.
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
[ -n "$TUNNEL_URL" ] && ensure_v3_pointer "wanees-url.txt" "$TUNNEL_URL"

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

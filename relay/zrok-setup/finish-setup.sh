#!/bin/bash
# Finish zrok setup once the account token exists.
# Prereq: owner completed registration (password set via the email
# link); the account token is in zrok-setup/.zrok-token (0600).
# Steps: enable env -> create reserved name -> start share service ->
# verify public healthz + latency + stranger 403 -> patch watchdog to
# prefer zrok (localhost.run fallback) -> publish pointer -> e2e proof.
# If the Ziti edge connection cannot traverse the egress MITM proxy,
# this script stops BEFORE touching the pointer and reports evidence.
set -u
RELAY_HOME=/home/hatch/workspace/wanees-relay
SETUP="$RELAY_HOME/zrok-setup"
TOKEN_FILE="$SETUP/.zrok-token"
ZROK=/home/hatch/workspace/tools/zrok
export HOME="$SETUP/zrok-home"
export HTTPS_PROXY=http://127.0.0.1:8899 HTTP_PROXY=http://127.0.0.1:8899
export https_proxy=http://127.0.0.1:8899 http_proxy=http://127.0.0.1:8899
export SSL_CERT_FILE="$SETUP/certs/bundle.pem"
mkdir -p "$HOME" "$RELAY_HOME/data"
fail() { echo "FAIL: $1"; exit 1; }

[ -f "$TOKEN_FILE" ] || fail "token file missing: $TOKEN_FILE (owner registration not done yet)"
systemctl is-active --quiet wanees-zrok-reframe || fail "reframe proxy not active"
curl -s -m 5 -o /dev/null http://127.0.0.1:3201/healthz || fail "relay not up locally"

echo "== enable environment =="
if [ ! -f "$HOME/.zrok2/environment.json" ]; then
  "$ZROK" enable "$(cat "$TOKEN_FILE")" --headless -d "wanees-relay-vm" || fail "zrok enable failed"
fi
"$ZROK" status | grep -q "EnvZId" || fail "zrok environment not active after enable"

echo "== create reserved name =="
"$ZROK" create name wanees-relay 2>&1 | tail -3 || true
"$ZROK" list names 2>&1 | tail -10 || true

echo "== start share service =="
cp "$RELAY_HOME/systemd/wanees-relay-zrok.service" /etc/systemd/system/ || fail "unit install failed"
systemctl daemon-reload
systemctl enable --now wanees-relay-zrok || fail "share service start failed"

echo "== discover share URL =="
ZROK_URL=""
for i in $(seq 1 30); do
  ZROK_URL=$(grep -oE "https://[a-z0-9.-]*\.shares\.zrok\.io" "$RELAY_HOME/data/zrok-share.log" 2>/dev/null | tail -1)
  if [ -z "$ZROK_URL" ]; then
    fe=$("$ZROK" list shares 2>/dev/null | grep -oE "[a-z0-9.-]+\.shares\.zrok\.io" | head -1)
    [ -n "$fe" ] && ZROK_URL="https://$fe"
  fi
  if [ -n "$ZROK_URL" ]; then
    c=$(curl -s -m 10 -o /dev/null -w "%{http_code}" "$ZROK_URL/healthz" 2>/dev/null || echo 000)
    [ "$c" = "200" ] && break
  fi
  sleep 2
done
if [ -z "$ZROK_URL" ]; then
  echo "--- share log tail (edge may be blocked by egress MITM) ---"
  tail -30 "$RELAY_HOME/data/zrok-share.log" 2>/dev/null
  fail "no share URL after 60s — inspect log above; pointer NOT touched"
fi
echo "zrok URL: $ZROK_URL"
printf '%s' "$ZROK_URL" > "$RELAY_HOME/data/zrok-url.txt"

echo "== public healthz proof =="
ok=0
for i in 1 2 3; do
  c=$(curl -s -m 15 -o /dev/null -w "%{http_code}" "$ZROK_URL/healthz" 2>/dev/null || echo 000)
  echo "healthz try $i: $c"
  [ "$c" = "200" ] && ok=$((ok+1))
  sleep 2
done
[ "$ok" -ge 2 ] || fail "zrok public healthz not reliably 200 (ok=$ok/3); pointer NOT touched"

echo "== latency: zrok vs localhost.run vs local =="
python3 - "$ZROK_URL" "$(cat "$RELAY_HOME/data/relay-tunnel-url.txt" 2>/dev/null)" <<'PYEOF'
import subprocess, statistics, sys
def times(url, n=10):
    ts = []
    for _ in range(n):
        r = subprocess.run(["curl","-s","-m","15","-o","/dev/null","-w","%{http_code} %{time_total}", url + "/healthz"], capture_output=True, text=True)
        parts = r.stdout.split()
        if len(parts) == 2 and parts[0] == "200":
            ts.append(float(parts[1]))
    return ts
for label, url in [("zrok", sys.argv[1]), ("localhost.run", sys.argv[2]), ("local", "http://127.0.0.1:3201")]:
    if not url: continue
    ts = times(url)
    if ts:
        print(f"{label}: n={len(ts)} median={statistics.median(ts):.3f}s max={max(ts):.3f}s")
    else:
        print(f"{label}: no successful probes")
PYEOF

echo "== stranger auth test via zrok (403 = PASS) =="
code=$(curl -s -m 15 -o /dev/null -w "%{http_code}" -X POST -H 'Content-Type: application/json' -d '{"identifier":"stranger-test@example.com"}' "$ZROK_URL/v1/auth/code" 2>/dev/null || echo 000)
echo "POST /v1/auth/code stranger -> $code"
[ "$code" = "403" ] || fail "stranger test unexpected code $code; pointer NOT touched"

echo "== patch watchdog: zrok primary, localhost.run fallback =="
cp "$RELAY_HOME/relay-watchdog.sh" "$RELAY_HOME/relay-watchdog.sh.pre-zrok"
python3 - "$RELAY_HOME/relay-watchdog.sh" <<'PYEOF'
import sys
p = sys.argv[1]
src = open(p).read()
anchor = "# --- tunnel ---\n"
block = '''# --- zrok primary (stable reserved share), localhost.run fallback ---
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
'''
assert anchor in src, "anchor not found"
src = src.replace(anchor, block + anchor, 1)
# close the if after the localhost.run probe/restart section, right before pointer publish
anchor2 = "# --- pointer publish (best-effort) ---"
assert anchor2 in src, "anchor2 not found"
src = src.replace(anchor2, "fi\n\n" + anchor2, 1)
# public_code is now defined twice (once in zrok block, once later) — harmless in bash
open(p, "w").write(src)
print("watchdog patched")
PYEOF
bash -n "$RELAY_HOME/relay-watchdog.sh" || { cp "$RELAY_HOME/relay-watchdog.sh.pre-zrok" "$RELAY_HOME/relay-watchdog.sh"; fail "watchdog patch broke syntax — restored original"; }

echo "== run watchdog (publishes pointer) =="
"$RELAY_HOME/relay-watchdog.sh" || fail "watchdog run failed after patch"

echo "== verify pointer =="
PTR=$(curl -s -m 15 https://barnda.onegym.dpdns.org/wanees-relay.txt || echo "")
echo "pointer: $PTR"
[ "$PTR" = "$ZROK_URL" ] || fail "pointer does not serve zrok URL yet (got: $PTR)"

echo "== e2e discovery simulation =="
c=$(curl -s -m 15 -o /dev/null -w "%{http_code}" "$PTR/healthz" 2>/dev/null || echo 000)
echo "discovery healthz via pointer: $c"
[ "$c" = "200" ] || fail "discovery healthz failed"
code=$(curl -s -m 15 -o /dev/null -w "%{http_code}" -X POST -H 'Content-Type: application/json' -d '{"identifier":"stranger-test@example.com"}' "$PTR/v1/auth/code" 2>/dev/null || echo 000)
echo "discovery stranger auth: $code"
[ "$code" = "403" ] || fail "discovery stranger auth unexpected $code"

echo "== relay log tail (owner session sanity) =="
tail -5 "$RELAY_HOME/data/relay-server.log" | grep -v healthz || true
echo "DONE — zrok is the primary public path: $ZROK_URL"

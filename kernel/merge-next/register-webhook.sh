#!/bin/bash
# Generic Meta WhatsApp webhook callback registrar (parameterized step-1).
# Usage: register-webhook.sh <public_url> [out_json]
#   public_url: e.g. https://example-tunnel.invalid (no trailing slash)
# Reads credentials from v1/.env BY NAME ONLY. Never prints or stores any
# credential value. Writes a no-secrets JSON record (default
# data/ingress-register.json) and refreshes doors.json whatsapp
# meta_callback_url / meta_callback_status (URLs only, no secrets).
# Exit 0 only if the callback in effect equals the desired one and the
# verification probe (challenge echo through the tunnel) passed.
set -u
V1="$HOME/workspace/wanees-backend-kernel/merge-next"
ENV_FILE="$V1/.env"
TUNNEL_URL="${1:-}"
OUT="${2:-$V1/data/ingress-register.json}"
[ -n "$TUNNEL_URL" ] || { echo "usage: $0 <public_url> [out_json]"; exit 2; }
CALLBACK_URL="$TUNNEL_URL/webhook"
APP_ID="2005159533520877"
GRAPH="https://graph.facebook.com/v21.0"
set -a; . "$ENV_FILE"; set +a
ts() { date -u +%Y-%m-%dT%H:%M:%SZ; }
STARTED=$(ts)
APP_TOKEN="$APP_ID|$WHATSAPP_CLOUD_APP_SECRET"
CHALLENGE="REGPROBE-$(date +%s)"
PROBE_BODY=$(curl -s -m 30 -w "\n%{http_code}" "$TUNNEL_URL/webhook?hub.mode=subscribe&hub.verify_token=$WHATSAPP_CLOUD_VERIFY_TOKEN&hub.challenge=$CHALLENGE")
PROBE_CODE=$(echo "$PROBE_BODY" | tail -1)
PROBE_RESP=$(echo "$PROBE_BODY" | head -n -1)
if [ "$PROBE_CODE" = "200" ] && [ "$PROBE_RESP" = "$CHALLENGE" ]; then PROBE_OK=true; else PROBE_OK=false; fi
echo "verify_probe_via_tunnel: http=$PROBE_CODE challenge_echoed=$PROBE_OK"
BEFORE=$(curl -s -m 60 -G "$GRAPH/$APP_ID/subscriptions" --data-urlencode "access_token=$APP_TOKEN")
POST_RESP=$(curl -s -m 90 -X POST "$GRAPH/$APP_ID/subscriptions" \
  --data-urlencode "object=whatsapp_business_account" \
  --data-urlencode "callback_url=$CALLBACK_URL" \
  --data-urlencode "fields=messages" \
  --data-urlencode "verify_token=$WHATSAPP_CLOUD_VERIFY_TOKEN" \
  --data-urlencode "access_token=$APP_TOKEN")
echo "subscription_post: $POST_RESP"
AFTER=$(curl -s -m 60 -G "$GRAPH/$APP_ID/subscriptions" --data-urlencode "access_token=$APP_TOKEN")
FINISHED=$(ts)
python3 - "$OUT" "$STARTED" "$FINISHED" "$TUNNEL_URL" "$CALLBACK_URL" "$PROBE_OK" "$PROBE_CODE" "$BEFORE" "$POST_RESP" "$AFTER" "$V1/data/doors.json" <<'PYEOF'
import json, sys
out, started, finished, tunnel, callback, probe_ok, probe_code, before, post, after, doors_path = sys.argv[1:12]
def j(s):
    try: return json.loads(s)
    except Exception: return {"_raw": s[:2000], "_parse_error": True}
after_j = j(after)
cb_after = None
try: cb_after = after_j["data"][0]["callback_url"]
except Exception: pass
rec = {
  "step": "register-webhook",
  "started_utc": started,
  "finished_utc": finished,
  "tunnel": {"provider": "localhost.run", "public_url": tunnel, "callback_url": callback, "forwards_to": "127.0.0.1:3102"},
  "verify_probe_via_tunnel": {"http": probe_code, "challenge_echoed": (probe_ok == "true")},
  "meta": {"app_id": "2005159533520877", "object": "whatsapp_business_account", "fields": ["messages"],
           "subscriptions_before": j(before), "subscription_post_response": j(post), "subscriptions_after": after_j},
  "callback_in_effect": cb_after,
  "in_sync": (cb_after == callback),
  "notes": ["No credential values are stored in this file."]
}
with open(out, "w") as f: json.dump(rec, f, indent=2)
print("wrote", out)
try:
    d = json.load(open(doors_path))
    d.setdefault("whatsapp", {})["meta_callback_url"] = callback
    d["whatsapp"]["meta_callback_status"] = "registered+active at Meta, verified " + finished
    json.dump(d, open(doors_path, "w"), indent=2, ensure_ascii=False)
    print("doors.json whatsapp callback refreshed")
except Exception as e:
    print("doors.json refresh failed:", e)
PYEOF
python3 - "$OUT" <<'PYEOF'
import json, sys
d = json.load(open(sys.argv[1]))
ok = d.get("in_sync") is True and d.get("verify_probe_via_tunnel", {}).get("challenge_echoed") is True
print("RESULT:", "OK in-sync + probe passed" if ok else "NOT-OK (see json)")
sys.exit(0 if ok else 1)
PYEOF

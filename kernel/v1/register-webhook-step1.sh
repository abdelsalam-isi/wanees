#!/bin/bash
# STEP 1 — register localhost.run tunnel URL as Meta WhatsApp webhook callback.
# Reads credentials from v1/.env BY NAME ONLY. Never prints or stores any
# credential value. Writes results (no secrets) to data/ingress-step1.json.
set -u
V1="$HOME/workspace/wanees-backend-kernel/v1"
ENV_FILE="$V1/.env"
OUT="$V1/data/ingress-step1.json"
TUNNEL_URL="https://example-tunnel.invalid"
CALLBACK_URL="$TUNNEL_URL/webhook"
APP_ID="2005159533520877"
GRAPH="https://graph.facebook.com/v21.0"

# Load .env values by name (no echo of values).
set -a; . "$ENV_FILE"; set +a

ts() { date -u +%Y-%m-%dT%H:%M:%SZ; }
STARTED=$(ts)

# App access token for the /{app-id}/subscriptions endpoint (Meta requires an
# APP token here, not the user token). Built from .env values; never printed.
APP_TOKEN="$APP_ID|$WHATSAPP_CLOUD_APP_SECRET"

# 0. Note: WHATSAPP_CLOUD_WABA_ID is the WhatsApp Business Account id — a
# DIFFERENT identifier from the Meta app id. Comparing them is meaningless;
# record only that both exist.
if [ -n "${WHATSAPP_CLOUD_WABA_ID:-}" ]; then WABA_PRESENT=true; else WABA_PRESENT=false; fi
echo "waba_id_present_in_env: $WABA_PRESENT (waba id != app id by design)"

# 1. Real-token verification probe THROUGH the tunnel (proves Meta's GET will pass).
CHALLENGE="STEP1PROBE-$(date +%s)"
PROBE_BODY=$(curl -s -m 30 -w "\n%{http_code}" "$TUNNEL_URL/webhook?hub.mode=subscribe&hub.verify_token=$WHATSAPP_CLOUD_VERIFY_TOKEN&hub.challenge=$CHALLENGE")
PROBE_CODE=$(echo "$PROBE_BODY" | tail -1)
PROBE_RESP=$(echo "$PROBE_BODY" | head -n -1)
if [ "$PROBE_CODE" = "200" ] && [ "$PROBE_RESP" = "$CHALLENGE" ]; then PROBE_OK=true; else PROBE_OK=false; fi
echo "verify_probe_via_tunnel: http=$PROBE_CODE challenge_echoed=$PROBE_OK"

# 2. Current subscriptions BEFORE (app token, URL-encoded).
BEFORE=$(curl -s -m 60 -G "$GRAPH/$APP_ID/subscriptions" --data-urlencode "access_token=$APP_TOKEN")
echo "subscriptions_before: $BEFORE"

# 3. Register the new callback (Meta auto-verifies by GETting the callback).
POST_RESP=$(curl -s -m 90 -X POST "$GRAPH/$APP_ID/subscriptions" \
  --data-urlencode "object=whatsapp_business_account" \
  --data-urlencode "callback_url=$CALLBACK_URL" \
  --data-urlencode "fields=messages" \
  --data-urlencode "verify_token=$WHATSAPP_CLOUD_VERIFY_TOKEN" \
  --data-urlencode "access_token=$APP_TOKEN")
echo "subscription_post: $POST_RESP"

# 4. Read back the subscription.
AFTER=$(curl -s -m 60 -G "$GRAPH/$APP_ID/subscriptions" --data-urlencode "access_token=$APP_TOKEN")
echo "subscriptions_after: $AFTER"

# 5. Record results — no secrets. (Responses contain no tokens.)
FINISHED=$(ts)
python3 - "$OUT" "$STARTED" "$FINISHED" "$TUNNEL_URL" "$CALLBACK_URL" "$WABA_PRESENT" "$PROBE_OK" "$PROBE_CODE" "$BEFORE" "$POST_RESP" "$AFTER" <<'PYEOF'
import json, sys
out, started, finished, tunnel, callback, waba, probe_ok, probe_code, before, post, after = sys.argv[1:12]
def j(s):
    try: return json.loads(s)
    except Exception: return {"_raw": s[:2000], "_parse_error": True}
rec = {
  "step": "ingress-step1-localhost-run",
  "started_utc": started,
  "finished_utc": finished,
  "tunnel": {
    "provider": "localhost.run",
    "public_url": tunnel,
    "callback_url": callback,
    "forwards_to": "127.0.0.1:3102",
    "ssh_pid": 20558,
    "note": "domain rotates periodically; fast-proof tunnel only, not durable"
  },
  "waba_id_present_in_env": (waba == "true"),
  "waba_vs_app_id_note": "WHATSAPP_CLOUD_WABA_ID is the WhatsApp Business Account id, a different identifier from the Meta app id 2005159533520877; they are not expected to match.",
  "verify_probe_via_tunnel": {"http": probe_code, "challenge_echoed": (probe_ok == "true")},
  "meta": {
    "app_id": "2005159533520877",
    "object": "whatsapp_business_account",
    "fields": ["messages"],
    "subscriptions_before": j(before),
    "subscription_post_response": j(post),
    "subscriptions_after": j(after)
  },
  "coordination": {
    "ingress_step2_file_existed": False,
    "durable_case_path_live": False
  },
  "notes": [
    "ingress-step2.json did not exist at step start, so no durable path had re-pointed the callback; proceeding with step 1 was correct.",
    "First Meta attempt used the user access token and failed as expected for this endpoint: POST returned OAuthException code 15 (app access_token required). Retried with the app access token (app id + app secret from .env).",
    "No credential values are stored in this file."
  ]
}
with open(out, "w") as f:
    json.dump(rec, f, indent=2)
print("wrote", out)
PYEOF

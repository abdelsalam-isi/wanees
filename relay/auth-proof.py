#!/usr/bin/env python3
"""Slice 2 proof: public auth round trip + admin unlimited + models + chat.

Reads the tunnel URL from data/relay-tunnel-url.txt, requests a code for
the owner address, extracts it from the relay log (CODE_SENDER=log dev
sender), verifies, and exercises the issued key. Prints key PREFIX only.
Saves the full key to data/proof-key.json (600) for the hub proof; the
key is revoked at the end of the proof run by hub-proof.py.
"""
import json, os, pathlib, re, time
import httpx

HOME = pathlib.Path("/home/hatch/workspace/wanees-relay")
BASE = (HOME / "data/relay-tunnel-url.txt").read_text().strip()
EMAIL = "owner@example.com"
LOG = HOME / "data/relay-server.log"

env = {}
for line in (HOME / "relay.env").read_text().splitlines():
    line = line.strip()
    if line and not line.startswith("#") and "=" in line:
        k, v = line.split("=", 1)
        env[k.strip()] = v.strip()

def client():
    return httpx.Client(proxy="http://198.19.0.1:3128", trust_env=False, timeout=60)

out = []
def say(s):
    print(s)
    out.append(s)

with client() as c:
    r = c.get(f"{BASE}/healthz")
    say(f"GET /healthz -> {r.status_code} {r.text[:160]}")

    r = c.post(f"{BASE}/v1/auth/code", json={"identifier": EMAIL})
    say(f"POST /v1/auth/code -> {r.status_code} (expect 204)")

    time.sleep(1.5)
    code = None
    for line in reversed(LOG.read_text(errors="ignore").splitlines()):
        m = re.search(r"verification code for .*\(email\): (\d{6})", line)
        if m:
            code = m.group(1)
            break
    assert code, "code not found in relay log"
    say("code extracted from relay log (log sender): ******")

    r = c.post(f"{BASE}/v1/auth/verify", json={"identifier": EMAIL, "code": code, "device": "Slice2 Proof"})
    say(f"POST /v1/auth/verify -> {r.status_code}")
    body = r.json()
    key = body.get("api_key", "")
    assert key.startswith("nm_"), f"no nm_ key in reply: {str(body)[:200]}"
    say(f"api_key issued: prefix={key[:10]}... created={body.get('created')}")
    acct = body.get("account", {})
    say(f"account: id={acct.get('id')} hint={acct.get('hint')} channel={acct.get('channel')} member={acct.get('member')}")

    kf = HOME / "data/proof-key.json"
    kf.write_text(json.dumps({"api_key": key, "account_id": acct.get("id"), "base": BASE}))
    os.chmod(kf, 0o600)

    h = {"Authorization": f"Bearer {key}"}
    r = c.get(f"{BASE}/v1/me", headers=h)
    me = r.json()
    say(f"GET /v1/me -> {r.status_code} models={len(me.get('models', []))} spend_unlimited={me.get('spend', {}).get('unlimited')}")

    # Admin: mark the owner account unlimited (member).
    ah = {"X-Admin-Token": env["CLOUD_ADMIN_TOKEN"], "X-Admin-Actor": "slice2-proof"}
    r = c.post(f"{BASE}/v1/admin/unlimited", headers=ah, json={"identifier": EMAIL, "unlimited": True})
    say(f"POST /v1/admin/unlimited -> {r.status_code}")
    r = c.get(f"{BASE}/v1/me", headers=h)
    me = r.json()
    say(f"GET /v1/me after admin -> member={me.get('account', {}).get('member')} unlimited={me.get('spend', {}).get('unlimited')}")

    r = c.get(f"{BASE}/v1/models", headers=h)
    models = [m["id"] for m in r.json().get("data", [])]
    say(f"GET /v1/models -> {r.status_code} {models}")

    # Chat proof through the relay model pool (free OpenRouter models).
    reply = None
    for model in ["nvidia/nemotron-3-ultra-550b-a55b:free", "openrouter/free", "google/gemma-4-31b-it:free"]:
        try:
            r = c.post(f"{BASE}/v1/chat/completions", headers=h, json={
                "model": model,
                "messages": [{"role": "user", "content": "Reply with exactly: WANEES-RELAY-OK"}],
                "max_completion_tokens": 32,
            }, timeout=120)
            if r.status_code == 200:
                j = r.json()
                reply = j["choices"][0]["message"]["content"]
                say(f"POST /v1/chat/completions model={model} -> 200 reply={reply!r} usage={j.get('usage')}")
                break
            say(f"POST /v1/chat/completions model={model} -> {r.status_code} {r.text[:160]}")
        except Exception as e:
            say(f"POST /v1/chat/completions model={model} -> ERROR {type(e).__name__}: {e}")
    assert reply, "chat proof failed on all menu models"

(HOME / "data/auth-proof-output.txt").write_text("\n".join(out) + "\n")
say("AUTH PROOF PASS")

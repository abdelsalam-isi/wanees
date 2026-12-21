#!/usr/bin/env python3
"""Slice 2 proof (chat): one completion through the relay model pool."""
import json, pathlib
import httpx

HOME = pathlib.Path("/home/hatch/workspace/wanees-relay")
saved = json.loads((HOME / "data/proof-key.json").read_text())
BASE, KEY = saved["base"], saved["api_key"]
h = {"Authorization": f"Bearer {KEY}"}
out = []
def say(s):
    print(s); out.append(s)

with httpx.Client(proxy="http://198.19.0.1:3128", trust_env=False, timeout=180) as c:
    reply = None
    for model in ["openrouter/free", "nvidia/nemotron-3-ultra-550b-a55b:free", "google/gemma-4-31b-it:free"]:
        try:
            r = c.post(f"{BASE}/v1/chat/completions", headers=h, json={
                "model": model,
                "messages": [{"role": "user", "content": "Reply with exactly: WANEES-RELAY-OK"}],
                "max_completion_tokens": 512,
            })
            if r.status_code == 200:
                j = r.json()
                msg = j["choices"][0]["message"]
                reply = msg.get("content") or msg.get("reasoning_content") or ""
                say(f"POST /v1/chat/completions model={model} -> 200 reply={reply!r} usage={j.get('usage')}")
                if reply:
                    break
                say("  (empty content; trying next model)")
            else:
                say(f"POST /v1/chat/completions model={model} -> {r.status_code} {r.text[:200]}")
        except Exception as e:
            say(f"POST /v1/chat/completions model={model} -> ERROR {type(e).__name__}: {e}")
    assert reply, "chat proof failed on all tried models"
    # Streaming shape check (the app streams by default).
    with c.stream("POST", f"{BASE}/v1/chat/completions", headers=h, json={
        "model": "openrouter/free",
        "messages": [{"role": "user", "content": "Count: 1 2 3"}],
        "max_completion_tokens": 256, "stream": True,
    }) as r:
        chunks = 0; done = False; text = ""
        for line in r.iter_lines():
            if line.startswith("data:"):
                chunks += 1
                payload = line[5:].strip()
                if payload == "[DONE]":
                    done = True
                else:
                    try:
                        d = json.loads(payload)
                        delta = (d.get("choices") or [{}])[0].get("delta", {})
                        text += delta.get("content") or ""
                    except Exception:
                        pass
        say(f"streaming chat -> status={r.status_code} chunks={chunks} done={done} text={text!r}")
        assert r.status_code == 200 and chunks > 0

(HOME / "data/chat-proof-output.txt").write_text("\n".join(out) + "\n")
say("CHAT PROOF PASS")

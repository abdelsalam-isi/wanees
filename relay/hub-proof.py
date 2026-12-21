#!/usr/bin/env python3
"""Slice 2 proof: hub WebSocket end to end over the public tunnel.

A stub brain device (computer) and a phone simulator (phone) join
/v1/hub on the owner's account. The phone sends a task call; the stub
answers with thinking/text event frames and a final result. Also
exercises task.status, an approval push + approve call, and stop.
The stub is proof-only: the real kernel brain joins in Slice 3.
Both proof keys are revoked (sign-out) at the end.
"""
import json, pathlib, threading, time
import httpx
import websocket

HOME = pathlib.Path("/home/hatch/workspace/wanees-relay")
saved = json.loads((HOME / "data/proof-key.json").read_text())
BASE = (HOME / "data/relay-tunnel-url.txt").read_text().strip()
PHONE_KEY = saved["api_key"]
WS_URL = BASE.replace("https://", "wss://") + "/v1/hub"

out = []
def say(s):
    print(s); out.append(s)

def http():
    return httpx.Client(proxy="http://198.19.0.1:3128", trust_env=False, timeout=60)

# Mint a session key for the stub brain device.
with http() as c:
    r = c.post(f"{BASE}/v1/auth/session-key",
               headers={"Authorization": f"Bearer {PHONE_KEY}"},
               json={"device": "Wanees Brain (stub)", "ttl_s": 3600})
    assert r.status_code == 200, r.text[:200]
    BRAIN_KEY = r.json()["api_key"]
say(f"brain session key minted: prefix={BRAIN_KEY[:10]}...")

def ws_connect(key, hello):
    ws = websocket.create_connection(
        WS_URL,
        header=[f"Authorization: Bearer {key}", "User-Agent: nanoMuse-Android/0.1.0-proof"],
        http_proxy_host="198.19.0.1", http_proxy_port=3128, proxy_type="http",
        timeout=30,
    )
    ws.send(json.dumps(hello))
    return ws

def recv_until(ws, pred, timeout=30):
    ws.settimeout(timeout)
    frames = []
    end = time.time() + timeout
    while time.time() < end:
        f = json.loads(ws.recv())
        frames.append(f)
        if pred(f):
            return f, frames
    raise TimeoutError(f"no matching frame; got {[f.get('type') for f in frames]}")

# --- stub brain -------------------------------------------------------------
brain_state = {"journal": {}, "stop": False, "ready": threading.Event()}

def brain_run():
    ws = ws_connect(BRAIN_KEY, {"type": "hello", "device": {
        "id": "brain-stub-01", "name": "Wanees Brain (stub)", "kind": "computer",
        "os": "Linux", "version": "slice2-stub",
        "actions": ["info", "task", "task.status", "approve", "stop"]}})
    f, _ = recv_until(ws, lambda x: x.get("type") == "welcome")
    say(f"brain welcome: device_id={f.get('device_id')} frame_limit={f.get('server', {}).get('frame_limit')}")
    brain_state["ws"] = ws
    brain_state["ready"].set()
    while not brain_state["stop"]:
        try:
            ws.settimeout(2)
            raw = ws.recv()
        except websocket.WebSocketTimeoutException:
            continue
        except Exception:
            break
        f = json.loads(raw)
        if f.get("type") != "call":
            continue
        cid, action, args = f.get("id"), f.get("action"), f.get("args", {})
        say(f"brain received call action={action} id={cid} from={f.get('from', {}).get('id')}")
        if action == "task":
            ws.send(json.dumps({"type": "event", "id": cid, "body": {"stage": "thinking", "session": "stub-1"}}))
            time.sleep(0.3)
            ws.send(json.dumps({"type": "event", "id": cid, "body": {"stage": "text", "text": "WANEES-HUB-OK", "partial": False}}))
            body = {"text": "WANEES-HUB-OK", "conversation": args.get("conversation", "stub-conv"),
                    "session": "stub-1", "device": "brain-stub-01", "status": "completed",
                    "state": "completed"}
            brain_state["journal"][(args.get("conversation"), args.get("turn_id"))] = body
            ws.send(json.dumps({"type": "result", "id": cid, "ok": True, "body": body}))
        elif action == "task.status":
            body = brain_state["journal"].get((args.get("conversation"), args.get("turn_id")))
            ws.send(json.dumps({"type": "result", "id": cid, "ok": True,
                                "body": {"state": "completed", "text": (body or {}).get("text", "")}}))
        elif action == "info":
            ws.send(json.dumps({"type": "result", "id": cid, "ok": True, "body": {
                "name": "Wanees Brain (stub)", "os": "Linux", "model": "stub",
                "app": "wanees-relay-stub", "sandbox": "n/a", "screen": False,
                "actions": ["info", "task", "task.status", "approve", "stop"],
                "note": "Slice 2 stub brain; the merged kernel joins in Slice 3"}}))
        elif action == "approve":
            ws.send(json.dumps({"type": "result", "id": cid, "ok": True, "body": {
                "ok": True, "approval_id": args.get("approval_id"),
                "status": "approved" if args.get("allow") else "denied"}}))
        elif action == "stop":
            ws.send(json.dumps({"type": "result", "id": cid, "ok": True, "body": {"stopped": True}}))
        else:
            ws.send(json.dumps({"type": "result", "id": cid, "ok": False,
                                "error": "unknown_action", "message": f"stub does not do {action}"}))
    ws.close()

t = threading.Thread(target=brain_run, daemon=True)
t.start()
assert brain_state["ready"].wait(30), "brain stub did not connect"

# --- phone simulator --------------------------------------------------------
phone = ws_connect(PHONE_KEY, {"type": "hello", "device": {
    "id": "phone-proof01", "name": "Proof Phone", "kind": "phone",
    "os": "Android 16", "version": "0.1.0-proof",
    "actions": ["info", "shell", "files", "file.get", "file.put", "open", "screen",
                "notify", "task", "task.status", "approve", "stop", "approve.any"]}})
f, _ = recv_until(phone, lambda x: x.get("type") == "welcome")
devs = [d.get("id") for d in f.get("devices", [])]
say(f"phone welcome: device_id={f.get('device_id')} devices={devs}")
assert "brain-stub-01" in devs, "brain not in device list"

# task call -> events -> result
phone.send(json.dumps({"type": "call", "id": "proof-task-1", "to": "brain-stub-01",
                       "action": "task",
                       "args": {"text": "Say the proof word", "conversation": "proof-conv-1",
                                "turn_id": "proof-turn-1", "stream": True}}))
result, frames = recv_until(phone, lambda x: x.get("type") == "result" and x.get("id") == "proof-task-1")
events = [x for x in frames if x.get("type") == "event"]
stages = [e.get("body", {}).get("stage") for e in events]
say(f"task frames received: events={stages} result_ok={result.get('ok')} text={result.get('body', {}).get('text')!r}")
assert stages == ["thinking", "text"], stages
assert result.get("ok") and result["body"]["text"] == "WANEES-HUB-OK"

# task.status
phone.send(json.dumps({"type": "call", "id": "proof-status-1", "to": "brain-stub-01",
                       "action": "task.status",
                       "args": {"conversation": "proof-conv-1", "turn_id": "proof-turn-1"}}))
result, _ = recv_until(phone, lambda x: x.get("type") == "result" and x.get("id") == "proof-status-1")
say(f"task.status -> state={result.get('body', {}).get('state')}")
assert result["body"]["state"] == "completed"

# approval push from brain -> phone approve call -> brain result
brain_state["ws"].send(json.dumps({"type": "event", "to": "*", "body": {
    "stage": "approval", "approval_id": "proof-appr-1", "any_device": True,
    "preview": "Slice 2 proof approval", "reason": "proof", "timeout": 120}}))
push, _ = recv_until(phone, lambda x: x.get("type") == "event" and not x.get("id"))
say(f"approval push received: stage={push.get('body', {}).get('stage')} from={push.get('from', {}).get('id')}")
assert push["body"]["approval_id"] == "proof-appr-1"
phone.send(json.dumps({"type": "call", "id": "proof-approve-1", "to": "brain-stub-01",
                       "action": "approve", "args": {"approval_id": "proof-appr-1", "allow": True}}))
result, _ = recv_until(phone, lambda x: x.get("type") == "result" and x.get("id") == "proof-approve-1")
say(f"approve -> status={result.get('body', {}).get('status')}")
assert result["body"]["status"] == "approved"

# stop
phone.send(json.dumps({"type": "call", "id": "proof-stop-1", "to": "brain-stub-01",
                       "action": "stop", "args": {"call": "proof-task-1"}}))
result, _ = recv_until(phone, lambda x: x.get("type") == "result" and x.get("id") == "proof-stop-1")
say(f"stop -> stopped={result.get('body', {}).get('stopped')}")
assert result["body"]["stopped"] is True

phone.close()
brain_state["stop"] = True
t.join(timeout=5)

# Revoke both proof keys.
with http() as c:
    for name, k in [("phone", PHONE_KEY), ("brain", BRAIN_KEY)]:
        r = c.post(f"{BASE}/v1/auth/sign-out", headers={"Authorization": f"Bearer {k}"}, json={})
        say(f"sign-out {name} key -> {r.status_code}")
    r = c.get(f"{BASE}/v1/me", headers={"Authorization": f"Bearer {PHONE_KEY}"})
    say(f"revoked phone key /v1/me -> {r.status_code} (expect 401)")

(HOME / "data/hub-proof-output.txt").write_text("\n".join(out) + "\n")
say("HUB PROOF PASS")

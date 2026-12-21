#!/usr/bin/env python3
"""Slice 3 live proof: phone simulator against the PUBLIC relay URL.

The simulator signs in as its own phone device (code flow, dev-log
sender), joins /v1/hub, and drives the real kernel brain
(wanees-brain-01) through: info, greeting, file task (tools + PDF),
memory recall, model chat, approval approve/deny (+late approve),
stop, busy, dedupe, context_lost, task.status. Phase 2 runs after a
wanees-hub restart (journal persistence); phase 3 after a relay
tunnel rotation (pointer self-heal). Seeds (sandbox files + one fact)
are setup only and cleaned up at the end; the sim key is revoked.

Usage: python3 proofs/slice3_phone_sim.py phase1|phase2|phase3
Output appended to proofs/slice3-sim-output.txt (no secret values).
"""
import json
import os
import pathlib
import re
import sys
import threading
import time
import urllib.request

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from wanees import config, memory, tools  # noqa: E402
from wanees.hub_client import WSConnection, _http_json  # noqa: E402
from wanees.isolation import SessionContext  # noqa: E402

RELAY = pathlib.Path.home() / "workspace/wanees-relay"
POINTER = RELAY / "data/relay-tunnel-url.txt"
RELAY_LOG = RELAY / "data/relay-server.log"
PROXY = "http://198.19.0.1:3128"
OWNER_USER = "wa-201000000000"
SANDBOX = config.SANDBOX_ROOT / OWNER_USER
STATE_FILE = pathlib.Path("/tmp/slice3-sim-state.json")
OUT = ROOT / "proofs/slice3-sim-output.txt"

out_lines = []
def say(s):
    print(s, flush=True)
    out_lines.append(s)

def flush_out():
    with OUT.open("a", encoding="utf-8") as f:
        f.write("\n".join(out_lines) + "\n")
    out_lines.clear()

# ---------------------------------------------------------------- phone ----
class Phone:
    def __init__(self, key):
        base = POINTER.read_text().strip()
        self.base = base
        self.ws = WSConnection(base.replace("https://", "wss://") + "/v1/hub",
                               key, PROXY)
        self.ws.connect()
        self.frames = []
        self.lock = threading.Lock()
        self.alive = True
        self.ws.send_json({"type": "hello", "device": {
            "id": "slice3-sim-phone", "name": "Slice3 Sim Phone",
            "kind": "phone", "os": "Android 16", "version": "0.1.0-proof",
            "actions": ["info", "shell", "files", "file.get", "file.put",
                        "open", "screen", "notify", "task", "task.status",
                        "approve", "stop", "approve.any"]}})
        self.reader = threading.Thread(target=self._read, daemon=True)
        self.reader.start()
        welcome = self.wait(lambda f: f.get("type") == "welcome", 30)
        self.devices = [d.get("id") for d in welcome.get("devices", [])]
        say(f"phone welcome: devices={self.devices} "
            f"features={(welcome.get('server') or {}).get('features')}")
        assert "wanees-brain-01" in self.devices, "brain device missing"

    def _read(self):
        while self.alive:
            try:
                raw = self.ws.recv_message(timeout=55)
            except Exception:
                return
            try:
                frame = json.loads(raw)
            except Exception:
                continue
            with self.lock:
                self.frames.append(frame)

    def wait(self, pred, timeout=60):
        end = time.time() + timeout
        seen = 0
        while time.time() < end:
            with self.lock:
                batch = self.frames[seen:]
                seen = len(self.frames)
            for f in batch:
                if pred(f):
                    return f
            time.sleep(0.05)
        raise TimeoutError("no matching frame in time")

    def call(self, action, args=None, cid=None, to="wanees-brain-01"):
        cid = cid or f"sim-{int(time.time()*1000)}-{len(self.frames)}"
        self.ws.send_json({"type": "call", "id": cid, "to": to,
                           "action": action, "args": args or {}})
        return cid

    def result(self, cid, timeout=120):
        return self.wait(lambda f: f.get("type") == "result"
                         and f.get("id") == cid, timeout)

    def events(self, cid):
        with self.lock:
            return [f["body"] for f in self.frames
                    if f.get("type") == "event" and f.get("id") == cid]

    def task(self, text, conversation, turn_id, new=True, timeout=300):
        cid = self.call("task", {"text": text, "conversation": conversation,
                                 "turn_id": turn_id,
                                 "new_conversation": new, "stream": True})
        return cid, self.result(cid, timeout)

    def close(self):
        self.alive = False
        self.ws.close()


def provision_phone_key():
    base = POINTER.read_text().strip()
    status, _ = _http_json("POST", f"{base}/v1/auth/code",
                           {"identifier": "owner@example.com"}, proxy=PROXY)
    assert status in (200, 204), status
    code = None
    for _ in range(20):
        time.sleep(0.5)
        for line in reversed(RELAY_LOG.read_text(errors="ignore").splitlines()):
            m = re.search(r"verification code for .*\(email\): (\d{6})", line)
            if m:
                code = m.group(1)
                break
        if code:
            break
    assert code, "code not in relay log"
    status, body = _http_json("POST", f"{base}/v1/auth/verify", {
        "identifier": "owner@example.com", "code": code,
        "device": "Slice3 Sim Phone", "device_id": "slice3-sim-phone",
        "device_kind": "phone"}, proxy=PROXY)
    key = body.get("api_key", "")
    assert status == 200 and key.startswith("nm_"), (status, str(body)[:160])
    say(f"sim phone key issued: prefix={key[:10]}...")
    return key


def load_state():
    if STATE_FILE.exists():
        return json.loads(STATE_FILE.read_text())
    return {}

def save_state(state):
    STATE_FILE.write_text(json.dumps(state))
    os.chmod(STATE_FILE, 0o600)


# ---------------------------------------------------------------- seeds ----
def seed():
    SANDBOX.mkdir(parents=True, exist_ok=True)
    (SANDBOX / "slice3-a.md").write_text(
        "# Glucose\n\nGlucose is a monosaccharide with an aldehyde group.\n",
        encoding="utf-8")
    (SANDBOX / "slice3-b.md").write_text(
        "# Fructose\n\nFructose is a monosaccharide with a ketone group.\n",
        encoding="utf-8")
    (SANDBOX / "slice3-delete-me.txt").write_text("delete me\n", encoding="utf-8")
    (SANDBOX / "slice3-keep-me.txt").write_text("keep me\n", encoding="utf-8")
    wa_ctx = SessionContext(user_id=OWNER_USER, session_id=OWNER_USER)
    memory.save_fact(wa_ctx, "slice3:proof", "كلمة الإثبات هي زعفران",
                     source="slice3-proof")
    say("seeds placed: slice3-a.md slice3-b.md slice3-delete-me.txt "
        "slice3-keep-me.txt + fact slice3:proof (WhatsApp-side ctx)")


def cleanup():
    for name in ("slice3-a.md", "slice3-b.md", "slice3-keep-me.txt",
                 "combined-study.pdf"):
        p = SANDBOX / name
        if p.exists():
            p.unlink()
    wa_ctx = SessionContext(user_id=OWNER_USER, session_id=OWNER_USER)
    memory.forget_fact(wa_ctx, "slice3:proof")
    say("cleanup done: seeds + generated PDF + proof fact removed")


# ---------------------------------------------------------------- phases ---
def phase1():
    say("=== PHASE 1: task / approval / stop / memory proofs ===")
    seed()
    key = provision_phone_key()
    state = {"key": key}
    save_state(state)
    phone = Phone(key)
    conv = "slice3-conv-1"

    # info
    cid = phone.call("info")
    info = phone.result(cid)["body"]
    say(f"info -> name={info.get('name')} actions={info.get('actions')}")
    assert info["name"] == "ونيس" and "task" in info["actions"]

    # greeting round trip
    cid, res = phone.task("ازيك يا ونيس", conv, "s3-t1")
    stages = [e["stage"] for e in phone.events(cid)]
    say(f"greeting -> stages={stages} text={res['body']['text'][:60]!r}")
    assert res["ok"] and res["body"]["state"] == "completed"

    # file task: tools + PDF
    cid, res = phone.task(
        "اجمع ملفين slice3-a.md و slice3-b.md في ملف pdf واحد", conv, "s3-t2")
    events = phone.events(cid)
    stages = [e["stage"] for e in events]
    tool_names = [e.get("name") for e in events if e["stage"] == "tool"]
    pdf = SANDBOX / "combined-study.pdf"
    say(f"file task -> stages={stages} tools={tool_names}")
    say(f"file task -> text={res['body']['text'][:140]!r}")
    assert res["ok"] and pdf.exists() and pdf.read_bytes()[:4] == b"%PDF"
    assert "make_pdf" in tool_names, tool_names
    say(f"PDF verified in kernel sandbox: {pdf.name} {pdf.stat().st_size} bytes")
    state["pdf_mtime"] = pdf.stat().st_mtime
    save_state(state)

    # dedupe: same turn_id returns stored result, no re-execution
    cid, res = phone.task(
        "اجمع ملفين slice3-a.md و slice3-b.md في ملف pdf واحد", conv, "s3-t2")
    assert res["ok"] and pdf.stat().st_mtime == state["pdf_mtime"]
    say("dedupe -> repeated turn_id returned stored result; PDF mtime unchanged")

    # memory recall (fact seeded WhatsApp-side, recalled via phone task)
    cid, res = phone.task("إيه كلمة الإثبات؟", conv, "s3-t3")
    say(f"memory recall -> {res['body']['text'][:100]!r}")
    assert "زعفران" in res["body"]["text"]

    # WhatsApp-side state check (read-only, same user/session family)
    wa_ctx = SessionContext(user_id=OWNER_USER, session_id=OWNER_USER)
    facts = memory.recall(wa_ctx, "كلمة الإثبات")
    found = tools.call(wa_ctx, "file_find", pattern="combined-study.pdf")
    say(f"whatsapp-side check -> facts={[f['key'] for f in facts]} "
        f"file_find matches={len(found.get('matches', []))}")
    assert any(f["key"] == "slice3:proof" for f in facts)
    assert found.get("matches"), "WhatsApp-side find must see the phone-made PDF"

    # model chat
    cid, res = phone.task("قول نكتة قصيرة عن القهوة", conv, "s3-t4",
                          timeout=300)
    say(f"model chat -> ok={res['ok']} text={res['body'].get('text','')[:120]!r}")
    assert res["ok"] and res["body"]["text"].strip()

    # context_lost
    cid = phone.call("task", {"text": "hello", "conversation": "slice3-never",
                              "turn_id": "s3-tx", "new_conversation": False})
    res = phone.result(cid)
    say(f"context_lost -> ok={res['ok']} error={res.get('error')}")
    assert not res["ok"] and res["error"] == "context_lost"

    # busy + status mid-run + stop
    slow_cid = phone.call("task", {
        "text": "اكتب مقال طويل ومفصل عن تاريخ القهوة في مصر من العصر المملوكي لحد النهاردة",
        "conversation": conv, "turn_id": "s3-t5",
        "new_conversation": False, "stream": True})
    phone.wait(lambda f: f.get("type") == "event" and f.get("id") == slow_cid
               and f["body"].get("stage") == "thinking", 60)
    st = phone.call("task.status", {"conversation": conv, "turn_id": "s3-t5"})
    st_body = phone.result(st)["body"]
    say(f"status mid-run -> state={st_body.get('state')} "
        f"events={len(st_body.get('events', []))}")
    assert st_body["state"] == "accepted"
    busy_cid = phone.call("task", {"text": "ازيك", "conversation": conv,
                                   "turn_id": "s3-t6",
                                   "new_conversation": False})
    busy_res = phone.result(busy_cid)
    say(f"busy -> ok={busy_res['ok']} error={busy_res.get('error')}")
    assert not busy_res["ok"] and busy_res["error"] == "busy"
    stop_cid = phone.call("stop", {"call": slow_cid})
    stopped = phone.result(stop_cid)["body"]["stopped"]
    say(f"stop -> stopped={stopped}")
    assert stopped is True
    slow_res = phone.result(slow_cid, timeout=180)
    say(f"stopped task result -> ok={slow_res['ok']} error={slow_res.get('error')}")
    assert not slow_res["ok"] and slow_res["error"] == "cancelled"
    st = phone.call("task.status", {"conversation": conv, "turn_id": "s3-t5"})
    assert phone.result(st)["body"]["state"] == "cancelled"
    say("status after stop -> cancelled")

    # approval: approve executes
    target = SANDBOX / "slice3-delete-me.txt"
    cid = phone.call("task", {"text": "احذف ملف slice3-delete-me.txt",
                              "conversation": conv, "turn_id": "s3-t7",
                              "new_conversation": False})
    approval = phone.wait(
        lambda f: f.get("type") == "event" and f.get("id") == cid
        and f["body"].get("stage") == "approval", 120)
    ab = approval["body"]
    say(f"approval event -> preview={ab['preview']!r} risk={ab['risk']} "
        f"grant_key={ab['grant_key']} timeout={ab['timeout']}")
    assert "slice3-delete-me.txt" in ab["preview"] and "هحذف" in ab["preview"]
    assert target.exists(), "file must exist before approval"
    ac = phone.call("approve", {"approval_id": ab["approval_id"],
                                "allow": True})
    ares = phone.result(ac)
    say(f"approve -> {ares['body']}")
    assert ares["body"]["status"] == "approved"
    res = phone.result(cid, timeout=120)
    say(f"task after approval -> text={res['body']['text'][:160]!r}")
    assert not target.exists(), "approved delete must execute"
    stages = [e["stage"] for e in phone.events(cid)]
    assert "approval_result" in stages
    say("approved delete executed; file gone; approval_result received")

    # approval: deny never executes (+ late approve is inert)
    keep = SANDBOX / "slice3-keep-me.txt"
    cid = phone.call("task", {"text": "احذف ملف slice3-keep-me.txt",
                              "conversation": conv, "turn_id": "s3-t8",
                              "new_conversation": False})
    approval = phone.wait(
        lambda f: f.get("type") == "event" and f.get("id") == cid
        and f["body"].get("stage") == "approval", 120)
    card_id = approval["body"]["approval_id"]
    ac = phone.call("approve", {"approval_id": card_id, "allow": False})
    assert phone.result(ac)["body"]["status"] == "denied"
    res = phone.result(cid, timeout=120)
    say(f"denied task -> text={res['body']['text'][:160]!r}")
    assert keep.exists(), "denied delete must not execute"
    ac = phone.call("approve", {"approval_id": card_id, "allow": True})
    late = phone.result(ac)
    time.sleep(1)
    say(f"late approve after deny -> {late['body']} file_exists={keep.exists()}")
    assert keep.exists(), "late approval must never execute"

    # WhatsApp health regression
    with urllib.request.urlopen("http://127.0.0.1:3102/health", timeout=5) as r:
        say(f"whatsapp /health -> {r.status} {r.read().decode()[:60]}")
        assert r.status == 200

    state["conv"] = conv
    state["done_turn"] = "s3-t2"
    save_state(state)
    phone.close()
    say("PHASE 1 PASS")
    flush_out()


def phase2():
    say("=== PHASE 2: after wanees-hub restart ===")
    state = load_state()
    phone = Phone(state["key"])
    st = phone.call("task.status", {"conversation": state["conv"],
                                    "turn_id": state["done_turn"]})
    body = phone.result(st)["body"]
    say(f"status of pre-restart turn -> state={body.get('state')}")
    assert body["state"] == "completed", "journal must survive restart"
    cid, res = phone.task("ازيك يا ونيس", state["conv"], "s3-t9", new=False)
    say(f"post-restart task -> ok={res['ok']} text={res['body']['text'][:60]!r}")
    assert res["ok"]
    phone.close()
    say("PHASE 2 PASS")
    flush_out()


def phase3():
    say("=== PHASE 3: after relay tunnel rotation ===")
    state = load_state()
    phone = Phone(state["key"])
    say(f"sim reconnected via pointer: {phone.base}")
    cid, res = phone.task("ازيك يا ونيس", state["conv"], "s3-t10", new=False)
    say(f"post-rotation task -> ok={res['ok']} text={res['body']['text'][:60]!r}")
    assert res["ok"]
    phone.close()
    # revoke sim key + cleanup
    base = POINTER.read_text().strip()
    status, _ = _http_json("POST", f"{base}/v1/auth/sign-out",
                           {}, {"Authorization": f"Bearer {state['key']}"},
                           proxy=PROXY)
    say(f"sim key sign-out -> {status}")
    status, _ = _http_json("GET", f"{base}/v1/me",
                           None, {"Authorization": f"Bearer {state['key']}"},
                           proxy=PROXY)
    say(f"revoked sim key /v1/me -> {status} (expect 401)")
    assert status == 401
    cleanup()
    say("PHASE 3 PASS")
    flush_out()


if __name__ == "__main__":
    phase = sys.argv[1] if len(sys.argv) > 1 else "phase1"
    {"phase1": phase1, "phase2": phase2, "phase3": phase3}[phase]()

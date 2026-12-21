#!/usr/bin/env python3
"""Slice 3.5 live proof: brain knows + drives the phone app.

The simulator phone joins the PUBLIC relay hub advertising the shared
contract (capabilities + screens + permission states), answers the
brain's call{capabilities} / call{device_tool} / call{open_screen},
and drives real turns: capability question answered from the
registry, ungated contacts.read, gated sms.send (approve executes
once, deny never), gated alarm.set, open_screen deep link, SMS
permission denied (honest Arabic, nothing sent), phone offline
(honest failure from a second device). The sim keys are revoked and
the sim registry entries removed at the end.

Usage: python3 proofs/slice35_phone_sim.py
Output appended to proofs/slice35-sim-output.txt (no secret values).
"""
import json
import pathlib
import re
import sys
import threading
import time
import urllib.request

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from wanees import capabilities, config, gate  # noqa: E402
from wanees.hub_client import WSConnection, _http_json  # noqa: E402

RELAY = pathlib.Path.home() / "workspace/wanees-relay"
POINTER = RELAY / "data/relay-tunnel-url.txt"
RELAY_LOG = RELAY / "data/relay-server.log"
PROXY = "http://198.19.0.1:3128"
OWNER_USER = "wa-201000000000"
OUT = ROOT / "proofs/slice35-sim-output.txt"

out_lines = []
def say(s):
    print(s, flush=True)
    out_lines.append(s)

def flush_out():
    with OUT.open("a", encoding="utf-8") as f:
        f.write("\n".join(out_lines) + "\n")
    out_lines.clear()

CAPS = [
    {"id": "contacts.read", "name_ar": "قراءة جهات الاتصال",
     "description_ar": "البحث في جهات الاتصال",
     "params": [{"name": "query", "type": "string", "required": False}],
     "permission": "contacts", "gated": False},
    {"id": "alarm.set", "name_ar": "ضبط منبه",
     "description_ar": "ضبط منبه على الموبايل",
     "params": [{"name": "time", "type": "string", "required": True},
                {"name": "label", "type": "string", "required": False}],
     "permission": "alarms", "gated": True},
    {"id": "sms.send", "name_ar": "إرسال رسالة",
     "description_ar": "إرسال رسالة نصية من الموبايل",
     "params": [{"name": "to", "type": "string", "required": True},
                {"name": "text", "type": "string", "required": True}],
     "permission": "sms", "gated": True},
    {"id": "app.launch", "name_ar": "فتح تطبيق",
     "description_ar": "فتح تطبيق على الموبايل",
     "params": [{"name": "app", "type": "string", "required": True}],
     "permission": None, "gated": False},
]
SCREENS = [
    {"id": "home", "name_ar": "الرئيسية", "deep_link": "wanees://home",
     "purpose_ar": "الشاشة الرئيسية", "main_actions": ["chat"]},
    {"id": "settings", "name_ar": "الإعدادات",
     "deep_link": "wanees://settings",
     "purpose_ar": "إعدادات التطبيق والصلاحيات",
     "main_actions": ["permissions"]},
    {"id": "chat", "name_ar": "المحادثة", "deep_link": "wanees://chat",
     "purpose_ar": "محادثة ونيس", "main_actions": ["send"]},
]
CONTACTS = [{"name": "أحمد", "phone": "01000000000"},
            {"name": "سارة", "phone": "01000000000"}]


class Phone:
    def __init__(self, key, device_id, name, kind="phone", with_caps=True):
        base = POINTER.read_text().strip()
        self.base = base
        self.device_id = device_id
        self.ws = WSConnection(base.replace("https://", "wss://") + "/v1/hub",
                               key, PROXY)
        self.ws.connect()
        self.frames = []
        self.lock = threading.Lock()
        self.alive = True
        self.permission_states = {"contacts": "granted", "sms": "granted",
                                  "alarms": "granted"}
        self.sent_sms = []
        self.alarms = []
        self.opened = []
        self.device_calls = []
        actions = ["task", "task.status", "approve", "stop"]
        if with_caps:
            actions += ["capabilities", "device_tool", "open_screen",
                        "approve.any"]
        device = {"id": device_id, "name": name, "kind": kind,
                  "os": "Android 16", "version": "0.1.0-proof",
                  "actions": actions}
        if with_caps:
            device["capabilities"] = CAPS
            device["screens"] = SCREENS
        self.ws.send_json({"type": "hello", "device": device})
        self.reader = threading.Thread(target=self._read, daemon=True)
        self.reader.start()
        welcome = self.wait(lambda f: f.get("type") == "welcome", 30)
        self.devices = [d.get("id") for d in welcome.get("devices", [])]
        say(f"{device_id} welcome: devices={self.devices}")
        assert "wanees-brain-01" in self.devices, "brain device missing"

    # -- brain-initiated calls -------------------------------------------
    def _payload(self):
        return {"capabilities": CAPS, "screens": SCREENS,
                "permission_states": dict(self.permission_states)}

    def _answer_brain_call(self, frame):
        cid = frame["id"]
        action = frame.get("action")
        args = frame.get("args") or {}

        def reply(body, ok=True, error=None):
            out = {"type": "result", "id": cid, "ok": ok, "body": body}
            if error:
                out["error"] = error
            self.ws.send_json(out)

        if action == "capabilities":
            reply(self._payload())
        elif action == "device_tool":
            self.device_calls.append(dict(args))
            tool_id = args.get("tool_id")
            targs = args.get("args") or {}
            if tool_id == "contacts.read":
                q = targs.get("query") or ""
                rows = [c for c in CONTACTS if q in c["name"]] if q else CONTACTS
                reply({"ok": True, "data": {"contacts": rows}})
            elif tool_id == "sms.send":
                self.sent_sms.append(dict(targs))
                reply({"ok": True, "data": {"sent": True}})
            elif tool_id == "alarm.set":
                self.alarms.append(dict(targs))
                reply({"ok": True, "data": {"set": True}})
            elif tool_id == "app.launch":
                reply({"ok": True, "data": {"launched": targs.get("app", "")}})
            else:
                reply({"ok": False, "error_ar": "أداة مش معروفة"},
                      ok=False, error="unknown_tool")
        elif action == "open_screen":
            self.opened.append(dict(args))
            reply({"ok": True, "data": {"opened": args.get("screen_id", "")}})
        elif action == "info":
            reply({"name": "Sim Phone", "actions": ["capabilities",
                                                    "device_tool"]})
        else:
            reply({}, ok=False, error="unknown_action")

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
            if frame.get("type") == "call":
                try:
                    self._answer_brain_call(frame)
                except Exception as exc:  # noqa: BLE001
                    say(f"responder error: {type(exc).__name__}")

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
        cid = cid or f"s35-{int(time.time()*1000)}-{len(self.frames)}"
        self.ws.send_json({"type": "call", "id": cid, "to": to,
                           "action": action, "args": args or {}})
        return cid

    def result(self, cid, timeout=180):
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

    def approval_task(self, text, conversation, turn_id, new=False):
        cid = self.call("task", {"text": text, "conversation": conversation,
                                 "turn_id": turn_id,
                                 "new_conversation": new, "stream": True})
        approval = self.wait(
            lambda f: f.get("type") == "event" and f.get("id") == cid
            and f["body"].get("stage") == "approval", 120)
        return cid, approval["body"]

    def close(self):
        self.alive = False
        try:
            self.ws.close()
        except Exception:
            pass


STATE_FILE = pathlib.Path("/tmp/slice35-sim-state.json")


def _load_state():
    if STATE_FILE.exists():
        return json.loads(STATE_FILE.read_text())
    return {}


def _save_state(state):
    STATE_FILE.write_text(json.dumps(state))
    STATE_FILE.chmod(0o600)


def provision_key(device_id, name, kind="phone"):
    state = _load_state()
    saved = state.get(device_id)
    if saved:
        base = POINTER.read_text().strip()
        status, _ = _http_json("GET", f"{base}/v1/me", None,
                               {"Authorization": f"Bearer {saved}"},
                               proxy=PROXY)
        if status == 200:
            say(f"reusing saved sim key for {device_id}")
            return saved
    key = _provision_key_fresh(device_id, name, kind)
    state[device_id] = key
    _save_state(state)
    return key


def _provision_key_fresh(device_id, name, kind="phone"):
    base = POINTER.read_text().strip()
    status = None
    for attempt in range(8):  # relay pace-limits code issuance (429)
        status, _ = _http_json("POST", f"{base}/v1/auth/code",
                               {"identifier": "owner@example.com"},
                               proxy=PROXY)
        if status in (200, 204):
            break
        say(f"code request -> {status}; backing off (attempt {attempt + 1})")
        time.sleep(15)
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
        "device": name, "device_id": device_id,
        "device_kind": kind}, proxy=PROXY)
    key = body.get("api_key", "")
    assert status == 200 and key.startswith("nm_"), (status, str(body)[:160])
    say(f"sim key issued for {device_id}: prefix={key[:10]}...")
    return key


def revoke(key, device_id):
    base = POINTER.read_text().strip()
    status, _ = _http_json("POST", f"{base}/v1/auth/sign-out",
                           {}, {"Authorization": f"Bearer {key}"},
                           proxy=PROXY)
    say(f"{device_id} key sign-out -> {status}")
    status, _ = _http_json("GET", f"{base}/v1/me",
                           None, {"Authorization": f"Bearer {key}"},
                           proxy=PROXY)
    say(f"revoked {device_id} key /v1/me -> {status} (expect 401)")
    assert status == 401


def wait_registry(device_id, timeout=40):
    end = time.time() + timeout
    reg = capabilities.registry()
    while time.time() < end:
        rec = reg.device(OWNER_USER, device_id)
        if rec and rec.get("capabilities"):
            return rec
        time.sleep(0.5)
    raise AssertionError("registry never filled for sim phone")


def main():
    say("=== SLICE 3.5 LIVE PROOF: brain knows + drives the app ===")
    key = provision_key("slice35-sim-phone", "Slice35 Sim Phone")
    phone = Phone(key, "slice35-sim-phone", "Slice35 Sim Phone")
    RUN = str(int(time.time()))
    conv = f"slice35-conv-{RUN}"

    # registry fills from brain-initiated call{capabilities}
    rec = wait_registry("slice35-sim-phone")
    cap_ids = [c["id"] for c in rec["capabilities"]]
    say(f"registry persisted: device=slice35-sim-phone caps={cap_ids} "
        f"screens={[s['id'] for s in rec['screens']]} online={rec['online']}")
    assert cap_ids == ["contacts.read", "alarm.set", "sms.send", "app.launch"]
    on_disk = json.loads(
        (config.DATA_DIR / "capabilities.json").read_text(encoding="utf-8"))
    disk_caps = on_disk["users"][OWNER_USER]["devices"]["slice35-sim-phone"]["capabilities"]
    say(f"capabilities.json on disk: {len(disk_caps)} caps for sim phone")
    assert len(disk_caps) == 4

    # 1) capability question answered from the registry
    cid, res = phone.task("تقدر تعمل إيه على موبايلي؟", conv, f"s35-{RUN}-t1")
    text = res["body"]["text"]
    say(f"capability question -> {text!r}")
    assert res["ok"]
    for needle in ("قراءة جهات الاتصال", "إرسال رسالة", "ضبط منبه",
                   "بحتاج موافقتك", "الإعدادات"):
        assert needle in text, f"missing {needle!r} in capability answer"

    # 2) ungated invocation: contacts.read
    cid, res = phone.task("دور على أحمد في جهات الاتصال", conv, f"s35-{RUN}-t2",
                          new=False)
    text = res["body"]["text"]
    say(f"contacts task -> {text!r}")
    assert "أحمد" in text and "01000000000" in text
    assert any(c.get("tool_id") == "contacts.read"
               for c in phone.device_calls), phone.device_calls
    say(f"phone saw device_tool calls: "
        f"{[c.get('tool_id') for c in phone.device_calls]}")

    # 3) gated sms.send: approve executes
    cid, ab = phone.approval_task("ابعت رسالة لأحمد: أهلا بيك", conv, f"s35-{RUN}-t3")
    say(f"sms approval event -> preview={ab['preview']!r} "
        f"risk={ab['risk']} timeout={ab['timeout']}")
    assert "هبعت رسالة لأحمد" in ab["preview"] and "أهلا بيك" in ab["preview"]
    assert phone.sent_sms == [], "nothing may send before approval"
    ac = phone.call("approve", {"approval_id": ab["approval_id"],
                                "allow": True})
    assert phone.result(ac)["body"]["status"] == "approved"
    res = phone.result(cid)
    say(f"sms approved task -> {res['body']['text']!r}")
    assert len(phone.sent_sms) == 1
    assert phone.sent_sms[0]["to"] == "أحمد"
    say(f"phone executed sms.send once: {phone.sent_sms}")

    # 4) gated sms.send: deny never executes
    cid, ab = phone.approval_task("ابعت رسالة لسارة: سلام", conv, f"s35-{RUN}-t4")
    ac = phone.call("approve", {"approval_id": ab["approval_id"],
                                "allow": False})
    assert phone.result(ac)["body"]["status"] == "denied"
    res = phone.result(cid)
    say(f"sms denied task -> {res['body']['text']!r}")
    assert "رفضت" in res["body"]["text"]
    assert len(phone.sent_sms) == 1, "denied sms must not execute"

    # 5) gated alarm.set
    cid, ab = phone.approval_task("حط منبه على الموبايل الساعة 7", conv,
                                  f"s35-{RUN}-t5")
    say(f"alarm approval event -> preview={ab['preview']!r}")
    assert "منبه" in ab["preview"]
    ac = phone.call("approve", {"approval_id": ab["approval_id"],
                                "allow": True})
    assert phone.result(ac)["body"]["status"] == "approved"
    res = phone.result(cid)
    say(f"alarm approved task -> {res['body']['text']!r}")
    assert len(phone.alarms) == 1 and phone.alarms[0].get("time") == "07:00"
    say(f"phone executed alarm.set: {phone.alarms}")

    # 6) open_screen deep link
    cid, res = phone.task("افتح شاشة الإعدادات", conv, f"s35-{RUN}-t6", new=False)
    text = res["body"]["text"]
    say(f"open screen task -> {text!r}")
    assert "فتحت شاشة الإعدادات" in text
    assert phone.opened and phone.opened[0]["deep_link"] == "wanees://settings"
    say(f"phone received open_screen: {phone.opened}")

    # 7) permission denied: honest Arabic, no card, nothing sent
    phone.permission_states["sms"] = "denied"
    pc = phone.call("capabilities", phone._payload())
    pres = phone.result(pc)
    say(f"permission push -> brain reply ok={pres['ok']} "
        f"caps={pres['body'].get('capabilities')}")
    time.sleep(1)
    cid, res = phone.task("ابعت رسالة لأحمد: تاني", conv, f"s35-{RUN}-t7",
                          new=False)
    text = res["body"]["text"]
    say(f"sms with denied permission -> {text!r}")
    assert "الرسايل" in text and ("إذن" in text or "صلاحية" in text)
    assert len(phone.sent_sms) == 1, "denied-permission sms must not send"
    stages = [e["stage"] for e in phone.events(cid)]
    assert "approval" not in stages, "no card may park without permission"
    phone.permission_states["sms"] = "granted"
    pc = phone.call("capabilities", phone._payload())
    phone.result(pc)

    # 8) phone offline: second device gets an honest failure
    phone.close()
    time.sleep(3)
    tablet_key = provision_key("slice35-sim-tablet", "Slice35 Sim Tablet",
                               kind="web")
    tablet = Phone(tablet_key, "slice35-sim-tablet", "Slice35 Sim Tablet",
                   kind="web", with_caps=False)
    cid, res = tablet.task("ابعت رسالة لأحمد: أهلا", f"slice35-conv2-{RUN}",
                           f"s35-{RUN}-t8")
    text = res["body"]["text"]
    say(f"offline sms task (from tablet) -> {text!r}")
    assert "مش متصل" in text, "offline phone must fail honestly"
    cid, res = tablet.task("تقدر تعمل إيه على موبايلي؟", f"slice35-conv2-{RUN}",
                           f"s35-{RUN}-t9", new=False)
    text = res["body"]["text"]
    say(f"offline capability question -> {text!r}")
    assert "مش متصل" in text and "قراءة جهات الاتصال" in text
    tablet.close()

    # registry kept last-known, marked stale
    rec = capabilities.registry().device(OWNER_USER,
                                         "slice35-sim-phone")
    say(f"registry after offline: online={rec['online']} stale={rec['stale']} "
        f"caps={len(rec['capabilities'])} updated_at={rec['updated_at']}")
    assert rec["online"] is False and rec["stale"] is True
    assert len(rec["capabilities"]) == 4

    # health regression
    with urllib.request.urlopen("http://127.0.0.1:3102/health", timeout=5) as r:
        say(f"whatsapp /health -> {r.status}")
        assert r.status == 200
    base = POINTER.read_text().strip()
    with urllib.request.urlopen(f"{base}/healthz", timeout=10) as r:
        say(f"relay public /healthz -> {r.status}")
        assert r.status == 200

    # cleanup: revoke keys, drop sim registry entries + any stray cards
    revoke(key, "slice35-sim-phone")
    revoke(tablet_key, "slice35-sim-tablet")
    reg = capabilities.registry()
    reg.remove_device(OWNER_USER, "slice35-sim-phone")
    reg.remove_device(OWNER_USER, "slice35-sim-tablet")
    left = [c for c in gate.list_pending(OWNER_USER)
            if (c.get("args") or {}).get("device_id", "").startswith("slice35")]
    for c in left:
        gate.decide(c["id"], "denied", OWNER_USER)
    STATE_FILE.unlink(missing_ok=True)
    say(f"cleanup: sim registry entries removed; stray sim cards denied: "
        f"{len(left)}")
    say("SLICE 3.5 LIVE PROOF PASS")
    flush_out()


if __name__ == "__main__":
    main()

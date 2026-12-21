"""Slice 3.5 proofs (unit level): brain knows + drives the phone app.

Covers the capability registry (persist / stale / isolation / Arabic
surfaces), brain-initiated hub calls (capabilities refresh, ungated
device_tool, gated approve/deny exactly-once, permission-denied and
offline honesty, open_screen), the cross-process request queue, and
the main-loop device routes. The transport is captured and answered
by a scripted phone responder — no network. Live end-to-end proof
against the public relay is proofs/slice35_phone_sim.py.

Run: python3 -m unittest tests.test_next_capabilities -v
"""
import shutil
import sys
import tempfile
import threading
import time
import unittest
import uuid
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from wanees import capabilities, card_execution, config, gate, hub_client, tools  # noqa: E402
from wanees.capabilities import CapabilityRegistry  # noqa: E402
from wanees.hub_client import HubBrain  # noqa: E402
from wanees.isolation import SessionContext  # noqa: E402

USER = f"captest-{uuid.uuid4().hex[:8]}"
PHONE = "captest-phone-1"

PAYLOAD = {
    "capabilities": [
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
         "description_ar": "إرسال رسالة نصية",
         "params": [{"name": "to", "type": "string", "required": True},
                    {"name": "text", "type": "string", "required": True}],
         "permission": "sms", "gated": True},
        {"id": "app.launch", "name_ar": "فتح تطبيق",
         "description_ar": "فتح تطبيق على الموبايل",
         "params": [{"name": "app", "type": "string", "required": True}],
         "permission": None, "gated": False},
    ],
    "screens": [
        {"id": "home", "name_ar": "الرئيسية", "deep_link": "wanees://home",
         "purpose_ar": "الشاشة الرئيسية", "main_actions": ["chat"]},
        {"id": "settings", "name_ar": "الإعدادات",
         "deep_link": "wanees://settings",
         "purpose_ar": "إعدادات التطبيق", "main_actions": ["permissions"]},
    ],
    "permission_states": {"contacts": "granted", "sms": "granted",
                          "alarms": "granted"},
}

CONTACTS = [{"name": "أحمد", "phone": "01000000000"},
            {"name": "سارة", "phone": "01000000000"}]


def _cleanup_user(user_id: str) -> None:
    with gate._locked():
        cards = gate._load()
        cards = {k: v for k, v in cards.items()
                 if v.get("user_id") != user_id}
        gate._save(cards)
    shutil.rmtree(config.SANDBOX_ROOT / user_id, ignore_errors=True)


class PhoneResponder:
    """Scripted phone: answers brain-initiated hub calls."""

    def __init__(self, brain: HubBrain):
        self.brain = brain
        self.sent_sms: list[dict] = []
        self.alarms: list[dict] = []
        self.launched: list[str] = []
        self.opened: list[dict] = []
        self.calls: list[dict] = []
        self.payload = PAYLOAD

    def handle(self, frame: dict) -> None:
        if frame.get("type") != "call":
            return
        self.calls.append(frame)
        cid = frame["id"]
        action = frame.get("action")
        args = frame.get("args") or {}

        def answer(body, ok=True, error=None):
            out = {"type": "result", "id": cid, "ok": ok, "body": body,
                   "from": {"id": PHONE, "name": "Sim", "kind": "phone"}}
            if error:
                out["error"] = error
            threading.Timer(0.02, lambda: self.brain._dispatch(out)).start()

        if action == "capabilities":
            answer(self.payload)
        elif action == "device_tool":
            tool_id = args.get("tool_id")
            targs = args.get("args") or {}
            if tool_id == "contacts.read":
                q = targs.get("query") or ""
                rows = [c for c in CONTACTS if q in c["name"]] if q else CONTACTS
                answer({"ok": True, "data": {"contacts": rows}})
            elif tool_id == "sms.send":
                self.sent_sms.append(dict(targs))
                answer({"ok": True, "data": {"sent": True}})
            elif tool_id == "alarm.set":
                self.alarms.append(dict(targs))
                answer({"ok": True, "data": {"set": True}})
            elif tool_id == "app.launch":
                self.launched.append(targs.get("app", ""))
                answer({"ok": True, "data": {"launched": targs.get("app", "")}})
            else:
                answer({"ok": False, "error_ar": "أداة مش معروفة"},
                       ok=False, error="unknown_tool")
        elif action == "open_screen":
            self.opened.append(dict(args))
            answer({"ok": True, "data": {"opened": args.get("screen_id", "")}})
        else:
            answer({}, ok=False, error="unknown_action")


class StubLoop:
    def turn(self, ctx: SessionContext, text: str) -> dict:
        t = text.strip()
        if t.startswith("sms "):
            _tag, to, body = t.split(" ", 2)
            r = tools.call(ctx, "device_tool", tool_id="sms.send",
                           args={"to": to, "text": body})
            return {"status": "ok", "reply": r.get("reply", "")}
        return {"status": "ok", "reply": f"echo:{t}"}


class CapCase(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="captest-"))
        self._saved_registry = capabilities._REGISTRY
        self.registry = CapabilityRegistry(self.tmp)
        capabilities._REGISTRY = self.registry
        self.loop = StubLoop()
        self.brain = HubBrain(self.loop, "nm_testkey", kernel_user=USER,
                              data_dir=self.tmp, proxy="")
        self.brain.registry = self.registry
        self.frames: list[dict] = []
        self.phone = PhoneResponder(self.brain)

        def send(frame):
            self.frames.append(frame)
            self.phone.handle(frame)
            return True

        self.brain._send = send
        self.brain._connected = True
        self.brain.features = ["event_push"]
        hub_client.set_active_brain(self.brain)
        self.ctx = SessionContext(user_id=USER, session_id="hub-captest")
        (config.SANDBOX_ROOT / USER).mkdir(parents=True, exist_ok=True)
        # phone online with a full map
        self.registry.update_from_payload(USER, PHONE, PAYLOAD,
                                          name="Sim Phone")
        with self.brain._lock:
            self.brain._devices[PHONE] = {
                "id": PHONE, "name": "Sim Phone", "kind": "phone",
                "online": True,
                "actions": ["capabilities", "device_tool", "open_screen",
                            "approve.any", "task"]}

    def tearDown(self):
        hub_client.set_active_brain(None)
        capabilities._REGISTRY = self._saved_registry
        _cleanup_user(USER)
        shutil.rmtree(self.tmp, ignore_errors=True)

    # helpers ---------------------------------------------------------------
    def outbound(self, action=None):
        return [f for f in self.frames
                if f.get("type") == "call"
                and (action is None or f.get("action") == action)]

    def call_brain(self, action, args=None, sender=PHONE):
        cid = f"c-{uuid.uuid4().hex[:8]}"
        self.brain._on_call({"type": "call", "id": cid,
                             "from": {"id": sender, "name": "Sim",
                                      "kind": "phone"},
                             "action": action, "args": args or {}})
        return cid

    def wait_frame(self, pred, timeout=10.0):
        end = time.time() + timeout
        while time.time() < end:
            for f in list(self.frames):
                if pred(f):
                    return f
            time.sleep(0.02)
        raise AssertionError("no matching frame")


class TestRegistry(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="capreg-"))
        self.reg = CapabilityRegistry(self.tmp)

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_persist_stale_isolation(self):
        self.reg.update_from_payload(USER, PHONE, PAYLOAD, name="Sim")
        reg2 = CapabilityRegistry(self.tmp)
        rec, cap = reg2.find_capability(USER, "sms.send")
        self.assertEqual(cap["name_ar"], "إرسال رسالة")
        self.assertEqual(cap["permission_state"], "granted")
        self.assertTrue(rec["online"])
        # isolation: another user sees nothing
        self.assertEqual(reg2.devices("someone-else"), [])
        self.assertEqual(reg2.find_capability("someone-else", "sms.send"),
                         (None, None))
        # offline keeps the map, marked stale
        reg2.mark_offline(USER, PHONE)
        rec, cap = reg2.find_capability(USER, "sms.send")
        self.assertFalse(rec["online"])
        self.assertTrue(rec["stale"])
        self.assertIsNotNone(cap)

    def test_summary_and_context_arabic(self):
        self.reg.update_from_payload(USER, PHONE, PAYLOAD)
        summary = self.reg.summary_ar(USER)
        self.assertIn("قراءة جهات الاتصال", summary)
        self.assertIn("بحتاج موافقتك", summary)
        self.assertIn("الإعدادات", summary)
        block = self.reg.context_block(USER)
        self.assertIn("sms.send", block)
        self.assertIn("بموافقة", block)
        empty = self.reg.summary_ar("nobody")
        self.assertIn("لسه معرفش", empty)

    def test_summary_prefers_mapped_phone_over_online_capless(self):
        self.reg.update_from_payload(USER, PHONE, PAYLOAD)
        self.reg.mark_offline(USER, PHONE)
        self.reg.note_device(USER, {"id": "web-1", "name": "Web",
                                    "kind": "web", "online": True,
                                    "actions": ["task"]})
        summary = self.reg.summary_ar(USER)
        self.assertIn("مش متصل", summary)
        self.assertIn("قراءة جهات الاتصال", summary)

    def test_close_matches(self):
        self.reg.update_from_payload(USER, PHONE, PAYLOAD)
        close = self.reg.close_matches(USER, "contacts.reed")
        self.assertIn("contacts.read", close)


class TestBrainCalls(CapCase):
    def test_refresh_on_welcome(self):
        # fresh registry: welcome triggers call{capabilities}
        self.registry.remove_device(USER, PHONE)
        self.brain._cap_requested.clear()
        self.brain._dispatch({"type": "welcome", "device_id": "wanees-brain-01",
                              "server": {"features": ["event_push"]},
                              "devices": [{"id": PHONE, "name": "Sim Phone",
                                           "kind": "phone", "online": True,
                                           "actions": ["capabilities",
                                                       "device_tool"]}]})
        deadline = time.time() + 5
        while time.time() < deadline:
            rec, cap = self.registry.find_capability(USER, "contacts.read")
            if cap:
                break
            time.sleep(0.05)
        self.assertIsNotNone(cap, "registry must fill from capabilities call")
        self.assertTrue(self.outbound("capabilities"))

    def test_refresh_retries_on_reconnect(self):
        # phone goes offline then back online: map refreshes again
        self.brain._dispatch({"type": "devices", "devices": [
            {"id": PHONE, "name": "Sim Phone", "kind": "phone",
             "online": False, "actions": ["capabilities"]}]})
        before = len(self.outbound("capabilities"))
        self.brain._dispatch({"type": "devices", "devices": [
            {"id": PHONE, "name": "Sim Phone", "kind": "phone",
             "online": True, "actions": ["capabilities", "device_tool"]}]})
        deadline = time.time() + 5
        while time.time() < deadline:
            if len(self.outbound("capabilities")) > before:
                break
            time.sleep(0.05)
        self.assertGreater(len(self.outbound("capabilities")), before)

    def test_ungated_contacts(self):
        r = tools.call(self.ctx, "device_tool", tool_id="contacts.read",
                       args={"query": "أحمد"})
        self.assertEqual(r["status"], "ok")
        self.assertIn("أحمد", r["reply"])
        self.assertNotIn("سارة", r["reply"])
        calls = self.outbound("device_tool")
        self.assertEqual(len(calls), 1)
        self.assertEqual(calls[0]["to"], PHONE)
        self.assertEqual(calls[0]["args"]["tool_id"], "contacts.read")
        self.assertIn("turn_id", calls[0]["args"])

    def test_unknown_capability_honest(self):
        r = tools.call(self.ctx, "device_tool", tool_id="contacts.reed",
                       args={})
        self.assertEqual(r["status"], "error")
        self.assertEqual(r["error"], "unknown_capability")
        self.assertIn("contacts.read", r["reply"])
        self.assertEqual(self.outbound("device_tool"), [])

    def test_permission_denied_honest(self):
        payload = json_clone(PAYLOAD)
        payload["permission_states"]["sms"] = "denied"
        self.registry.update_from_payload(USER, PHONE, payload)
        r = tools.call(self.ctx, "device_tool", tool_id="sms.send",
                       args={"to": "أحمد", "text": "أهلا"})
        self.assertEqual(r["status"], "error")
        self.assertEqual(r["error"], "permission_denied")
        self.assertIn("الرسايل", r["reply"])
        self.assertEqual(self.outbound("device_tool"), [])
        self.assertEqual(gate.list_pending(USER), [])

    def test_offline_honest(self):
        self.registry.mark_offline(USER, PHONE)
        r = tools.call(self.ctx, "device_tool", tool_id="contacts.read",
                       args={})
        self.assertEqual(r["status"], "error")
        self.assertEqual(r["error"], "phone_offline")
        self.assertIn("مش متصل", r["reply"])
        self.assertEqual(self.outbound("device_tool"), [])

    def test_open_screen(self):
        r = tools.call(self.ctx, "open_screen", screen_id="settings")
        self.assertEqual(r["status"], "ok")
        self.assertIn("الإعدادات", r["reply"])
        self.assertEqual(len(self.phone.opened), 1)
        self.assertEqual(self.phone.opened[0]["deep_link"], "wanees://settings")
        bad = tools.call(self.ctx, "open_screen", screen_id="nope")
        self.assertEqual(bad["error"], "unknown_screen")
        self.assertIn("settings", bad["reply"])

    def test_app_capabilities_tool(self):
        r = tools.call(self.ctx, "app_capabilities")
        self.assertEqual(r["status"], "ok")
        self.assertIn("إرسال رسالة", r["summary_ar"])
        self.assertIn("sms.send", r["context"])


class TestGated(CapCase):
    def _sms_task(self, turn_id):
        return self.call_brain("task", {
            "text": "sms أحمد أهلا بيك", "conversation": "cap-conv",
            "turn_id": turn_id, "new_conversation": True, "stream": True})

    def test_approve_executes_exactly_once(self):
        cid = self._sms_task("cap-t1")
        approval = self.wait_frame(
            lambda f: f.get("type") == "event" and f.get("id") == cid
            and f["body"].get("stage") == "approval")
        preview = approval["body"]["preview"]
        self.assertIn("هبعت رسالة لأحمد", preview)
        self.assertIn("أهلا بيك", preview)
        self.assertEqual(self.phone.sent_sms, [],
                         "nothing sends before approval")
        card_id = approval["body"]["approval_id"]
        ac = self.call_brain("approve", {"approval_id": card_id,
                                         "allow": True})
        self.wait_frame(lambda f: f.get("type") == "result"
                        and f.get("id") == ac)
        result = self.wait_frame(lambda f: f.get("type") == "result"
                                 and f.get("id") == cid)
        self.assertTrue(result["ok"])
        self.assertEqual(len(self.phone.sent_sms), 1)
        self.assertEqual(self.phone.sent_sms[0]["to"], "أحمد")
        # exactly once: a second execute is blocked, no second SMS
        again = card_execution.execute_card(self.ctx, card_id)
        self.assertEqual(again["status"], "blocked")
        self.assertEqual(len(self.phone.sent_sms), 1)

    def test_deny_never_executes(self):
        cid = self._sms_task("cap-t2")
        approval = self.wait_frame(
            lambda f: f.get("type") == "event" and f.get("id") == cid
            and f["body"].get("stage") == "approval")
        card_id = approval["body"]["approval_id"]
        ac = self.call_brain("approve", {"approval_id": card_id,
                                         "allow": False})
        self.wait_frame(lambda f: f.get("type") == "result"
                        and f.get("id") == ac)
        result = self.wait_frame(lambda f: f.get("type") == "result"
                                 and f.get("id") == cid)
        self.assertIn("رفضت", result["body"]["text"])
        self.assertEqual(self.phone.sent_sms, [])
        # late approve is inert
        ac2 = self.call_brain("approve", {"approval_id": card_id,
                                          "allow": True})
        self.wait_frame(lambda f: f.get("type") == "result"
                        and f.get("id") == ac2)
        time.sleep(0.2)
        self.assertEqual(self.phone.sent_sms, [])


class TestQueueBridge(CapCase):
    def test_queue_round_trip(self):
        hub_client.set_active_brain(None)  # webhook-process simulation
        out = {}

        def run_tool():
            out["r"] = tools.call(self.ctx, "device_tool",
                                  tool_id="contacts.read",
                                  args={"query": "سارة"})

        t = threading.Thread(target=run_tool, daemon=True)
        t.start()
        deadline = time.time() + 10
        req = None
        while time.time() < deadline:
            req = capabilities.claim_next_request(self.tmp)
            if req:
                break
            time.sleep(0.05)
        self.assertIsNotNone(req, "request must reach the queue")
        self.brain._execute_queued(req)
        t.join(timeout=10)
        self.assertEqual(out["r"]["status"], "ok")
        self.assertIn("سارة", out["r"]["reply"])


class TestRoutes(CapCase):
    def setUp(self):
        super().setUp()
        from wanees.main_loop import WaneesLoop
        self.real_loop = WaneesLoop()

    def test_capability_question(self):
        reply = self.real_loop.turn(
            self.ctx, "تقدر تعمل إيه على موبايلي؟")["reply"]
        self.assertIn("قراءة جهات الاتصال", reply)
        self.assertIn("بحتاج موافقتك", reply)
        self.assertIn("إرسال رسالة", reply)

    def test_contacts_route(self):
        reply = self.real_loop.turn(
            self.ctx, "دور على أحمد في جهات الاتصال")["reply"]
        self.assertIn("أحمد", reply)
        self.assertIn("01000000000", reply)

    def test_sms_route_parks_card(self):
        reply = self.real_loop.turn(
            self.ctx, "ابعت رسالة لأحمد: أهلا بيك")["reply"]
        self.assertIn("هبعت رسالة لأحمد", reply)
        pending = gate.list_pending(USER)
        self.assertEqual(len(pending), 1)
        self.assertEqual(pending[0]["action"], "device_tool")
        self.assertEqual(self.phone.sent_sms, [])
        gate.decide(pending[0]["id"], "denied", USER)

    def test_open_screen_route(self):
        reply = self.real_loop.turn(
            self.ctx, "افتح شاشة الإعدادات")["reply"]
        self.assertIn("فتحت شاشة الإعدادات", reply)
        self.assertEqual(self.phone.opened[0]["deep_link"],
                         "wanees://settings")

    def test_alarm_route(self):
        reply = self.real_loop.turn(
            self.ctx, "حط منبه على الموبايل الساعة 7")["reply"]
        self.assertIn("منبه", reply)
        pending = gate.list_pending(USER)
        self.assertEqual(len(pending), 1)
        self.assertEqual(pending[0]["args"]["tool_id"], "alarm.set")
        gate.decide(pending[0]["id"], "denied", USER)


def json_clone(obj):
    import copy
    return copy.deepcopy(obj)


if __name__ == "__main__":
    unittest.main()

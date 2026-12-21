"""Slice 3 proofs (unit level): kernel hub brain frame handling.

Drives ``HubBrain._on_call`` directly with a stub loop and a captured
transport — no network, no model. The gate, card execution, tools
funnel and journal are the REAL modules against a unique test user in
the real data dir (cleaned up after), following the existing test
pattern. Live end-to-end proof against the public relay is the phone
simulator in proofs/slice3_phone_sim.py.

Run: python3 -m unittest tests.test_next_hub -v
"""
import json
import shutil
import socket
import struct
import sys
import tempfile
import threading
import time
import unittest
import uuid
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from wanees import config, gate, hub_client, tools  # noqa: E402
from wanees.hub_client import HubBrain, Journal, card_preview_ar  # noqa: E402
from wanees.isolation import SessionContext  # noqa: E402

USER = f"hubtest-{uuid.uuid4().hex[:8]}"


def _cleanup_user(user_id: str) -> None:
    with gate._locked():
        cards = gate._load()
        cards = {k: v for k, v in cards.items()
                 if v.get("user_id") != user_id}
        gate._save(cards)
    sandbox = config.SANDBOX_ROOT / user_id
    shutil.rmtree(sandbox, ignore_errors=True)


class StubLoop:
    """Deterministic loop double: greet / delete / slow / echo."""

    def __init__(self):
        self.calls = 0

    def turn(self, ctx: SessionContext, text: str) -> dict:
        self.calls += 1
        t = text.strip()
        if t.startswith("delete "):
            name = t.split(" ", 1)[1]
            r = tools.call(ctx, "file_delete", rel=name)
            return {"status": "ok", "reply": r.get("reply", "parked")}
        if t == "slow":
            for _ in range(60):
                if hub_client.is_cancelled(ctx.user_id, ctx.session_id):
                    return {"status": "ok", "reply": "cancelled-midway"}
                time.sleep(0.1)
            return {"status": "ok", "reply": "slow-done"}
        if t == "find":
            r = tools.call(ctx, "file_find", pattern="slice3")
            return {"status": "ok",
                    "reply": f"found:{len(r.get('matches', []))}"}
        return {"status": "ok", "reply": f"echo:{t}"}


class BrainCase(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="hubtest-"))
        self.loop = StubLoop()
        self.brain = HubBrain(self.loop, "nm_testkey", kernel_user=USER,
                              data_dir=self.tmp, proxy="")
        self.frames: list[dict] = []
        self.brain._send = lambda f: self.frames.append(f) or True
        self.brain.features = ["event_push"]
        sandbox = config.SANDBOX_ROOT / USER
        sandbox.mkdir(parents=True, exist_ok=True)

    def tearDown(self):
        _cleanup_user(USER)
        shutil.rmtree(self.tmp, ignore_errors=True)

    # -- helpers ------------------------------------------------------------
    def call(self, action, args=None, sender="phone-1", cid=None):
        cid = cid or f"c-{uuid.uuid4().hex[:8]}"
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
            time.sleep(0.05)
        raise AssertionError(f"no matching frame; got "
                             f"{[(f.get('type'), f.get('id')) for f in self.frames]}")

    def result_of(self, cid, timeout=10.0):
        return self.wait_frame(
            lambda f: f.get("type") == "result" and f.get("id") == cid,
            timeout)

    def events_of(self, cid):
        return [f["body"] for f in self.frames
                if f.get("type") == "event" and f.get("id") == cid]

    def task(self, text, conversation="conv-1", turn_id=None,
             new_conversation=True, sender="phone-1"):
        args = {"text": text, "conversation": conversation,
                "new_conversation": new_conversation, "stream": True}
        if turn_id:
            args["turn_id"] = turn_id
        return self.call("task", args, sender=sender)


class TestTaskFlow(BrainCase):
    def test_round_trip_events_and_result(self):
        cid = self.task("hello", turn_id="t1")
        result = self.result_of(cid)
        self.assertTrue(result["ok"])
        self.assertEqual(result["body"]["text"], "echo:hello")
        self.assertEqual(result["body"]["state"], "completed")
        stages = [e["stage"] for e in self.events_of(cid)]
        self.assertEqual(stages[0], "accepted")
        self.assertIn("thinking", stages)
        self.assertEqual(stages[-1], "text")
        rec = self.brain.journal.get_turn("conv-1", "t1")
        self.assertEqual(rec["state"], "completed")

    def test_dedupe_same_turn_id(self):
        cid1 = self.task("hello", turn_id="t-dup")
        self.result_of(cid1)
        calls_after_first = self.loop.calls
        cid2 = self.task("hello", turn_id="t-dup")
        result = self.result_of(cid2)
        self.assertTrue(result["ok"])
        self.assertEqual(result["body"]["text"], "echo:hello")
        self.assertEqual(self.loop.calls, calls_after_first,
                         "repeated turn must not execute again")

    def test_context_lost_followup(self):
        cid = self.task("hello", conversation="never-bound",
                        turn_id="t-x", new_conversation=False)
        result = self.result_of(cid)
        self.assertFalse(result["ok"])
        self.assertEqual(result["error"], "context_lost")

    def test_busy_same_conversation(self):
        cid1 = self.task("slow", turn_id="t-slow")
        self.wait_frame(lambda f: f.get("type") == "event"
                        and f["body"].get("stage") == "thinking")
        cid2 = self.task("hello", turn_id="t-second")
        result = self.result_of(cid2)
        self.assertFalse(result["ok"])
        self.assertEqual(result["error"], "busy")
        self.call("stop", {"call": cid1})
        self.result_of(cid1)

    def test_status_unknown_and_completed(self):
        cid = self.call("task.status",
                        {"conversation": "nope", "turn_id": "zz"})
        self.assertEqual(self.result_of(cid)["body"]["state"], "unknown")
        cid = self.task("hello", turn_id="t-st")
        self.result_of(cid)
        cid = self.call("task.status",
                        {"conversation": "conv-1", "turn_id": "t-st"})
        body = self.result_of(cid)["body"]
        self.assertEqual(body["state"], "completed")
        self.assertEqual(body["text"], "echo:hello")

    def test_info_and_unknown_action(self):
        cid = self.call("info")
        body = self.result_of(cid)["body"]
        self.assertEqual(body["name"], "ونيس")
        self.assertIn("task", body["actions"])
        cid = self.call("shell", {"command": "ls"})
        result = self.result_of(cid)
        self.assertFalse(result["ok"])
        self.assertEqual(result["error"], "unknown_action")


class TestApprovals(BrainCase):
    def _seed(self, name: str) -> Path:
        p = config.SANDBOX_ROOT / USER / name
        p.write_text("slice3 test content", encoding="utf-8")
        return p

    def test_approve_executes_delete(self):
        target = self._seed("slice3-delete-me.txt")
        cid = self.task("delete slice3-delete-me.txt", turn_id="t-del")
        approval = self.wait_frame(
            lambda f: f.get("type") == "event"
            and f["body"].get("stage") == "approval")
        body = approval["body"]
        self.assertIn("slice3-delete-me.txt", body["preview"])
        self.assertIn("هحذف", body["preview"])
        self.assertNotIn("external_send", body["preview"])
        card_id = body["approval_id"]
        self.assertTrue(target.exists(), "nothing executes before approval")
        ac = self.call("approve", {"approval_id": card_id, "allow": True})
        aresult = self.result_of(ac)
        self.assertTrue(aresult["body"]["ok"])
        self.assertEqual(aresult["body"]["status"], "approved")
        result = self.result_of(cid)
        self.assertTrue(result["ok"])
        self.assertFalse(target.exists(), "approved delete must execute")
        stages = [e["stage"] for e in self.events_of(cid)]
        self.assertIn("approval_result", stages)
        self.assertIn("وافقت", result["body"]["text"])

    def test_deny_never_executes(self):
        target = self._seed("slice3-keep-me.txt")
        cid = self.task("delete slice3-keep-me.txt", turn_id="t-keep")
        approval = self.wait_frame(
            lambda f: f.get("type") == "event"
            and f["body"].get("stage") == "approval")
        card_id = approval["body"]["approval_id"]
        ac = self.call("approve", {"approval_id": card_id, "allow": False})
        self.assertEqual(self.result_of(ac)["body"]["status"], "denied")
        result = self.result_of(cid)
        self.assertTrue(target.exists(), "denied delete must not execute")
        self.assertIn("رفضت", result["body"]["text"])
        # a late approve after denial changes nothing
        ac2 = self.call("approve", {"approval_id": card_id, "allow": True})
        self.result_of(ac2)
        time.sleep(0.3)
        self.assertTrue(target.exists())

    def test_approve_only_from_asking_device(self):
        self._seed("slice3-guard.txt")
        cid = self.task("delete slice3-guard.txt", turn_id="t-guard",
                        sender="phone-1")
        approval = self.wait_frame(
            lambda f: f.get("type") == "event"
            and f["body"].get("stage") == "approval")
        card_id = approval["body"]["approval_id"]
        ac = self.call("approve", {"approval_id": card_id, "allow": True},
                       sender="phone-2")
        self.assertFalse(self.result_of(ac)["body"]["ok"],
                         "another device must not approve this run's card")
        ac = self.call("approve", {"approval_id": card_id, "allow": False},
                       sender="phone-1")
        self.result_of(ac)
        self.result_of(cid)

    def test_pushed_card_any_device(self):
        target = self._seed("slice3-pushed.txt")
        ctx = SessionContext(user_id=USER, session_id=f"wa-{USER}")
        parked = tools.call(ctx, "file_delete", rel="slice3-pushed.txt")
        self.assertEqual(parked["status"], "parked")
        card = gate.get_card(parked["approval_id"])
        self.brain._watch_once()
        push = self.wait_frame(
            lambda f: f.get("type") == "event" and f.get("to") == "*"
            and f["body"].get("stage") == "approval")
        self.assertTrue(push["body"]["any_device"])
        self.assertEqual(push["body"]["approval_id"], card["id"])
        ac = self.call("approve",
                       {"approval_id": card["id"], "allow": True},
                       sender="phone-9")
        self.assertTrue(self.result_of(ac)["body"]["ok"])
        deadline = time.time() + 5
        while target.exists() and time.time() < deadline:
            time.sleep(0.05)
        self.assertFalse(target.exists(), "pushed-card approval must execute")
        self.wait_frame(
            lambda f: f.get("type") == "event" and f.get("to") == "*"
            and f["body"].get("stage") == "approval_result")


class TestStop(BrainCase):
    def test_stop_cancels_and_status(self):
        cid = self.task("slow", turn_id="t-stop")
        self.wait_frame(lambda f: f.get("type") == "event"
                        and f["body"].get("stage") == "thinking")
        sc = self.call("stop", {"call": cid})
        self.assertTrue(self.result_of(sc)["body"]["stopped"])
        result = self.result_of(cid)
        self.assertFalse(result["ok"])
        self.assertEqual(result["error"], "cancelled")
        st = self.call("task.status",
                       {"conversation": "conv-1", "turn_id": "t-stop"})
        self.assertEqual(self.result_of(st)["body"]["state"], "cancelled")
        # conversation is free again after the stop
        cid2 = self.task("hello", turn_id="t-after")
        self.assertTrue(self.result_of(cid2)["ok"])

    def test_stop_only_own_task(self):
        cid = self.task("slow", turn_id="t-own", sender="phone-1")
        self.wait_frame(lambda f: f.get("type") == "event"
                        and f["body"].get("stage") == "thinking")
        sc = self.call("stop", {"call": cid}, sender="phone-2")
        self.assertFalse(self.result_of(sc)["body"]["stopped"])
        sc = self.call("stop", {"call": cid}, sender="phone-1")
        self.assertTrue(self.result_of(sc)["body"]["stopped"])
        self.result_of(cid)

    def test_tools_funnel_honours_cancel(self):
        ctx = SessionContext(user_id=USER, session_id="hub-cancel-test")
        events = []
        handle = hub_client.register_run(USER, ctx.session_id, events.append)
        try:
            r = tools.call(ctx, "file_find", pattern="slice3")
            self.assertIn(r["status"], ("ok", "not_found", "error"))
            stages = [e["stage"] for e in events]
            self.assertEqual(stages, ["tool", "tool_result"])
            handle.cancel.set()
            r = tools.call(ctx, "file_find", pattern="slice3")
            self.assertEqual(r["status"], "cancelled")
        finally:
            hub_client.unregister_run(USER, ctx.session_id)


class TestDeleteRouteRegex(unittest.TestCase):
    """Regression: «احذف ملف X» must name X, not «ملف» (Slice 3 proof)."""

    def test_delete_names_the_file(self):
        from wanees.main_loop import WaneesLoop
        loop = WaneesLoop()
        ctx = SessionContext(user_id=USER, session_id=f"wa-{USER}")
        try:
            for text in ("احذف ملف slice3-route.txt",
                         "احذف الملف slice3-route.txt",
                         "احذف slice3-route.txt"):
                reply = loop.turn(ctx, text)["reply"]
                pending = gate.list_pending(USER)
                self.assertEqual(len(pending), 1, text)
                path = (pending[0].get("args") or {}).get("path", "")
                self.assertTrue(path.endswith("slice3-route.txt"),
                                f"{text!r} parked {path!r}")
                gate.decide(pending[0]["id"], "denied", USER)
        finally:
            _cleanup_user(USER)


class TestPreviews(unittest.TestCase):
    def test_delete_preview_plain_arabic(self):
        preview, risk, gk = card_preview_ar(
            {"action": "file_delete", "args": {"rel": "a/b.txt"},
             "reason": "x"})
        self.assertIn("b.txt", preview)
        self.assertEqual(risk, "high")
        self.assertEqual(gk, "file_delete:b.txt")

    def test_external_send_preview_honest(self):
        preview, _r, _g = card_preview_ar(
            {"action": "external_send",
             "args": {"text": "ابعت السلام"}, "reason": "x"})
        self.assertIn("ابعت السلام", preview)
        self.assertIn("لسه مش مربوط", preview)
        self.assertNotIn("external_send", preview)


class TestJournal(unittest.TestCase):
    def test_interrupted_on_reload(self):
        tmp = Path(tempfile.mkdtemp(prefix="hubjournal-"))
        try:
            j = Journal(tmp / "j.json")
            j.bind("c1", "hub-c1", "phone-1")
            j.put_turn("c1", "t1", {"state": "accepted"})
            j2 = Journal(tmp / "j.json")
            self.assertEqual(j2.get_turn("c1", "t1")["state"], "interrupted")
            self.assertIsNotNone(j2.binding("c1"))
        finally:
            shutil.rmtree(tmp, ignore_errors=True)


class TestWSCodec(unittest.TestCase):
    def _pair(self):
        a, b = socket.socketpair()
        conn = hub_client.WSConnection("wss://example.invalid/v1/hub", "k")
        conn.sock = a
        return conn, b

    @staticmethod
    def _server_frame(opcode, payload: bytes, fin=True):
        head = bytearray([(0x80 if fin else 0) | opcode])
        n = len(payload)
        if n < 126:
            head.append(n)
        elif n <= 0xFFFF:
            head.append(126)
            head += struct.pack(">H", n)
        else:
            head.append(127)
            head += struct.pack(">Q", n)
        return bytes(head) + payload

    def test_text_and_fragmentation(self):
        conn, peer = self._pair()
        try:
            peer.sendall(self._server_frame(1, b'{"type":"wel', fin=False))
            peer.sendall(self._server_frame(0, b'come"}', fin=True))
            self.assertEqual(conn.recv_message(timeout=5),
                             '{"type":"welcome"}')
        finally:
            peer.close()
            conn.sock.close()

    def test_ping_answered_with_pong(self):
        conn, peer = self._pair()
        try:
            peer.sendall(self._server_frame(9, b"hi"))
            peer.sendall(self._server_frame(1, b"{}"))
            self.assertEqual(conn.recv_message(timeout=5), "{}")
            peer.settimeout(2)
            data = peer.recv(64)
            self.assertEqual(data[0] & 0x0F, 10)      # pong opcode
            self.assertTrue(data[1] & 0x80)           # client frames masked
        finally:
            peer.close()
            conn.sock.close()

    def test_close_code(self):
        conn, peer = self._pair()
        try:
            peer.sendall(self._server_frame(
                8, struct.pack(">H", 4001) + b"bad_key"))
            with self.assertRaises(hub_client.WSClosed) as cm:
                conn.recv_message(timeout=5)
            self.assertEqual(cm.exception.code, 4001)
        finally:
            peer.close()
            conn.sock.close()

    def test_encode_masked_round_trip(self):
        frame = hub_client.encode_frame(1, b"hello", mask_key=b"\x01\x02\x03\x04")
        self.assertTrue(frame[1] & 0x80)
        masked = frame[6:]
        plain = bytes(b ^ b"\x01\x02\x03\x04"[i % 4]
                      for i, b in enumerate(masked))
        self.assertEqual(plain, b"hello")
        hdr = hub_client.decode_frame_header(frame)
        self.assertEqual(hdr[0], 1)
        self.assertEqual(hdr[2], 5)


if __name__ == "__main__":
    unittest.main()

"""Unit tests for the Wanees v1 thin slice. Stdlib unittest only.

Run: python3 -m unittest discover -s tests -v   (from v1/)
"""
import os
import shutil
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from wanees import gate, isolation, memory, scheduler, study, tools  # noqa: E402
from wanees.isolation import IsolationViolation, SessionContext  # noqa: E402

A = SessionContext(user_id="user-a", session_id="s-a")
B = SessionContext(user_id="user-b", session_id="s-b")


class TestIsolation(unittest.TestCase):
    def test_b_cannot_read_a_fact(self):
        memory.save_fact(A, "test-secret", "عبارة سرية للمستخدم أ")
        facts = memory.recall(B, "عبارة سرية")
        self.assertEqual(facts, [])
        with self.assertRaises(IsolationViolation):
            isolation.check(B, "user-a")
        memory.forget_fact(A, "test-secret")

    def test_memory_scoped_by_user(self):
        memory.save_fact(A, "k1", "قيمة أ")
        memory.save_fact(B, "k1", "قيمة ب")
        self.assertEqual(memory.recall(A, "قيمة")[0]["value"], "قيمة أ")
        self.assertEqual(memory.recall(B, "قيمة")[0]["value"], "قيمة ب")
        memory.forget_fact(A, "k1")
        memory.forget_fact(B, "k1")


class TestGate(unittest.TestCase):
    def test_delete_parks_and_never_executes(self):
        r = tools.call(A, "file_delete", rel="probe.txt")
        self.assertEqual(r["status"], "parked")
        self.assertFalse(r["deleted"])
        card = gate.get_card(r["approval_id"])
        self.assertEqual(card["status"], "pending")
        # another user cannot decide A's card
        with self.assertRaises(PermissionError):
            gate.decide(r["approval_id"], "approved", "user-b")
        gate.decide(r["approval_id"], "denied", "user-a")
        self.assertEqual(gate.get_card(r["approval_id"])["status"], "denied")

    def test_unknown_action_fails_closed(self):
        self.assertEqual(gate.classify("something_weird"), "ASK")
        self.assertEqual(gate.classify("file_delete"), "ASK")
        self.assertEqual(gate.classify("file_read"), "ALLOW")


class TestRegistry(unittest.TestCase):
    def test_duplicate_tool_rejected(self):
        with self.assertRaises(ValueError):
            tools.register("file_read", "x", "dup", lambda *a, **k: {})


class TestScheduler(unittest.TestCase):
    def test_job_fires_into_outbox(self):
        import time
        from wanees import outbox
        job = scheduler.schedule(A, "reminder", "تذكير اختبار", time.time() - 1)
        fired = scheduler.tick()
        self.assertTrue(any(f["id"] == job["id"] for f in fired))
        self.assertTrue(any("تذكير اختبار" in d["text"]
                            for d in outbox.pending("user-a")))
        outbox.deliver_all("user-a")


class TestStudy(unittest.TestCase):
    def test_one_question_at_a_time(self):
        qs = [{"q": "س1؟", "choices": ["أ", "ب"], "answer": 0},
              {"q": "س2؟", "choices": ["أ", "ب"], "answer": 1}]
        first = study.start_quiz(A, qs)
        self.assertIn("سؤال 1 من 2", first)
        self.assertNotIn("س2", first)  # second question NOT shown yet
        nxt = study.answer_quiz(A, "A")
        self.assertIn("سؤال 2 من 2", nxt)

    def test_facts_only_from_material(self):
        out = study.explain("Glucose is a monosaccharide.", "Insulin")
        self.assertIn("مش موجود", out)


class TestWhatsAppDoor(unittest.TestCase):
    def test_verify_and_webhook_simulated(self):
        from whatsapp.adapter import WhatsAppAdapter
        from whatsapp.simulate_webhook import FAKE_VERIFY_QUERY, FAKE_WEBHOOK
        adapter = WhatsAppAdapter(verify_token="test-verify")
        self.assertEqual(adapter.mode, "simulated")
        status, challenge = adapter.verify_webhook(FAKE_VERIFY_QUERY)
        self.assertEqual(status, 200)
        self.assertEqual(challenge, "CHALLENGE-12345")
        # wrong token must fail verification
        self.assertEqual(adapter.verify_webhook(
            {"hub.mode": "subscribe", "hub.verify_token": "wrong"})[0], 403)
        results = adapter.handle_webhook(FAKE_WEBHOOK)
        self.assertEqual(len(results), 1)
        self.assertEqual(results[0]["from"], "201000000000")
        self.assertEqual(results[0]["mode"], "simulated")

    def test_telegram_door_simulated(self):
        from telegram.adapter import TelegramAdapter
        from telegram.simulate_update import FAKE_UPDATE
        adapter = TelegramAdapter(token="")
        self.assertEqual(adapter.mode, "simulated")
        result = adapter.handle_update(FAKE_UPDATE)
        self.assertEqual(result["chat_id"], "111222333")
        self.assertIn("لقيته", result["reply"])


if __name__ == "__main__":
    unittest.main()

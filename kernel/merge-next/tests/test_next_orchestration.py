"""Unit tests: orchestrator + proactive (Muse-style core)."""
import os
import tempfile
import unittest
from datetime import datetime

os.environ["WANEES_DATA_DIR"] = tempfile.mkdtemp(prefix="wanees-orch-test-")

from wanees import orchestrator, proactive  # noqa: E402
from wanees.isolation import SessionContext  # noqa: E402

CTX = SessionContext(user_id="orch-unit", session_id="wa-orch-unit")
SENT = []


def sender(user_id, text):
    SENT.append(text)
    return True


class TestOrchestrator(unittest.TestCase):
    def test_decompose_numbered(self):
        specs = orchestrator.decompose("ابحث:\n1. أ\n2. ب\n3. ج")
        self.assertEqual(len(specs), 3)

    def test_run_merges_and_reports(self):
        SENT.clear()

        def w(ctx, spec):
            return {"status": "done", "resultText": f"out:{spec['brief']}",
                    "usage": {"tokens": 1, "cost_usd": 0.0}}

        rid = orchestrator.run_task(CTX, "t", subtasks=[{"brief": "أ"},
                                                        {"brief": "ب"}],
                                    worker_fn=w, sender=sender)
        st = orchestrator.wait_run(rid, timeout=30)
        self.assertEqual(st["runs"][0]["status"], "done")
        self.assertTrue(st["runs"][0]["output_file"])
        self.assertTrue(SENT)

    def test_failure_named(self):
        def w(ctx, spec):
            raise RuntimeError("nope")

        rid = orchestrator.run_task(CTX, "t", subtasks=[{"brief": "أ"}],
                                    worker_fn=w, sender=sender)
        st = orchestrator.wait_run(rid, timeout=30)
        self.assertEqual(st["runs"][0]["status"], "completed_with_failures")

    def test_status_query(self):
        txt = orchestrator.handle_status_query(CTX, "مين شغال على إيه؟")
        self.assertIsNotNone(txt)
        self.assertIsNone(orchestrator.handle_status_query(CTX, "سلام"))


class TestProactive(unittest.TestCase):
    def test_bubbles_split(self):
        bubbles = proactive.split_bubbles("أ\n\nب\n\n" + "ج" * 2000)
        self.assertGreaterEqual(len(bubbles), 3)
        self.assertTrue(all(len(b) <= 900 for b in bubbles))

    def test_quiet_hold_and_release(self):
        import time as _t
        _t.sleep(0.5)  # let async coordinator completions land
        SENT.clear()
        out = proactive.initiate(CTX, "idea", "فكرة", sender=sender,
                                 now=datetime(2026, 12, 1, 3, 0).timestamp())
        self.assertEqual(out["status"], "held_quiet")
        self.assertNotIn("فكرة", SENT)
        proactive.release_held(now=datetime(2026, 12, 1, 9, 0).timestamp(),
                               sender=sender)
        self.assertIn("فكرة", SENT)

    def test_reminder_exempt_and_mute(self):
        SENT.clear()
        out = proactive.initiate(CTX, "reminder", "منبه", sender=sender,
                                 now=datetime(2026, 12, 1, 3, 0).timestamp())
        self.assertEqual(out["status"], "sent")
        proactive.mute(CTX, "x")
        out = proactive.initiate(CTX, "idea", "فكرة", topic="x",
                                 sender=sender,
                                 now=datetime(2026, 12, 1, 12, 0).timestamp())
        self.assertEqual(out["status"], "muted")
        proactive.unmute(CTX, "x")


if __name__ == "__main__":
    unittest.main()

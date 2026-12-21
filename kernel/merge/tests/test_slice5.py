"""Unit tests for Wanees merge slice 5 (hub + hands). Stdlib unittest only.

Run: python3 -m unittest discover -s tests -v   (from merge/)

Covers (no live model, no network, no live device):
- Hub task round-trip: submit -> run as a main-loop turn -> result
  events -> reply (fake device; the live S26 Ultra round-trip is owed).
- Hub rate check (60 frames / 8 MB per second -> rate_limited).
- Grounding takes (OmniParser + SeeClick): fail-closed without weights;
  the test detector proves the operator loop shape (labelled test-only).
- Phone operator: one GUI action recorded to the trace; the
  Manager -> Operator -> Reflector loop runs bounded.
- H4 write->serve->test is proven LIVE in the slice-5 proof runner
  (delegated turn), not here.
"""
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from wanees import grounding, hub, phone_operator  # noqa: E402
from wanees.isolation import SessionContext  # noqa: E402

A = SessionContext(user_id="slice5-test-user", session_id="s-slice5")


class TestHubRoundTrip(unittest.TestCase):
    def test_submit_run_result(self):
        task = hub.submit_task(A, "hello from the phone", device_id="s26-test")
        self.assertEqual(task["status"], "received")

        def fake_turn(ctx, text):
            return "أهلاً — المهمة وصلت واتنفذت."

        out = hub.run_task(A, task, fake_turn)
        self.assertEqual(out["status"], "done")
        self.assertIn("أهلاً", out["reply"])
        stages = [e["stage"] for e in out["events"]]
        self.assertIn("result", stages)

    def test_oversize_task_rejected(self):
        big = "x" * (hub.FRAME_LIMIT_BYTES + 1)
        out = hub.submit_task(A, big, device_id="s26-test")
        self.assertEqual(out["error"], "too_large")

    def test_rate_check(self):
        self.assertFalse(hub.check_rate(10, 1000, 1.0)["limited"])
        self.assertTrue(hub.check_rate(100, 1000, 1.0)["limited"])
        self.assertTrue(hub.check_rate(10, 9 * 1024 * 1024, 1.0)["limited"])


class TestGrounding(unittest.TestCase):
    def test_fail_closed_without_weights(self):
        ad = grounding.GroundingAdapter(model="omniparser")
        self.assertFalse(ad.status()["available"])
        with tempfile.NamedTemporaryFile(suffix=".png", delete=False) as f:
            f.write(b"\x89PNG")
            shot = f.name
        out = ad.parse(shot)
        self.assertEqual(out["status"], "unavailable")
        Path(shot).unlink(missing_ok=True)

    def test_test_detector_proves_operator_loop_shape(self):
        with tempfile.NamedTemporaryFile(suffix=".png", delete=False) as f:
            f.write(b"\x89PNG")
            shot = f.name
        ad = grounding.GroundingAdapter(model="seeclick", test_detector=True)
        out = ad.parse(shot, "tap the middle button")
        self.assertEqual(out["status"], "ok")
        self.assertEqual(out["detector"], "test-grid (NOT a model)")
        self.assertIn("click_point", out)
        Path(shot).unlink(missing_ok=True)


class TestPhoneOperator(unittest.TestCase):
    def test_one_action_recorded(self):
        out = phone_operator.act(A, "tap", {"x": 500, "y": 500})
        self.assertEqual(out["status"], "ok")
        self.assertTrue(out["simulated"])
        trace = Path(f"data/phone-traces/{A.user_id}/{A.session_id}.jsonl")
        self.assertTrue(trace.exists())
        self.assertIn("tap", trace.read_text(encoding="utf-8"))

    def test_loop_bounded(self):
        with tempfile.NamedTemporaryFile(suffix=".png", delete=False) as f:
            f.write(b"\x89PNG")
            shot = f.name
        out = phone_operator.loop(A, "open settings", shot, max_steps=3)
        self.assertEqual(out["status"], "ok")
        self.assertLessEqual(len(out["steps"]), 3)
        Path(shot).unlink(missing_ok=True)


if __name__ == "__main__":
    unittest.main()

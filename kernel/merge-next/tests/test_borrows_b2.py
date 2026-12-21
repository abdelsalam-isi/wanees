"""Unit tests for the B2 quota client (merge staging only).

Covers the same boundary behaviour as the TS kernel module
(kernel/test/quota.ts): plan limits, allow/block boundary, cached-input
deduction, warn band, UTC day rollover, the shared ledger format, and
that the documented delegate.py integration point still exists
(run_real / _run_attempt are the anchors the parent wires the hook to).

Run: python3 -m unittest discover -s tests -v   (from merge/)
Stdlib unittest only. No provider keys, no live calls.
"""
import os
import sys
import tempfile
import unittest
from datetime import datetime, timezone

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from wanees import quota_client  # noqa: E402
from wanees.quota_client import (  # noqa: E402
    PLAN_LIMITS, QuotaClient, counted_tokens)

DAY = datetime(2026, 12, 1, 10, 0, tzinfo=timezone.utc)
NEXT_DAY = datetime(2026, 12, 2, 0, 0, 1, tzinfo=timezone.utc)


class TestCountedTokens(unittest.TestCase):
    def test_cached_input_deducted(self):
        self.assertEqual(counted_tokens(1000, 100, 400), 700)
        self.assertEqual(counted_tokens(100, 0, 500), 0)
        self.assertEqual(counted_tokens(0, 50, 0), 50)


class TestQuotaClient(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.q = QuotaClient(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def test_plan_limits(self):
        self.assertEqual(PLAN_LIMITS, {"FREE": 300_000, "PRO": 3_000_000,
                                       "MAX": 9_000_000, "ULTRA": 27_000_000})

    def test_free_boundary(self):
        self.q.record("u-free", 200_000, 99_999, now=DAY)
        gate = self.q.check("u-free", "FREE", 1, now=DAY)
        self.assertTrue(gate["allowed"])
        self.assertEqual(gate["used"], 299_999)
        self.assertEqual(gate["remaining"], 1)
        self.q.record("u-free", 1, 0, now=DAY)
        blocked = self.q.check("u-free", "FREE", 1, now=DAY)
        self.assertFalse(blocked["allowed"])
        self.assertTrue(blocked["reached"])
        self.assertEqual(blocked["periodKey"], "2026-12-01")
        self.assertEqual(blocked["resetsAt"],
                         int(datetime(2026, 12, 2, tzinfo=timezone.utc)
                             .timestamp() * 1000))

    def test_higher_plans(self):
        self.assertTrue(self.q.check("u", "PRO", 3_000_000, now=DAY)["allowed"])
        self.assertFalse(self.q.check("u", "PRO", 3_000_001, now=DAY)["allowed"])
        self.assertTrue(self.q.check("u", "ULTRA", 27_000_000, now=DAY)["allowed"])
        self.assertFalse(self.q.check("u", "ULTRA", 27_000_001, now=DAY)["allowed"])

    def test_warn_band_and_usage_surface(self):
        self.q.record("u-warn", 240_000, 0, now=DAY)
        usage = self.q.usage("u-warn", "FREE", now=DAY)
        self.assertEqual(usage["percent"], 80)
        self.assertTrue(usage["warn"])
        self.assertFalse(usage["reached"])
        self.assertEqual(usage["used"], 240_000)
        self.assertNotIn("allowed", usage)

    def test_day_rollover(self):
        self.q.record("u-free", 300_000, 0, now=DAY)
        gate = self.q.check("u-free", "FREE", 1, now=NEXT_DAY)
        self.assertTrue(gate["allowed"])
        self.assertEqual(gate["used"], 0)

    def test_record_total_books_full_amount(self):
        result = self.q.record_total("u-del", 1234, model="m", now=DAY)
        self.assertEqual(result["counted"], 1234)
        self.assertEqual(self.q.used_today("u-del", DAY), 1234)

    def test_unknown_plan_and_negative_fail_closed(self):
        with self.assertRaises(ValueError):
            self.q.check("u", "GOLD", 1, now=DAY)
        with self.assertRaises(ValueError):
            self.q.check("u", "FREE", -1, now=DAY)
        with self.assertRaises(ValueError):
            self.q.record("", 1, 0, now=DAY)

    def test_ledger_format_matches_kernel(self):
        """One JSON object per line, same field names the TS store reads."""
        import json
        self.q.record("u-led", 100, 50, 10, model="m", now=DAY)
        path = os.path.join(self.tmp.name, "quota", "usage-2026-12.jsonl")
        with open(path, encoding="utf-8") as fh:
            lines = fh.read().splitlines()
        self.assertEqual(len(lines), 1)
        row = json.loads(lines[0])
        self.assertEqual(row["userId"], "u-led")
        self.assertEqual(row["day"], "2026-12-01")
        self.assertEqual((row["input"], row["output"], row["cachedInput"]),
                         (100, 50, 10))
        self.assertEqual(row["model"], "m")


class TestIntegrationPoint(unittest.TestCase):
    """The hook anchors the quota_client docstring names must exist.

    The parent wires the hook into delegate.py after slice 1 lands; if
    run_real() is renamed or restructured, the docstring must be updated
    with it — this test catches the drift.
    """

    def test_run_real_and_attempt_anchors_exist(self):
        # Read as text, never import: slice 1 owns delegate.py and may
        # leave it mid-edit; the anchors are names, not behaviour.
        path = os.path.join(os.path.dirname(os.path.dirname(
            os.path.abspath(__file__))), "wanees", "delegate.py")
        with open(path, encoding="utf-8") as fh:
            source = fh.read()
        self.assertIn("def run_real", source)
        self.assertIn("def _run_attempt", source)
        self.assertIn("sandbox.mkdir", source)


if __name__ == "__main__":
    unittest.main()

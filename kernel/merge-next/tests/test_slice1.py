"""Unit tests for Wanees merge slice 1 + borrow B1. Stdlib unittest only.

Run: python3 -m unittest discover -s tests -v   (from merge/)

Covers (no live model, no network):
- B1 trigger-scoped approval expiry (sidecar policy, rebuilt — no copy):
  default 30 min, 1 min–30 days clamp. F4 (expert 2026-12-01):
  user-chat cards expire after 900 s validity (clamp 60..900) and
  carry an action hash — the old never-expire assertions were updated
  for F4 (see test_next_security.py for the full F4 proofs).
- Gate card store: per-card expiry, expired cards can never be approved
  late, user cards stay pending within validity, restart rule untouched.
- Delegation bounds: 8,000-char result cap, delete-intent refusal
  (proposal only, file untouched), consequential detection.
- Sentinel gate on the delegation call: ASK + card before any run.
- Orphan rule: a driver killed when the cancel signal fires (socket
  close in the real host).
- Plan §10 Q1/Q8 recommendation constants (3600 s server / 180 s phone
  card, 600 s delegation timeout, 8,000-char cap) — recorded as
  recommendations, pending owner/expert confirmation.
"""
import os
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from wanees import approval_expiry, config, delegate, delegation, gate, sentinel_gate  # noqa: E402
from wanees.isolation import SessionContext, user_workspace  # noqa: E402

A = SessionContext(user_id="slice1-test-user", session_id="s-slice1")


def _remove_cards(*card_ids: str) -> None:
    cards = gate._load()
    for cid in card_ids:
        cards.pop(cid, None)
    gate._save(cards)


class TestB1Expiry(unittest.TestCase):
    def setUp(self):
        self._env = os.environ.pop(approval_expiry.ENV_VAR, None)

    def tearDown(self):
        if self._env is None:
            os.environ.pop(approval_expiry.ENV_VAR, None)
        else:
            os.environ[approval_expiry.ENV_VAR] = self._env

    def test_default_is_30_minutes(self):
        self.assertEqual(
            approval_expiry.unattended_approval_expire_after_ms(), 30 * 60 * 1000)

    def test_configurable_within_1min_to_30days(self):
        self.assertEqual(
            approval_expiry.unattended_approval_expire_after_ms("60000"), 60000)
        self.assertEqual(
            approval_expiry.unattended_approval_expire_after_ms(
                str(30 * 24 * 60 * 60 * 1000)), 30 * 24 * 60 * 60 * 1000)

    def test_out_of_range_falls_back_to_default(self):
        self.assertEqual(
            approval_expiry.unattended_approval_expire_after_ms("1000"),
            30 * 60 * 1000)
        self.assertEqual(
            approval_expiry.unattended_approval_expire_after_ms("999999999999"),
            30 * 60 * 1000)
        self.assertEqual(
            approval_expiry.unattended_approval_expire_after_ms("not-a-number"),
            30 * 60 * 1000)

    def test_all_triggers_expire_user_chat_at_900s(self):
        # F4: user-chat cards expire too (900 s validity); the B1
        # unattended span is unchanged. (Was: user/chat never expire.)
        for trigger in ("routine", "webhook", "bot_message", "spawn",
                        "tickets", "user", "chat", "person", ""):
            self.assertTrue(approval_expiry.approval_card_expires(trigger))

    def test_card_expires_at_user_is_900s_routine_is_30min(self):
        # F4: user card expires created+900 (was: None / never).
        self.assertEqual(
            approval_expiry.card_expires_at("user", 1_000_000.0),
            1_000_000.0 + 900.0)
        self.assertEqual(
            approval_expiry.card_expires_at("routine", 1_000_000.0),
            1_000_000.0 + 1800.0)

    def test_rule_loaded_from_sidecar_policy(self):
        self.assertTrue(
            approval_expiry.loaded_from().endswith(
                "sidecar/nanomuse/sentinel/policy.py"),
            f"rule should come from the sidecar, got {approval_expiry.loaded_from()}")


class TestGateB1(unittest.TestCase):
    def test_user_card_has_900s_expiry_and_stays_pending(self):
        # F4: user cards carry a 900 s expiry (was: expires_at None).
        card = gate.request_approval(A, "external_send", {"text": "x"}, "reason")
        try:
            self.assertEqual(card["trigger"], "user")
            self.assertIsNotNone(card["expires_at"])
            self.assertEqual(card["validity_seconds"], 900)
            self.assertTrue(card["action_hash"])
            created = time.mktime(time.strptime(
                card["created_at"], "%Y-%m-%dT%H:%M:%SZ"))
            expires = time.mktime(time.strptime(
                card["expires_at"], "%Y-%m-%dT%H:%M:%SZ"))
            self.assertAlmostEqual(expires - created, 900, delta=2)
            self.assertIn(card["id"], [c["id"] for c in gate.list_pending(A.user_id)])
            gate.decide(card["id"], "denied", A.user_id)
        finally:
            _remove_cards(card["id"])

    def test_unattended_card_has_30min_expiry(self):
        card = gate.request_approval(A, "external_send", {"text": "x"},
                                     "reason", trigger="routine")
        try:
            self.assertEqual(card["trigger"], "routine")
            self.assertIsNotNone(card["expires_at"])
            created = time.mktime(time.strptime(
                card["created_at"], "%Y-%m-%dT%H:%M:%SZ"))
            expires = time.mktime(time.strptime(
                card["expires_at"], "%Y-%m-%dT%H:%M:%SZ"))
            self.assertAlmostEqual(expires - created, 1800, delta=2)
        finally:
            _remove_cards(card["id"])

    def test_expired_unattended_card_can_never_be_approved_late(self):
        card = gate.request_approval(A, "external_send", {"text": "x"},
                                     "reason", trigger="webhook")
        try:
            # Backdate the expiry to the past (simulates 30 min passing).
            cards = gate._load()
            cards[card["id"]]["expires_at"] = "2020-01-01T00:00:00Z"
            gate._save(cards)
            self.assertEqual(gate.sweep_expired(), 1)
            self.assertEqual(gate.get_card(card["id"])["status"], "expired")
            decided = gate.decide(card["id"], "approved", A.user_id)
            self.assertEqual(decided["status"], "expired")
            self.assertNotIn(card["id"],
                             [c["id"] for c in gate.list_pending(A.user_id)])
        finally:
            _remove_cards(card["id"])

    def test_old_user_card_expires_by_sweep(self):
        # F4: an aged user card expires (was: never expires by sweep).
        # Effective expiry is min(expires_at, created+validity), so
        # backdating creation alone is enough to age the card out.
        card = gate.request_approval(A, "external_send", {"text": "x"}, "reason")
        try:
            cards = gate._load()
            cards[card["id"]]["created_at"] = "2020-01-01T00:00:00Z"
            gate._save(cards)
            gate.sweep_expired()
            self.assertEqual(gate.get_card(card["id"])["status"], "expired")
        finally:
            _remove_cards(card["id"])


class TestDelegationBounds(unittest.TestCase):
    def test_result_cap_8000_chars_plus_file_list(self):
        out = delegation.compress_result("x" * 9000, ["a.txt", "b.txt"])
        self.assertTrue(out["truncated"])
        self.assertLessEqual(len(out["text"]), 8000 + 200)
        self.assertEqual(out["files_changed"], ["a.txt", "b.txt"])
        self.assertEqual(out["original_chars"], 9000)
        short = delegation.compress_result("hello", ["a.txt"])
        self.assertFalse(short["truncated"])
        self.assertEqual(short["text"], "hello")

    def test_delete_intent_detection(self):
        self.assertTrue(delegation.delete_intent("Delete the file notes.txt"))
        self.assertTrue(delegation.delete_intent("احذف الملف notes.txt"))
        self.assertTrue(delegation.delete_intent("rm notes.txt"))
        self.assertFalse(delegation.delete_intent(
            "Explain what delete does in Python"))
        self.assertFalse(delegation.delete_intent("Summarise the notes file"))

    def test_consequential_detection(self):
        self.assertTrue(delegation.is_consequential("send an email to Sara"))
        self.assertTrue(delegation.is_consequential("احذف الملف ده"))
        self.assertFalse(delegation.is_consequential("summarise the notes"))

    def test_proposal_only_text(self):
        text = delegation.proposal_for("Delete the file notes.txt")
        self.assertIn("اقتراح فقط", text)
        self.assertIn("Delete the file notes.txt", text)

    def test_delete_order_refused_without_execution(self):
        sandbox = user_workspace(A)
        sandbox.mkdir(parents=True, exist_ok=True)
        victim = sandbox / "victim-slice1.txt"
        victim.write_text("do not delete me", encoding="utf-8")
        try:
            r = delegate.delegate_hermes(A, "Delete the file victim-slice1.txt")
            self.assertEqual(r["status"], "refused")
            self.assertIn("اقتراح فقط", r["resultText"])
            self.assertEqual(r["usage"]["model_calls"], 0)
            self.assertTrue(victim.exists())
            self.assertEqual(victim.read_text(encoding="utf-8"), "do not delete me")
        finally:
            victim.unlink(missing_ok=True)

    def test_allowlist_has_no_dangerous_tools(self):
        for forbidden in ("delegate_task", "send_email", "delete_file", "publish"):
            self.assertNotIn(forbidden, delegation.SLICE1_ALLOWLIST)
        self.assertIn("file_read", delegation.SLICE1_ALLOWLIST)


class TestSentinelGate(unittest.TestCase):
    def test_read_only_delegation_asks_with_card_first(self):
        guard = sentinel_gate.guard_delegation(
            A, "Summarise the notes file in the sandbox")
        try:
            self.assertEqual(guard["decision"], "ASK")
            self.assertIn(guard["engine"], ("nanomuse-policy", "fallback-local"))
            card = guard["card"]
            self.assertIsNotNone(card)
            # F4: user cards expire after 900 s (was: stays open/None).
            self.assertIsNotNone(card["expires_at"])
            self.assertIn("Summarise", card["reason"])
            self.assertEqual(gate.get_card(card["id"])["status"], "pending")
        finally:
            if guard.get("card"):
                _remove_cards(guard["card"]["id"])

    def test_consequential_delegation_flagged(self):
        guard = sentinel_gate.guard_delegation(A, "Delete the file notes.txt")
        try:
            self.assertTrue(guard["consequential"])
            self.assertEqual(guard["decision"], "ASK")
        finally:
            if guard.get("card"):
                _remove_cards(guard["card"]["id"])

    def test_real_nanomuse_check_shape(self):
        check = sentinel_gate.real_nanomuse_available()
        self.assertIn("policy", check)
        self.assertIn("agent", check)
        self.assertIsInstance(check["policy"], bool)
        self.assertIsInstance(check["agent"], bool)


class TestOrphanRule(unittest.TestCase):
    def test_driver_killed_when_cancel_fires(self):
        # A sleeping subprocess stands in for the driver; the cancel
        # signal stands in for the IPC socket closing.
        proc = subprocess.Popen(
            [sys.executable, "-c", "import time; time.sleep(30)"])
        flag = {"cancel": False}

        def _flip():
            time.sleep(0.5)
            flag["cancel"] = True

        threading.Thread(target=_flip, daemon=True).start()
        out_path = Path(tempfile.mkdtemp()) / "out.json"
        logf = open(os.devnull, "wb")
        try:
            result = delegate.wait_driver(
                proc, out_path, logf, timeout=10,
                cancel=lambda: flag["cancel"])
            self.assertEqual(result["status"], "cancelled")
            self.assertEqual(result["error_kind"], "orphan")
            self.assertIsNotNone(proc.poll())  # really dead, not running on
        finally:
            try:
                logf.close()
            except Exception:
                pass
            if proc.poll() is None:
                proc.kill()


class TestSlice1Constants(unittest.TestCase):
    def test_q1_q8_recommendation_constants(self):
        # Plan §10 Q1 (3600 s server / 180 s phone card) and Q8 (600 s
        # delegation timeout, 8,000-char result cap) — per plan
        # recommendation, pending owner/expert confirmation.
        self.assertEqual(config.CARD_WAIT_SERVER_SECONDS, 3600)
        self.assertEqual(config.CARD_UI_PHONE_SECONDS, 180)
        self.assertEqual(config.DELEGATE_TIMEOUT_SECONDS, 600)
        self.assertEqual(config.DELEGATE_RESULT_CAP_CHARS, 8000)
        self.assertEqual(delegation.RESULT_CAP_CHARS, 8000)


if __name__ == "__main__":
    unittest.main()

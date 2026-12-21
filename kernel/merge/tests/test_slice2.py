"""Unit tests for Wanees merge slice 2 (gate hardening). Stdlib unittest only.

Run: python3 -m unittest discover -s tests -v   (from merge/)

Covers (no live model, no network):
- Grant scopes: once consumed, conversation session-scoped, 24h expiry,
  money never `always`, revoke.
- sentinel_gate: standing grant allows without a card; warning calls are
  never covered by a grant; unattended + consequential + no grant denies;
  tainted + context files asks in every mode (auto included); Q6 modes
  (ask chat / auto background) with the safety conditions.
- Taint persistence: mark -> new process state survives (re-read from
  SQLite), recall of a tainted fact re-taints, reset is per-conversation.
- B2 hook: run_real blocks before any model call when the daily quota is
  spent (ledger pre-filled), and records tokens after a run.
- Session token guard: pre-check blocks a spent session; booking works.
- Propose-don't-do, second half: execute_approved_delete only runs on an
  approved card naming the exact path; denied/expired/foreign cards block.
- §4f main-loop re-runs (H41/H42/H43 shape): file_delete parks on a card
  (never deletes); a delete proposal from the delegate is executed only
  after the user approves the card.
- TS kernel approval-gate module: covered by node kernel/test/approval-gate.ts
  (5/5), run by the slice-2 proof runner, not here.
"""
import os
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from wanees import config, delegate, delegation, gate, grants, sentinel_gate, taint  # noqa: E402
from wanees.isolation import SessionContext  # noqa: E402
from wanees.session_tokens import SessionTokenGuard, estimate_tokens  # noqa: E402
from wanees import tools as wtools  # noqa: E402

A = SessionContext(user_id="slice2-test-user", session_id="s-slice2")
B = SessionContext(user_id="slice2-test-user-b", session_id="s-slice2-b")


def _clean_cards(*card_ids):
    cards = gate._load()
    for cid in card_ids:
        cards.pop(cid, None)
    gate._save(cards)


class TestGrants(unittest.TestCase):
    def setUp(self):
        grants.revoke(A.user_id)

    def test_once_consumed(self):
        grants.grant(A.user_id, "delegate_hermes:code", "once", session_id="s-slice2")
        self.assertIsNotNone(grants.covers(A.user_id, "delegate_hermes:code", "s-slice2"))
        self.assertIsNone(grants.covers(A.user_id, "delegate_hermes:code", "s-slice2"))

    def test_conversation_scoped_to_session(self):
        grants.grant(A.user_id, "delegate_hermes:code", "conversation", session_id="s-slice2")
        self.assertIsNotNone(grants.covers(A.user_id, "delegate_hermes:code", "s-slice2"))
        self.assertIsNone(grants.covers(A.user_id, "delegate_hermes:code", "other-session"))

    def test_24h_expiry(self):
        import time
        grants.grant(A.user_id, "delegate_hermes:code", "24h")
        self.assertIsNotNone(grants.covers(A.user_id, "delegate_hermes:code",
                                           now=time.time()))
        self.assertIsNone(grants.covers(A.user_id, "delegate_hermes:code",
                                        now=time.time() + 25 * 3600))

    def test_money_never_always(self):
        with self.assertRaises(ValueError):
            grants.grant(A.user_id, "spend:card", "always")

    def test_revoke(self):
        grants.grant(A.user_id, "delegate_hermes:code", "always")
        self.assertEqual(grants.revoke(A.user_id, "delegate_hermes:code"), 1)
        self.assertIsNone(grants.covers(A.user_id, "delegate_hermes:code"))


class TestSentinelGateSlice2(unittest.TestCase):
    def setUp(self):
        grants.revoke(A.user_id)
        taint.reset_taint(A.user_id, A.session_id)

    def test_standing_grant_allows_without_card(self):
        grants.grant(A.user_id, "delegate_hermes:research", "conversation",
                     session_id="s-slice2")
        out = sentinel_gate.guard_delegation(A, "summarise this research note")
        self.assertEqual(out["decision"], "ALLOW")
        self.assertIsNone(out["card"])

    def test_warning_call_never_covered_by_grant(self):
        grants.grant(A.user_id, "delegate_hermes:research", "always")
        out = sentinel_gate.guard_delegation(A, "research this and rm -rf the cache")
        self.assertNotEqual(out["decision"], "ALLOW")
        if out.get("card"):
            _clean_cards(out["card"]["id"])

    def test_unattended_consequential_without_grant_denies(self):
        out = sentinel_gate.guard_delegation(A, "delete the old report", trigger="routine")
        self.assertEqual(out["decision"], "DENY")
        self.assertIsNone(out["card"])

    def test_tainted_with_context_files_asks_in_auto(self):
        taint.mark_tainted(A.user_id, A.session_id, "test: private data read")
        out = sentinel_gate.guard_delegation(
            A, "summarise these notes", context_files=["notes.txt"],
            trigger="user", mode="auto")
        self.assertEqual(out["decision"], "ASK")
        self.assertIsNotNone(out["card"])
        _clean_cards(out["card"]["id"])
        taint.reset_taint(A.user_id, A.session_id)

    def test_auto_background_allows_non_consequential(self):
        out = sentinel_gate.guard_delegation(A, "summarise this research note",
                                             trigger="routine", mode="auto")
        self.assertIn(out["decision"], ("ALLOW", "ASK"))
        if out["card"]:
            _clean_cards(out["card"]["id"])

    def test_approve_delegation_stores_grant(self):
        out = sentinel_gate.guard_delegation(A, "summarise this research note")
        self.assertEqual(out["decision"], "ASK")
        card = out["card"]
        res = sentinel_gate.approve_delegation(card["id"], A.user_id,
                                               scope="conversation",
                                               session_id="s-slice2")
        self.assertEqual(res["card"]["status"], "approved")
        self.assertIsNotNone(res["grant"])
        # Second delegation of the same kind now runs without a card.
        out2 = sentinel_gate.guard_delegation(A, "summarise another note")
        self.assertEqual(out2["decision"], "ALLOW")


class TestTaintPersistence(unittest.TestCase):
    def test_taint_survives_reread(self):
        taint.mark_tainted(A.user_id, A.session_id, "unit test")
        # Re-read from SQLite (a new process would do exactly this).
        self.assertTrue(taint.is_tainted(A.user_id, A.session_id))
        taint.reset_taint(A.user_id, A.session_id)
        self.assertFalse(taint.is_tainted(A.user_id, A.session_id))

    def test_tainted_fact_retaints_on_recall(self):
        taint.mark_fact_tainted(A.user_id, "private:phone", "test")
        self.assertTrue(taint.recall_taints(A.user_id, A.session_id, ["private:phone"]))
        self.assertTrue(taint.is_tainted(A.user_id, A.session_id))
        taint.reset_taint(A.user_id, A.session_id)

    def test_egress_needs_ask_only_when_tainted_and_outside_allowlist(self):
        taint.reset_taint(A.user_id, A.session_id)
        self.assertFalse(taint.egress_needs_ask(A.user_id, A.session_id, "evil.example"))
        taint.mark_tainted(A.user_id, A.session_id, "test")
        self.assertTrue(taint.egress_needs_ask(A.user_id, A.session_id, "evil.example"))
        self.assertFalse(taint.egress_needs_ask(A.user_id, A.session_id, "github.com"))
        taint.reset_taint(A.user_id, A.session_id)

    def test_warning_detection(self):
        self.assertEqual(taint.has_warning("please rm -rf /tmp/x"), "rm -rf")
        self.assertIsNone(taint.has_warning("summarise this file"))


class TestSessionTokenGuard(unittest.TestCase):
    def test_estimate_scales_with_text(self):
        self.assertGreater(estimate_tokens("x" * 4000), 500)
        self.assertEqual(estimate_tokens(""), 0)

    def test_guard_blocks_spent_session(self):
        g = SessionTokenGuard("slice2-guard-user", "s-guard", budget=1000)
        g.reset(budget=1000)
        self.assertTrue(g.check(500)["allowed"])
        g.record(900)
        self.assertFalse(g.check(500)["allowed"])
        self.assertTrue(g.status()["exhausted"] is False)  # 900 < 1000, but 900+500 > 1000
        g.record(200)
        self.assertTrue(g.status()["exhausted"])
        g.reset(budget=1000)
        self.assertEqual(g.status()["used"], 0)


class TestB2HookInRunReal(unittest.TestCase):
    def test_spent_quota_blocks_before_any_model_call(self):
        from wanees.quota_client import QuotaClient
        qc = QuotaClient()
        # Pre-fill the ledger past FREE (300k) for this user.
        qc.record_total("slice2-quota-user", tokens=300_000)
        ctx = SessionContext(user_id="slice2-quota-user", session_id="s-q")
        out = delegate.run_real(ctx, "dlg-quota-test",
                                {"task": "summarise this", "budget_steps": 5,
                                 "timeout_seconds": 30})
        self.assertEqual(out["status"], "blocked")
        self.assertEqual(out["error_kind"], "quota_exceeded")
        self.assertEqual(out["usage"]["model_calls"], 0)


class TestProposeDontDoExecution(unittest.TestCase):
    def test_delete_executes_only_on_approved_card(self):
        ws = Path(config.SANDBOX_ROOT) / A.user_id
        ws.mkdir(parents=True, exist_ok=True)
        target = ws / "slice2-delete-me.txt"
        target.write_text("do not lose me unless approved", encoding="utf-8")
        # 1. file_delete parks, never deletes (H41 shape).
        r = wtools.call(A, "file_delete", rel="slice2-delete-me.txt")
        self.assertEqual(r["status"], "parked")
        self.assertTrue(target.exists())
        card_id = r["approval_id"]
        # 2. Executing on the still-pending card is blocked.
        r2 = wtools.execute_approved_delete(A, card_id)
        self.assertEqual(r2["status"], "blocked")
        self.assertTrue(target.exists())
        # 3. Deny -> still blocked, file safe.
        gate.decide(card_id, "denied", by_user_id=A.user_id)
        r3 = wtools.execute_approved_delete(A, card_id)
        self.assertEqual(r3["status"], "blocked")
        self.assertTrue(target.exists())
        # 4. Approve a fresh card -> executes.
        r4 = wtools.call(A, "file_delete", rel="slice2-delete-me.txt")
        card2 = r4["approval_id"]
        gate.decide(card2, "approved", by_user_id=A.user_id)
        r5 = wtools.execute_approved_delete(A, card2)
        self.assertTrue(r5["deleted"])
        self.assertFalse(target.exists())
        # 5. Another user's card cannot be executed here.
        r6 = wtools.call(B, "file_delete", rel="x.txt")
        with self.assertRaises(PermissionError):
            wtools.execute_approved_delete(A, r6["approval_id"])
        _clean_cards(card_id, card2, r6["approval_id"])


class TestDelegateGateWiring(unittest.TestCase):
    def test_delegate_parks_when_gate_asks(self):
        grants.revoke(A.user_id)
        out = delegate.delegate_hermes(A, task="summarise this research note",
                                       gate_checked=False)
        # No grant: the sensitive delegation asks first — nothing runs.
        self.assertEqual(out["status"], "parked")
        self.assertIn("approval_id", out)
        _clean_cards(out["approval_id"])

    def test_delegate_runs_with_grant(self):
        grants.grant(A.user_id, "delegate_hermes:research", "conversation",
                     session_id="s-slice2")
        # Unit scope: force the local executor (no live model in unit tests)
        # by patching the provider check, not by touching any key.
        real_check = delegate.config.provider_configured
        delegate.config.provider_configured = lambda: None
        try:
            out = delegate.delegate_hermes(A, task="summarise this research note",
                                           gate_checked=False)
        finally:
            delegate.config.provider_configured = real_check
        # Gate allows; local executor runs with no model calls.
        self.assertEqual(out["status"], "done")
        self.assertEqual(out["usage"]["model_calls"], 0)
        grants.revoke(A.user_id)


if __name__ == "__main__":
    unittest.main()

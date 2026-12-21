"""merge-next proofs: WhatsApp card replies + stable sessions + execution.

Synthetic WhatsApp path only: ``WhatsAppAdapter`` in simulated mode
with ``_reply`` stubbed — no real message is ever sent. Unique test
users (``wa-nexttest-*``) in the real data dir, cleaned up after
(cards, grants, sandbox dirs), following the existing test pattern.

These proofs run through the REAL coordinator hook in
``main_loop._route`` (``card_replies.handle_card_reply`` before other
routing). Without that hook a «موافق» webhook falls through to
general chat and these tests fail — that is the integration signal.
Provider keys are masked (``provider_configured`` -> None) so
delegation runs the local executor: no model, no network.

One unrelated next-batch hook is mid-flight at proof time:
``main_loop`` calls ``goals.handle_goal_command``, which does not
exist yet, and only ``ImportError`` is guarded — so every turn would
crash with ``AttributeError``. ``setUpModule`` stubs that one missing
function to ``None`` (test-only) so the card proofs measure the card
path; the coordinator must land the function or widen the guard.

Run: python3 -m unittest tests.test_next_whatsapp_cards -v
"""
import os
import re
import shutil
import sys
import unittest
import uuid
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from wanees import (card_execution, card_replies, config, gate, grants,  # noqa: E402
                    isolation, sentinel_gate)
from wanees.isolation import SessionContext  # noqa: E402
from whatsapp.adapter import WhatsAppAdapter  # noqa: E402

_CARD_RE = re.compile(r"appr-[0-9a-f]+")
_ADAPTER = None
_SAVED_PROVIDER = None


def setUpModule():
    global _ADAPTER, _SAVED_PROVIDER
    # Mask any WhatsApp credentials in the environment while the
    # adapter is constructed (values are never read or printed), so
    # it is simulated even on a credentialled host.
    wa_names = (config.WHATSAPP_PHONE_NUMBER_ID_ENVS
                + config.WHATSAPP_ACCESS_TOKEN_ENVS
                + config.WHATSAPP_VERIFY_TOKEN_ENVS
                + config.WHATSAPP_APP_SECRET_ENVS)
    saved = {n: os.environ.pop(n, None) for n in wa_names}
    try:
        _ADAPTER = WhatsAppAdapter(phone_number_id="", access_token="")
    finally:
        for n, v in saved.items():
            if v is not None:
                os.environ[n] = v
    assert _ADAPTER.mode == "simulated", _ADAPTER.mode
    _ADAPTER._reply = lambda to, text: {"simulated": True, "stubbed": True}
    # Real coordinator hook in main_loop._route is used as-is. Stub
    # only the unrelated mid-flight goals hook (see module docstring).
    from wanees import goals as _goals
    if not hasattr(_goals, "handle_goal_command"):
        _goals.handle_goal_command = lambda ctx, text: None
    # No live model in proofs: delegation uses the local executor.
    _SAVED_PROVIDER = config.provider_configured
    config.provider_configured = lambda: None


def tearDownModule():
    if _SAVED_PROVIDER is not None:
        config.provider_configured = _SAVED_PROVIDER


def _webhook(sender: str, text: str) -> dict:
    payload = {"entry": [{"changes": [{"value": {"messages": [
        {"type": "text", "from": sender,
         "id": f"wamid.{uuid.uuid4().hex[:16]}",
         "text": {"body": text}}]}}]}]}
    results = _ADAPTER.handle_webhook(payload)
    assert len(results) == 1, results
    return results[0]


class _Base(unittest.TestCase):
    def setUp(self):
        self.users = []

    def tearDown(self):
        for user_id in self.users:
            cards = gate._load()
            for cid in [c for c, v in cards.items()
                        if v.get("user_id") == user_id]:
                cards.pop(cid, None)
            gate._save(cards)
            grants.revoke(user_id)
            shutil.rmtree(config.SANDBOX_ROOT / user_id, ignore_errors=True)

    def new_user(self):
        sender = f"nexttest-{uuid.uuid4().hex[:8]}"
        user_id = f"wa-{sender}"
        self.users.append(user_id)
        ctx = SessionContext(user_id=user_id, session_id=f"wa-{sender}")
        sandbox = isolation.user_workspace(ctx)
        return sender, ctx, sandbox

    def make_file(self, sandbox: Path, name: str) -> Path:
        p = sandbox / name
        p.write_text("card test payload\n", encoding="utf-8")
        self.assertEqual(p.read_text(encoding="utf-8"),
                         "card test payload\n")  # write read-back probe
        return p

    def card_id_from(self, reply: str) -> str:
        m = _CARD_RE.search(reply)
        self.assertIsNotNone(m, reply)
        return m.group(0)


class TestWhatsAppCardFlow(_Base):
    def test_gated_delete_then_approve_executes(self):
        sender, ctx, sandbox = self.new_user()
        target = self.make_file(sandbox, "card-test.txt")
        r1 = _webhook(sender, "احذف الملف card-test.txt")
        card_id = self.card_id_from(r1["reply"])
        self.assertTrue(target.exists(), "parked card must not delete")
        self.assertEqual(gate.get_card(card_id)["status"], "pending")
        r2 = _webhook(sender, "موافق")
        self.assertFalse(target.exists(), "approved card must delete")
        self.assertIn("نفذت", r2["reply"])
        self.assertEqual(gate.get_card(card_id)["status"], "approved")

    def test_deny_keeps_file(self):
        sender, ctx, sandbox = self.new_user()
        target = self.make_file(sandbox, "keep-me.txt")
        r1 = _webhook(sender, "احذف الملف keep-me.txt")
        card_id = self.card_id_from(r1["reply"])
        r2 = _webhook(sender, "لأ")
        self.assertTrue(target.exists(), "denied card must never delete")
        self.assertEqual(gate.get_card(card_id)["status"], "denied")
        self.assertIn("مفيش حاجة اتنفذت", r2["reply"])

    def test_variants_aywa_approves_balash_denies(self):
        sender, ctx, sandbox = self.new_user()
        a = self.make_file(sandbox, "variant-a.txt")
        _webhook(sender, "احذف الملف variant-a.txt")
        _webhook(sender, "أيوه")
        self.assertFalse(a.exists(), "«أيوه» must approve")
        b = self.make_file(sandbox, "variant-b.txt")
        r = _webhook(sender, "احذف الملف variant-b.txt")
        card_b = self.card_id_from(r["reply"])
        _webhook(sender, "بلاش")
        self.assertTrue(b.exists(), "«بلاش» must deny")
        self.assertEqual(gate.get_card(card_b)["status"], "denied")

    def test_multiple_pending_asks_then_named_executes_one(self):
        sender, ctx, sandbox = self.new_user()
        a = self.make_file(sandbox, "multi-a.txt")
        b = self.make_file(sandbox, "multi-b.txt")
        card_a = self.card_id_from(
            _webhook(sender, "احذف الملف multi-a.txt")["reply"])
        card_b = self.card_id_from(
            _webhook(sender, "احذف الملف multi-b.txt")["reply"])
        r = _webhook(sender, "موافق")
        self.assertIn(card_a, r["reply"])
        self.assertIn(card_b, r["reply"])
        self.assertTrue(a.exists() and b.exists(),
                        "ambiguous approval must execute nothing")
        self.assertEqual(gate.get_card(card_a)["status"], "pending")
        r2 = _webhook(sender, f"موافق {card_a}")
        self.assertFalse(a.exists(), "named card must execute")
        self.assertTrue(b.exists(), "unnamed card must not execute")
        self.assertEqual(gate.get_card(card_b)["status"], "pending")
        self.assertIn("نفذت", r2["reply"])

    def test_stable_session_and_conversation_grant(self):
        sender, ctx, sandbox = self.new_user()
        target = self.make_file(sandbox, "stable.txt")
        r1 = _webhook(sender, "احذف الملف stable.txt")
        r2 = _webhook(sender, "موافق")
        self.assertEqual(r1["session_id"], f"wa-{sender}")
        self.assertEqual(r2["session_id"], r1["session_id"],
                         "session must be stable per sender")
        self.assertTrue(r1["message_id"] and r2["message_id"])
        self.assertNotEqual(r1["message_id"], r2["message_id"])
        self.assertFalse(target.exists())
        # Delegate card approved in chat stores a conversation grant
        # bound to the stable session; the next delegation is covered.
        gated = sentinel_gate.guard_delegation(
            ctx, "summarise this research note")
        self.assertEqual(gated["decision"], "ASK")
        r3 = _webhook(sender, "موافق")
        self.assertIn("نفذت", r3["reply"])
        covered = grants.covers(ctx.user_id, "delegate_hermes:research",
                                ctx.session_id)
        self.assertIsNotNone(covered,
                             "conversation grant must cover stable session")
        gated2 = sentinel_gate.guard_delegation(
            ctx, "summarise this research note")
        self.assertEqual(gated2["decision"], "ALLOW")
        self.assertIsNone(gated2["card"])


class TestExecutionParity(_Base):
    def test_dashboard_parity_execute_once(self):
        sender, ctx, sandbox = self.new_user()
        target = self.make_file(sandbox, "dash.txt")
        card = gate.request_approval(
            ctx, "file_delete", {"path": str(target)}, "حذف تجريبي")
        gate.decide(card["id"], "approved", ctx.user_id)  # dashboard act
        out1 = card_execution.execute_card(ctx, card["id"])
        self.assertEqual(out1["status"], "executed", out1)
        self.assertFalse(target.exists())
        out2 = card_execution.execute_card(ctx, card["id"])
        self.assertEqual(out2["status"], "blocked", out2)

    def test_unsupported_external_send_is_honest(self):
        sender, ctx, sandbox = self.new_user()
        card = gate.request_approval(
            ctx, "external_send", {"text": "hello"}, "إرسال تجريبي")
        handled = card_replies.handle_card_reply(ctx, "موافق")
        self.assertIsNotNone(handled)
        self.assertEqual(handled["execution"]["status"], "unsupported")
        self.assertIn("مش مربوط", handled["reply"])
        out2 = card_execution.execute_card(ctx, card["id"])
        self.assertEqual(out2["status"], "blocked")

    def test_shell_sudo_refused(self):
        sender, ctx, sandbox = self.new_user()
        card = gate.request_approval(
            ctx, "shell_mutating", {"cmd": "sudo touch pwned.txt"},
            "أمر تجريبي")
        gate.decide(card["id"], "approved", ctx.user_id)
        out = card_execution.execute_card(ctx, card["id"])
        self.assertEqual(out["status"], "refused", out)
        self.assertFalse((sandbox / "pwned.txt").exists())

    def test_expired_named_card_refused(self):
        sender, ctx, sandbox = self.new_user()
        target = self.make_file(sandbox, "expired.txt")
        card = gate.request_approval(
            ctx, "file_delete", {"path": str(target)}, "حذف تجريبي")
        cards = gate._load()
        cards[card["id"]]["status"] = "expired"
        gate._save(cards)
        handled = card_replies.handle_card_reply(
            ctx, f"موافق {card['id']}")
        self.assertIsNotNone(handled)
        self.assertEqual(handled["outcome"], "expired")
        self.assertTrue(target.exists(), "expired card must never run")


class TestParsing(_Base):
    def test_parse_decision_variants(self):
        cases = [
            ("موافق", "approved"), ("أوافق", "approved"),
            ("موافقة", "approved"), ("أيوه", "approved"),
            ("ايوه", "approved"), ("أيوا", "approved"),
            ("نعم", "approved"), ("تمام موافق", "approved"),
            ("نفذ", "approved"), ("نفّذ", "approved"),
            ("اعملها", "approved"), ("ok", "approved"),
            ("OKAY", "approved"), ("yes", "approved"),
            ("approve", "approved"), ("approved", "approved"),
            ("تمام", "approved"),
            ("لأ", "denied"), ("لا", "denied"), ("لاء", "denied"),
            ("لاا", "denied"), ("رفض", "denied"),
            ("ارفض", "denied"), ("أرفض", "denied"),
            ("مش موافق", "denied"), ("بلاش", "denied"),
            ("وقف", "denied"), ("no", "denied"),
            ("deny", "denied"), ("denied", "denied"),
            ("cancel", "denied"), ("إلغاء", "denied"),
            ("احذف الملف x.txt", None), ("عامل ايه", None),
            ("نفذ بحث تقيل عن السوق واعمل تقرير كامل مفصل", None),
        ]
        for text, want in cases:
            with self.subTest(text=text):
                self.assertEqual(card_replies.parse_decision(text), want)

    def test_card_id_extraction(self):
        self.assertEqual(
            card_replies.extract_card_id("موافق appr-0123abcdef45"),
            "appr-0123abcdef45")
        self.assertIsNone(card_replies.extract_card_id("موافق"))

    def test_no_pending_falls_through(self):
        sender, ctx, sandbox = self.new_user()
        self.assertIsNone(card_replies.handle_card_reply(ctx, "موافق"))
        self.assertIsNone(card_replies.handle_card_reply(ctx, "تمام"))
        self.assertIsNone(card_replies.handle_card_reply(ctx, "عامل ايه"))


if __name__ == "__main__":
    unittest.main()

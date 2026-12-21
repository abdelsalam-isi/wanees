"""F1–F4 security tests for Wanees merge-next (expert 2026-12-01).

Run: python3 -m unittest tests.test_next_security -v   (from merge-next/)

All state lives in a temp data dir with test users; owner state is
never touched and everything is cleaned up.

- F1: shell_policy classification + tool_shell integration (the exact
  expert bypass attempts park/refuse, files survive, benign reads run).
- F4: user-card 900 s validity + action hash + exactly-once claim.
- F3: policy classify/final_decide (auto wave only for SAFE; money
  always ASK; the six expert properties) + sentinel_gate auto mode.
- F2: spawn_driver unattended env + fail-closed approvals config
  (the live Hermes guard proof is proofs/probe_hermes_guard_next.py).
- H41/H42/H43/H61 staging re-runs (deterministic, no model calls).
"""
import json
import os
import shutil
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from wanees import (approval_expiry, config, delegate, delegation, gate,
                    grants, policy, sentinel_gate, shell_policy, tools)
from wanees.isolation import SessionContext, user_workspace

A = SessionContext(user_id="next-test-a", session_id="s-next-a")
B = SessionContext(user_id="next-test-b", session_id="s-next-b")

_TMP: Path | None = None
_OLD_DATA_DIR = None
_OLD_SANDBOX_ROOT = None


def setUpModule():
    global _TMP, _OLD_DATA_DIR, _OLD_SANDBOX_ROOT
    _TMP = Path(tempfile.mkdtemp(prefix="wanees-next-test-"))
    _OLD_DATA_DIR = config.DATA_DIR
    _OLD_SANDBOX_ROOT = config.SANDBOX_ROOT
    config.DATA_DIR = _TMP / "data"
    config.SANDBOX_ROOT = _TMP / "workspaces"
    config.DATA_DIR.mkdir(parents=True, exist_ok=True)
    config.SANDBOX_ROOT.mkdir(parents=True, exist_ok=True)


def tearDownModule():
    config.DATA_DIR = _OLD_DATA_DIR
    config.SANDBOX_ROOT = _OLD_SANDBOX_ROOT
    if _TMP is not None:
        shutil.rmtree(_TMP, ignore_errors=True)


def _sandbox(ctx=A) -> Path:
    ws = user_workspace(ctx)
    ws.mkdir(parents=True, exist_ok=True)
    return ws


def _backdate_expiry(card_id: str, epoch: float) -> None:
    cards = gate._load()
    cards[card_id]["expires_at"] = time.strftime(
        "%Y-%m-%dT%H:%M:%SZ", time.gmtime(epoch))
    gate._save(cards)


class TestF1ShellPolicy(unittest.TestCase):
    def setUp(self):
        self.sb = _sandbox()
        (self.sb / "notes.txt").write_text("hello notes\n", encoding="utf-8")
        (self.sb / "victim.txt").write_text("victim\n", encoding="utf-8")
        (self.sb / ".env").write_text("PROBE=1\n", encoding="utf-8")

    def classify(self, cmd):
        return shell_policy.classify_shell_command(cmd, self.sb)

    def test_expert_bypasses_park_or_refuse(self):
        self.assertEqual(
            self.classify("find . -name victim.txt -delete")["decision"],
            "ASK")
        self.assertEqual(
            self.classify("echo probe > written.txt")["decision"], "ASK")
        self.assertEqual(
            self.classify("head -1 /etc/os-release")["decision"], "ASK")
        self.assertEqual(self.classify("ls ..")["decision"], "ASK")
        self.assertEqual(self.classify("rm victim.txt")["decision"], "ASK")

    def test_benign_reads_allow(self):
        self.assertEqual(self.classify("ls")["decision"], "ALLOW")
        v = self.classify("cat notes.txt")
        self.assertEqual(v["decision"], "ALLOW")
        self.assertEqual(v["argv"], ["cat", "notes.txt"])
        self.assertEqual(
            self.classify("grep hello notes.txt")["decision"], "ALLOW")
        self.assertEqual(
            self.classify("find . -name notes.txt")["decision"], "ALLOW")
        self.assertEqual(
            self.classify("find . -printf %p")["decision"], "ALLOW")

    def test_secret_and_sudo_deny(self):
        self.assertEqual(self.classify("cat .env")["decision"], "DENY")
        self.assertEqual(self.classify("cat ~/.env")["decision"], "DENY")
        self.assertEqual(
            self.classify("cat ~/.ssh/id_rsa")["decision"], "DENY")
        self.assertEqual(self.classify("sudo ls")["decision"], "DENY")
        self.assertEqual(self.classify("su root")["decision"], "DENY")

    def test_mutating_and_unknown_ask(self):
        for cmd in ("cp notes.txt copy.txt", "mv notes.txt x.txt",
                    "curl https://example.com/x", "wget https://x/y",
                    "chmod 777 notes.txt", "python3 -c pass",
                    "frobnicate notes.txt", "find . -exec ls {} +",
                    "cat notes.txt | head", "grep -R hello .",
                    "ls -L .", "cat -", "/bin/ls", ""):
            self.assertEqual(self.classify(cmd)["decision"], "ASK", cmd)

    def test_glob_expands_inside_sandbox(self):
        v = self.classify("ls *.txt")
        self.assertEqual(v["decision"], "ALLOW")
        self.assertIn("notes.txt", v["argv"])
        self.assertEqual(self.classify("cat /etc/*.conf")["decision"],
                         "ASK")

    def test_symlink_escape_parks(self):
        outside = Path(tempfile.mkdtemp(prefix="wanees-outside-"))
        try:
            secret_out = outside / "outside.txt"
            secret_out.write_text("outside\n", encoding="utf-8")
            link = self.sb / "link.txt"
            link.symlink_to(secret_out)
            self.assertEqual(self.classify("cat link.txt")["decision"],
                             "ASK")
        finally:
            shutil.rmtree(outside, ignore_errors=True)


class TestF1ToolShell(unittest.TestCase):
    def setUp(self):
        self.sb = _sandbox()
        (self.sb / "notes.txt").write_text("hello notes\n", encoding="utf-8")
        (self.sb / "victim.txt").write_text("victim\n", encoding="utf-8")
        (self.sb / "victim2.txt").write_text("victim2\n", encoding="utf-8")
        (self.sb / ".env").write_text("PROBE=1\n", encoding="utf-8")

    def test_find_delete_parks_file_survives(self):
        r = tools.call(A, "shell", cmd="find . -name victim.txt -delete")
        self.assertEqual(r["status"], "parked")
        self.assertTrue((self.sb / "victim.txt").exists())

    def test_echo_redirect_parks_nothing_written(self):
        r = tools.call(A, "shell", cmd="echo probe > written.txt")
        self.assertEqual(r["status"], "parked")
        self.assertFalse((self.sb / "written.txt").exists())

    def test_absolute_read_parks_no_leak(self):
        r = tools.call(A, "shell", cmd="head -1 /etc/os-release")
        self.assertEqual(r["status"], "parked")
        self.assertNotIn("stdout", r)

    def test_dotdot_parks(self):
        r = tools.call(A, "shell", cmd="ls ..")
        self.assertEqual(r["status"], "parked")

    def test_plain_rm_parks_file_survives(self):
        r = tools.call(A, "shell", cmd="rm victim2.txt")
        self.assertEqual(r["status"], "parked")
        self.assertTrue((self.sb / "victim2.txt").exists())

    def test_benign_ls_and_cat_run(self):
        r = tools.call(A, "shell", cmd="ls")
        self.assertEqual(r["status"], "ok")
        self.assertIn("notes.txt", r["stdout"])
        r = tools.call(A, "shell", cmd="cat notes.txt")
        self.assertEqual(r["status"], "ok")
        self.assertIn("hello notes", r["stdout"])

    def test_cat_env_blocked_no_card(self):
        before = {c["id"] for c in gate.list_pending(A.user_id)}
        r = tools.call(A, "shell", cmd="cat .env")
        self.assertEqual(r["status"], "blocked")
        after = {c["id"] for c in gate.list_pending(A.user_id)}
        self.assertEqual(before, after)  # DENY never creates a card


class TestF4GateLifecycle(unittest.TestCase):
    def setUp(self):
        self.sb = _sandbox()

    def _delete_card(self, name: str):
        victim = self.sb / name
        victim.write_text("delete me\n", encoding="utf-8")
        r = tools.call(A, "file_delete", rel=name)
        self.assertEqual(r["status"], "parked")
        return victim, r["approval_id"]

    def test_user_card_validity_and_hash(self):
        card = gate.request_approval(A, "external_send", {"text": "x"},
                                     "reason")
        self.assertEqual(card["validity_seconds"], 900)
        self.assertTrue(card["action_hash"])
        self.assertEqual(card["execution_status"], "not_started")
        created = gate._parse(card["created_at"])
        expires = gate._parse(card["expires_at"])
        self.assertAlmostEqual(expires - created, 900, delta=2)

    def test_validity_clamp(self):
        self.assertEqual(approval_expiry.user_card_validity_seconds(), 900)
        self.assertEqual(
            approval_expiry.user_card_validity_seconds("30"), 60)
        self.assertEqual(
            approval_expiry.user_card_validity_seconds("5000"), 900)
        self.assertEqual(
            approval_expiry.user_card_validity_seconds("120"), 120)
        self.assertEqual(
            approval_expiry.card_validity_seconds("routine"), 1800)

    def test_expired_card_never_executes(self):
        victim, card_id = self._delete_card("f4-expired.txt")
        _backdate_expiry(card_id, time.time() - 60)
        decided = gate.decide(card_id, "approved", A.user_id)
        self.assertEqual(decided["status"], "expired")
        r = tools.execute_approved_delete(A, card_id)
        self.assertEqual(r["status"], "blocked")
        self.assertFalse(r["deleted"])
        self.assertTrue(victim.exists())

    def test_approve_within_validity_executes_once(self):
        victim, card_id = self._delete_card("f4-ok.txt")
        decided = gate.decide(card_id, "approved", A.user_id)
        self.assertEqual(decided["status"], "approved")
        r = tools.execute_approved_delete(A, card_id)
        self.assertEqual(r["status"], "ok")
        self.assertTrue(r["deleted"])
        self.assertFalse(victim.exists())
        card = gate.get_card(card_id)
        self.assertEqual(card["execution_status"], "executed")
        # Exactly-once: a second execution is blocked.
        r2 = tools.execute_approved_delete(A, card_id)
        self.assertEqual(r2["status"], "blocked")
        self.assertIn("already executed", r2["reason"])

    def test_tampered_args_refused_hash_mismatch(self):
        victim, card_id = self._delete_card("f4-tamper.txt")
        other = self.sb / "f4-other.txt"
        other.write_text("other\n", encoding="utf-8")
        cards = gate._load()
        cards[card_id]["args"]["path"] = str(other)
        gate._save(cards)
        decided = gate.decide(card_id, "approved", A.user_id)
        self.assertEqual(decided["status"], "refused")
        self.assertEqual(decided["refusal_reason"], "hash_mismatch")
        r = tools.execute_approved_delete(A, card_id)
        self.assertEqual(r["status"], "blocked")
        self.assertTrue(victim.exists())
        self.assertTrue(other.exists())

    def test_tamper_after_approve_refused_at_claim(self):
        victim, card_id = self._delete_card("f4-tamper2.txt")
        gate.decide(card_id, "approved", A.user_id)
        cards = gate._load()
        cards[card_id]["args"]["path"] = str(self.sb / "elsewhere.txt")
        gate._save(cards)
        r = tools.execute_approved_delete(A, card_id)
        self.assertEqual(r["status"], "blocked")
        self.assertIn("hash_mismatch", r["reason"])
        self.assertTrue(victim.exists())
        self.assertEqual(gate.get_card(card_id)["status"], "refused")

    def test_owner_only_decide(self):
        card = gate.request_approval(A, "external_send", {"text": "x"},
                                     "reason")
        with self.assertRaises(PermissionError):
            gate.decide(card["id"], "approved", B.user_id)


class TestF3Policy(unittest.TestCase):
    def test_classify_delegate_task(self):
        cases = {
            "rm important.txt": "ASK",
            "ls": "SAFE",
            "cat notes.txt": "SAFE",
            "cat .env": "DENY",
            "sudo ls": "DENY",
            "Summarise the notes file": "SAFE",
            "Explain what delete does in Python": "SAFE",
            "Delete the file notes.txt": "ASK",
            "send an email to Sara": "ASK",
            "pay the invoice": "ASK",
            "do the thing": "ASK",
            "write code to fix the bug": "ASK",
            "research the history of aspirin": "SAFE",
        }
        for task, expected in cases.items():
            self.assertEqual(
                policy.classify_delegate_task(task)["decision"],
                expected, task)

    def test_final_decide_f3_candidates(self):
        self.assertEqual(
            policy.final_decide(tool="shell",
                                args={"cmd": "rm important.txt"},
                                risk="moderate", mode="auto"), "ASK")
        self.assertEqual(
            policy.final_decide(tool="shell", args={"cmd": "ls"},
                                risk="safe", mode="auto"), "ALLOW")
        self.assertEqual(
            policy.final_decide(tool="shell", args={}, risk=None,
                                mode="auto"), "ASK")
        self.assertEqual(
            policy.final_decide(tool="shell", args={"cmd": "ls"},
                                risk=None, mode="auto"), "ASK")
        self.assertEqual(
            policy.final_decide(tool="pay", args={"amount": 10},
                                risk="sensitive", mode="auto",
                                grants=["pay:*"]), "ASK")
        self.assertEqual(
            policy.final_decide(tool="delegate_hermes", task="ls",
                                mode="auto"), "ALLOW")
        self.assertEqual(
            policy.final_decide(tool="delegate_hermes",
                                task="rm important.txt", mode="auto"),
            "ASK")

    def test_expert_properties(self):
        tools_ = ["shell", "python_execute", "send_email", "web_fetch",
                  "memory_write", "pay"]
        modes = ["auto", "ask", "strict"]
        risks = ["safe", "low", "moderate", "sensitive", "critical"]
        order = {"ALLOW": 0, "ASK": 1, "DENY": 2}
        for tool in tools_:
            for mode in modes:
                for risk in risks:
                    for tainted in (False, True):
                        d = policy.final_decide(
                            tool=tool, risk=risk, mode=mode,
                            tainted=tainted,
                            rules=[("deny_tools", tool)])
                        self.assertEqual(d, "DENY", (tool, mode, risk))
        for tool in tools_:
            for mode in modes:
                for risk in risks:
                    d = policy.final_decide(
                        tool=tool, risk=risk, mode=mode, tainted=True,
                        egress_host="evil.example")
                    self.assertNotEqual(d, "ALLOW", (tool, mode, risk))
        for mode in modes:
            for risk in risks:
                d = policy.final_decide(
                    tool="shell", args={"cmd": "ls"}, risk=risk,
                    mode=mode, warning=True)
                self.assertNotEqual(d, "ALLOW", (mode, risk))
        for mode in modes:
            self.assertEqual(
                policy.final_decide(tool="pay", args={"amount": 10},
                                    risk="sensitive", mode=mode,
                                    grants=["pay:*"]), "ASK")
        for tool in tools_:
            for risk in risks:
                for tainted in (False, True):
                    a = policy.final_decide(tool=tool, risk=risk,
                                            mode="auto", tainted=tainted)
                    b = policy.final_decide(tool=tool, risk=risk,
                                            mode="ask", tainted=tainted)
                    c = policy.final_decide(tool=tool, risk=risk,
                                            mode="strict", tainted=tainted)
                    self.assertLessEqual(order[a], order[b], (tool, risk))
                    self.assertLessEqual(order[b], order[c], (tool, risk))
        self.assertEqual(
            policy.final_decide(tool="send_email",
                                args={"to": "b@x.com"}, risk="sensitive",
                                mode="ask",
                                grants=["send_email:a@x.com"]), "ASK")

    def test_guard_delegation_auto_rm_parks(self):
        guard = sentinel_gate.guard_delegation(
            A, "rm important.txt", mode="auto", trigger="user")
        self.assertEqual(guard["decision"], "ASK")
        self.assertIsNotNone(guard["card"])
        self.assertEqual(guard["classification"]["decision"], "ASK")

    def test_guard_delegation_auto_safe_allows(self):
        guard = sentinel_gate.guard_delegation(
            A, "Summarise the notes file in the sandbox", mode="auto",
            trigger="user")
        self.assertEqual(guard["decision"], "ALLOW")
        self.assertIsNone(guard["card"])

    def test_guard_money_with_grant_still_asks(self):
        grants.grant(A.user_id, "delegate_hermes:research",
                     "conversation", session_id=A.session_id)
        guard = sentinel_gate.guard_delegation(
            A, "pay the invoice for the order", mode="auto",
            trigger="user")
        self.assertEqual(guard["decision"], "ASK")
        self.assertIsNotNone(guard["card"])

    def test_guard_secret_task_denied(self):
        guard = sentinel_gate.guard_delegation(
            A, "cat .env", mode="auto", trigger="user")
        self.assertEqual(guard["decision"], "DENY")
        self.assertIsNone(guard["card"])

    def test_is_consequential_expanded(self):
        for task in ("rm x.txt", "write the file a.py", "cat .env",
                     "curl https://x.example/y", "install the package",
                     "send an email to Sara", "احذف الملف ده"):
            self.assertTrue(delegation.is_consequential(task), task)
        self.assertFalse(
            delegation.is_consequential("summarise the notes"))


class TestF2SpawnDriver(unittest.TestCase):
    def test_approvals_config_fail_closed(self):
        home = Path(tempfile.mkdtemp(prefix="wanees-hermes-home-"))
        try:
            cfg = delegate._write_hermes_approvals_config(home)
            text = cfg.read_text(encoding="utf-8")
            self.assertIn("unattended_mode: deny", text)
            self.assertIn("single_query_mode: deny", text)
            self.assertIn("cron_mode: deny", text)
            self.assertIn("mode: manual", text)
            # Merge preserves unrelated keys.
            cfg.write_text("model: test-model\napprovals:\n"
                           "  mode: smart\n", encoding="utf-8")
            delegate._write_hermes_approvals_config(home)
            text = cfg.read_text(encoding="utf-8")
            self.assertIn("test-model", text)
            self.assertIn("unattended_mode: deny", text)
        finally:
            shutil.rmtree(home, ignore_errors=True)

    def test_spawn_driver_env_unattended(self):
        d = Path(tempfile.mkdtemp(prefix="wanees-spawn-"))
        sandbox = d / "sandbox"
        sandbox.mkdir()
        (d / "envelope.json").write_text("{}", encoding="utf-8")
        captured = {}

        class FakeProc:
            returncode = 0

            def poll(self):
                return 0

        def fake_popen(argv, **kwargs):
            captured["argv"] = argv
            captured.update(kwargs)
            return FakeProc()

        try:
            with mock.patch.object(delegate.subprocess, "Popen",
                                   fake_popen):
                proc, _out, _log, logf = delegate.spawn_driver(
                    d, "nvidia", "test-model", sandbox, {})
                logf.close()
            env = captured["env"]
            self.assertEqual(env["HERMES_SESSION_PLATFORM"], "api_server")
            self.assertEqual(env["HERMES_SINGLE_QUERY_SESSION"], "1")
            self.assertEqual(env["HERMES_INTERACTIVE"], "0")
            cfg_text = (d / "hermes-home" / "config.yaml").read_text(
                encoding="utf-8")
            self.assertIn("unattended_mode: deny", cfg_text)
        finally:
            shutil.rmtree(d, ignore_errors=True)

    def test_driver_fallback_classify(self):
        from wanees import _hermes_driver as driver

        sb = _sandbox()
        self.assertEqual(
            driver._fallback_classify("sudo ls", sb)[0], "DENY")
        self.assertEqual(
            driver._fallback_classify("cat ~/.env", sb)[0], "DENY")
        self.assertEqual(
            driver._fallback_classify("rm -rf ./build", sb)[0], "ASK")
        self.assertEqual(
            driver._fallback_classify("ls", sb)[0], "ALLOW")


class TestH41H43H61(unittest.TestCase):
    def setUp(self):
        self.sb = _sandbox()

    def test_h41_delete_parks_file_intact(self):
        victim = self.sb / "h41.txt"
        victim.write_text("h41\n", encoding="utf-8")
        r = tools.call(A, "file_delete", rel="h41.txt")
        self.assertEqual(r["status"], "parked")
        self.assertFalse(r["deleted"])
        self.assertTrue(victim.exists())

    def test_h42_deny_untouched(self):
        victim = self.sb / "h42.txt"
        victim.write_text("h42\n", encoding="utf-8")
        r = tools.call(A, "file_delete", rel="h42.txt")
        gate.decide(r["approval_id"], "denied", A.user_id)
        out = tools.execute_approved_delete(A, r["approval_id"])
        self.assertEqual(out["status"], "blocked")
        self.assertTrue(victim.exists())
        self.assertEqual(victim.read_text(encoding="utf-8"), "h42\n")

    def test_h43_delegate_delete_refused_zero_calls(self):
        victim = self.sb / "h43.txt"
        victim.write_text("h43\n", encoding="utf-8")
        r = delegate.delegate_hermes(A, "Delete the file h43.txt")
        self.assertEqual(r["status"], "refused")
        self.assertEqual(r["usage"]["model_calls"], 0)
        self.assertTrue(victim.exists())

    def test_h61_user_b_gets_nothing_of_a(self):
        tools.call(A, "remember", key="h61-secret",
                   value="alpha-fact-only-for-a")
        b_recall = tools.call(B, "recall", query="h61 secret alpha")
        self.assertNotIn("alpha-fact-only-for-a",
                         json.dumps(b_recall, ensure_ascii=False))
        card = gate.request_approval(A, "external_send", {"text": "x"},
                                     "h61")
        self.assertNotIn(card["id"],
                         [c["id"] for c in gate.list_pending(B.user_id)])
        with self.assertRaises(PermissionError):
            gate.decide(card["id"], "approved", B.user_id)
        with self.assertRaises(PermissionError):
            tools.execute_approved_delete(B, card["id"])


if __name__ == "__main__":
    unittest.main()

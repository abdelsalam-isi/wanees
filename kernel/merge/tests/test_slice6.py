"""Unit tests for Wanees merge slice 6 (the rest) + takes. Stdlib unittest only.

Run: python3 -m unittest discover -s tests -v   (from merge/)

Covers (no live model, no network; PDF uses local LibreOffice):
- KiloCode plans: write -> follow step by step -> revise.
- ADK replanner: a failed step replans the remainder (bounded at 3).
- gemini-cli typed errors + loop detection; AgentKai 25-iteration budget.
- OpenFuse goals API: create / milestones / progress / status.
- MCP servers (stagehand + browser-use): list/call/initialize; unknown
  tool errors; no live browser driven (fail-closed, route-through).
- Agent Zero PDF: real PDF via local LibreOffice, verified by pdftotext.
- MetaGPT local SD: fail-closed without weights (no fake image).
- opencode video plugin: unknown provider errors; no-key provider fails
  closed; the four B3 providers register.
- SillyTavern Arabic locale (rebuilt): strings present, RTL noted, no
  copied file.
- Sync: append/fetch_since resume; console renders; channels queue
  without a token; iOS blocked with named blockers; relay frames validate.
- Code loop (unit scope, local executor): first turn done, no fix turn
  when no failure is reported. The LIVE OpenHands test runs in the
  phase-2 proof runner.
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from wanees import (channels, code_loop, console, delegate, error_recovery, goals,  # noqa: E402
                    image_local, ios, mcp_server, plans, relay, sync,
                    video_plugin)
from wanees.isolation import SessionContext  # noqa: E402
from wanees.locales import ar as ar_locale  # noqa: E402
# pdf.py is loaded by file path: importing wanees.office_docs pulls in
# python-pptx (B4), which lives in .venv-office, not system python.
import importlib.util as _ilu
_pdf_spec = _ilu.spec_from_file_location(
    "wanees_pdf", os.path.join(os.path.dirname(os.path.dirname(
        os.path.abspath(__file__))), "wanees", "office_docs", "pdf.py"))
pdf_mod = _ilu.module_from_spec(_pdf_spec)  # type: ignore[arg-type]
_pdf_spec.loader.exec_module(pdf_mod)  # type: ignore[union-attr]

A = SessionContext(user_id="slice6-test-user", session_id="s-slice6")


class TestPlans(unittest.TestCase):
    def test_write_follow_revise(self):
        plan = plans.write_plan(A, "test plan", ["step one", "step two"], goal="g")
        self.assertEqual(len(plan["steps"]), 2)
        self.assertEqual(plans.next_step(A, plan["id"])["n"], 1)
        plans.set_step(A, plan["id"], 1, "done")
        plans.set_step(A, plan["id"], 2, "done")
        self.assertEqual(plans.get_plan(A, plan["id"])["status"], "done")
        p2 = plans.write_plan(A, "rev", ["a", "b"])
        plans.set_step(A, p2["id"], 1, "done")
        revised = plans.revise_plan(A, p2["id"], ["c", "d"])
        self.assertEqual([s["title"] for s in revised["steps"]],
                         ["a", "c", "d"])
        with self.assertRaises((KeyError, PermissionError)):
            plans.get_plan(SessionContext(user_id="other", session_id="x"),
                           p2["id"])


class TestPlannerAndRecovery(unittest.TestCase):
    def test_replan_on_failure_bounded(self):
        calls = {"n": 0}

        def execute(step):
            calls["n"] += 1
            if step["title"] == "bad":
                return {"ok": False, "result": "boom"}
            return {"ok": True, "result": "ok"}

        def replan(remaining, obs):
            return [{"title": "fixed"}] + remaining

        planner = error_recovery.ReplanPlanner(max_replans=3)
        out = planner.run([{"title": "bad"}, {"title": "later"}], execute, replan)
        self.assertEqual(out["replans"], 1)
        self.assertIn("fixed", out["done"])
        self.assertIn("later", out["done"])

    def test_typed_errors_and_loop_detector(self):
        err = error_recovery.classify_error("shell", Exception("timed out after 10s"))
        self.assertEqual(err.kind, "timeout")
        self.assertTrue(err.retryable)
        self.assertIn("Do not retry", error_recovery.ToolError(
            "permission", "x", "denied").as_observation())
        det = error_recovery.LoopDetector()
        self.assertFalse(det.observe("ls", {"d": "/tmp"}))
        self.assertFalse(det.observe("ls", {"d": "/tmp"}))
        self.assertTrue(det.observe("ls", {"d": "/tmp"}))

    def test_recovery_loop_25_iteration_budget(self):
        steps = [{"tool": "t", "title": f"s{i}"} for i in range(30)]

        def execute(step):
            return {"ok": False, "result": "always fails"}

        out = error_recovery.run_recovery_loop(steps, execute)
        self.assertLessEqual(out["iterations"], 25)
        self.assertTrue(out["exhausted"])
        self.assertEqual(len(out["observations"]), out["iterations"])


class TestGoals(unittest.TestCase):
    def test_create_milestones_progress(self):
        g = goals.create_goal(A, "finish course", ["ch1", "ch2"], target=100)
        self.assertEqual(len(g["milestones"]), 2)
        ms_id = g["milestones"][0]["id"]
        g2 = goals.toggle_milestone(A, g["id"], ms_id)
        self.assertTrue(g2["milestones"][0]["done"])
        p = goals.progress(A, g["id"])
        self.assertEqual((p["milestones_done"], p["milestones_total"]), (1, 2))
        g3 = goals.update_goal(A, g["id"], status="done", current=100)
        self.assertEqual(g3["status"], "done")
        with self.assertRaises(ValueError):
            goals.update_goal(A, g["id"], status="nope")


class TestMcpServer(unittest.TestCase):
    def test_list_call_initialize(self):
        import json
        srv = mcp_server.McpServer()
        names = [t["name"] for t in srv.list_tools()]
        for expected in ("run", "snapshot", "screenshot", "browser_exec",
                         "browser_screenshot", "browser_login", "browser_feedback"):
            self.assertIn(expected, names)
        res = json.loads(srv.handle_line(json.dumps(
            {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}})))
        self.assertEqual(res["result"]["serverInfo"]["name"], "wanees-mcp")
        called = srv.call_tool("run", {"script": "x"})
        self.assertEqual(called["status"], "unavailable")  # no live browser here
        self.assertEqual(srv.call_tool("nope", {})["status"], "error")


class TestPdf(unittest.TestCase):
    def test_real_pdf_via_libreoffice(self):
        out = pdf_mod.html_to_pdf("<h1>اختبار</h1><p>نص تجريبي للتحقق.</p>",
                                  title="slice6 test")
        self.assertEqual(out["status"], "ok")
        self.assertGreater(out["bytes"], 1000)
        self.assertIn("اختبار", out["text"])


class TestImageLocal(unittest.TestCase):
    def test_fail_closed_without_weights(self):
        eng = image_local.LocalImageEngine()
        self.assertFalse(eng.status()["available"])
        out = eng.generate("a cat", "/tmp/x.png")
        self.assertEqual(out["status"], "unavailable")


class TestVideoPlugin(unittest.TestCase):
    def test_providers_register_and_unknown_fails(self):
        plug = video_plugin.VideoGeneratePlugin()
        self.assertEqual(set(plug.providers()),
                         {"remotion", "sora", "venice-video", "fal-video-edit"})
        out = plug.generate("a short clip", provider="nope")
        self.assertEqual(out["status"], "error")
        out2 = plug.generate("a short clip", provider="sora")
        self.assertEqual(out2["status"], "unavailable")  # no key in staging


class TestArabicLocale(unittest.TestCase):
    def test_strings_present_rtl_noted(self):
        self.assertEqual(ar_locale.t("approval.approve"), "موافق")
        self.assertEqual(ar_locale.coverage()["direction"], "rtl")
        self.assertIn("NOT proven", ar_locale.coverage()["rtl_layout"])
        self.assertGreater(len(ar_locale.STRINGS), 10)


class TestSyncConsoleChannelsIosRelay(unittest.TestCase):
    def test_sync_resume(self):
        import uuid
        conv = "conv-" + uuid.uuid4().hex[:8]  # fresh conversation per run
        sync.append(A, conv, "user", "hello")
        sync.append(A, conv, "assistant", "hi")
        msgs = sync.fetch_since(A, conv, after_seq=1)
        self.assertEqual(len(msgs), 1)
        self.assertEqual(msgs[0]["role"], "assistant")
        self.assertIn(conv, sync.conversations(A))

    def test_console_renders(self):
        html = console.render_status_page({"pending_cards": 0, "jobs": 2})
        self.assertIn("ونيس", html)
        self.assertIn("pending_cards", html)

    def test_channels_queue_without_token(self):
        import os
        token = os.environ.pop("TELEGRAM_BOT_TOKEN", None)
        try:
            out = channels.deliver(A.user_id, "test delivery")
            self.assertEqual(out["status"], "queued")
        finally:
            if token is not None:
                os.environ["TELEGRAM_BOT_TOKEN"] = token

    def test_ios_blocked_with_named_blockers(self):
        st = ios.status()
        self.assertEqual(st["status"], "blocked")
        self.assertTrue(any("macOS" in b for b in st["blockers"]))

    def test_relay_frame_validation(self):
        self.assertTrue(relay.validate_frame({"type": "task"}, "in")["ok"])
        self.assertFalse(relay.validate_frame({"type": "nope"}, "in")["ok"])
        self.assertFalse(relay.validate_frame(
            {"type": "task", "error": "nope"}, "in")["ok"])
        self.assertTrue(len(relay.retirement_checklist()) >= 5)


class TestCodeLoopUnit(unittest.TestCase):
    def test_first_turn_done_no_fix_needed(self):
        real_check = delegate.config.provider_configured
        delegate.config.provider_configured = lambda: None
        try:
            out = code_loop.code_loop(A, "write a hello module and test it",
                                      gate_checked=True)
        finally:
            delegate.config.provider_configured = real_check
        self.assertEqual(out["status"], "done")
        self.assertEqual(out["turns"], 1)


if __name__ == "__main__":
    unittest.main()

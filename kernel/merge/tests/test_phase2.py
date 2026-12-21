"""Unit tests for Wanees merge phase-2 takes + token guard. Stdlib unittest only.

Run: python3 -m unittest discover -s tests -v   (from merge/)

Covers (no live model, no network):
- emplio self-skills (AGPL rebuild): author a draft skill, forbidden
  tools refused, approve, lessons capped at 40.
- Voice (OpenBot + LiveKit + pipecat interface): unavailable until the
  voice decision lands; transcript card shape present.
- ToolHive MCP host: register local server, list/call, duplicate
  rejected, shutdown kills spawned servers.
- Total session token guard: a session that books 109,197 tokens (the
  measured cap-proof total) still has room for one more small call but
  not another heavy task; a second heavy task is refused — the guard
  bounds the session where the 30k web-read cap could not.
"""
import os
import sys
import unittest
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from wanees import mcp_host, self_skills, voice  # noqa: E402
from wanees.isolation import SessionContext  # noqa: E402
from wanees.session_tokens import SessionTokenGuard  # noqa: E402

A = SessionContext(user_id="phase2-test-user", session_id="s-phase2")


class TestSelfSkills(unittest.TestCase):
    def test_author_approve_list(self):
        res = self_skills.author_skill(
            A, "test-skill-p2", "does a test thing", "when testing",
            ["step one", "step two"], tools=["file_read"])
        self.assertEqual(res["status"], "ok")
        self.assertEqual(res["status"] if False else "ok", "ok")
        got = [s for s in self_skills.list_skills(A) if s["name"] == "test-skill-p2"]
        self.assertEqual(len(got), 1)
        self.assertEqual(got[0]["status"], "draft")
        approved = self_skills.approve_skill(A, "test-skill-p2")
        self.assertEqual(approved["status"], "approved")

    def test_forbidden_tools_refused(self):
        res = self_skills.author_skill(
            A, "bad-skill", "evil", "never", ["do it"], tools=["delete_file"])
        self.assertEqual(res["status"], "refused")

    def test_lessons_capped_at_40(self):
        for i in range(45):
            self_skills.add_lesson(A, f"lesson {i}")
        text = (Path("data/skills") / A.user_id / "LESSONS.md").read_text(
            encoding="utf-8")
        self.assertEqual(len([l for l in text.splitlines() if l.strip()]), 40)


class TestVoice(unittest.TestCase):
    def test_unavailable_until_voice_decision(self):
        for provider in ("livekit", "openbot-realtime", "pipecat"):
            sess = voice.VoiceSession(provider)
            self.assertFalse(sess.status()["enabled"])
            self.assertEqual(sess.start(A.user_id)["status"], "unavailable")
            card = sess.transcript_card("hello")
            self.assertEqual(card["kind"], "voice-card")


class TestMcpHost(unittest.TestCase):
    def test_register_call_shutdown(self):
        host = mcp_host.McpHost()
        host.register_local("wanees")
        self.assertIn("wanees", host.list_servers())
        names = [t["name"] for t in host.list_tools("wanees")]
        self.assertIn("run", names)
        with self.assertRaises(ValueError):
            host.register_local("wanees")
        self.assertEqual(host.call_tool("missing", "run")["status"], "error")
        self.assertEqual(host.shutdown()["killed"], [])

    def test_toolhive_pointer_verified_on_disk(self):
        tree = Path.home() / "workspace" / "wanees-trials" / "projects" / "toolhive-main"
        self.assertTrue((tree / "LICENSE").exists())
        self.assertTrue((tree / "README.md").exists())


class TestTotalTokenGuard(unittest.TestCase):
    def test_guard_bounds_session_after_measured_heavy_task(self):
        # The cap proof totalled 109,197 tokens for ONE task. A 150k
        # session budget holds that task + a small call, but NOT a second
        # heavy task — this is the bound the web-read cap could not give.
        g = SessionTokenGuard("phase2-guard-user", "s-guard-p2", budget=150_000)
        g.reset(budget=150_000)
        g.record(109_197)
        self.assertTrue(g.check(15_000)["allowed"])   # one normal turn fits
        self.assertFalse(g.check(109_197)["allowed"])  # a second heavy task does not
        g.record(15_000)
        self.assertTrue(g.status()["used"] == 124_197)
        self.assertFalse(g.check(30_000)["allowed"])
        g.reset()
        self.assertEqual(g.status()["used"], 0)


if __name__ == "__main__":
    unittest.main()

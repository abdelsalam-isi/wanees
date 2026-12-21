"""Unit tests for Wanees merge-next §D (a,b,c,d,f). Stdlib unittest only.

Run: python3 -m unittest tests.test_next_section_d -v   (from merge-next/)

Covers (no live model, no network):
- (a) memory conflicts: same-key + semantic (negation/antonym/numbers)
  detection, pending-not-overwrite, resolve keep new/old, chat replies.
- (b) ideas: goal-referencing generation, quiet-hours suppression,
  delivery, per-day dedupe, 08:00 scheduling.
- (c) RTL: dashboard + console pages — dir=rtl, logical CSS only,
  Latin values isolated with <bdi dir="ltr">, Arabic headings.
- (d) goals: full progress model (unit, events, blended %), chat
  round-trip create -> progress -> query, isolation.
- (f) cost budget: price table, session + day caps, free models never
  block, persistence across instances, driver-cost booking.

Data-dir pattern: setUpModule points config.DATA_DIR / SANDBOX_ROOT at
a fresh temp dir BEFORE the modules under test do any IO — every wanees
module reads config.DATA_DIR dynamically in its _db_path(), so no
reload is needed (and none is done, to stay a good citizen next to
sibling suites). The one exception is dashboard.server, which captures
DATA at import time: it is reloaded under the temp dir and again after
restore. tearDownModule restores the real paths. Tests therefore never
touch merge-next/data.
"""
import datetime as dt
import importlib
import os
import sys
import tempfile
import unittest
import uuid
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from wanees import config  # noqa: E402

_ORIG_DATA_DIR = config.DATA_DIR
_ORIG_SANDBOX = config.SANDBOX_ROOT
_TMP = None


def setUpModule():
    global _TMP
    _TMP = tempfile.mkdtemp(prefix="wanees-section-d-")
    config.DATA_DIR = Path(_TMP)
    config.SANDBOX_ROOT = Path(_TMP) / "workspaces"
    # wanees modules read config.DATA_DIR dynamically — no reload needed.
    # dashboard.server captures DATA at import: rebind it to the temp dir.
    if "dashboard.server" in sys.modules:
        importlib.reload(sys.modules["dashboard.server"])


def tearDownModule():
    config.DATA_DIR = _ORIG_DATA_DIR
    config.SANDBOX_ROOT = _ORIG_SANDBOX
    if "dashboard.server" in sys.modules:
        importlib.reload(sys.modules["dashboard.server"])


from wanees import (console, cost_budget, goals, ideas, memory,  # noqa: E402
                    memory_conflicts, outbox, scheduler)
from wanees.isolation import SessionContext  # noqa: E402


def _ctx(tag: str) -> SessionContext:
    return SessionContext(user_id=f"sd-{tag}-{uuid.uuid4().hex[:8]}",
                          session_id="s-test")


def _epoch(hour: int, minute: int = 0) -> float:
    return dt.datetime(2026, 12, 2, hour, minute).timestamp()


# ---------------------------------------------------------------- (a)
class TestMemoryConflicts(unittest.TestCase):
    def setUp(self):
        self.ctx = _ctx("conf")

    def test_same_key_conflict_keeps_old_until_resolved_new(self):
        r1 = memory_conflicts.save_with_conflict_check(
            self.ctx, "fav_color", "لوني المفضل الفيروز")
        self.assertEqual(r1["status"], "saved")
        r2 = memory_conflicts.save_with_conflict_check(
            self.ctx, "fav_color", "لوني المفضل الأحمر")
        self.assertEqual(r2["status"], "conflict")
        self.assertEqual(r2["kind"], "same_key_different_value")
        self.assertIn("خلي الجديد", r2["message_ar"])
        # Old value still stored — no silent overwrite.
        self.assertEqual(memory.get_fact(self.ctx, "fav_color"),
                         "لوني المفضل الفيروز")
        pending = memory_conflicts.list_pending_conflicts(self.ctx)
        self.assertEqual(len(pending), 1)
        res = memory_conflicts.resolve_conflict(
            self.ctx, r2["conflict_id"], keep="new")
        self.assertEqual(res["status"], "resolved")
        self.assertEqual(memory.get_fact(self.ctx, "fav_color"),
                         "لوني المفضل الأحمر")
        self.assertEqual(memory_conflicts.list_pending_conflicts(self.ctx), [])

    def test_resolve_keep_old_discards_new(self):
        memory_conflicts.save_with_conflict_check(
            self.ctx, "fav_color", "لوني المفضل الفيروز")
        r = memory_conflicts.save_with_conflict_check(
            self.ctx, "fav_color", "لوني المفضل الأحمر")
        memory_conflicts.resolve_conflict(self.ctx, r["conflict_id"], keep="old")
        self.assertEqual(memory.get_fact(self.ctx, "fav_color"),
                         "لوني المفضل الفيروز")

    def test_semantic_negation_conflict_different_keys(self):
        memory_conflicts.save_with_conflict_check(
            self.ctx, "coffee", "بيحب القهوة")
        r = memory_conflicts.save_with_conflict_check(
            self.ctx, "coffee_pref", "مش بيحب القهوة")
        self.assertEqual(r["status"], "conflict")
        self.assertEqual(r["kind"], "semantic")
        self.assertEqual(r["existing"]["key"], "coffee")
        # keep=new stores the new fact and forgets the contradicted one.
        memory_conflicts.resolve_conflict(self.ctx, r["conflict_id"], keep="new")
        self.assertEqual(memory.get_fact(self.ctx, "coffee_pref"),
                         "مش بيحب القهوة")
        self.assertIsNone(memory.get_fact(self.ctx, "coffee"))

    def test_antonym_and_number_conflicts(self):
        memory_conflicts.save_with_conflict_check(
            self.ctx, "tea", "بيحب الشاي")
        r = memory_conflicts.save_with_conflict_check(
            self.ctx, "tea2", "بيكره الشاي")
        self.assertEqual((r["status"], r["kind"]), ("conflict", "semantic"))
        memory_conflicts.save_with_conflict_check(
            self.ctx, "exam_day", "امتحاني يوم 5")
        r2 = memory_conflicts.save_with_conflict_check(
            self.ctx, "exam_when", "امتحاني يوم 7")
        self.assertEqual((r2["status"], r2["kind"]), ("conflict", "semantic"))

    def test_non_conflicting_saves_normally(self):
        memory_conflicts.save_with_conflict_check(
            self.ctx, "coffee", "بيحب القهوة")
        # Different subject, negated — not a contradiction.
        r = memory_conflicts.save_with_conflict_check(
            self.ctx, "tea", "مش بيحب الشاي")
        self.assertEqual(r["status"], "saved")
        # Identical re-save on the same key is not a conflict.
        r2 = memory_conflicts.save_with_conflict_check(
            self.ctx, "coffee", "بيحب القهوة")
        self.assertEqual(r2["status"], "saved")
        # Negated-positive AGREES with the antonym verb — no conflict.
        r3 = memory_conflicts.save_with_conflict_check(
            self.ctx, "coffee3", "بيكره القهوة")
        self.assertEqual(r3["status"], "conflict")  # vs بيحب القهوة
        memory_conflicts.resolve_conflict(self.ctx, r3["conflict_id"], keep="new")
        r4 = memory_conflicts.save_with_conflict_check(
            self.ctx, "coffee4", "مش بيحب القهوة")
        self.assertEqual(r4["status"], "saved")  # agrees with بيكره

    def test_handle_conflict_reply(self):
        memory_conflicts.save_with_conflict_check(
            self.ctx, "fav_color", "لوني المفضل الفيروز")
        memory_conflicts.save_with_conflict_check(
            self.ctx, "fav_color", "لوني المفضل الأحمر")
        self.assertIsNone(
            memory_conflicts.handle_conflict_reply(self.ctx, "ازيك عامل ايه"))
        reply = memory_conflicts.handle_conflict_reply(self.ctx, "خلي الجديد")
        self.assertIn("خليت الجديد", reply)
        self.assertEqual(memory.get_fact(self.ctx, "fav_color"),
                         "لوني المفضل الأحمر")
        # Nothing pending -> resolution phrases fall through to chat.
        self.assertIsNone(
            memory_conflicts.handle_conflict_reply(self.ctx, "خلي القديم"))

    def test_conflicts_are_isolated_per_user(self):
        other = _ctx("conf-other")
        memory_conflicts.save_with_conflict_check(
            self.ctx, "fav_color", "لوني المفضل الفيروز")
        memory_conflicts.save_with_conflict_check(
            self.ctx, "fav_color", "لوني المفضل الأحمر")
        self.assertEqual(memory_conflicts.list_pending_conflicts(other), [])


# ---------------------------------------------------------------- (b)
class TestIdeas(unittest.TestCase):
    def setUp(self):
        self.ctx = _ctx("ideas")

    def _seed(self):
        goals.create_goal(self.ctx, "مذاكرة البيو",
                          milestones=["قراءة الإنزيمات", "حل الأسئلة"],
                          target=100, unit="صفحة")
        memory.save_fact(self.ctx, "study:bio",
                         "محاضرة الإنزيمات فيها جزئين مهمين للامتحان")

    def test_generate_references_goal_and_study(self):
        self._seed()
        out = ideas.generate_ideas(self.ctx, now=_epoch(10))
        self.assertTrue(out)
        titles = " ".join(i["title_ar"] + i["detail_ar"] for i in out)
        self.assertIn("مذاكرة البيو", titles)
        self.assertTrue(any(i["source"] == "goal" for i in out))
        self.assertTrue(any(i["source"] == "study" for i in out))

    def test_quiet_hours_suppress_and_enqueue_nothing(self):
        self._seed()
        res = ideas.run_ideas(self.ctx, now=_epoch(2))
        self.assertEqual(res["status"], "suppressed_quiet_hours")
        self.assertEqual(res["delivered"], 0)
        self.assertEqual(outbox.pending(self.ctx.user_id), [])

    def test_run_delivers_digest_at_10am(self):
        self._seed()
        res = ideas.run_ideas(self.ctx, now=_epoch(10))
        self.assertEqual(res["status"], "ok")
        self.assertEqual(res["delivered"], 1)
        pending = outbox.pending(self.ctx.user_id)
        self.assertEqual(len(pending), 1)
        self.assertEqual(pending[0]["id"], res["delivery_id"])
        self.assertIn("مذاكرة البيو", pending[0]["text"])

    def test_dedupe_same_day_and_schedule(self):
        self._seed()
        first = ideas.generate_ideas(self.ctx, now=_epoch(10))
        second = ideas.generate_ideas(self.ctx, now=_epoch(11))
        self.assertEqual([i["id"] for i in first], [i["id"] for i in second])
        job = ideas.schedule_ideas(self.ctx)
        self.assertEqual(job["kind"], "ideas")
        self.assertEqual(job["status"], "pending")
        run_hour = dt.datetime.fromtimestamp(job["run_at"]).hour
        self.assertEqual(run_hour, config.FEED_BATCH_HOUR)
        again = ideas.schedule_ideas(self.ctx)
        self.assertEqual(again["id"], job["id"])  # idempotent


# ---------------------------------------------------------------- (c)
def _status_fixture() -> dict:
    return {
        "tasks_run": 3, "total_model_cost_usd": 0.0,
        "latency_ms": {"avg": 120, "max": 340},
        "engine": "local-deterministic (no live LLM)",
        "live_runs": 0, "live_runs_note": "no live runs yet",
        "modules": {"memory": "ok", "delegate": "ok"},
        "hermes": {"tree": "/home/hatch/workspace/hermes-trial",
                   "run_agent_exists": True,
                   "venv_python": "/home/hatch/workspace/hermes-trial/.venv/bin/python",
                   "venv_exists": True, "version": "v0.23.4", "license": "MIT"},
        "doors": {"whatsapp": {"role": "primary", "mode": "simulated",
                               "note": "simulated — no real WhatsApp account connected"}},
        "providers": {"OPENROUTER_API_KEY": False, "NVIDIA_API_KEY": True},
        "provider_configured": "NVIDIA_API_KEY",
        "pending_approvals": [{"id": "card-123", "user_id": "owner",
                               "action": "file_delete", "reason": "حذف ملف"}],
        "all_cards": [], "tasks": [{"at": "2026-12-01T10:00:00Z", "task": "turn",
                                    "user_id": "owner", "status": "done",
                                    "wall_ms": 120, "model_cost_usd": 0.0}],
        "per_user_activity": {"owner": 5}, "cost_by_user": {"owner": 0.0},
        "recent_audit": [{"at": "2026-12-01T10:00:00Z", "user_id": "owner",
                          "event": "chat.message-done"}],
        "section_d": {"modules": {"memory_conflicts": "ok", "ideas": "ok",
                                  "cost_budget": "ok", "goals": "ok",
                                  "memory_core": "ok"},
                      "cost": {"session_cap_usd": 1.0, "daily_cap_usd": 5.0,
                               "today_usd": 0.0},
                      "pending_conflicts": 1, "ideas_today": 2},
    }


class TestRTL(unittest.TestCase):
    def _assert_rtl(self, html_text: str, require_bdi: bool = True):
        self.assertIn('lang="ar"', html_text)
        self.assertIn('dir="rtl"', html_text)
        for banned in ("margin-left", "margin-right", "text-align:left",
                       "text-align:right", "float:left", "float:right"):
            self.assertNotIn(banned, html_text)
        for logical in ("text-align:start", "padding-inline",
                        "margin-inline", "inset-inline-start"):
            self.assertIn(logical, html_text)
        if require_bdi:
            # Pages carrying Latin values must isolate them.
            self.assertIn('<bdi dir="ltr">', html_text)

    def test_dashboard_pages_true_rtl(self):
        from dashboard import server as dash
        login = dash._login_page().decode("utf-8")
        self.assertIn("تسجيل الدخول", login)
        self._assert_rtl(login, require_bdi=False)  # pure-Arabic page
        setup = dash._setup_page({"needs_setup": True}).decode("utf-8")
        self.assertIn("تعيين كلمة المرور", setup)
        self._assert_rtl(setup, require_bdi=False)
        panel = dash._panel_page(_status_fixture()).decode("utf-8")
        self.assertIn("لوحة التحكم", panel)
        self.assertIn("الذاكرة والأفكار وميزانية التكلفة", panel)
        self._assert_rtl(panel)
        # Latin values isolated: env name, path, id, $ amount.
        self.assertIn('<bdi dir="ltr">OPENROUTER_API_KEY</bdi>', panel)
        self.assertIn('<bdi dir="ltr">card-123</bdi>', panel)
        self.assertIn('<bdi dir="ltr">$0.0</bdi>', panel)
        self.assertIn("/home/hatch/workspace/hermes-trial", panel)

    def test_console_true_rtl(self):
        page = console.render_status_page(
            {"pending_cards": 0, "jobs": 2, "session": "s-1",
             "note": "كل حاجة تمام"})
        self.assertIn("حالة النظام", page)
        self._assert_rtl(page)
        self.assertIn('<bdi dir="ltr">pending_cards</bdi>', page)

    def test_status_carries_section_d(self):
        from dashboard import server as dash
        st = dash.status()
        self.assertIn("section_d", st)
        self.assertEqual(st["section_d"]["modules"]["memory_conflicts"], "ok")
        self.assertIn("session_cap_usd", st["section_d"]["cost"])


# ---------------------------------------------------------------- (d)
class TestGoals(unittest.TestCase):
    def setUp(self):
        self.ctx = _ctx("goals")

    def test_full_progress_model(self):
        g = goals.create_goal(self.ctx, "مذاكرة البيو",
                              milestones=["قراءة الإنزيمات"],
                              target=100, unit="صفحة")
        self.assertEqual(g["unit"], "صفحة")
        g = goals.add_milestone(self.ctx, g["id"], "حل الأسئلة")
        self.assertEqual(len(g["milestones"]), 2)
        ms_id = g["milestones"][0]["id"]
        goals.set_milestone_done(self.ctx, g["id"], ms_id)
        p = goals.record_progress(self.ctx, g["id"], current=40, note="جزء أول")
        self.assertEqual(p["milestone_pct"], 50)
        self.assertEqual(p["value_pct"], 40)
        self.assertEqual(p["overall_pct"], 40)  # target set -> value wins
        p = goals.record_progress(self.ctx, g["id"], delta=60)
        self.assertEqual(p["overall_pct"], 100)
        self.assertTrue(p["reached_target"])
        self.assertEqual(goals.get_goal(self.ctx, g["id"])["status"], "done")
        history = goals.goal_history(self.ctx, g["id"])
        events = [e["event"] for e in history]
        self.assertEqual(events[0], "created")
        self.assertIn("milestone_added", events)
        self.assertIn("milestone_done", events)
        self.assertIn("progress", events)
        self.assertIn("status", events)
        self.assertEqual(p["events_count"], len(history))
        self.assertIsNotNone(p["last_event"])

    def test_milestone_only_overall(self):
        g = goals.create_goal(self.ctx, "هدف خطوات", milestones=["أ", "ب"])
        goals.set_milestone_done(self.ctx, g["id"], g["milestones"][0]["id"])
        p = goals.progress(self.ctx, g["id"])
        self.assertIsNone(p["value_pct"])
        self.assertEqual(p["overall_pct"], 50)

    def test_chat_round_trip(self):
        reply = goals.handle_goal_command(
            self.ctx, "اعمل هدف: مذاكرة البيو، قراءة الإنزيمات، حل الأسئلة الهدف 100 صفحة")
        self.assertIn("عملت هدف", reply)
        self.assertIn("مذاكرة البيو", reply)
        reply = goals.handle_goal_command(self.ctx, "تقدم الهدف مذاكرة البيو: 40")
        self.assertIn("40%", reply)
        reply = goals.handle_goal_command(self.ctx, "زود تقدم مذاكرة البيو بـ 10")
        self.assertIn("50%", reply)
        reply = goals.handle_goal_command(self.ctx, "هدف مذاكرة البيو وصل لفين")
        self.assertIn("50%", reply)
        self.assertIn("50 من 100", reply)
        reply = goals.handle_goal_command(self.ctx, "أهدافي")
        self.assertIn("مذاكرة البيو", reply)
        # Non-goal chat falls through untouched.
        self.assertIsNone(goals.handle_goal_command(self.ctx, "ازيك عامل ايه"))
        self.assertIsNone(goals.handle_goal_command(self.ctx, "خلصت المذاكرة"))
        # Persisted across fresh connections (every call reopens the DB).
        g = goals.find_goal_by_title(self.ctx, "مذاكرة البيو")
        self.assertEqual(goals.progress(self.ctx, g["id"])["current"], 50)

    def test_goals_isolated_per_user(self):
        other = _ctx("goals-other")
        g = goals.create_goal(self.ctx, "هدف خاص")
        self.assertIsNone(goals.get_goal(other, g["id"]))
        self.assertIsNone(goals.progress(other, g["id"]))
        self.assertEqual(goals.goal_history(other, g["id"]), [])
        self.assertEqual(goals.list_goals(other), [])
        self.assertIn("مفيش أهداف", goals.handle_goal_command(other, "أهدافي"))


# ---------------------------------------------------------------- (f)
class TestCostBudget(unittest.TestCase):
    def setUp(self):
        self.user = f"sd-cost-{uuid.uuid4().hex[:8]}"
        self.prices = {"test-model": (10.0, 10.0)}  # $10 per 1M tokens

    def test_estimate_math(self):
        self.assertEqual(
            cost_budget.estimate_cost_usd("test-model", 500_000, 500_000,
                                          self.prices), 10.0)
        self.assertEqual(
            cost_budget.estimate_cost_usd(
                "nvidia/nemotron-3-ultra-550b-a55b", 10_000_000, 10_000_000), 0.0)

    def test_session_cap_blocks_after_first_call(self):
        guard = cost_budget.CostBudgetGuard(
            session_cap_usd=0.01, day_cap_usd=5.0, prices=self.prices)
        first = guard.check(self.user, "s1", "test-model", 500, 500)
        self.assertTrue(first["allowed"])
        self.assertEqual(first["est_cost_usd"], 0.01)
        booked = guard.record(self.user, "s1", "test-model",
                              input_tokens=500, output_tokens=500)
        self.assertEqual(booked["recorded_cost_usd"], 0.01)
        second = guard.check(self.user, "s1", "test-model", 500, 500)
        self.assertFalse(second["allowed"])
        self.assertEqual(second["reason"], "session_cap_exceeded")
        self.assertEqual(second["session_used_usd"], 0.01)
        self.assertEqual(second["session_cap_usd"], 0.01)

    def test_free_model_never_blocks_and_spends_zero(self):
        guard = cost_budget.CostBudgetGuard(
            session_cap_usd=0.01, day_cap_usd=0.01, prices=self.prices)
        free = "nvidia/nemotron-3-ultra-550b-a55b:free"
        check = guard.check(self.user, "s1", free, 50_000_000, 50_000_000)
        self.assertTrue(check["allowed"])
        self.assertEqual(check["est_cost_usd"], 0.0)
        booked = guard.record(self.user, "s1", free, input_tokens=50_000_000,
                              output_tokens=50_000_000, cost_usd=None)
        self.assertEqual(booked["recorded_cost_usd"], 0.0)
        self.assertEqual(guard.day_used_usd(self.user), 0.0)

    def test_day_cap_binds_across_sessions(self):
        guard = cost_budget.CostBudgetGuard(
            session_cap_usd=100.0, day_cap_usd=0.01, prices=self.prices)
        guard.record(self.user, "s1", "test-model",
                     input_tokens=500, output_tokens=500)
        check = guard.check(self.user, "s2", "test-model", 500, 500)
        self.assertFalse(check["allowed"])
        self.assertEqual(check["reason"], "day_cap_exceeded")
        self.assertEqual(check["session_used_usd"], 0.0)
        self.assertEqual(check["day_used_usd"], 0.01)

    def test_driver_cost_books_and_persistence(self):
        guard = cost_budget.CostBudgetGuard(
            session_cap_usd=5.0, day_cap_usd=5.0, prices=self.prices)
        booked = guard.record(self.user, "s1", "test-model",
                              input_tokens=10, output_tokens=10,
                              cost_usd=0.004)
        self.assertEqual(booked["recorded_cost_usd"], 0.004)
        fresh = cost_budget.CostBudgetGuard(
            session_cap_usd=5.0, day_cap_usd=5.0, prices=self.prices)
        self.assertEqual(fresh.session_used_usd(self.user, "s1"), 0.004)
        self.assertEqual(fresh.day_used_usd(self.user), 0.004)

    def test_default_caps_from_config(self):
        guard = cost_budget.CostBudgetGuard()
        self.assertEqual(guard.session_cap_usd, config.SESSION_COST_CAP_USD)
        self.assertEqual(guard.day_cap_usd, config.DAILY_COST_CAP_USD)


if __name__ == "__main__":
    unittest.main()

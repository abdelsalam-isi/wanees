"""§D proof runner (merge-next): items a, b, c, d, f + integration.

Runs every §D item against a TEMP data dir (config.DATA_DIR patched
before any wanees module does IO — merge-next/data is never touched),
prints PASS/FAIL per item with the concrete evidence, writes
proofs/evidence-next-section-d.json, and renders the RTL pages to
proofs/evidence-next-rtl/{dashboard,console}.html for eyeballing.

Integration proofs included: main_loop turn round-trips (goal commands
+ conflict replies through WaneesLoop.turn), scheduler tick firing an
ideas job, and delegate.run_real's cost gate (with _run_attempt stubbed
— no network, no model call — proving the block happens BEFORE any
attempt and free-model runs book $0).

Run: python3 proofs/run_section_d_next.py   (from merge-next/)
"""
import datetime as dt
import json
import os
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from wanees import config  # noqa: E402

TMP = tempfile.mkdtemp(prefix="wanees-section-d-proof-")
config.DATA_DIR = Path(TMP)
config.SANDBOX_ROOT = Path(TMP) / "workspaces"

from wanees import (console, cost_budget, goals, ideas, memory,  # noqa: E402
                    memory_conflicts, outbox, scheduler)
from wanees.isolation import SessionContext  # noqa: E402

EVIDENCE: dict = {"at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
                  "items": {}, "integration": {}}
FAILURES: list[str] = []


def ctx(user: str) -> SessionContext:
    return SessionContext(user_id=user, session_id=f"s-{user}")


def epoch(hour: int, minute: int = 0, day: int = 2) -> float:
    return dt.datetime(2026, 12, day, hour, minute).timestamp()


def verdict(item: str, ok: bool, evidence: dict) -> None:
    EVIDENCE["items"][item] = {"verdict": "PASS" if ok else "FAIL",
                               "evidence": evidence}
    print(f"[{'PASS' if ok else 'FAIL'}] §D-{item}: "
          + json.dumps(evidence, ensure_ascii=False)[:400])
    if not ok:
        FAILURES.append(item)


# ------------------------------------------------------------------ (a)
def proof_a() -> None:
    c = ctx("proof-a")
    r1 = memory_conflicts.save_with_conflict_check(
        c, "fav_color", "لوني المفضل الفيروز")
    r2 = memory_conflicts.save_with_conflict_check(
        c, "fav_color", "لوني المفضل الأحمر")
    kept_old = memory.get_fact(c, "fav_color")
    pending = memory_conflicts.list_pending_conflicts(c)
    res = memory_conflicts.resolve_conflict(c, r2["conflict_id"], keep="new")
    after_new = memory.get_fact(c, "fav_color")

    c2 = ctx("proof-a2")
    memory_conflicts.save_with_conflict_check(c2, "coffee", "بيحب القهوة")
    sem = memory_conflicts.save_with_conflict_check(
        c2, "coffee_pref", "مش بيحب القهوة")
    normal = memory_conflicts.save_with_conflict_check(
        c2, "city", "ساكن في المنصورة")

    ok = (r1["status"] == "saved" and r2["status"] == "conflict"
          and r2["kind"] == "same_key_different_value"
          and kept_old == "لوني المفضل الفيروز" and len(pending) == 1
          and res["status"] == "resolved"
          and after_new == "لوني المفضل الأحمر"
          and sem["status"] == "conflict" and sem["kind"] == "semantic"
          and normal["status"] == "saved")
    verdict("a", ok, {
        "same_key": {"first": r1["status"], "second": r2["status"],
                     "kind": r2["kind"], "similarity": r2["similarity"],
                     "old_kept_before_resolve": kept_old,
                     "value_after_keep_new": after_new,
                     "pending_before_resolve": len(pending)},
        "semantic": {"status": sem["status"], "kind": sem["kind"],
                     "similarity": sem["similarity"],
                     "existing": sem["existing"],
                     "explanation_ar": sem["explanation_ar"]},
        "non_conflicting": normal["status"]})


# ------------------------------------------------------------------ (b)
def proof_b() -> None:
    c = ctx("proof-b")
    goals.create_goal(c, "مذاكرة البيو",
                      milestones=["قراءة الإنزيمات", "حل الأسئلة"],
                      target=100, unit="صفحة")
    memory.save_fact(c, "study:bio", "محاضرة الإنزيمات مهمة للامتحان")
    generated = ideas.generate_ideas(c, now=epoch(10))
    mentions_goal = any("مذاكرة البيو" in (i["title_ar"] + i["detail_ar"])
                        for i in generated)
    quiet = ideas.run_ideas(c, now=epoch(2))
    outbox_after_quiet = outbox.pending(c.user_id)
    delivered = ideas.run_ideas(c, now=epoch(10))
    outbox_after_10 = outbox.pending(c.user_id)
    ok = (mentions_goal and quiet["status"] == "suppressed_quiet_hours"
          and quiet["delivered"] == 0 and outbox_after_quiet == []
          and delivered["status"] == "ok" and delivered["delivered"] == 1
          and len(outbox_after_10) == 1
          and outbox_after_10[0]["id"] == delivered["delivery_id"])
    verdict("b", ok, {
        "generated": generated,
        "quiet_0200": quiet, "outbox_after_quiet": outbox_after_quiet,
        "delivered_1000": {"status": delivered["status"],
                           "delivery_id": delivered["delivery_id"],
                           "digest": outbox_after_10[0]["text"] if outbox_after_10 else None}})


# ------------------------------------------------------------------ (c)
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


def _rtl_checks(html_text: str, require_bdi: bool) -> dict:
    banned = [b for b in ("margin-left", "margin-right", "text-align:left",
                          "text-align:right", "float:left", "float:right")
              if b in html_text]
    logical = [p for p in ("text-align:start", "padding-inline",
                           "margin-inline", "inset-inline-start")
               if p in html_text]
    return {"dir_rtl": 'dir="rtl"' in html_text and 'lang="ar"' in html_text,
            "physical_props_found": banned,
            "logical_props_found": logical,
            "bdi_ltr_wraps": html_text.count('<bdi dir="ltr">'),
            "bdi_ok": (html_text.count('<bdi dir="ltr">') > 0) if require_bdi else True}


def proof_c() -> None:
    from dashboard import server as dash
    login = dash._login_page().decode("utf-8")
    setup = dash._setup_page({"needs_setup": True}).decode("utf-8")
    panel = dash._panel_page(_status_fixture()).decode("utf-8")
    console_page = console.render_status_page(
        {"pending_cards": 0, "jobs": 2, "session": "s-1", "note": "تمام"})
    out_dir = ROOT / "proofs" / "evidence-next-rtl"
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "dashboard.html").write_text(panel, encoding="utf-8")
    (out_dir / "console.html").write_text(console_page, encoding="utf-8")
    checks = {"login": _rtl_checks(login, False),
              "setup": _rtl_checks(setup, False),
              "panel": _rtl_checks(panel, True),
              "console": _rtl_checks(console_page, True)}
    headings = {"panel_ar": "لوحة التحكم" in panel,
                "section_d_ar": "الذاكرة والأفكار وميزانية التكلفة" in panel,
                "console_ar": "حالة النظام" in console_page,
                "env_wrapped": '<bdi dir="ltr">OPENROUTER_API_KEY</bdi>' in panel,
                "dollar_wrapped": '<bdi dir="ltr">$0.0</bdi>' in panel}
    ok = (all(v["dir_rtl"] and not v["physical_props_found"]
              and len(v["logical_props_found"]) == 4 and v["bdi_ok"]
              for v in checks.values()) and all(headings.values()))
    verdict("c", ok, {"checks": checks, "headings": headings,
                      "rendered": ["proofs/evidence-next-rtl/dashboard.html",
                                   "proofs/evidence-next-rtl/console.html"]})


# ------------------------------------------------------------------ (d)
def proof_d() -> None:
    c = ctx("proof-d")
    other = ctx("proof-d-other")
    r_create = goals.handle_goal_command(
        c, "اعمل هدف: مذاكرة البيو، قراءة الإنزيمات، حل الأسئلة الهدف 100 صفحة")
    g = goals.find_goal_by_title(c, "مذاكرة البيو")
    goals.add_milestone(c, g["id"], "مراجعة أخيرة")
    goals.set_milestone_done(c, g["id"], g["milestones"][0]["id"])
    r_prog = goals.handle_goal_command(c, "تقدم الهدف مذاكرة البيو: 40")
    p = goals.record_progress(c, g["id"], delta=10, note="جلسة تانية")
    r_query = goals.handle_goal_command(c, "هدف مذاكرة البيو وصل لفين")
    r_list = goals.handle_goal_command(c, "أهدافي")
    fresh = goals.get_goal(ctx("proof-d"), g["id"])  # fresh connection read
    history = goals.goal_history(c, g["id"])
    ok = ("عملت هدف" in r_create and "40%" in r_prog and p["overall_pct"] == 50
          and p["milestone_pct"] == 33 and p["value_pct"] == 50
          and "50%" in r_query and "مذاكرة البيو" in r_list
          and fresh["current"] == 50 and fresh["unit"] == "صفحة"
          and len(history) >= 5
          and goals.list_goals(other) == []
          and goals.progress(other, g["id"]) is None)
    verdict("d", ok, {
        "chat_create": r_create, "chat_progress": r_prog,
        "chat_query": r_query, "chat_list": r_list,
        "progress": {k: p[k] for k in ("overall_pct", "milestone_pct",
                                       "value_pct", "events_count")},
        "history_events": [e["event"] for e in history],
        "persisted_current": fresh["current"],
        "isolation_other_goals": goals.list_goals(other)})


# ------------------------------------------------------------------ (f)
def proof_f() -> None:
    user = "proof-f"
    prices = {"test-model": (10.0, 10.0)}
    guard = cost_budget.CostBudgetGuard(session_cap_usd=0.01,
                                        day_cap_usd=5.0, prices=prices)
    first = guard.check(user, "s1", "test-model", 500, 500)
    booked = guard.record(user, "s1", "test-model",
                          input_tokens=500, output_tokens=500)
    second = guard.check(user, "s1", "test-model", 500, 500)
    free = "nvidia/nemotron-3-ultra-550b-a55b:free"
    free_check = guard.check(user, "s1", free, 50_000_000, 50_000_000)
    free_booked = guard.record(user, "s1", free, input_tokens=50_000_000,
                               output_tokens=50_000_000, cost_usd=None)
    day_guard = cost_budget.CostBudgetGuard(session_cap_usd=100.0,
                                            day_cap_usd=0.01, prices=prices)
    day_guard.record("proof-f-day", "s1", "test-model",
                     input_tokens=500, output_tokens=500)
    day_block = day_guard.check("proof-f-day", "s2", "test-model", 500, 500)
    fresh = cost_budget.CostBudgetGuard(session_cap_usd=0.01,
                                        day_cap_usd=5.0, prices=prices)
    persisted = fresh.session_used_usd(user, "s1")
    ok = (first["allowed"] and booked["recorded_cost_usd"] == 0.01
          and not second["allowed"] and second["reason"] == "session_cap_exceeded"
          and free_check["allowed"] and free_booked["recorded_cost_usd"] == 0.0
          and not day_block["allowed"] and day_block["reason"] == "day_cap_exceeded"
          and persisted == 0.01)
    verdict("f", ok, {
        "first_check": first, "booked": booked["recorded_cost_usd"],
        "second_check": second,
        "free_model": {"allowed": free_check["allowed"],
                       "est_cost_usd": free_check["est_cost_usd"],
                       "recorded": free_booked["recorded_cost_usd"]},
        "day_cap": day_block, "persisted_session_used_usd": persisted})


# ------------------------------------------------------------- integration
def proof_integration() -> None:
    from wanees.main_loop import WaneesLoop
    loop = WaneesLoop()
    c = ctx("proof-loop")
    t1 = loop.turn(c, "اعمل هدف: مذاكرة الفيزيو الهدف 50 صفحة")
    t2 = loop.turn(c, "تقدم الهدف مذاكرة الفيزيو: 25")
    t3 = loop.turn(c, "هدف مذاكرة الفيزيو وصل لفين")
    memory_conflicts.save_with_conflict_check(c, "fav", "لوني المفضل الفيروز")
    memory_conflicts.save_with_conflict_check(c, "fav", "لوني المفضل الأحمر")
    t4 = loop.turn(c, "خلي الجديد")
    loop_ok = ("عملت هدف" in t1["reply"] and "50%" in t2["reply"]
               and "50%" in t3["reply"] and "خليت الجديد" in t4["reply"]
               and memory.get_fact(c, "fav") == "لوني المفضل الأحمر")

    # Scheduler tick fires a due ideas job (10:00) and suppresses at 02:00.
    c2 = ctx("proof-tick")
    goals.create_goal(c2, "هدف التيك", milestones=["خطوة"], target=10)
    scheduler.schedule(c2, "ideas", "أفكار", epoch(9))
    fired = scheduler.tick(now=epoch(10))
    tick_delivered = len(outbox.pending(c2.user_id)) == 1
    c3 = ctx("proof-tick-quiet")
    scheduler.schedule(c3, "ideas", "أفكار", epoch(1))
    fired_quiet = scheduler.tick(now=epoch(2))
    quiet_stays_pending = (len(scheduler.list_jobs(c3, status="pending")) == 1
                           and outbox.pending(c3.user_id) == [])

    # delegate.run_real cost gate: stub the attempt (no network/model).
    import wanees.delegate as delegate
    import wanees.quota_client as quota_client

    class TempQuota(quota_client.QuotaClient):
        def __init__(self):
            super().__init__(data_dir=Path(TMP))

    calls = {"n": 0}

    def fake_attempt(ctx_, task_id, envelope, d, provider, model, sandbox,
                     cancel=None):
        calls["n"] += 1
        return {"status": "done", "resultText": "تمام", "model": model,
                "filesChanged": [],
                "usage": {"model_calls": 1, "cost_usd": 0.0, "tokens": 1000,
                          "web_read_tokens_est": 0, "web_read_capped": False}}

    saved = (delegate._run_attempt, delegate._load_dotenv,
             quota_client.QuotaClient, delegate.LIVE_MODEL,
             config.SESSION_COST_CAP_USD)
    try:
        delegate._run_attempt = fake_attempt
        delegate._load_dotenv = lambda: None
        quota_client.QuotaClient = TempQuota
        delegate.LIVE_MODEL = "paid-test-model"
        config.SESSION_COST_CAP_USD = 0.0
        blocked = delegate.run_real(ctx("proof-cost"), "task-blocked",
                                    {"task": "مهمة", "budget_steps": 10})
        blocked_ok = (blocked["status"] == "blocked"
                      and blocked["error_kind"] == "cost_budget_exceeded"
                      and calls["n"] == 0)
        delegate.LIVE_MODEL = saved[3]
        config.SESSION_COST_CAP_USD = saved[4]
        done = delegate.run_real(ctx("proof-cost"), "task-free",
                                 {"task": "مهمة", "budget_steps": 10})
        free_ok = (done["status"] == "done" and calls["n"] == 1
                   and cost_budget.spend_today_usd("proof-cost") == 0.0)
    finally:
        (delegate._run_attempt, delegate._load_dotenv,
         quota_client.QuotaClient, delegate.LIVE_MODEL,
         config.SESSION_COST_CAP_USD) = saved

    ok = loop_ok and tick_delivered and quiet_stays_pending and blocked_ok and free_ok
    EVIDENCE["integration"] = {
        "verdict": "PASS" if ok else "FAIL",
        "main_loop": {"create": t1["reply"], "progress": t2["reply"],
                      "query": t3["reply"], "conflict_reply": t4["reply"]},
        "scheduler_tick": {"fired": fired, "delivered": tick_delivered,
                           "quiet_fired": fired_quiet,
                           "quiet_stays_pending": quiet_stays_pending},
        "delegate_cost_gate": {"blocked": {k: blocked.get(k) for k in
                                           ("status", "error_kind", "note")},
                               "attempts_before_block": 0,
                               "free_run_status": done["status"],
                               "free_spend_today_usd":
                                   cost_budget.spend_today_usd("proof-cost")}}
    print(f"[{'PASS' if ok else 'FAIL'}] integration: main_loop={loop_ok} "
          f"tick={tick_delivered} quiet={quiet_stays_pending} "
          f"cost_block={blocked_ok} free_run={free_ok}")
    if not ok:
        FAILURES.append("integration")


def main() -> int:
    proof_a()
    proof_b()
    proof_c()
    proof_d()
    proof_f()
    proof_integration()
    out = ROOT / "proofs" / "evidence-next-section-d.json"
    out.write_text(json.dumps(EVIDENCE, ensure_ascii=False, indent=2),
                   encoding="utf-8")
    print(f"evidence: {out}")
    if FAILURES:
        print(f"SECTION D: FAIL ({', '.join(FAILURES)})")
        return 1
    print("SECTION D: PASS (a, b, c, d, f + integration)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

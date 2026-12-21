"""Ideas / proactivity engine — §D-b (build-new).

Deterministic, no model call: ideas are derived from state the system
already holds, scored, deduped per day, and delivered proactively
through the outbox (the AI messages him first — owner rule).

Sources (highest score first):
1. Pending memory conflicts (§D-a) — «حل تعارض في ذاكرتك» (score 90).
2. Active goals with low progress — suggest the next milestone step
   (score 80 − pct/2); near-finished goals get a finish-line nudge (65).
3. Study-related memory facts — suggest a quiz/review (score 70).
4. The next pending scheduler job — a heads-up (score 50).

``run_ideas`` is the delivery entry point: the scheduler tick calls it
for kind="ideas" jobs (08:00, the feed-batch pattern) and it re-checks
quiet hours itself — inside 23:00–07:00 it suppresses and enqueues
NOTHING. Generated ideas persist in ``data/ideas.db`` with dedupe by
(user, title, day), so the same suggestion never repeats within a day.
"""
from __future__ import annotations

import datetime as _dt
import sqlite3
import time
from pathlib import Path

from . import config, goals, isolation, memory, memory_conflicts, outbox, scheduler
from .isolation import SessionContext

_STUDY_KEYWORDS = ("محاضرة", "محاضرات", "امتحان", "مذاكرة", "كويز",
                   "quiz", "lecture", "exam", "مراجعة", "إنزيم", "انزيم")


def _db_path() -> Path:
    config.DATA_DIR.mkdir(parents=True, exist_ok=True)
    return config.DATA_DIR / "ideas.db"


def _conn() -> sqlite3.Connection:
    c = sqlite3.connect(str(_db_path()))
    c.execute("""CREATE TABLE IF NOT EXISTS ideas(
        id INTEGER PRIMARY KEY, user_id TEXT NOT NULL,
        title_ar TEXT NOT NULL, detail_ar TEXT, source TEXT,
        score INTEGER, day TEXT NOT NULL, created_at REAL,
        delivered INTEGER DEFAULT 0,
        UNIQUE(user_id, title_ar, day))""")
    return c


def _to_epoch(now) -> float:
    if now is None:
        return time.time()
    if isinstance(now, _dt.datetime):
        return now.timestamp()
    return float(now)


def _day_of(epoch: float) -> str:
    return _dt.datetime.fromtimestamp(epoch).strftime("%Y-%m-%d")


def _candidates(ctx: SessionContext, epoch: float) -> list[dict]:
    out: list[dict] = []

    for rec in memory_conflicts.list_pending_conflicts(ctx)[:2]:
        out.append({
            "title_ar": "حل تعارض في ذاكرتك",
            "detail_ar": (f"عندي معلومتين متعارضين: «{rec['old_value']}» "
                          f"و«{rec['new_value']}». قولّي أنهي الصح وأنا أظبطها."),
            "source": "memory_conflict", "score": 90})

    for g in goals.list_goals(ctx, status="active"):
        p = goals.progress(ctx, g["id"])
        pct = p["overall_pct"]
        undone = next((m["title"] for m in g["milestones"] if not m["done"]), None)
        if pct < 50:
            detail = (f"لسه عندك خطوة: «{undone}». تقدمك الحالي {pct}%."
                      if undone else
                      f"تقدمك الحالي {pct}% — سجل تقدمك أو ضيف خطوة جديدة نبدأ بيها.")
            out.append({"title_ar": f"خطوة جاية في هدف «{g['title']}»",
                        "detail_ar": detail, "source": "goal",
                        "score": 80 - pct // 2})
        elif pct >= 80:
            out.append({"title_ar": f"قربت تخلص هدف «{g['title']}»",
                        "detail_ar": f"تقدمك {pct}% — خطوة أخيرة وتخلصه خالص.",
                        "source": "goal", "score": 65})
        else:
            out.append({"title_ar": f"كمل في هدف «{g['title']}»",
                        "detail_ar": (f"تقدمك {pct}%"
                                      + (f" والخطوة الجاية: «{undone}»." if undone else ".")),
                        "source": "goal", "score": 55})

    for f in memory.recall(ctx, "", limit=20):
        text = f["key"] + " " + f["value"]
        if f["key"].startswith("study:") or any(k in text for k in _STUDY_KEYWORDS):
            snippet = f["value"][:80]
            out.append({
                "title_ar": "مراجعة سريعة من مذاكرتك",
                "detail_ar": (f"عندي من مذاكرتك: «{snippet}» — تحب أعملك "
                              "كويز سؤال سؤال نثبت بيه المعلومة؟"),
                "source": "study", "score": 70})
            break  # one study idea is enough

    upcoming = [j for j in scheduler.list_jobs(ctx, status="pending")
                if j["kind"] != "ideas"]
    if upcoming:
        j = min(upcoming, key=lambda x: x["run_at"])
        when = _dt.datetime.fromtimestamp(j["run_at"]).strftime("%H:%M")
        out.append({"title_ar": "عندك حاجة جاية",
                    "detail_ar": f"«{j['text']}» — الساعة {when}.",
                    "source": "scheduler", "score": 50})

    out.sort(key=lambda i: i["score"], reverse=True)
    return out


def generate_ideas(ctx: SessionContext, now=None, limit: int = 3) -> list[dict]:
    """Generate (and persist, deduped by user+title+day) today's ideas."""
    isolation.check(ctx, ctx.user_id)
    epoch = _to_epoch(now)
    day = _day_of(epoch)
    picked: list[dict] = []
    seen: set[str] = set()
    for cand in _candidates(ctx, epoch):
        if cand["title_ar"] in seen:
            continue
        seen.add(cand["title_ar"])
        picked.append(cand)
        if len(picked) >= max(1, int(limit)):
            break
    c = _conn()
    try:
        for cand in picked:
            c.execute("INSERT OR IGNORE INTO ideas(user_id,title_ar,detail_ar,"
                      "source,score,day,created_at) VALUES(?,?,?,?,?,?,?)",
                      (ctx.user_id, cand["title_ar"], cand["detail_ar"],
                       cand["source"], cand["score"], day, epoch))
        c.commit()
        result = []
        for cand in picked:
            row = c.execute("SELECT id FROM ideas WHERE user_id=? AND title_ar=?"
                            " AND day=?", (ctx.user_id, cand["title_ar"], day)).fetchone()
            result.append({"id": row[0] if row else None,
                           "title_ar": cand["title_ar"],
                           "detail_ar": cand["detail_ar"],
                           "source": cand["source"], "score": cand["score"]})
    finally:
        c.close()
    return result


def recent_ideas(ctx: SessionContext, limit: int = 10) -> list[dict]:
    """Most recently generated ideas for the user (dashboard surface)."""
    isolation.check(ctx, ctx.user_id)
    c = _conn()
    try:
        rows = c.execute("SELECT id,title_ar,detail_ar,source,score,day,delivered"
                         " FROM ideas WHERE user_id=? ORDER BY created_at DESC, id DESC"
                         " LIMIT ?", (ctx.user_id, int(limit))).fetchall()
    finally:
        c.close()
    return [{"id": r[0], "title_ar": r[1], "detail_ar": r[2], "source": r[3],
             "score": r[4], "day": r[5], "delivered": bool(r[6])} for r in rows]


def schedule_ideas(ctx: SessionContext) -> dict:
    """One pending kind="ideas" job at the next 08:00 (feed-batch pattern).

    Idempotent: an existing pending ideas job is returned as-is instead
    of stacking duplicates.
    """
    isolation.check(ctx, ctx.user_id)
    for j in scheduler.list_jobs(ctx, status="pending"):
        if j["kind"] == "ideas":
            return j
    now = time.time()
    base = _dt.datetime.fromtimestamp(now)
    run_at = base.replace(hour=config.FEED_BATCH_HOUR, minute=0,
                          second=0, microsecond=0)
    if run_at.timestamp() <= now:
        run_at = run_at + _dt.timedelta(days=1)
    return scheduler.schedule(ctx, "ideas", "أفكار الصبح — اقتراحات اليوم",
                              run_at.timestamp())


def run_ideas(ctx: SessionContext, now=None) -> dict:
    """Generate + deliver the ideas digest (quiet hours suppress all)."""
    isolation.check(ctx, ctx.user_id)
    epoch = _to_epoch(now)
    if scheduler._in_quiet_hours(epoch):
        return {"status": "suppressed_quiet_hours", "delivered": 0,
                "ideas": [], "delivery_id": None}
    ideas = generate_ideas(ctx, now=epoch)
    if not ideas:
        return {"status": "ok", "ideas": [], "delivery_id": None, "delivered": 0}
    lines = ["💡 أفكار النهارده ليك:"]
    for i, idea in enumerate(ideas, 1):
        lines.append(f"{i}. {idea['title_ar']} — {idea['detail_ar']}")
    lines.append("قولّي لو عايز نشتغل على أي واحدة فيهم.")
    delivery_id = outbox.enqueue(ctx.user_id, "\n".join(lines))
    c = _conn()
    try:
        for idea in ideas:
            if idea["id"] is not None:
                c.execute("UPDATE ideas SET delivered=1 WHERE id=?", (idea["id"],))
        c.commit()
    finally:
        c.close()
    return {"status": "ok", "ideas": ideas, "delivery_id": delivery_id,
            "delivered": 1}

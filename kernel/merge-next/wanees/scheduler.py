"""Scheduler — reminders / alarms / daily checks that actually fire.

SQLite-backed jobs, one row per job, scoped by user_id. tick() moves due
jobs into the outbox (proactive delivery) and marks them fired. No cron
daemon in the thin slice: tick() is called by the loop, the CLI, and the
dashboard health pass. A job is never claimed as set before it is stored.
"""
from __future__ import annotations

import sqlite3
import time
from pathlib import Path

from . import config, isolation
from .isolation import SessionContext
from .outbox import enqueue

# --- time parsing: the user's clock is Africa/Cairo ---------------------------
# Owner bug 1 Dec 2026: «فكرني كمان 5 دقايق» was parsed as 05:00 tomorrow
# (first number taken as an hour, process TZ=UTC). parse_when understands
# relative delays («كمان 5 دقايق», «بعد نص ساعة») and clock times on the
# Cairo clock, and refuses to guess when nothing parseable is present.
import re as _re
from datetime import datetime as _datetime, timedelta as _timedelta
from zoneinfo import ZoneInfo as _ZoneInfo

CAIRO = _ZoneInfo("Africa/Cairo")

_AR_DIGITS = str.maketrans("٠١٢٣٤٥٦٧٨٩", "0123456789")
_NUM_WORDS = {
    "تلاتة": 3, "تلات": 3, "ثلاثة": 3, "ثلاث": 3,
    "أربعة": 4, "اربعة": 4, "أربع": 4, "اربع": 4,
    "خمسة": 5, "خمس": 5, "ستة": 6, "ست": 6, "سبعة": 7, "سبع": 7,
    "تمانية": 8, "ثمانية": 8, "تمن": 8, "تسعة": 9, "تسع": 9,
    "عشرة": 10, "عشر": 10, "حداشر": 11, "اتناشر": 12, "خمستاشر": 15,
    "عشرين": 20, "تلاتين": 30, "ثلاثين": 30, "أربعين": 40, "اربعين": 40,
    "خمسين": 50, "ستين": 60,
}
_REL_RE = _re.compile(
    r"(كمان|بعد|خلال)\s*(?:(\d+)|(\S+))?\s*"
    r"(دقيقتين|دقيقة|دقيقه|دقايق|دقائق|ساعتين|ساعة|ساعات|يومين|يوم|أيام|ايام|أسبوع|اسبوع)")
_PM_MARKERS = ("مساء", "بالليل", "العصر", "المغرب", "ظهرا", "الضهر", "م")
_AM_MARKERS = ("صباحا", "صباحاً", "ص")


def _norm(text: str) -> str:
    return text.translate(_AR_DIGITS)


def parse_when(text: str, now_epoch: float | None = None) -> tuple[float, str] | None:
    """Parse a reminder time from Arabic text. Returns (run_at_epoch,
    human_description) or None when no time is parseable — never guesses."""
    now_epoch = now_epoch or time.time()
    t = _norm(text)
    now = _datetime.fromtimestamp(now_epoch, CAIRO)

    m = _REL_RE.search(t)
    if m:
        amount_s, word, unit = m.group(2), m.group(3), m.group(4)
        if unit == "دقيقتين":
            delta, desc = _timedelta(minutes=2), "بعد دقيقتين"
        elif unit == "ساعتين":
            delta, desc = _timedelta(hours=2), "بعد ساعتين"
        elif unit == "يومين":
            delta, desc = _timedelta(days=2), "بعد يومين"
        elif unit in ("أسبوع", "اسبوع"):
            delta, desc = _timedelta(days=7), "بعد أسبوع"
        else:
            if amount_s:
                amount = float(amount_s)
            elif word in ("نص", "نصف"):
                amount = 0.5
            elif word == "ربع":
                amount = 0.25
            elif word in _NUM_WORDS:
                amount = float(_NUM_WORDS[word])
            elif word is None:
                amount = 1.0
            else:
                return None  # a word we cannot read as a number — ask, don't guess
            if unit in ("دقيقة", "دقيقه", "دقايق", "دقائق"):
                delta = _timedelta(minutes=amount)
                desc = f"بعد {int(amount)} دقايق" if amount != 1 else "بعد دقيقة"
            elif unit in ("ساعة", "ساعات"):
                delta = _timedelta(hours=amount)
                desc = ("بعد نص ساعة" if amount == 0.5 else
                        "بعد ربع ساعة" if amount == 0.25 else
                        "بعد ساعة" if amount == 1 else f"بعد {int(amount)} ساعات")
            else:  # يوم / أيام
                delta = _timedelta(days=amount)
                desc = "بعد يوم" if amount == 1 else f"بعد {int(amount)} أيام"
        return (now + delta).timestamp(), desc

    m = _re.search(
        r"(الساعة|الساعه)?\s*(\d{1,2})(?::(\d{2}))?\s*"
        r"(صباحا|صباحاً|مساء|مساءً|بالليل|العصر|المغرب|ظهرا|الضهر|ص|م)?", t)
    if m and (m.group(1) or m.group(3) or m.group(4)):
        hour = int(m.group(2)) % 24
        minute = int(m.group(3)) if m.group(3) else 0
        marker = m.group(4) or ""
        tomorrow = "بكرة" in t or "بكره" in t

        def at(h: int, add_days: int = 0) -> _datetime:
            base = now.replace(hour=h % 24, minute=minute, second=0,
                               microsecond=0) + _timedelta(days=add_days)
            return base

        if marker in _PM_MARKERS:
            cand = at(hour + 12 if hour < 12 else hour, 1 if tomorrow else 0)
            if not tomorrow and cand <= now:
                cand = at(hour + 12 if hour < 12 else hour, 1)
        elif marker in _AM_MARKERS:
            cand = at(0 if hour == 12 else hour, 1 if tomorrow else 0)
            if not tomorrow and cand <= now:
                cand = at(0 if hour == 12 else hour, 1)
        else:
            # No marker: «الساعة 5» at 13:40 means 17:00 today, not 05:00
            # tomorrow. AM today -> PM today -> AM tomorrow.
            cand = at(hour, 1 if tomorrow else 0)
            if not tomorrow and cand <= now:
                cand = at(hour + 12 if hour < 12 else hour)
            if not tomorrow and cand <= now:
                cand = at(hour, 1)
        return cand.timestamp(), f"الساعة {cand.strftime('%H:%M')}"

    if "بكرة" in t or "بكره" in t:
        cand = (now + _timedelta(days=1)).replace(hour=9, minute=0, second=0,
                                                  microsecond=0)
        return cand.timestamp(), "بكرة الساعة 09:00"
    return None


def is_time_correction(text: str) -> bool:
    """A follow-up that corrects a just-set reminder's time."""
    t = _norm(text)
    if "مش الساع" in t or "مش الساعة" in t:
        return True
    if _REL_RE.search(t) and not _re.search(r"فكرني|منبه|صحيني|نبهني", t):
        return True  # bare «كمان 5 دقايق» right after a reminder was set
    if _re.search(r"عدل|عدّل|غير|غيّر|بدل", t) and parse_when(t) is not None:
        return True
    return False


def reminder_body(text: str) -> str:
    """The reminder's own words, minus the scheduling phrase."""
    t = _norm(text)
    t = _REL_RE.sub(" ", t)
    t = _re.sub(r"(الساعة|الساعه)\s*\d{1,2}(?::\d{2})?\s*"
                r"(صباحا|صباحاً|مساء|مساءً|بالليل|العصر|المغرب|ص|م)?", " ", t)
    t = _re.sub(r"فكرني|فكرّني|منبه|صحيني|نبهني|نبّهني|alarm|remind|مش الساعة|مش الساعه",
                " ", t)
    t = _re.sub(r"^\s*(لا|لأ|مش|عدل|عدّل)\s+", " ", t)
    t = _re.sub(r"\s+(لا|مش)\s*$", " ", t)
    t = _re.sub(r"\s+", " ", t).strip(" .!؟،")
    return f"تذكير: {t}" if t else "التذكير اللي طلبته"


def _db_path() -> Path:
    config.DATA_DIR.mkdir(parents=True, exist_ok=True)
    return config.DATA_DIR / "scheduler.db"


def _conn() -> sqlite3.Connection:
    c = sqlite3.connect(str(_db_path()))
    c.execute("""CREATE TABLE IF NOT EXISTS jobs(
        id INTEGER PRIMARY KEY, user_id TEXT NOT NULL, kind TEXT,
        text TEXT, run_at REAL, status TEXT, created_at REAL)""")
    return c


def schedule(ctx: SessionContext, kind: str, text: str, run_at: float) -> dict:
    isolation.check(ctx, ctx.user_id)
    c = _conn()
    try:
        cur = c.execute("INSERT INTO jobs(user_id,kind,text,run_at,status,created_at)"
                        " VALUES(?,?,?,?,?,?)",
                        (ctx.user_id, kind, text, run_at, "pending", time.time()))
        c.commit()
        job_id = cur.lastrowid
    finally:
        c.close()
    return {"id": job_id, "kind": kind, "text": text, "run_at": run_at,
            "status": "pending"}


def list_jobs(ctx: SessionContext, status: str | None = None) -> list[dict]:
    isolation.check(ctx, ctx.user_id)
    c = _conn()
    try:
        if status:
            rows = c.execute("SELECT id,kind,text,run_at,status FROM jobs"
                             " WHERE user_id=? AND status=? ORDER BY run_at",
                             (ctx.user_id, status)).fetchall()
        else:
            rows = c.execute("SELECT id,kind,text,run_at,status FROM jobs"
                             " WHERE user_id=? ORDER BY run_at",
                             (ctx.user_id,)).fetchall()
    finally:
        c.close()
    return [{"id": r[0], "kind": r[1], "text": r[2], "run_at": r[3], "status": r[4]}
            for r in rows]


def tick(now: float | None = None) -> list[dict]:
    """Fire every due job: enqueue a proactive delivery, mark fired.

    Quiet hours (config.QUIET_START_HOUR–QUIET_END_HOUR, default
    23:00–07:00): non-urgent PROACTIVE jobs (feed_batch / routine / goal
    / checkin) are NOT fired — they stay pending until morning. An
    explicit user reminder ("reminder") and "urgent" jobs fire any time:
    an alarm the user set must ring even at night.
    """
    now = now or time.time()
    c = _conn()
    try:
        rows = c.execute("SELECT id,user_id,kind,text FROM jobs"
                         " WHERE status='pending' AND run_at<=?", (now,)).fetchall()
        fired = []
        for job_id, user_id, kind, text in rows:
            if kind in ("feed_batch", "routine", "goal", "checkin", "ideas") \
                    and _in_quiet_hours(now):
                continue  # stays pending until morning
            if kind == "ideas":
                # §D-b: the ideas engine generates + enqueues its own
                # digest (and re-checks quiet hours itself).
                try:
                    from . import ideas as ideas_mod
                    ictx = SessionContext(user_id=user_id,
                                          session_id=f"sched-{user_id}")
                    ideas_mod.run_ideas(ictx, now=now)
                except Exception:
                    enqueue(user_id, f"⏰ {text}")
                c.execute("UPDATE jobs SET status='fired' WHERE id=?", (job_id,))
                fired.append({"id": job_id, "user_id": user_id, "kind": kind, "text": text})
                continue
            enqueue(user_id, f"⏰ {text}")
            c.execute("UPDATE jobs SET status='fired' WHERE id=?", (job_id,))
            fired.append({"id": job_id, "user_id": user_id, "kind": kind, "text": text})
        c.commit()
    finally:
        c.close()
    # Initiation-first: held proactive bubbles release after quiet hours.
    try:
        from . import proactive
        proactive.release_held(now=now)
    except Exception:
        pass
    return fired


def cancel(ctx: SessionContext, job_id: int) -> bool:
    """Cancel one of the user's pending jobs (corrections replace, never stack)."""
    isolation.check(ctx, ctx.user_id)
    c = _conn()
    try:
        cur = c.execute("UPDATE jobs SET status='cancelled' WHERE id=?"
                        " AND user_id=? AND status='pending'",
                        (job_id, ctx.user_id))
        c.commit()
        return cur.rowcount > 0
    finally:
        c.close()


def latest_pending(ctx: SessionContext, kind: str = "reminder",
                   within_seconds: float = 1800) -> dict | None:
    """The user's most recent pending job of `kind` created within the window."""
    isolation.check(ctx, ctx.user_id)
    c = _conn()
    try:
        row = c.execute("SELECT id,kind,text,run_at,status,created_at FROM jobs"
                        " WHERE user_id=? AND kind=? AND status='pending'"
                        " AND created_at>=? ORDER BY id DESC LIMIT 1",
                        (ctx.user_id, kind, time.time() - within_seconds)).fetchone()
    finally:
        c.close()
    if not row:
        return None
    return {"id": row[0], "kind": row[1], "text": row[2], "run_at": row[3],
            "status": row[4], "created_at": row[5]}


def _in_quiet_hours(now: float) -> bool:
    """True when `now` (epoch) is inside quiet hours on the user's clock."""
    import datetime as _dt
    hour = _dt.datetime.fromtimestamp(now, CAIRO).hour
    start, end = config.QUIET_START_HOUR, config.QUIET_END_HOUR
    if start < end:
        return start <= hour < end
    return hour >= start or hour < end


def schedule_feed_batch(ctx: SessionContext, day_epoch: float | None = None) -> dict:
    """Slice 4 — feed batch at 08:00: one job that generates the morning
    feed batch into the outbox. The batch itself is generated by the
    main loop's feed routine (nanoMuse ``_run_feed_routine`` shape);
    here the job carries the batch request and tick() delivers it."""
    import datetime as _dt
    base = _dt.datetime.fromtimestamp(day_epoch or time.time())
    run_at = base.replace(hour=config.FEED_BATCH_HOUR, minute=0,
                          second=0, microsecond=0)
    if run_at.timestamp() <= (day_epoch or time.time()):
        run_at = run_at + _dt.timedelta(days=1)
    return schedule(ctx, "feed_batch",
                    "الخلاصة الصباحية (feed batch 08:00)",
                    run_at.timestamp())


def run_feed_routine(ctx: SessionContext) -> dict:
    """Generate the morning feed batch into the outbox (one delivery per
    feed item the loop produced). In staging the batch is the pending
    reminders + goal progress + memory highlights — the feed routine's
    real content comes from the main loop; this is the delivery half."""
    from . import goals as goals_mod
    from . import memory as memory_mod
    items = []
    for job in list_jobs(ctx, status="pending"):
        items.append(f"⏰ {job['text']}")
    for g in goals_mod.list_goals(ctx, status="active"):
        p = goals_mod.progress(ctx, g["id"])
        items.append(f"🎯 {g['title']}: {p['milestones_done']}/{p['milestones_total']} خطوات")
    facts = memory_mod.recall(ctx, "", limit=3)
    for f in facts:
        items.append(f"🧠 {f['value'][:120]}")
    text = "الخلاصة الصباحية:\n" + ("\n".join(items) if items else "مفيش جديد النهارده.")
    delivery_id = enqueue(ctx.user_id, text)
    return {"status": "ok", "delivery_id": delivery_id, "items": len(items)}

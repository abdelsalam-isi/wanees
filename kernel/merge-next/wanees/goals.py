"""Goals API — OpenFuse take (slice 6, MIT) + §D-d full progress model.

Source (verified on disk, read-only):
``~/workspace/openfuse-trial/apps/server/src/engine/routes.ts``
(``POST /goals``, ``POST /goals/:id``, ``POST
/goals/:id/milestones/:milestoneId``) +
``apps/server/src/engine/service.ts`` (``createGoal`` / ``updateGoal``,
milestones as ``{id, title, done}``). OpenFuse is the only live-proven
goals implementation in the sweep (H64 29/50, LIVE).

Form of the take (MIT, with attribution): the goals API shape —
create goal, list goals, patch status, toggle a milestone — rebuilt in
Python over a SQLite store (``data/goals.db``). Its hash-bound expiring
approval gate is NOT taken (§B N12 — Sentinel covers the gate).

§D-d (build-new on top of the take): the full goal-progress data model —
``unit`` on the goal, an append-only ``goal_events`` history (created /
progress / milestone_added / milestone_done / milestone_undone / status),
blended progress (value_pct from current/target when a target is set,
else milestone_pct; overall_pct picks accordingly), and a chat command
surface (``handle_goal_command`` — wired in ``main_loop._route``):
«اعمل هدف: X», «تقدم الهدف X: 40», «زود تقدم X بـ 10»,
«هدف X وصل لفين», «أهدافي». Reaching the numeric target through
``record_progress`` transitions the goal to done (logged as an event).
Per-user scoped; isolation enforced on every call.
"""
from __future__ import annotations

import json
import re
import sqlite3
import time
import uuid
from pathlib import Path

from . import config, isolation
from .isolation import SessionContext

STATUSES = ("active", "paused", "done", "dropped")
_STATUS_AR = {"active": "شغال", "paused": "موقوف", "done": "خلص",
              "dropped": "اتلغى"}


def _db_path() -> Path:
    config.DATA_DIR.mkdir(parents=True, exist_ok=True)
    return config.DATA_DIR / "goals.db"


def _conn() -> sqlite3.Connection:
    c = sqlite3.connect(str(_db_path()))
    c.execute("""CREATE TABLE IF NOT EXISTS goals(
        id TEXT PRIMARY KEY, user_id TEXT NOT NULL, title TEXT NOT NULL,
        status TEXT NOT NULL DEFAULT 'active',
        milestones TEXT NOT NULL DEFAULT '[]',
        target REAL, current REAL DEFAULT 0,
        created_at REAL, updated_at REAL)""")
    # §D-d migration (safe on existing DBs): unit column + events table.
    cols = {r[1] for r in c.execute("PRAGMA table_info(goals)").fetchall()}
    if "unit" not in cols:
        c.execute("ALTER TABLE goals ADD COLUMN unit TEXT")
    c.execute("""CREATE TABLE IF NOT EXISTS goal_events(
        id INTEGER PRIMARY KEY, goal_id TEXT NOT NULL,
        user_id TEXT NOT NULL, event TEXT NOT NULL,
        detail TEXT, at REAL)""")
    c.execute("CREATE INDEX IF NOT EXISTS idx_goal_events_goal"
              " ON goal_events(goal_id, at)")
    return c


def _log_event(c: sqlite3.Connection, goal_id: str, user_id: str,
               event: str, detail: dict | None = None) -> None:
    c.execute("INSERT INTO goal_events(goal_id,user_id,event,detail,at)"
              " VALUES(?,?,?,?,?)",
              (goal_id, user_id, event,
               json.dumps(detail or {}, ensure_ascii=False), time.time()))


def create_goal(ctx: SessionContext, title: str,
                milestones: list[str] | None = None,
                target: float | None = None,
                unit: str | None = None) -> dict:
    """POST /goals — a goal with milestones {id, title, done}."""
    isolation.check(ctx, ctx.user_id)
    goal_id = "goal-" + uuid.uuid4().hex[:12]
    ms = [{"id": "ms-" + uuid.uuid4().hex[:8], "title": t, "done": False}
          for t in (milestones or [])]
    now = time.time()
    c = _conn()
    try:
        c.execute(
            "INSERT INTO goals(id,user_id,title,status,milestones,target,current,"
            "created_at,updated_at,unit) VALUES(?,?,?,?,?,?,?,?,?,?)",
            (goal_id, ctx.user_id, title, "active", json.dumps(ms, ensure_ascii=False),
             target, 0, now, now, unit))
        _log_event(c, goal_id, ctx.user_id, "created",
                   {"title": title, "target": target, "unit": unit,
                    "milestones": [m["title"] for m in ms]})
        c.commit()
    finally:
        c.close()
    return get_goal(ctx, goal_id)


def get_goal(ctx: SessionContext, goal_id: str) -> dict | None:
    isolation.check(ctx, ctx.user_id)
    c = _conn()
    try:
        row = c.execute(
            "SELECT id,title,status,milestones,target,current,created_at,updated_at,unit"
            " FROM goals WHERE user_id=? AND id=?", (ctx.user_id, goal_id)).fetchone()
    finally:
        c.close()
    if not row:
        return None
    return {"id": row[0], "title": row[1], "status": row[2],
            "milestones": json.loads(row[3]), "target": row[4],
            "current": row[5], "created_at": row[6], "updated_at": row[7],
            "unit": row[8]}


def list_goals(ctx: SessionContext, status: str | None = None) -> list[dict]:
    isolation.check(ctx, ctx.user_id)
    c = _conn()
    try:
        if status:
            rows = c.execute(
                "SELECT id FROM goals WHERE user_id=? AND status=? ORDER BY created_at",
                (ctx.user_id, status)).fetchall()
        else:
            rows = c.execute(
                "SELECT id FROM goals WHERE user_id=? ORDER BY created_at",
                (ctx.user_id,)).fetchall()
    finally:
        c.close()
    return [g for g in (get_goal(ctx, r[0]) for r in rows) if g]


def update_goal(ctx: SessionContext, goal_id: str,
                status: str | None = None, current: float | None = None,
                target: float | None = None, unit: str | None = None) -> dict | None:
    """POST /goals/:id — status transition / progress update (logged)."""
    goal = get_goal(ctx, goal_id)
    if not goal:
        return None
    if status is not None and status not in STATUSES:
        raise ValueError(f"unknown goal status: {status!r}")
    c = _conn()
    try:
        c.execute(
            "UPDATE goals SET status=COALESCE(?,status), current=COALESCE(?,current),"
            " target=COALESCE(?,target), unit=COALESCE(?,unit), updated_at=?"
            " WHERE user_id=? AND id=?",
            (status, current, target, unit, time.time(), ctx.user_id, goal_id))
        if status is not None and status != goal["status"]:
            _log_event(c, goal_id, ctx.user_id, "status",
                       {"from": goal["status"], "to": status})
        if current is not None and current != goal["current"]:
            _log_event(c, goal_id, ctx.user_id, "progress",
                       {"from": goal["current"], "to": current, "via": "update_goal"})
        c.commit()
    finally:
        c.close()
    return get_goal(ctx, goal_id)


def toggle_milestone(ctx: SessionContext, goal_id: str, milestone_id: str,
                     done: bool | None = None) -> dict | None:
    """POST /goals/:id/milestones/:milestoneId — flip (or set) done."""
    goal = get_goal(ctx, goal_id)
    if not goal:
        return None
    changed = None
    for m in goal["milestones"]:
        if m["id"] == milestone_id:
            m["done"] = (not m["done"]) if done is None else bool(done)
            changed = m
    if not changed:
        return goal
    c = _conn()
    try:
        c.execute("UPDATE goals SET milestones=?, updated_at=? WHERE user_id=? AND id=?",
                  (json.dumps(goal["milestones"], ensure_ascii=False),
                   time.time(), ctx.user_id, goal_id))
        _log_event(c, goal_id, ctx.user_id,
                   "milestone_done" if changed["done"] else "milestone_undone",
                   {"milestone_id": changed["id"], "title": changed["title"]})
        c.commit()
    finally:
        c.close()
    return get_goal(ctx, goal_id)


def set_milestone_done(ctx: SessionContext, goal_id: str, milestone_id: str,
                       done: bool = True) -> dict | None:
    """§D-d name for the existing toggle with an explicit done value."""
    return toggle_milestone(ctx, goal_id, milestone_id, done=done)


def add_milestone(ctx: SessionContext, goal_id: str, title: str) -> dict | None:
    """Append a milestone to a goal (logged)."""
    goal = get_goal(ctx, goal_id)
    if not goal:
        return None
    ms = {"id": "ms-" + uuid.uuid4().hex[:8], "title": title, "done": False}
    goal["milestones"].append(ms)
    c = _conn()
    try:
        c.execute("UPDATE goals SET milestones=?, updated_at=? WHERE user_id=? AND id=?",
                  (json.dumps(goal["milestones"], ensure_ascii=False),
                   time.time(), ctx.user_id, goal_id))
        _log_event(c, goal_id, ctx.user_id, "milestone_added",
                   {"milestone_id": ms["id"], "title": title})
        c.commit()
    finally:
        c.close()
    return get_goal(ctx, goal_id)


def record_progress(ctx: SessionContext, goal_id: str,
                    current: float | None = None, delta: float | None = None,
                    note: str = "") -> dict | None:
    """Record progress: set ``current`` outright or add ``delta``.

    Logs a progress event and returns the extended progress dict.
    Reaching the numeric target transitions an active goal to done.
    """
    goal = get_goal(ctx, goal_id)
    if not goal:
        return None
    previous = float(goal["current"] or 0)
    if current is not None:
        new_current = float(current)
    elif delta is not None:
        new_current = previous + float(delta)
    else:
        new_current = previous
    new_current = max(0.0, new_current)
    reached = bool(goal["target"]) and new_current >= float(goal["target"])
    c = _conn()
    try:
        c.execute("UPDATE goals SET current=?, updated_at=? WHERE user_id=? AND id=?",
                  (new_current, time.time(), ctx.user_id, goal_id))
        _log_event(c, goal_id, ctx.user_id, "progress",
                   {"from": previous, "to": new_current,
                    "delta": round(new_current - previous, 6), "note": note})
        if reached and goal["status"] == "active":
            c.execute("UPDATE goals SET status='done' WHERE user_id=? AND id=?",
                      (ctx.user_id, goal_id))
            _log_event(c, goal_id, ctx.user_id, "status",
                       {"from": "active", "to": "done", "via": "target_reached"})
        c.commit()
    finally:
        c.close()
    p = progress(ctx, goal_id)
    p["previous_current"] = previous
    p["reached_target"] = reached
    return p


def goal_history(ctx: SessionContext, goal_id: str,
                 limit: int = 50) -> list[dict]:
    """Chronological event history for one of the user's goals ([] when
    the goal is not theirs — no information about other users' goals)."""
    if get_goal(ctx, goal_id) is None:
        return []
    c = _conn()
    try:
        rows = c.execute(
            "SELECT id,event,detail,at FROM goal_events"
            " WHERE user_id=? AND goal_id=? ORDER BY at, id LIMIT ?",
            (ctx.user_id, goal_id, int(limit))).fetchall()
    finally:
        c.close()
    out = []
    for r in rows:
        try:
            detail = json.loads(r[2]) if r[2] else {}
        except json.JSONDecodeError:
            detail = {}
        out.append({"id": r[0], "event": r[1], "detail": detail, "at": r[3]})
    return out


def progress(ctx: SessionContext, goal_id: str) -> dict | None:
    """Goal progress (§D-d): milestone_pct AND value_pct exposed, with
    overall_pct = value_pct when a target is set, else milestone_pct."""
    goal = get_goal(ctx, goal_id)
    if not goal:
        return None
    ms = goal["milestones"]
    done = sum(1 for m in ms if m["done"])
    milestone_pct = round(done / len(ms) * 100) if ms else None
    target, current = goal["target"], float(goal["current"] or 0)
    value_pct = None
    if target:
        value_pct = max(0, min(100, round(current / float(target) * 100)))
    if value_pct is not None:
        overall_pct = value_pct
    elif milestone_pct is not None:
        overall_pct = milestone_pct
    else:
        overall_pct = 0
    history = goal_history(ctx, goal_id, limit=1000)
    return {"id": goal_id, "title": goal["title"], "status": goal["status"],
            "milestones_done": done, "milestones_total": len(ms),
            "milestone_pct": milestone_pct, "value_pct": value_pct,
            "overall_pct": overall_pct, "progress_pct": overall_pct,
            "target": target, "current": current, "unit": goal.get("unit"),
            "events_count": len(history),
            "last_event": history[-1] if history else None}


# ---------------------------------------------------------------- chat surface
def _norm_digits(text: str) -> str:
    return (text or "").translate(str.maketrans("٠١٢٣٤٥٦٧٨٩", "0123456789"))


def _norm_title(text: str) -> str:
    t = _norm_digits(text).lower().strip()
    t = re.sub(r"[؟?!.,،؛:]+", "", t)
    return re.sub(r"\s+", " ", t)


def find_goal_by_title(ctx: SessionContext, query: str) -> dict | None:
    """Best title match for a chat reference: exact, then title-contains-
    query (shortest title wins), then query-contains-title."""
    q = _norm_title(query)
    if len(q) < 2:
        return None
    goals = list_goals(ctx)
    for g in goals:
        if _norm_title(g["title"]) == q:
            return g
    contains = [g for g in goals if q in _norm_title(g["title"])]
    if contains:
        return min(contains, key=lambda g: len(g["title"]))
    inside = [g for g in goals if _norm_title(g["title"]) in q]
    if inside:
        return max(inside, key=lambda g: len(g["title"]))
    return None


def _fmt_num(v) -> str:
    f = float(v or 0)
    return str(int(f)) if f == int(f) else str(round(f, 2))


def _progress_reply(p: dict, prefix: str = "") -> str:
    parts = [f"🎯 «{p['title']}»: تقدمك {p['overall_pct']}%"]
    if p["milestones_total"]:
        parts.append(f"الخطوات {p['milestones_done']}/{p['milestones_total']}")
    if p["target"]:
        unit = f" {p['unit']}" if p.get("unit") else ""
        parts.append(f"الحالي {_fmt_num(p['current'])} من {_fmt_num(p['target'])}{unit}")
    elif p["current"]:
        parts.append(f"الحالي {_fmt_num(p['current'])}")
    line = " — ".join(parts) + "."
    if p.get("reached_target"):
        line += " وصلت للهدف 🎉"
    return (prefix + line) if prefix else line


def _parse_create(rest: str) -> tuple[str, list[str], float | None, str | None]:
    """«اعمل هدف: X» payload -> (title, milestones, target, unit)."""
    target: float | None = None
    unit: str | None = None
    m = re.search(r"\s+(?:الهدف|لحد)\s+(\d+(?:\.\d+)?)(?:\s+(\S+))?\s*$", rest)
    if m:
        target = float(m.group(1))
        unit = m.group(2)
        rest = rest[:m.start()].strip()
    m = re.split(r"(?:خطواته|خطواتها|خطوات|مراحله|مراحلها)\s*[:：]", rest, maxsplit=1)
    if len(m) == 2:
        title = m[0].strip(" ،,")
        milestones = [s.strip() for s in
                      re.split(r"[،,؛;]|\s+و\s+", m[1]) if s.strip()]
        return title, milestones, target, unit
    segments = [s.strip() for s in re.split(r"[،,؛;]|\s+و\s+", rest) if s.strip()]
    if len(segments) >= 2:
        return segments[0], segments[1:], target, unit
    return rest.strip(), [], target, unit


_LIST_PHRASES = {"أهدافي", "اهدافي", "أهدافى", "اهدافى", "إيه أهدافي",
                 "ايه اهدافي", "أهدافي إيه", "اهدافي ايه", "اعرض أهدافي",
                 "عرض الأهداف", "أهدافي ايه"}


def handle_goal_command(ctx: SessionContext, text: str) -> str | None:
    """Chat goal commands (wired in main_loop._route before recall).

    Returns an Arabic reply for goal commands, None for anything else so
    normal chat routing continues untouched.
    """
    t = _norm_digits((text or "").strip())
    if not t:
        return None
    bare = re.sub(r"[؟?!.,،؛:]+", "", t).strip()

    # -- list -------------------------------------------------------------
    if bare in _LIST_PHRASES or bare.startswith(("أهدافي", "اهدافي")):
        goals = list_goals(ctx)
        if not goals:
            return ("مفيش أهداف لسه — قولّي «اعمل هدف: ...» وأنا أعملهولك.")
        lines = [f"🎯 أهدافك ({len(goals)}):"]
        for g in goals:
            p = progress(ctx, g["id"])
            lines.append(f"• {g['title']} — {p['overall_pct']}%"
                         f" ({_STATUS_AR.get(g['status'], g['status'])})")
        return "\n".join(lines)

    # -- create -------------------------------------------------------------
    m = re.match(r"^(?:اعمل|اعملي|اعملّي|أنشئ|انشئ|ضيف|ضيفي|سجل|سجلي|حط|حطي)"
                 r"\s+هدف\s*[:：]?\s*(.+)$", t) or \
        re.match(r"^هدف جديد\s*[:：]\s*(.+)$", t)
    if m:
        title, milestones, target, unit = _parse_create(m.group(1).strip())
        if not title:
            return "قولّي اسم الهدف بعد «اعمل هدف:» وأنا أعمله."
        g = create_goal(ctx, title, milestones=milestones,
                        target=target, unit=unit)
        reply = f"تمام، عملت هدف «{g['title']}» 🎯"
        if milestones:
            reply += "\nخطواته:\n" + "\n".join(
                f"{i + 1}. {ms}" for i, ms in enumerate(milestones))
        if target:
            reply += f"\nالهدف الرقمي: {_fmt_num(target)}" + (f" {unit}" if unit else "")
        reply += "\nتقدمك دلوقتي 0%."
        return reply

    # -- set progress ---------------------------------------------------------
    m = re.match(r"^(?:تقدم الهدف|تقدم هدف|سجل تقدم|خلي تقدم|تقدم)\s+(.+?)"
                 r"\s*[:：]\s*(\d+(?:\.\d+)?)\s*%?\s*$", t) or \
        re.match(r"^تقدم الهدف\s+(.+?)\s+(\d+(?:\.\d+)?)\s*%?\s*$", t)
    if m:
        g = find_goal_by_title(ctx, m.group(1))
        if not g:
            return f"مش لاقي هدف اسمه «{m.group(1).strip()}» — قولّي «أهدافي» أشوفهم."
        p = record_progress(ctx, g["id"], current=float(m.group(2)))
        return _progress_reply(p, prefix="سجلت تقدمك ✔ ")

    # -- add progress ---------------------------------------------------------
    m = re.match(r"^(?:زود|زودي|ضيف|ضيفي)\s+(?:تقدم\s+)?(?:الهدف\s+|هدف\s+)?"
                 r"(.+?)\s+بـ?\s*(\d+(?:\.\d+)?)\s*%?\s*$", t)
    if m:
        g = find_goal_by_title(ctx, m.group(1))
        if not g:
            return f"مش لاقي هدف اسمه «{m.group(1).strip()}» — قولّي «أهدافي» أشوفهم."
        p = record_progress(ctx, g["id"], delta=float(m.group(2)))
        return _progress_reply(p, prefix="زودت تقدمك ✔ ")

    # -- mark done -------------------------------------------------------------
    m = re.match(r"^(?:خلصت|أنجزت|انجزت|كملت)\s+(?:الهدف\s+|هدف\s+)?(.+)$", t)
    if m:
        g = find_goal_by_title(ctx, m.group(1))
        if g:
            update_goal(ctx, g["id"], status="done")
            return f"برافو 🎉 خلصت هدف «{g['title']}» وعلمته منتهي."
        return None  # «خلصت المذاكرة» without a matching goal is normal chat

    # -- query -------------------------------------------------------------------
    m = re.match(r"^(?:هدف|الهدف)\s+(.+?)\s+(?:وصل لفين|وصلت لفين|عامل إيه|"
                 r"عامل ايه|أخباره إيه|اخباره ايه|تقدمه إيه|تقدمه ايه)\s*[؟?]?\s*$", t)
    if m:
        g = find_goal_by_title(ctx, m.group(1))
        if not g:
            return f"مش لاقي هدف اسمه «{m.group(1).strip()}» — قولّي «أهدافي» أشوفهم."
        return _progress_reply(progress(ctx, g["id"]))
    m = re.match(r"^(.+?)\s+وصل لفين\s*[؟?]?\s*$", t)
    if m:
        g = find_goal_by_title(ctx, m.group(1))
        if g:
            return _progress_reply(progress(ctx, g["id"]))
        return None
    return None

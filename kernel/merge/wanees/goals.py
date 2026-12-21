"""Goals API — OpenFuse take (slice 6, MIT).

Source (verified on disk, read-only):
``~/workspace/openfuse-trial/apps/server/src/engine/routes.ts``
(``POST /goals``, ``POST /goals/:id``, ``POST
/goals/:id/milestones/:milestoneId``) +
``apps/server/src/engine/service.ts`` (``createGoal`` / ``updateGoal``,
milestones as ``{id, title, done}``). OpenFuse is the only live-proven
goals implementation in the sweep (H64 29/50, LIVE).

Form of the take (MIT, with attribution): the goals API shape —
create goal, list goals, patch status, toggle a milestone — rebuilt in
Python over a SQLite store (``data/goals.db``; the real goal-progress
data model — target + current + history + status transitions — is the
§D build-new item on top of this API, not part of the take). Per-user
scoped; isolation enforced on every call. Its hash-bound expiring
approval gate is NOT taken (§B N12 — Sentinel covers the gate).
"""
from __future__ import annotations

import json
import sqlite3
import time
import uuid
from pathlib import Path

from . import config, isolation
from .isolation import SessionContext

STATUSES = ("active", "paused", "done", "dropped")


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
    return c


def create_goal(ctx: SessionContext, title: str,
                milestones: list[str] | None = None,
                target: float | None = None) -> dict:
    """POST /goals — a goal with milestones {id, title, done}."""
    isolation.check(ctx, ctx.user_id)
    goal_id = "goal-" + uuid.uuid4().hex[:12]
    ms = [{"id": "ms-" + uuid.uuid4().hex[:8], "title": t, "done": False}
          for t in (milestones or [])]
    now = time.time()
    c = _conn()
    try:
        c.execute(
            "INSERT INTO goals(id,user_id,title,status,milestones,target,current,created_at,updated_at)"
            " VALUES(?,?,?,?,?,?,?,?,?)",
            (goal_id, ctx.user_id, title, "active", json.dumps(ms, ensure_ascii=False),
             target, 0, now, now))
        c.commit()
    finally:
        c.close()
    return get_goal(ctx, goal_id)


def get_goal(ctx: SessionContext, goal_id: str) -> dict | None:
    isolation.check(ctx, ctx.user_id)
    c = _conn()
    try:
        row = c.execute(
            "SELECT id,title,status,milestones,target,current,created_at,updated_at"
            " FROM goals WHERE user_id=? AND id=?", (ctx.user_id, goal_id)).fetchone()
    finally:
        c.close()
    if not row:
        return None
    return {"id": row[0], "title": row[1], "status": row[2],
            "milestones": json.loads(row[3]), "target": row[4],
            "current": row[5], "created_at": row[6], "updated_at": row[7]}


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
                status: str | None = None, current: float | None = None) -> dict | None:
    """POST /goals/:id — status transition / progress update."""
    goal = get_goal(ctx, goal_id)
    if not goal:
        return None
    if status is not None and status not in STATUSES:
        raise ValueError(f"unknown goal status: {status!r}")
    c = _conn()
    try:
        c.execute(
            "UPDATE goals SET status=COALESCE(?,status), current=COALESCE(?,current),"
            " updated_at=? WHERE user_id=? AND id=?",
            (status, current, time.time(), ctx.user_id, goal_id))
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
    changed = False
    for m in goal["milestones"]:
        if m["id"] == milestone_id:
            m["done"] = (not m["done"]) if done is None else bool(done)
            changed = True
    if not changed:
        return goal
    c = _conn()
    try:
        c.execute("UPDATE goals SET milestones=?, updated_at=? WHERE user_id=? AND id=?",
                  (json.dumps(goal["milestones"], ensure_ascii=False),
                   time.time(), ctx.user_id, goal_id))
        c.commit()
    finally:
        c.close()
    return get_goal(ctx, goal_id)


def progress(ctx: SessionContext, goal_id: str) -> dict | None:
    """Goal progress: milestones done/total + target/current (the §D
    data-model seed — target + current + history live here)."""
    goal = get_goal(ctx, goal_id)
    if not goal:
        return None
    ms = goal["milestones"]
    done = sum(1 for m in ms if m["done"])
    return {"id": goal_id, "title": goal["title"], "status": goal["status"],
            "milestones_done": done, "milestones_total": len(ms),
            "milestone_pct": round(done / len(ms) * 100) if ms else None,
            "target": goal["target"], "current": goal["current"]}

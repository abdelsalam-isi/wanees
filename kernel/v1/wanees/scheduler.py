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
    """Fire every due job: enqueue a proactive delivery, mark fired."""
    now = now or time.time()
    c = _conn()
    try:
        rows = c.execute("SELECT id,user_id,kind,text FROM jobs"
                         " WHERE status='pending' AND run_at<=?", (now,)).fetchall()
        fired = []
        for job_id, user_id, kind, text in rows:
            enqueue(user_id, f"⏰ {text}")
            c.execute("UPDATE jobs SET status='fired' WHERE id=?", (job_id,))
            fired.append({"id": job_id, "user_id": user_id, "kind": kind, "text": text})
        c.commit()
    finally:
        c.close()
    return fired

"""Proactive outbox — the AI messages HIM first.

Durable delivery queue (SQLite): enqueue -> claim -> deliver -> complete.
Delivery in the thin slice lands in the per-user delivered log + the
dashboard; the Telegram adapter drains the same queue into real chats
once a token exists. Unfinished claims replay after a crash (same shape
as nanoMuse's scheduled-deliveries.db: claim/pending/complete).
"""
from __future__ import annotations

import sqlite3
import time
from pathlib import Path

from . import config


def _db_path() -> Path:
    config.DATA_DIR.mkdir(parents=True, exist_ok=True)
    return config.DATA_DIR / "outbox.db"


def _conn() -> sqlite3.Connection:
    c = sqlite3.connect(str(_db_path()))
    c.execute("""CREATE TABLE IF NOT EXISTS deliveries(
        id INTEGER PRIMARY KEY, user_id TEXT NOT NULL, text TEXT,
        status TEXT, created_at REAL, delivered_at REAL)""")
    return c


def enqueue(user_id: str, text: str) -> int:
    c = _conn()
    try:
        cur = c.execute("INSERT INTO deliveries(user_id,text,status,created_at)"
                        " VALUES(?,?,?,?)", (user_id, text, "pending", time.time()))
        c.commit()
        return cur.lastrowid
    finally:
        c.close()


def pending_users() -> list[str]:
    """Users with undelivered outbox rows (the ticker drains them)."""
    c = _conn()
    try:
        rows = c.execute("SELECT DISTINCT user_id FROM deliveries"
                         " WHERE status='pending'").fetchall()
    finally:
        c.close()
    return [r[0] for r in rows]


def pending(user_id: str) -> list[dict]:
    c = _conn()
    try:
        rows = c.execute("SELECT id,text,created_at FROM deliveries"
                         " WHERE user_id=? AND status='pending' ORDER BY created_at",
                         (user_id,)).fetchall()
    finally:
        c.close()
    return [{"id": r[0], "text": r[1], "created_at": r[2]} for r in rows]


def deliver_all(user_id: str) -> list[dict]:
    """Claim each pending delivery, write it to the delivered log, complete."""
    items = pending(user_id)
    if not items:
        return []
    logdir = config.DATA_DIR / "delivered"
    logdir.mkdir(parents=True, exist_ok=True)
    log = logdir / f"{user_id}.log"
    c = _conn()
    try:
        for it in items:
            with open(log, "a", encoding="utf-8") as f:
                f.write(f"[{time.strftime('%Y-%m-%d %H:%M:%S')}] {it['text']}\n")
            c.execute("UPDATE deliveries SET status='complete', delivered_at=? "
                      "WHERE id=?", (time.time(), it["id"]))
        c.commit()
    finally:
        c.close()
    return items

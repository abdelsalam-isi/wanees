"""Conversation sync — slice 6 (nanoMuse ``sync/`` slot, route-through).

Sync is nanoMuse-native (``sync/`` conversation sync engine/client) —
this module is the staging sync store: conversations sync between the
user's devices through the kernel session store (the relay's sync
becomes kernel session storage, plan §7). One record per
(user, conversation): messages are appended in order, each with a
monotonic sequence number; a device resumes by asking for everything
after its last sequence. Conflict rule: last-writer-wins per message id
(messages are immutable once written — no merge of edited text).
"""
from __future__ import annotations

import json
import sqlite3
import time
from pathlib import Path

from . import config, isolation
from .isolation import SessionContext


def _db_path() -> Path:
    config.DATA_DIR.mkdir(parents=True, exist_ok=True)
    return config.DATA_DIR / "sync.db"


def _conn() -> sqlite3.Connection:
    c = sqlite3.connect(str(_db_path()))
    c.execute("""CREATE TABLE IF NOT EXISTS messages(
        id INTEGER PRIMARY KEY, user_id TEXT NOT NULL,
        conversation_id TEXT NOT NULL, seq INTEGER NOT NULL,
        role TEXT, text TEXT, at REAL,
        UNIQUE(user_id, conversation_id, seq))""")
    return c


def append(ctx: SessionContext, conversation_id: str, role: str, text: str) -> dict:
    isolation.check(ctx, ctx.user_id)
    c = _conn()
    try:
        row = c.execute(
            "SELECT COALESCE(MAX(seq),0) FROM messages WHERE user_id=? AND conversation_id=?",
            (ctx.user_id, conversation_id)).fetchone()
        seq = (row[0] or 0) + 1
        c.execute("INSERT INTO messages(user_id,conversation_id,seq,role,text,at)"
                  " VALUES(?,?,?,?,?,?)",
                  (ctx.user_id, conversation_id, seq, role, text, time.time()))
        c.commit()
    finally:
        c.close()
    return {"conversation_id": conversation_id, "seq": seq, "role": role, "text": text}


def fetch_since(ctx: SessionContext, conversation_id: str, after_seq: int = 0) -> list[dict]:
    """Everything after the device's last sequence (resume point)."""
    isolation.check(ctx, ctx.user_id)
    c = _conn()
    try:
        rows = c.execute(
            "SELECT seq,role,text,at FROM messages WHERE user_id=? AND conversation_id=?"
            " AND seq>? ORDER BY seq",
            (ctx.user_id, conversation_id, after_seq)).fetchall()
    finally:
        c.close()
    return [{"seq": r[0], "role": r[1], "text": r[2], "at": r[3]} for r in rows]


def conversations(ctx: SessionContext) -> list[str]:
    isolation.check(ctx, ctx.user_id)
    c = _conn()
    try:
        rows = c.execute(
            "SELECT DISTINCT conversation_id FROM messages WHERE user_id=?",
            (ctx.user_id,)).fetchall()
    finally:
        c.close()
    return [r[0] for r in rows]

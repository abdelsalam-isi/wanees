"""Per-user memory store (SQLite) — facts survive across sessions.

One table, always scoped by user_id. Every query filters on user_id, so a
recall for user B can never return user A's rows — the SQL itself enforces
it, and isolation.check() is applied on top. Recall is keyword overlap +
recency (the thin-slice version of nanoMuse's TF-IDF + recency recall).
Study rules (quiz one-at-a-time, facts-only-from-slides, Arabic-first) are
stored as facts for the owner, so the loop recalls them without re-telling.
"""
from __future__ import annotations

import re
import sqlite3
import time
from pathlib import Path

from . import config, isolation
from .isolation import SessionContext

_STOP = set("من في على إلى أن ما لا لم هل يا ده دي دا هو هي كان كانت".split())


def _db_path() -> Path:
    config.DATA_DIR.mkdir(parents=True, exist_ok=True)
    return config.DATA_DIR / "memory.db"


def _conn() -> sqlite3.Connection:
    c = sqlite3.connect(str(_db_path()))
    c.execute("""CREATE TABLE IF NOT EXISTS facts(
        id INTEGER PRIMARY KEY, user_id TEXT NOT NULL, key TEXT NOT NULL,
        value TEXT NOT NULL, source TEXT, created_at TEXT,
        UNIQUE(user_id, key))""")
    c.execute("""CREATE TABLE IF NOT EXISTS memory_log(
        id INTEGER PRIMARY KEY, user_id TEXT NOT NULL, action TEXT,
        key TEXT, at TEXT)""")
    return c


def _now() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())


def save_fact(ctx: SessionContext, key: str, value: str, source: str = "user") -> None:
    isolation.check(ctx, ctx.user_id)
    c = _conn()
    try:
        c.execute("INSERT OR REPLACE INTO facts(user_id,key,value,source,created_at)"
                  " VALUES(?,?,?,?,?)", (ctx.user_id, key, value, source, _now()))
        c.execute("INSERT INTO memory_log(user_id,action,key,at) VALUES(?,?,?,?)",
                  (ctx.user_id, "save", key, _now()))
        c.commit()
    finally:
        c.close()


def forget_fact(ctx: SessionContext, key: str) -> bool:
    isolation.check(ctx, ctx.user_id)
    c = _conn()
    try:
        cur = c.execute("DELETE FROM facts WHERE user_id=? AND key=?", (ctx.user_id, key))
        c.execute("INSERT INTO memory_log(user_id,action,key,at) VALUES(?,?,?,?)",
                  (ctx.user_id, "forget", key, _now()))
        c.commit()
        return cur.rowcount > 0
    finally:
        c.close()


def _tokens(text: str) -> set[str]:
    words = re.findall(r"[\w\u0600-\u06FF]+", text.lower())
    out = set()
    for w in words:
        if w in _STOP or len(w) <= 1:
            continue
        out.add(w)
        # Arabic definite article: "المحاضرة" must match a query for "محاضرة".
        if w.startswith("ال") and len(w) > 3:
            out.add(w[2:])
    return out


def get_fact(ctx: SessionContext, key: str) -> str | None:
    """Direct lookup by key — same-user only, isolation enforced."""
    isolation.check(ctx, ctx.user_id)
    c = _conn()
    try:
        row = c.execute("SELECT value FROM facts WHERE user_id=? AND key=?",
                        (ctx.user_id, key)).fetchone()
    finally:
        c.close()
    return row[0] if row else None


def recall(ctx: SessionContext, query: str, limit: int = 5) -> list[dict]:
    """Recall ONLY this user's facts. Another user's rows are unreachable."""
    isolation.check(ctx, ctx.user_id)
    c = _conn()
    try:
        rows = c.execute(
            "SELECT key,value,source,created_at FROM facts WHERE user_id=?",
            (ctx.user_id,)).fetchall()
    finally:
        c.close()
    qt = _tokens(query)
    scored = []
    for key, value, source, created_at in rows:
        ft = _tokens(key + " " + value)
        score = len(qt & ft)
        if score or not qt:
            scored.append((score, created_at, {"key": key, "value": value, "source": source}))
    scored.sort(key=lambda t: (t[0], t[1]), reverse=True)
    return [s[2] for s in scored[:limit]]


def count_facts(ctx: SessionContext) -> int:
    isolation.check(ctx, ctx.user_id)
    c = _conn()
    try:
        return c.execute("SELECT COUNT(*) FROM facts WHERE user_id=?",
                         (ctx.user_id,)).fetchone()[0]
    finally:
        c.close()

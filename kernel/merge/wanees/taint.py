"""Persistent taint — closes the plan §5 gap (slice 2) and answers the
expert's "taint persistence after restart" question.

nanoMuse taint is per-conversation and in-memory only: it does not
survive a restart and does not follow data across conversations through
memory or workspace files. The merged design persists a ``tainted``
flag per (user, session) record in SQLite (``data/taint.db``) and
re-applies it on resume. Rules (from plan §4d steps 5–6, §5 layer 4):

- Reading private data (recall, contacts, files outside the workspace,
  MCP servers marked reads_private_data, phone tools with private=True)
  marks the conversation tainted.
- A tainted conversation + egress to a host outside ``egress_allowlist``
  asks first, in EVERY mode including ``auto``. ``auto`` cannot wave
  this through.
- Warnings (rm -rf, sudo, curl|sh, env-reading/deleting code) escalate
  ALLOW to ASK; only an explicit ``allow`` rule overrides.
- Taint is per-conversation, never global; ``reset()`` untaints only its
  own conversation. Cross-conversation taint follows only through
  persisted memory facts flagged private (see ``mark_fact_tainted``) —
  a fact saved from a tainted conversation carries the flag, and
  recalling it re-taints the recalling conversation.

No provider-key value is ever stored here — only flags and reasons.
"""
from __future__ import annotations

import sqlite3
import time
from pathlib import Path

from . import config

EGRESS_ALLOWLIST = frozenset({
    "search", "wikipedia.org", "github.com", "pypi.org",
})

WARNING_PATTERNS = ("rm -rf", "sudo", "curl | sh", "curl|sh",
                    "os.environ", "environ", "rm -r /", "mkfs", "dd if=")


def _db_path() -> Path:
    config.DATA_DIR.mkdir(parents=True, exist_ok=True)
    return config.DATA_DIR / "taint.db"


def _conn() -> sqlite3.Connection:
    c = sqlite3.connect(str(_db_path()))
    c.execute("""CREATE TABLE IF NOT EXISTS taint(
        user_id TEXT NOT NULL, session_id TEXT NOT NULL,
        tainted INTEGER NOT NULL DEFAULT 0, reason TEXT,
        updated_at REAL, PRIMARY KEY(user_id, session_id))""")
    c.execute("""CREATE TABLE IF NOT EXISTS tainted_facts(
        user_id TEXT NOT NULL, fact_key TEXT NOT NULL,
        reason TEXT, updated_at REAL, PRIMARY KEY(user_id, fact_key))""")
    return c


def is_tainted(user_id: str, session_id: str) -> bool:
    c = _conn()
    try:
        row = c.execute(
            "SELECT tainted FROM taint WHERE user_id=? AND session_id=?",
            (user_id, session_id)).fetchone()
    finally:
        c.close()
    return bool(row and row[0])


def mark_tainted(user_id: str, session_id: str, reason: str) -> None:
    c = _conn()
    try:
        c.execute(
            "INSERT INTO taint(user_id,session_id,tainted,reason,updated_at)"
            " VALUES(?,?,1,?,?) ON CONFLICT(user_id,session_id) DO UPDATE"
            " SET tainted=1, reason=excluded.reason, updated_at=excluded.updated_at",
            (user_id, session_id, reason, time.time()))
        c.commit()
    finally:
        c.close()


def reset_taint(user_id: str, session_id: str) -> None:
    """Untaint ONE conversation only (never global, never another user)."""
    c = _conn()
    try:
        c.execute(
            "UPDATE taint SET tainted=0, reason=NULL, updated_at=?"
            " WHERE user_id=? AND session_id=?",
            (time.time(), user_id, session_id))
        c.commit()
    finally:
        c.close()


def mark_fact_tainted(user_id: str, fact_key: str, reason: str) -> None:
    """A fact saved from a tainted conversation carries the flag."""
    c = _conn()
    try:
        c.execute(
            "INSERT OR REPLACE INTO tainted_facts(user_id,fact_key,reason,updated_at)"
            " VALUES(?,?,?,?)", (user_id, fact_key, reason, time.time()))
        c.commit()
    finally:
        c.close()


def fact_is_tainted(user_id: str, fact_key: str) -> bool:
    c = _conn()
    try:
        row = c.execute(
            "SELECT 1 FROM tainted_facts WHERE user_id=? AND fact_key=?",
            (user_id, fact_key)).fetchone()
    finally:
        c.close()
    return row is not None


def recall_taints(user_id: str, session_id: str, fact_keys: list[str]) -> bool:
    """Recalling a tainted fact re-taints the recalling conversation."""
    hit = [k for k in fact_keys if fact_is_tainted(user_id, k)]
    if hit:
        mark_tainted(user_id, session_id,
                     f"recalled tainted fact(s): {', '.join(hit[:3])}")
        return True
    return False


def has_warning(text: str) -> str | None:
    """First warning pattern found in the text, else None (§4d step 6)."""
    low = (text or "").lower()
    for pat in WARNING_PATTERNS:
        if pat in low:
            return pat
    return None


def egress_needs_ask(user_id: str, session_id: str, host: str,
                     mode: str = "ask") -> bool:
    """Tainted conversation + egress outside the allowlist asks — in
    every mode, including auto. Untainted or allowlisted egress does not
    ask on taint grounds (other rules may still ask)."""
    if not host or host in EGRESS_ALLOWLIST:
        return False
    return is_tainted(user_id, session_id)

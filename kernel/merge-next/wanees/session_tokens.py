"""Total session token guard — closes the open work from slice 1.

The 30k web-read cap bounds ONE quantity (web-read output per delegated
task). It does NOT bound total session tokens: the cap proof totalled
109,197 tokens for one task (Nemotron reasoning + history re-sent per
call). This module bounds the TOTAL: every model-facing call in a
session (main-loop chat turns + delegated turns) is estimated before it
runs and booked after it returns. When the session budget is spent the
session stops spending — new model calls are refused with a clear note,
and the session must be compacted/reset before it can spend again.

Design (clean-room, no borrow):
- Estimate: ~4 UTF-8 bytes per token, CJK x1.5 (same estimator family
  as nanoMuse ``llm/budget.py`` — chars/4, CJK-aware). Estimates are
  advisory; BOOKED tokens are the delegate/driver's reported totals
  (``session_total_tokens``) wherever available, so the guard is exact
  on the delegate path and estimated only on paths with no usage report.
- Budget: default 150,000 tokens per session (env
  ``WANEES_SESSION_TOKEN_BUDGET``). Rationale: one heavy delegated task
  measured 109,197 tokens, so a session must hold at least one such task
  plus a normal chat turn (~15k); 150k is ~1.4x that worst measured task.
  The DAILY plan quota (FREE 300k, B2) still caps the day on top.
- State: SQLite ``data/session_tokens.db`` — per (user_id, session_id):
  budgeted, used, calls, last update. Survives restart (unlike taint
  before slice 2, this was built persistent from day one).
- Enforcement points: ``delegate.delegate_hermes`` (pre-check before
  ``run_real``, book after) and ``main_loop._chat`` (pre-check, book the
  delegate's reported tokens). A blocked call returns
  ``status="blocked"``, ``error_kind="session_token_budget"`` — never a
  silent partial run.
"""
from __future__ import annotations

import os
import re
import sqlite3
import time
from pathlib import Path

from . import config

DEFAULT_SESSION_TOKEN_BUDGET = int(
    os.environ.get("WANEES_SESSION_TOKEN_BUDGET", "150000"))

_CJK_RE = re.compile(r"[\u2e80-\u9fff\uac00-\ud7af\uf900-\ufaff]")


def estimate_tokens(text: str) -> int:
    """Rough token estimate: ~4 UTF-8 bytes per token, CJK x1.5."""
    if not text:
        return 0
    n_cjk = len(_CJK_RE.findall(text))
    n_bytes = len(text.encode("utf-8", errors="ignore"))
    # CJK chars cost ~1.5x in the nanoMuse estimator; approximate by
    # counting each CJK char as 2 bytes-equivalent extra half-token.
    return max(1, (n_bytes + n_cjk * 2) // 4)


def _db_path() -> Path:
    config.DATA_DIR.mkdir(parents=True, exist_ok=True)
    return config.DATA_DIR / "session_tokens.db"


def _conn() -> sqlite3.Connection:
    c = sqlite3.connect(str(_db_path()))
    c.execute("""CREATE TABLE IF NOT EXISTS sessions(
        user_id TEXT NOT NULL, session_id TEXT NOT NULL,
        budget INTEGER NOT NULL, used INTEGER NOT NULL DEFAULT 0,
        calls INTEGER NOT NULL DEFAULT 0, updated_at REAL,
        PRIMARY KEY(user_id, session_id))""")
    return c


class SessionTokenGuard:
    """Per-session total-token budget. One instance per session."""

    def __init__(self, user_id: str, session_id: str,
                 budget: int | None = None) -> None:
        self.user_id = user_id
        self.session_id = session_id
        self.budget = int(budget if budget is not None
                          else DEFAULT_SESSION_TOKEN_BUDGET)
        c = _conn()
        try:
            c.execute(
                "INSERT OR IGNORE INTO sessions(user_id,session_id,budget,used,calls,updated_at)"
                " VALUES(?,?,?,?,?,?)",
                (user_id, session_id, self.budget, 0, 0, time.time()))
            c.commit()
        finally:
            c.close()

    def status(self) -> dict:
        c = _conn()
        try:
            row = c.execute(
                "SELECT budget,used,calls FROM sessions WHERE user_id=? AND session_id=?",
                (self.user_id, self.session_id)).fetchone()
        finally:
            c.close()
        budget, used, calls = row or (self.budget, 0, 0)
        return {"user_id": self.user_id, "session_id": self.session_id,
                "budget": budget, "used": used, "calls": calls,
                "remaining": max(0, budget - used),
                "percent": round(used / budget * 100) if budget else 0,
                "exhausted": used >= budget}

    def check(self, estimated_tokens: int = 0) -> dict:
        """Whether a call estimated at ``estimated_tokens`` may run."""
        st = self.status()
        return {"allowed": st["used"] + max(0, int(estimated_tokens)) <= st["budget"],
                **st, "requested": int(estimated_tokens)}

    def record(self, tokens: int, calls: int = 1) -> dict:
        """Book real tokens spent (delegate-reported totals preferred)."""
        tokens = max(0, int(tokens))
        c = _conn()
        try:
            c.execute(
                "UPDATE sessions SET used=used+?, calls=calls+?, updated_at=?"
                " WHERE user_id=? AND session_id=?",
                (tokens, calls, time.time(), self.user_id, self.session_id))
            c.commit()
        finally:
            c.close()
        return self.status()

    def reset(self, budget: int | None = None) -> dict:
        """Start a fresh session budget (explicit user/session reset only).

        Resetting is a deliberate act: it is audit-logged by the caller.
        It does NOT touch the daily plan quota (B2) — the day still caps.
        """
        c = _conn()
        try:
            c.execute(
                "UPDATE sessions SET used=0, calls=0, updated_at=?, budget=?"
                " WHERE user_id=? AND session_id=?",
                (time.time(), int(budget if budget is not None else self.budget),
                 self.user_id, self.session_id))
            c.commit()
        finally:
            c.close()
        return self.status()


def guard_for(user_id: str, session_id: str,
              budget: int | None = None) -> SessionTokenGuard:
    return SessionTokenGuard(user_id, session_id, budget)

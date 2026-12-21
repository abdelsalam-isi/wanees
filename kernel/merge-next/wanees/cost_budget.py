"""Cost-USD budget enforcer — §D-f (build-new).

The token guards bound TOKENS (session_tokens: 150k/session; quota_client:
plan caps/day). This module bounds DOLLARS beside them, in the delegate
path (``delegate.run_real`` — wired by the coordinator):

- Price table: USD per 1M tokens, keyed by model-name substring.
  Free models price at exactly $0.00 — the live Nemotron path and
  OpenRouter ``:free`` variants — so they NEVER block and real spend on
  them stays $0. Unknown models fall back to a conservative paid default
  so the budget still protects spend on a model nobody priced yet.
- Caps: per-session USD (``WANEES_SESSION_COST_CAP_USD``, default $1.00)
  and per-day USD (``WANEES_DAILY_COST_CAP_USD``, default $5.00), read
  from ``config.SESSION_COST_CAP_USD`` / ``DAILY_COST_CAP_USD`` at
  construction time (dynamic — tests may inject caps or prices).
- Ledger: SQLite ``data/cost_budget.db`` — one append-only table;
  session and day totals are SUMs over it, so a fresh guard instance
  sees exactly what a previous one booked (persistence across restarts).
- ``check`` pre-flights an estimated call; ``record`` books the actual
  (driver-reported cost when > 0, else the price-table computation —
  the delegate passes ``usage.cost_usd or None``, so free models arrive
  as None and compute to $0.00).
"""
from __future__ import annotations

import os
import sqlite3
import time
from datetime import datetime, timezone
from pathlib import Path

from . import config

# USD per 1M tokens: (input_per_1m, output_per_1m), substring match on
# the lowercased model name, longest key wins.
DEFAULT_PRICES: dict[str, tuple[float, float]] = {
    # Free in this deployment (proven $0.00 live): NVIDIA Nemotron direct
    # and OpenRouter free variants.
    "nemotron": (0.0, 0.0),
    ":free": (0.0, 0.0),
    "openrouter/free": (0.0, 0.0),
    # Paid list prices (placeholders at published list rates — inject
    # real contracted prices via CostBudgetGuard(prices=...) when paid
    # providers go live).
    "gpt-4o-mini": (0.15, 0.60),
    "gpt-4o": (2.50, 10.00),
    "claude-haiku": (0.80, 4.00),
    "claude-sonnet": (3.00, 15.00),
    "claude-opus": (15.00, 75.00),
    "gemini-flash": (0.10, 0.40),
    "gemini-pro": (1.25, 5.00),
    "deepseek": (0.27, 1.10),
}
# Unknown model: assume a mid-priced paid model so caps still bind.
DEFAULT_UNKNOWN_PRICE: tuple[float, float] = (1.00, 3.00)


def price_for(model: str,
              prices: dict[str, tuple[float, float]] | None = None
              ) -> tuple[float, float]:
    # Injected prices merge OVER the defaults: free models stay $0.00
    # unless explicitly repriced, and test tables only add their rows.
    table = {**DEFAULT_PRICES, **(prices or {})}
    name = (model or "").lower()
    for key in sorted(table, key=len, reverse=True):
        if key.lower() in name:
            return table[key]
    return DEFAULT_UNKNOWN_PRICE


def estimate_cost_usd(model: str, input_tokens: int, output_tokens: int,
                      prices: dict[str, tuple[float, float]] | None = None
                      ) -> float:
    p_in, p_out = price_for(model, prices)
    cost = (max(0, int(input_tokens)) / 1_000_000) * p_in \
        + (max(0, int(output_tokens)) / 1_000_000) * p_out
    return round(cost, 6)


def _day_key(now: float | None = None) -> str:
    dt = datetime.fromtimestamp(now, tz=timezone.utc) if now is not None \
        else datetime.now(timezone.utc)
    return dt.strftime("%Y-%m-%d")


def _db_path() -> Path:
    config.DATA_DIR.mkdir(parents=True, exist_ok=True)
    return config.DATA_DIR / "cost_budget.db"


def _conn() -> sqlite3.Connection:
    c = sqlite3.connect(str(_db_path()))
    c.execute("""CREATE TABLE IF NOT EXISTS ledger(
        id INTEGER PRIMARY KEY, user_id TEXT NOT NULL,
        session_id TEXT NOT NULL, model TEXT,
        input_tokens INTEGER, output_tokens INTEGER,
        cost_usd REAL NOT NULL, day TEXT NOT NULL, at REAL)""")
    c.execute("CREATE INDEX IF NOT EXISTS idx_ledger_session"
              " ON ledger(user_id, session_id)")
    c.execute("CREATE INDEX IF NOT EXISTS idx_ledger_day"
              " ON ledger(user_id, day)")
    return c


def spend_today_usd(user_id: str | None = None) -> float:
    """Today's (UTC) booked spend — one user, or all users when None."""
    c = _conn()
    try:
        if user_id is None:
            row = c.execute("SELECT COALESCE(SUM(cost_usd),0) FROM ledger"
                            " WHERE day=?", (_day_key(),)).fetchone()
        else:
            row = c.execute("SELECT COALESCE(SUM(cost_usd),0) FROM ledger"
                            " WHERE user_id=? AND day=?",
                            (user_id, _day_key())).fetchone()
    finally:
        c.close()
    return round(float(row[0]), 6)


class CostBudgetGuard:
    """Per-session + per-day USD caps over the shared ledger."""

    def __init__(self, session_cap_usd: float | None = None,
                 day_cap_usd: float | None = None,
                 prices: dict[str, tuple[float, float]] | None = None) -> None:
        self.session_cap_usd = float(
            session_cap_usd if session_cap_usd is not None
            else getattr(config, "SESSION_COST_CAP_USD",
                         float(os.environ.get("WANEES_SESSION_COST_CAP_USD", "1.00"))))
        self.day_cap_usd = float(
            day_cap_usd if day_cap_usd is not None
            else getattr(config, "DAILY_COST_CAP_USD",
                         float(os.environ.get("WANEES_DAILY_COST_CAP_USD", "5.00"))))
        self.prices = prices

    # -- totals ---------------------------------------------------------
    def session_used_usd(self, user_id: str, session_id: str) -> float:
        c = _conn()
        try:
            row = c.execute("SELECT COALESCE(SUM(cost_usd),0) FROM ledger"
                            " WHERE user_id=? AND session_id=?",
                            (user_id, session_id)).fetchone()
        finally:
            c.close()
        return round(float(row[0]), 6)

    def day_used_usd(self, user_id: str) -> float:
        return spend_today_usd(user_id)

    def status(self, user_id: str, session_id: str) -> dict:
        s_used = self.session_used_usd(user_id, session_id)
        d_used = self.day_used_usd(user_id)
        return {"user_id": user_id, "session_id": session_id,
                "session_used_usd": s_used, "session_cap_usd": self.session_cap_usd,
                "day_used_usd": d_used, "day_cap_usd": self.day_cap_usd,
                "session_remaining_usd": round(max(0.0, self.session_cap_usd - s_used), 6),
                "day_remaining_usd": round(max(0.0, self.day_cap_usd - d_used), 6)}

    # -- enforcement ------------------------------------------------------
    def check(self, user_id: str, session_id: str, model: str,
              est_input_tokens: int, est_output_tokens: int) -> dict:
        """Whether a call estimated at these token counts may run."""
        est = estimate_cost_usd(model, est_input_tokens, est_output_tokens,
                                self.prices)
        s_used = self.session_used_usd(user_id, session_id)
        d_used = self.day_used_usd(user_id)
        if est <= 0:
            allowed, reason = True, "free_model_zero_cost"
        elif s_used + est > self.session_cap_usd:
            allowed, reason = False, "session_cap_exceeded"
        elif d_used + est > self.day_cap_usd:
            allowed, reason = False, "day_cap_exceeded"
        else:
            allowed, reason = True, "ok"
        return {"allowed": allowed, "reason": reason, "model": model,
                "est_cost_usd": est,
                "session_used": s_used, "session_used_usd": s_used,
                "session_cap": self.session_cap_usd,
                "session_cap_usd": self.session_cap_usd,
                "day_used": d_used, "day_used_usd": d_used,
                "day_cap": self.day_cap_usd, "day_cap_usd": self.day_cap_usd}

    def record(self, user_id: str, session_id: str, model: str,
               input_tokens: int = 0, output_tokens: int = 0,
               cost_usd: float | None = None) -> dict:
        """Book a finished call. Driver-reported cost wins when > 0;
        otherwise the price table computes it (free models book $0.00)."""
        if cost_usd is not None and float(cost_usd) > 0:
            booked = round(float(cost_usd), 6)
        else:
            booked = estimate_cost_usd(model, input_tokens, output_tokens,
                                       self.prices)
        c = _conn()
        try:
            c.execute("INSERT INTO ledger(user_id,session_id,model,input_tokens,"
                      "output_tokens,cost_usd,day,at) VALUES(?,?,?,?,?,?,?,?)",
                      (user_id, session_id, model, int(input_tokens),
                       int(output_tokens), booked, _day_key(), time.time()))
            c.commit()
        finally:
            c.close()
        st = self.status(user_id, session_id)
        return {"recorded_cost_usd": booked, **st}

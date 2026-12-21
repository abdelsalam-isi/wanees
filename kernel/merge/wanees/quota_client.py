"""quota_client — delegate-side client for the kernel quota module (B2).

Same ledger, same arithmetic as ``kernel/src/quota.ts``: an append-only
JSONL ledger, one file per month (``<data_dir>/quota/usage-<YYYY-MM>.jsonl``),
one JSON object per line::

    {"userId", "day": "YYYY-MM-DD", "input": n, "output": n,
     "cachedInput": n, "at": "ISO-8601", "model": "..."}

Counted tokens = max(0, input - min(cachedInput, input)) + output — the
same rule as OpenMausBot's ``capTokens`` (borrow B2, Apache-2.0; design
rebuilt, not copied). Plans: FREE 300K / PRO 3M / MAX 9M / ULTRA 27M per
UTC day. Warn band at 80%.

The kernel module is the enforcement point (``quota.check`` /
``quota.record`` over the bus + ``quota.*`` tools). This client exists so
the Python delegate path can check/record against the SAME ledger files
the kernel reads — the parent wires it in (see INTEGRATION POINT below).
No provider-key value is ever read, logged or stored here; only token
counts and the key-env NAMES the caller already knows.

Default data dir is the merge staging data dir (``merge/data``). The
kernel must run with ``WANEES_DATA_DIR`` pointing at the same dir for
the two sides to share one ledger.
"""
from __future__ import annotations

import json
import os
from datetime import datetime, timezone
from pathlib import Path

# ---------------------------------------------------------------------------
# INTEGRATION POINT — for the parent to wire after slice 1 lands.
# DO NOT edit delegate.py from this module; the hook below is the whole
# wiring. Exact call site: ``merge/wanees/delegate.py::run_real()``.
#
# 1. BEFORE the first live attempt (top of run_real, right after
#    ``sandbox.mkdir(parents=True, exist_ok=True)``), add:
#
#        from .quota_client import QuotaClient
#        _quota = QuotaClient()  # merge/data/quota — same ledger as kernel
#        _gate = _quota.check(ctx.user_id, plan="FREE",
#                             requested_tokens=estimate_tokens(task))
#        if not _gate["allowed"]:
#            return {"status": "blocked", "delegationId": task_id,
#                    "mode": "live-model", "provider": LIVE_PROVIDER,
#                    "model": LIVE_MODEL, "steps_used": 0,
#                    "budget_steps": envelope["budget_steps"],
#                    "resultText": "",
#                    "filesChanged": [],
#                    "usage": {"model_calls": 0, "cost_usd": 0.0,
#                              "tokens": 0, "web_read_tokens_est": 0,
#                              "web_read_capped": False},
#                    "web_read_capped": False,
#                    "web_read_token_budget": envelope.get(
#                        "web_read_token_budget", config.WEB_READ_TOKEN_BUDGET),
#                    "note": "blocked by daily quota",
#                    "error_kind": "quota_exceeded"}
#
#    ``plan`` comes from the main loop (it owns the user's plan; default
#    FREE until a plan store exists). ``estimate_tokens`` is the caller's
#    pre-flight estimate; the check is advisory until the real usage is
#    recorded — a wrong estimate can only over- or under-block by the
#    estimate's error, never silently pass a spent quota, because the
#    record step below books the real tokens.
#
# 2. AFTER run_real() returns its result dict (end of run_real, just
#    before the final ``return {...}``), add:
#
#        _quota.record_total(ctx.user_id,
#                            tokens=result["usage"].get("tokens", 0),
#                            model=result.get("model", ""))
#
#    ``record_total`` books the delegate's reported token total as output
#    tokens (the delegate reports one total, not an input/output split).
#
# Until this hook is wired, the delegate path records nothing and the
# kernel quota module enforces nothing on it — that is the known gap,
# not a silent pass.
# ---------------------------------------------------------------------------

PLAN_LIMITS = {"FREE": 300_000, "PRO": 3_000_000, "MAX": 9_000_000,
               "ULTRA": 27_000_000}
CAP_WARN_PERCENT = 80
_DAY_SECONDS = 24 * 60 * 60


def counted_tokens(input_tokens: int, output_tokens: int,
                   cached_input: int = 0) -> int:
    """Tokens a quota counts: fresh input + output, cached input deducted."""
    fresh = max(0, int(input_tokens) - min(max(0, int(cached_input)),
                                           max(0, int(input_tokens))))
    return fresh + max(0, int(output_tokens))


def day_key(now: datetime | None = None) -> str:
    return (now or datetime.now(timezone.utc)).strftime("%Y-%m-%d")


def month_key(now: datetime | None = None) -> str:
    return (now or datetime.now(timezone.utc)).strftime("%Y-%m")


def next_utc_midnight_ms(now: datetime | None = None) -> int:
    now = now or datetime.now(timezone.utc)
    midnight = datetime(now.year, now.month, now.day,
                        tzinfo=timezone.utc).timestamp() + _DAY_SECONDS
    return int(midnight * 1000)


class QuotaClient:
    """Check/record daily per-user plan quota in the shared JSONL ledger."""

    def __init__(self, data_dir: str | Path | None = None) -> None:
        if data_dir is None:
            # merge/wanees/quota_client.py -> merge/data
            data_dir = Path(__file__).resolve().parent.parent / "data"
        self.data_dir = Path(data_dir)
        self.dir = self.data_dir / "quota"

    def _ledger_file(self, month: str) -> Path:
        return self.dir / f"usage-{month}.jsonl"

    def used_today(self, user_id: str, now: datetime | None = None) -> int:
        now = now or datetime.now(timezone.utc)
        path = self._ledger_file(month_key(now))
        if not path.exists():
            return 0
        day = day_key(now)
        total = 0
        for line in path.read_text(encoding="utf-8").splitlines():
            if not line.strip():
                continue
            try:
                row = json.loads(line)
            except json.JSONDecodeError:
                continue
            if row.get("userId") == user_id and row.get("day") == day:
                total += counted_tokens(row.get("input", 0),
                                        row.get("output", 0),
                                        row.get("cachedInput", 0))
        return total

    def check(self, user_id: str, plan: str = "FREE",
              requested_tokens: int = 0,
              now: datetime | None = None) -> dict:
        """Whether the user may spend ``requested_tokens`` more today."""
        if plan not in PLAN_LIMITS:
            raise ValueError(f"quota.check: unknown plan {plan!r}")
        if requested_tokens < 0:
            raise ValueError("quota.check: tokens must be non-negative")
        now = now or datetime.now(timezone.utc)
        limit = PLAN_LIMITS[plan]
        used = self.used_today(user_id, now)
        percent = min(999, round(used / limit * 100))
        return {"allowed": used + requested_tokens <= limit, "plan": plan,
                "limit": limit, "used": used,
                "remaining": max(0, limit - used), "percent": percent,
                "warn": percent >= CAP_WARN_PERCENT,
                "reached": used >= limit, "periodKey": day_key(now),
                "resetsAt": next_utc_midnight_ms(now)}

    def usage(self, user_id: str, plan: str = "FREE",
              now: datetime | None = None) -> dict:
        """Usage/Billing surface data for a user today."""
        result = self.check(user_id, plan, 0, now)
        result.pop("allowed")
        return result

    def record(self, user_id: str, input_tokens: int = 0,
               output_tokens: int = 0, cached_input: int = 0,
               model: str | None = None,
               now: datetime | None = None) -> dict:
        """Append one model call's token use to the ledger."""
        if not user_id:
            raise ValueError("quota.record: userId must be a non-empty string")
        for name, value in (("input", input_tokens), ("output", output_tokens),
                            ("cachedInput", cached_input)):
            if value < 0:
                raise ValueError(f"quota.record: {name} must be non-negative")
        now = now or datetime.now(timezone.utc)
        row = {"userId": user_id, "day": day_key(now),
               "input": int(input_tokens), "output": int(output_tokens),
               "cachedInput": int(cached_input), "at": now.isoformat()}
        if model:
            row["model"] = model
        self.dir.mkdir(parents=True, exist_ok=True)
        with open(self._ledger_file(month_key(now)), "a",
                  encoding="utf-8") as fh:
            fh.write(json.dumps(row, ensure_ascii=False) + "\n")
        counted = counted_tokens(input_tokens, output_tokens, cached_input)
        result = self.usage(user_id, "FREE", now)
        result["counted"] = counted
        return result

    def record_total(self, user_id: str, tokens: int = 0,
                     model: str | None = None,
                     now: datetime | None = None) -> dict:
        """Book a delegate-reported token total (no input/output split).

        The delegate reports one total; it is booked as output tokens so
        it is counted in full (no cached-input deduction on a total).
        """
        return self.record(user_id, input_tokens=0, output_tokens=tokens,
                           cached_input=0, model=model, now=now)

"""Append-only audit log + latency/cost meter.

Every turn, tool call, gate decision, delegation and delivery is appended
as one JSON line. The meter records wall time and model cost per task.
Thin slice: no model API is called (no provider key configured), so
model_cost_usd is 0.0 and model_calls is 0 — recorded honestly, not faked.
"""
from __future__ import annotations

import json
import time
from pathlib import Path

from . import config


def _audit_path(user_id: str) -> Path:
    p = config.DATA_DIR / "audit"
    p.mkdir(parents=True, exist_ok=True)
    return p / f"{user_id}.jsonl"


def audit(user_id: str, event: str, detail: dict) -> dict:
    entry = {"at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
             "user_id": user_id, "event": event, **detail}
    with open(_audit_path(user_id), "a", encoding="utf-8") as f:
        f.write(json.dumps(entry, ensure_ascii=False) + "\n")
    return entry


def meter_path() -> Path:
    p = config.DATA_DIR
    p.mkdir(parents=True, exist_ok=True)
    return p / "meter.jsonl"


class Meter:
    """Wall-time + cost measurement for one task run."""

    def __init__(self, task_id: str, user_id: str) -> None:
        self.task_id = task_id
        self.user_id = user_id
        self.started = time.perf_counter()
        self.model_calls = 0
        self.model_cost_usd = 0.0  # thin slice: local engine, no model API calls
        self.engine = "local-deterministic (no live LLM — no provider key configured)"

    def set_live(self, model_calls: int, model_cost_usd: float, engine: str) -> None:
        """Record a real live-model run (called by live eval/proofs only)."""
        self.model_calls = int(model_calls)
        self.model_cost_usd = float(model_cost_usd)
        self.engine = engine

    def finish(self, status: str, note: str = "") -> dict:
        wall_ms = int((time.perf_counter() - self.started) * 1000)
        rec = {"task": self.task_id, "user_id": self.user_id, "status": status,
               "wall_ms": wall_ms, "model_calls": self.model_calls,
               "model_cost_usd": self.model_cost_usd,
               "engine": self.engine,
               "note": note,
               "at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())}
        with open(meter_path(), "a", encoding="utf-8") as f:
            f.write(json.dumps(rec, ensure_ascii=False) + "\n")
        return rec

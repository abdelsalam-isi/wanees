"""Plans — KiloCode take (slice 6, MIT).

Source (verified on disk, read-only):
``~/workspace/wanees-trials/projects/kilocode-main`` — Plans 84/100,
#1 in the sweep: a plan written to a file and followed step by step
(``packages/kilo-memory/src/capture/plan.ts``) + ``todo.ts``
(``packages/core/src/session/todo.ts``). Its skills + MCP client are
NOT taken (§B N4/N5 — covered by nanoMuse skills/ + mcp_tools.py and
Hermes skill_manager_* / mcp_tool_*).

Form of the take (MIT, with attribution): the plan-file mechanism —
``write_plan`` (plan -> file), ``follow_plan`` (step-by-step execution
with per-step status), ``todo`` tracking — rebuilt in Python. Plans live
as JSON files under ``data/plans/<user_id>/`` (one file per plan, the
KiloCode shape: the plan IS the file). A plan step is
``{n, title, status: todo|doing|done|blocked, note}``.
"""
from __future__ import annotations

import json
import time
import uuid
from pathlib import Path

from . import config, isolation
from .isolation import SessionContext

STEP_STATUSES = ("todo", "doing", "done", "blocked")


def _plans_dir(ctx: SessionContext) -> Path:
    p = config.DATA_DIR / "plans" / ctx.user_id
    p.mkdir(parents=True, exist_ok=True)
    return p


def write_plan(ctx: SessionContext, title: str, steps: list[str],
               goal: str = "") -> dict:
    """Write the plan to a file and return it (KiloCode shape)."""
    isolation.check(ctx, ctx.user_id)
    plan_id = "plan-" + uuid.uuid4().hex[:12]
    plan = {"id": plan_id, "user_id": ctx.user_id, "title": title,
            "goal": goal, "status": "active",
            "steps": [{"n": i + 1, "title": s, "status": "todo", "note": ""}
                      for i, s in enumerate(steps)],
            "created_at": time.time(), "updated_at": time.time()}
    (_plans_dir(ctx) / f"{plan_id}.json").write_text(
        json.dumps(plan, ensure_ascii=False, indent=2), encoding="utf-8")
    return plan


def _load(ctx: SessionContext, plan_id: str) -> dict:
    p = _plans_dir(ctx) / f"{plan_id}.json"
    if not p.exists():
        raise KeyError(f"no such plan: {plan_id}")
    plan = json.loads(p.read_text(encoding="utf-8"))
    if plan.get("user_id") != ctx.user_id:
        raise PermissionError("ISOLATION_VIOLATION: cannot open another user's plan")
    return plan


def _save(ctx: SessionContext, plan: dict) -> dict:
    plan["updated_at"] = time.time()
    (_plans_dir(ctx) / f"{plan['id']}.json").write_text(
        json.dumps(plan, ensure_ascii=False, indent=2), encoding="utf-8")
    return plan


def get_plan(ctx: SessionContext, plan_id: str) -> dict:
    isolation.check(ctx, ctx.user_id)
    return _load(ctx, plan_id)


def list_plans(ctx: SessionContext) -> list[dict]:
    isolation.check(ctx, ctx.user_id)
    out = []
    for p in sorted(_plans_dir(ctx).glob("plan-*.json")):
        try:
            out.append(_load(ctx, p.stem))
        except (KeyError, PermissionError):
            continue
    return out


def set_step(ctx: SessionContext, plan_id: str, n: int, status: str,
             note: str = "") -> dict:
    """Follow the plan step by step: mark one step doing/done/blocked."""
    if status not in STEP_STATUSES:
        raise ValueError(f"unknown step status: {status!r}")
    isolation.check(ctx, ctx.user_id)
    plan = _load(ctx, plan_id)
    for step in plan["steps"]:
        if step["n"] == n:
            step["status"] = status
            if note:
                step["note"] = note
            break
    else:
        raise KeyError(f"plan {plan_id} has no step {n}")
    if all(s["status"] == "done" for s in plan["steps"]):
        plan["status"] = "done"
    return _save(ctx, plan)


def next_step(ctx: SessionContext, plan_id: str) -> dict | None:
    """The next todo/doing step — what the loop works on next."""
    plan = _load(ctx, plan_id)
    for step in plan["steps"]:
        if step["status"] in ("todo", "doing"):
            return step
    return None


def revise_plan(ctx: SessionContext, plan_id: str, steps: list[str]) -> dict:
    """Saved-plan revision: replace the remaining steps, keep done ones."""
    isolation.check(ctx, ctx.user_id)
    plan = _load(ctx, plan_id)
    done = [s for s in plan["steps"] if s["status"] == "done"]
    base = len(done)
    plan["steps"] = done + [
        {"n": base + i + 1, "title": s, "status": "todo", "note": ""}
        for i, s in enumerate(steps)]
    plan["status"] = "active"
    return _save(ctx, plan)

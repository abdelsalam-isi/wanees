"""Replanning planner + error recovery — ADK + gemini-cli + AgentKai takes
(slice 6, Apache-2.0).

Sources (verified on disk, read-only):
- ADK (Apache-2.0): ``PlanReActPlanner`` —
  ``~/workspace/wanees-trials/projects/adk-python-main/src/google/adk/planners/plan_re_act_planner.py``
  (+ ``flows/llm_flows/extensions/_planning.py``): a planner that writes
  a plan, executes it, and RE-PLANS (``/*REPLANNING*/``) when a step
  fails or the world changed, plus ``SequentialAgent`` (steps in order).
- gemini-cli (Apache-2.0): typed tool errors —
  ``packages/core/src/tools/tool-error.ts`` — and loop detection —
  ``packages/core/src/services/loopDetectionService.ts`` — plus
  saved-plan revision. Its browser agent is NOT taken (§B N6).
- AgentKai (Apache-2.0): error-as-observation + bounded 25-iteration
  budget — ``~/workspace/agentkai-trial/src/agentkai/agent.py``
  (``max_iterations = 25``), LIVE 96/100 on error recovery.

Form of the take (Apache-2.0, with attribution): the MECHANISMS,
rebuilt in Python — a typed error type (``ToolError`` with a kind, not
a bare string), a loop detector (same tool call with same args 3x in a
row = loop), a bounded recovery loop (error returned as an observation,
max 25 iterations), and a replanning planner (plan -> execute -> on
failure, replan the remaining steps, max 3 replans). No source code
copied.
"""
from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field

# --- Typed tool errors (gemini-cli tool-error.ts, rebuilt) --------------
ERROR_KINDS = ("validation", "not_found", "permission", "timeout",
               "rate_limited", "provider", "unknown")


@dataclass
class ToolError(Exception):
    kind: str = "unknown"
    tool: str = ""
    message: str = ""
    retryable: bool = False

    def __post_init__(self) -> None:
        if self.kind not in ERROR_KINDS:
            raise ValueError(f"unknown error kind: {self.kind!r}")
        super().__init__(f"[{self.kind}] {self.tool}: {self.message}")

    def as_observation(self) -> str:
        """Error-as-observation (AgentKai): the error goes back to the
        model as data it can act on, never as a crash."""
        return (f"Tool {self.tool} failed ({self.kind}): {self.message}. "
                + ("This is retryable — try a different approach."
                   if self.retryable else
                   "Do not retry the same call; change the plan."))


def classify_error(tool: str, exc: Exception) -> ToolError:
    """Map a raw exception to a typed error (retryable where sensible)."""
    text = str(exc)
    low = text.lower()
    if "not found" in low or "no such" in low:
        return ToolError("not_found", tool, text)
    if "permission" in low or "denied" in low or "forbidden" in low:
        return ToolError("permission", tool, text)
    if "timeout" in low or "timed out" in low:
        return ToolError("timeout", tool, text, retryable=True)
    if "429" in low or "rate limit" in low:
        return ToolError("rate_limited", tool, text, retryable=True)
    if "401" in low or "unauthorized" in low or "api key" in low:
        return ToolError("provider", tool, text)
    return ToolError("unknown", tool, text)


# --- Loop detection (gemini-cli loopDetectionService.ts, rebuilt) -------
@dataclass
class LoopDetector:
    """Same tool + same args 3x in a row = a loop. Identical-call notice
    at threshold 3 matches Hermes' own tripwire (file_safety guard)."""
    threshold: int = 3
    _recent: list[str] = field(default_factory=list)

    def observe(self, tool: str, args: dict) -> bool:
        """Record a call; returns True when a loop is detected."""
        digest = hashlib.sha256(
            json.dumps({"tool": tool, "args": args}, sort_keys=True,
                       ensure_ascii=False).encode()).hexdigest()[:16]
        self._recent.append(digest)
        self._recent = self._recent[-self.threshold:]
        return (len(self._recent) == self.threshold
                and len(set(self._recent)) == 1)

    def reset(self) -> None:
        self._recent.clear()


# --- Bounded recovery loop (AgentKai: 25-iteration budget) --------------
MAX_ITERATIONS = 25


def run_recovery_loop(steps: list[dict], execute) -> dict:
    """Run steps with error-as-observation, bounded at 25 iterations.

    ``execute(step)`` returns ``{"ok": bool, "result": str}`` or raises.
    A failure is fed back as an observation and the loop continues with
    the next step (or a revised step the caller supplies via the
    observation); after 25 iterations it stops with a partial result —
    never an infinite loop, never a silent truncation.
    """
    observations: list[str] = []
    done = 0
    iterations = 0
    for step in steps:
        if iterations >= MAX_ITERATIONS:
            break
        iterations += 1
        try:
            out = execute(step)
        except Exception as exc:  # noqa: BLE001 — typed below, fed back
            err = classify_error(step.get("tool", "step"), exc)
            observations.append(err.as_observation())
            continue
        if isinstance(out, dict) and out.get("ok") is False:
            err = ToolError(out.get("kind", "unknown"),
                            step.get("tool", "step"),
                            out.get("result", "step failed"),
                            retryable=bool(out.get("retryable")))
            observations.append(err.as_observation())
            continue
        done += 1
        observations.append(str((out or {}).get("result", "ok")))
    return {"done": done, "total": len(steps), "iterations": iterations,
            "exhausted": iterations >= MAX_ITERATIONS and done < len(steps),
            "observations": observations}


# --- Replanning planner (ADK PlanReActPlanner, rebuilt) -----------------
@dataclass
class ReplanPlanner:
    """Plan -> execute -> on failure, replan the remaining steps.

    ``plan`` is a list of step dicts; ``execute`` runs one step and
    returns ``{"ok": bool, ...}``; ``replan`` takes (remaining steps,
    failure observation) and returns a revised step list. At most 3
    replans per run (``/*REPLANNING*/`` in ADK); after that the run ends
    with a partial result.
    """
    max_replans: int = 3
    replans: int = 0

    def run(self, steps: list[dict], execute, replan) -> dict:
        remaining = list(steps)
        done: list[dict] = []
        observations: list[str] = []
        while remaining:
            step = remaining.pop(0)
            try:
                out = execute(step)
                ok = not (isinstance(out, dict) and out.get("ok") is False)
            except Exception as exc:  # noqa: BLE001 — typed, fed back
                out = {"ok": False}
                ok = False
                observations.append(
                    classify_error(step.get("tool", "step"), exc).as_observation())
            if ok:
                done.append(step)
                observations.append(str((out or {}).get("result", "ok")))
                continue
            # Step failed: replan the remainder (bounded).
            if self.replans >= self.max_replans:
                observations.append(
                    "replan budget exhausted — stopping with a partial result")
                break
            self.replans += 1
            remaining = replan(remaining,
                               observations[-1] if observations else "step failed")
        return {"done": [s.get("title", s.get("tool", "?")) for s in done],
                "remaining": [s.get("title", s.get("tool", "?")) for s in remaining],
                "replans": self.replans, "observations": observations}

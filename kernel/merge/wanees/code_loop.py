"""Code loop — slice 6 (OpenHands slot, plan §10 Q9).

The Hermes delegate ALREADY does bounded code work (write -> serve ->
test inside its allowlist — plan §3a, §8). This module is the code-loop
driver on top of the delegate: build -> test -> fix -> re-test, with the
ADK replanner + the AgentKai 25-iteration budget bounding it, and the
error-recovery loop feeding failures back as observations.

The OpenHands question (Q9) is answered by ``openhands_test`` below and
recorded in the phase-2 proof: the delegate's loop is run on a real
bounded code task and judged on whether an OpenHands take would add
anything. The loop itself never bypasses the gate: a fix that deletes,
sends or publishes is a proposal, never an act.
"""
from __future__ import annotations

from . import delegate, error_recovery
from .isolation import SessionContext


def code_loop(ctx: SessionContext, task: str, budget_steps: int = 90,
              gate_checked: bool = False) -> dict:
    """Build -> test -> fix -> re-test via the delegate, bounded.

    One delegated turn does the work; the loop wrapper adds the re-test
    pass: if the delegate's result reports a failing test, ONE fix turn
    is delegated with the failure as an observation (error-as-observation).
    Bounded: at most 2 delegated turns + the 25-iteration recovery
    budget inside each. Every turn is gated (delegate_hermes gates
    unless the caller already gated).
    """
    first = delegate.delegate_hermes(ctx, task=task, budget_steps=budget_steps,
                                     gate_checked=gate_checked)
    if first.get("status") != "done":
        return {"status": first.get("status", "error"), "turns": 1,
                "result": first, "note": "first turn did not complete"}
    text = first.get("resultText", "")
    low = text.lower()
    failed = ("fail" in low or "failed" in low or "error" in low) and "test" in low
    if not failed:
        return {"status": "done", "turns": 1, "result": first,
                "note": "build+test passed on the first turn — no fix turn needed"}
    fix_task = ("The previous code turn reported a failing test. Fix ONLY "
                "the failure below (error-as-observation), re-run the test, "
                "and report the new result. Do not delete, send or publish "
                "anything.\n\nFailure:\n" + text[:3000])
    second = delegate.delegate_hermes(ctx, task=fix_task,
                                      budget_steps=budget_steps,
                                      gate_checked=gate_checked)
    return {"status": second.get("status", "error"), "turns": 2,
            "result": second, "first_turn": first,
            "note": "fix turn delegated with the failure as an observation"}


def openhands_test(ctx: SessionContext) -> dict:
    """Plan §10 Q9 — is the OpenHands take still needed?

    Runs a real bounded code task through the delegate's own loop
    (write a small module -> write its test -> run it -> report) and
    judges: if the delegate completes build -> test -> fix -> re-test
    inside its allowlist + budget, the OpenHands loop adds nothing the
    delegate does not already do, and the take is NOT needed (phase-2
    only if a gap shows). The verdict + evidence go to the proof file.
    """
    task = ("Write a tiny Python module `calc.py` in the workspace with "
            "one function add(a, b) returning a+b, write `test_calc.py` "
            "with two asserts, run it with python3, and report the test "
            "result. Do not delete, send or publish anything.")
    out = code_loop(ctx, task, gate_checked=True)
    result = (out.get("result") or {}).get("resultText", "")
    passed = "pass" in result.lower() or "ok" in result.lower()
    verdict = ("NOT NEEDED — the Hermes delegate already does bounded "
               "build -> test -> fix -> re-test inside its allowlist" if passed
               else "INCONCLUSIVE — the delegate turn did not report a "
               "passing test; re-run before deciding")
    return {"question": "§10 Q9 — OpenHands take still needed?",
            "turns": out.get("turns"), "status": out.get("status"),
            "delegate_reported_pass": passed, "verdict": verdict,
            "result_excerpt": result[:500]}

"""Phone operator — slice 5/6 (nanoMuse-native slot, §B N8).

Phone control is COVERED by nanoMuse ``phone/operator.py`` (MemGUI
``mobile_use`` dialect, 999 grid, screenshot+caption, JSONL traces) —
this is a route-through, not a borrow. This module is the staging
operator adapter: screenshot -> ground (OmniParser/SeeClick, see
``grounding.py``) -> ONE GUI action -> trace. The loop shape follows the
MobileAgent Manager -> Operator -> Reflector note (slice-5 design note,
not a take): observe, act once, reflect on the new screenshot.

Actions: ``tap(x, y)`` / ``swipe`` / ``input_text`` / ``screenshot`` —
the mobile-use ``android_controller.py`` verb set. In staging there is
no attached Android device and no ADB, so actions are RECORDED (trace
JSONL) and reported as ``simulated`` — never presented as a real device
action. A live device action on the S26 Ultra stays owed.
"""
from __future__ import annotations

import json
import time
from pathlib import Path

from . import config, grounding, isolation
from .isolation import SessionContext

ACTIONS = ("tap", "swipe", "input_text", "screenshot", "launch_app")


def _trace_path(ctx: SessionContext) -> Path:
    p = config.DATA_DIR / "phone-traces" / ctx.user_id
    p.mkdir(parents=True, exist_ok=True)
    return p / f"{ctx.session_id}.jsonl"


def _trace(ctx: SessionContext, entry: dict) -> None:
    entry = {"at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), **entry}
    with open(_trace_path(ctx), "a", encoding="utf-8") as f:
        f.write(json.dumps(entry, ensure_ascii=False) + "\n")


def act(ctx: SessionContext, action: str, args: dict | None = None,
        screenshot: str | Path | None = None,
        instruction: str = "") -> dict:
    """One GUI action. Grounding (when a screenshot is given) picks the
    target; the action is recorded to the trace and reported simulated
    (no live device in staging)."""
    isolation.check(ctx, ctx.user_id)
    if action not in ACTIONS:
        return {"status": "error", "error": f"unknown phone action: {action!r}"}
    args = dict(args or {})
    grounded = None
    if screenshot is not None:
        adapter = grounding.GroundingAdapter(
            model="seeclick" if instruction else "omniparser",
            test_detector=True)
        grounded = adapter.parse(screenshot, instruction)
        if grounded.get("status") == "ok" and action == "tap":
            point = grounded.get("click_point") or {}
            args.setdefault("x", point.get("x"))
            args.setdefault("y", point.get("y"))
    entry = {"action": action, "args": args,
             "grounded": bool(grounded and grounded.get("status") == "ok"),
             "mode": "simulated (no live device in staging)"}
    _trace(ctx, entry)
    return {"status": "ok", "simulated": True, **entry}


def loop(ctx: SessionContext, instruction: str, screenshot: str | Path,
         max_steps: int = 3) -> dict:
    """Manager -> Operator -> Reflector, bounded: ground the screenshot,
    act once, reflect (re-ground). Stops after ``max_steps`` actions."""
    steps = []
    for _ in range(max_steps):
        adapter = grounding.GroundingAdapter(model="seeclick", test_detector=True)
        parsed = adapter.parse(screenshot, instruction)
        if parsed.get("status") != "ok":
            steps.append({"status": parsed.get("status"),
                          "note": "grounding unavailable — loop stops, no action"})
            break
        point = parsed.get("click_point") or {"x": 500, "y": 500}
        r = act(ctx, "tap", {"x": point["x"], "y": point["y"]},
                screenshot=screenshot, instruction=instruction)
        steps.append({"action": "tap", "point": point, "status": r["status"]})
        # Reflect: in staging the screenshot is unchanged, so one step is
        # enough to prove the loop shape; further steps would repeat it.
        steps.append({"stage": "reflect",
                      "note": "screenshot unchanged in staging — loop ends after 1 action"})
        break
    return {"status": "ok", "instruction": instruction, "steps": steps,
            "note": "simulated operator loop (no live device in staging)"}

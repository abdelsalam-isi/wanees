"""Hub — device tasks phone -> server -> phone (slice 5, plan §2/§7).

The kernel IS the relay (nanoMuse ``cloud/`` relay is NOT merged). This
module is the staging hub: a device submits a task
(``submit_task``), the main loop runs it as its own turn (``run="hub"``),
and the result travels back as hub event frames (``tool`` /
``tool_result`` / ``approval`` / ``text`` / ``error`` / ``result``) —
the nanoMuse ``docs/hub.md`` frame protocol, re-implemented in staging.

Frames, limits and close codes follow the contract the app already
obeys: frame > ``frame_limit`` -> ``too_large``; >60 frames or 8 MB/s ->
``rate_limited``; unanswered call -> ``timeout`` after 15 min. An
approval travels back as ``event{stage:"approval"}`` and the asking
device shows its usual card; the answer returns as ``approve``.
``stop`` cancels after the step in flight.

Staging proof uses a fake device (no real phone is attached to this
cell); the round-trip (submit -> run -> events -> result) is proven
here, and the live phone round-trip on the S26 Ultra stays owed.
"""
from __future__ import annotations

import time
import uuid

from . import audit
from .isolation import SessionContext

FRAME_LIMIT_BYTES = 1024 * 1024  # 1 MB per frame (hub contract)
RATE_FRAMES_PER_SEC = 60
RATE_BYTES_PER_SEC = 8 * 1024 * 1024
CALL_TIMEOUT_SECONDS = 15 * 60  # unanswered call -> timeout after 15 min


def submit_task(ctx: SessionContext, text: str, device_id: str,
                new_conversation: bool = False) -> dict:
    """A device submits a task. Returns the task envelope (hub ``task``)."""
    if len(text.encode("utf-8")) > FRAME_LIMIT_BYTES:
        return {"status": "error", "error": "too_large",
                "note": f"task exceeds frame_limit ({FRAME_LIMIT_BYTES} B)"}
    task_id = "hub-" + uuid.uuid4().hex[:12]
    audit.audit(ctx.user_id, "hub.task-received",
                {"task_id": task_id, "device": device_id,
                 "text": text[:200]})
    return {"task_id": task_id, "user_id": ctx.user_id,
            "session_id": ctx.session_id, "device_id": device_id,
            "text": text, "new_conversation": new_conversation,
            "submitted_at": time.time(), "status": "received"}


def run_task(ctx: SessionContext, task: dict, turn_fn) -> dict:
    """Run the task as the main loop's own turn (run="hub") and emit hub
    event frames. ``turn_fn(ctx, text)`` is the loop turn (injected so
    this module never imports the loop)."""
    events: list[dict] = [{"stage": "text", "task_id": task["task_id"],
                           "text": "بشغّل المهمة…"}]
    started = time.monotonic()
    try:
        reply = turn_fn(ctx, task["text"])
    except Exception as exc:  # noqa: BLE001 — a failed turn is an error frame
        events.append({"stage": "error", "task_id": task["task_id"],
                       "error": str(exc)[:300]})
        audit.audit(ctx.user_id, "hub.task-error",
                    {"task_id": task["task_id"], "error": str(exc)[:200]})
        return {"task_id": task["task_id"], "status": "error",
                "events": events, "wall_ms": int((time.monotonic() - started) * 1000)}
    events.append({"stage": "result", "task_id": task["task_id"], "text": reply})
    audit.audit(ctx.user_id, "hub.task-done",
                {"task_id": task["task_id"],
                 "wall_ms": int((time.monotonic() - started) * 1000)})
    return {"task_id": task["task_id"], "status": "done", "reply": reply,
            "events": events,
            "wall_ms": int((time.monotonic() - started) * 1000)}


def check_rate(frames: int, byte_count: int, window_seconds: float) -> dict:
    """Rate check (60 frames / 8 MB per second -> rate_limited)."""
    if window_seconds <= 0:
        return {"limited": False}
    fps = frames / window_seconds
    bps = byte_count / window_seconds
    limited = fps > RATE_FRAMES_PER_SEC or bps > RATE_BYTES_PER_SEC
    return {"limited": limited, "frames_per_sec": round(fps, 1),
            "bytes_per_sec": int(bps)}

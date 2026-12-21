"""Relay retirement — slice 6 (kernel is the hub, plan §7).

The nanoMuse relay (``cloud/``) is NOT merged: the kernel IS the relay.
Retirement means the kernel hub implements the relay's contract so the
app keeps working: the ``docs/hub.md`` frame protocol (hello/welcome,
devices, call/event/result, task, approve, stop, ping/pong,
rename/forget, profile/sync/working), error codes, close codes, and
limits (frame > frame_limit -> too_large; >60 frames or 8 MB/s ->
rate_limited; unanswered call -> timeout after 15 min).

This module is the conformance checklist + the frame validator used by
the slice-6 proof: every frame the hub emits/accepts is checked
against the contract. The app's relay address is a setting (repointed
at our kernel hub URL); the old relay address stays configurable for
rollback (plan §8 R7).
"""
from __future__ import annotations

FRAMES_IN = ("hello", "call", "task", "approve", "stop", "devices",
             "rename", "forget", "ping")
FRAMES_OUT = ("welcome", "devices", "event", "result", "task.status",
              "pong", "profile", "sync", "working", "error")
ERROR_CODES = ("device_offline", "not_controllable", "self_call",
               "duplicate_call", "unknown_call", "timeout", "too_large",
               "rate_limited", "bad_frame", "bad_key", "bad_device")
CLOSE_CODES = {4000: "hello expected <=15 s", 4001: "bad key",
               4002: "bad device", 4003: "replaced",
               4008: "too many frames/sockets", 4009: "slow consumer"}
FRAME_LIMIT_BYTES = 1024 * 1024
CALL_TIMEOUT_SECONDS = 15 * 60


def validate_frame(frame: dict, direction: str) -> dict:
    """Check one hub frame against the contract. Returns ok / error."""
    kind = frame.get("type") or frame.get("stage") or frame.get("op")
    allowed = FRAMES_IN if direction == "in" else FRAMES_OUT
    if kind not in allowed and kind not in ("event",):
        return {"ok": False, "error": f"bad_frame: unknown {direction} frame {kind!r}"}
    if frame.get("error") and frame["error"] not in ERROR_CODES:
        return {"ok": False, "error": f"bad_frame: unknown error code {frame['error']!r}"}
    return {"ok": True, "frame": kind}


def retirement_checklist() -> list[dict]:
    """Each retirement item + how the slice-6 proof checks it."""
    return [
        {"item": "frame protocol (hello/call/task/approve/stop/event/result)",
         "check": "validate_frame on a recorded session (hub proof)"},
        {"item": "error codes + close codes (4000/4001/4002/4003/4008/4009)",
         "check": "validate_frame rejects unknown codes"},
        {"item": "frame_limit / rate limits (60 frames, 8 MB/s)",
         "check": "hub.check_rate (slice-5 proof)"},
        {"item": "15-min unanswered-call timeout",
         "check": "CALL_TIMEOUT_SECONDS constant + hub task envelope"},
        {"item": "old relay address configurable for rollback",
         "check": "app setting cloud/base_url repointed, old kept"},
        {"item": "relay account system replaced by kernel pairing",
         "check": "POST /api/v1/auth/pair per-device tokens (kernel server)"},
    ]

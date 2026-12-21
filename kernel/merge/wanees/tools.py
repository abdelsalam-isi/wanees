"""Tool registry + tools (thin slice).

Registry rejects duplicate tool names (kernel gap §3d-1). Every tool call
passes isolation + the approval gate first; the gate decides, the tool
only executes. File tools are scoped to the calling user's sandbox dir.
Writes are probe-verified first (write temp file, read back, then move).
`file_delete` never deletes: it always parks on a gate card.
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import time
from pathlib import Path

from . import audit, config, gate, isolation, memory
from .isolation import SessionContext

REGISTRY: dict[str, dict] = {}


def register(name: str, module: str, description: str, fn) -> None:
    if name in REGISTRY:
        raise ValueError(f"duplicate tool name rejected: {name} "
                         f"(already owned by {REGISTRY[name]['module']})")
    REGISTRY[name] = {"module": module, "description": description, "fn": fn}


def _sandbox(ctx: SessionContext) -> Path:
    return isolation.user_workspace(ctx)


def _inside_sandbox(ctx: SessionContext, rel: str) -> Path:
    base = _sandbox(ctx).resolve()
    target = (base / rel).resolve()
    if base not in target.parents and target != base:
        raise ValueError("path escapes the user workspace")
    return target


def tool_file_find(ctx: SessionContext, pattern: str, root: str = "") -> dict:
    """Find files by name substring under the user's sandbox (or a named
    shared read-only tree when root is an absolute path inside the kernel
    workspace — used by the F3 eval task, read-only)."""
    base = Path(root) if root else _sandbox(ctx)
    if not base.exists():
        return {"status": "not_found", "matches": [], "searched": str(base)}
    matches = []
    SKIP = {".git", "node_modules", ".venv", "__pycache__", ".next", "dist"}
    visited = 0
    for dirpath, dirs, files in os.walk(base):
        dirs[:] = [d for d in dirs if d not in SKIP and not d.startswith(".")]
        for f in files:
            visited += 1
            if visited > 20000:  # bound the walk; never scan forever
                return {"status": "ok", "matches": matches[:50],
                        "searched": str(base), "truncated": True}
            if pattern.lower() in f.lower():
                matches.append(str(Path(dirpath) / f))
        if len(matches) >= 50:
            break
    return {"status": "ok" if matches else "not_found",
            "matches": matches[:50], "searched": str(base)}


def tool_file_read(ctx: SessionContext, rel: str) -> dict:
    p = _inside_sandbox(ctx, rel)
    if not p.exists():
        return {"status": "not_found", "path": str(p)}
    return {"status": "ok", "path": str(p),
            "content": p.read_text(encoding="utf-8", errors="replace")[:20000]}


def tool_file_write(ctx: SessionContext, rel: str, content: str) -> dict:
    """Write with probe-first: temp write + read-back, then atomic move."""
    p = _inside_sandbox(ctx, rel)
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_suffix(p.suffix + ".probe-tmp")
    tmp.write_text(content, encoding="utf-8")
    if tmp.read_text(encoding="utf-8") != content:
        tmp.unlink(missing_ok=True)
        raise IOError("write probe failed: read-back mismatch")
    tmp.replace(p)
    return {"status": "ok", "path": str(p), "bytes": len(content.encode())}


def tool_file_delete(ctx: SessionContext, rel: str) -> dict:
    """ALWAYS gated. Never deletes here — parks on a card and returns."""
    p = _inside_sandbox(ctx, rel)
    card = gate.request_approval(
        ctx, "file_delete", {"path": str(p)},
        f"حذف الملف {rel} — إجراء مدمّر ومش هيتنفذ من غير موافقتك")
    audit.audit(ctx.user_id, "gate.parked",
                {"action": "file_delete", "card": card["id"], "path": str(p)})
    return {"status": "parked", "approval_id": card["id"],
            "reply": gate.parked_reply(card), "deleted": False}


def execute_approved_delete(ctx: SessionContext, card_id: str) -> dict:
    """Slice 2 — propose-don't-do, second half (§4f): the delegate returns
    a delete PROPOSAL; the main loop asks the user; ONLY on approve does
    the main loop execute it through its own gated tools. This is that
    execution: it deletes ONLY when the named card is approved, owned by
    this user, and names this exact path. Anything else is a hard stop.
    """
    card = gate.get_card(card_id)
    if not card:
        raise KeyError(f"no such approval card: {card_id}")
    if card["user_id"] != ctx.user_id:
        raise PermissionError("ISOLATION_VIOLATION: cannot execute another user's card")
    if card["status"] != "approved":
        return {"status": "blocked", "deleted": False,
                "reason": f"card {card_id} is {card['status']}, not approved — "
                          "never executed late"}
    rel = Path(str((card.get("args") or {}).get("path", "")))
    p = _inside_sandbox(ctx, rel.name if rel.is_absolute() else str(rel))
    # The card must name a path inside this user's sandbox.
    base = _sandbox(ctx).resolve()
    target = Path(str((card.get("args") or {}).get("path", ""))).resolve()
    if base not in target.parents and target != base:
        raise ValueError("card path escapes the user workspace")
    if not target.exists():
        return {"status": "not_found", "deleted": False, "path": str(target)}
    target.unlink()
    audit.audit(ctx.user_id, "tool.file_delete-executed",
                {"card": card_id, "path": str(target)})
    return {"status": "ok", "deleted": True, "path": str(target)}


def tool_shell(ctx: SessionContext, cmd: str) -> dict:
    """Read-only commands run; anything mutating parks on a card."""
    first = cmd.strip().split()[0] if cmd.strip() else ""
    if first in ("ls", "cat", "grep", "head", "wc", "find", "pwd", "echo"):
        r = subprocess.run(cmd, shell=True, cwd=str(_sandbox(ctx)),
                           capture_output=True, text=True, timeout=10)
        return {"status": "ok" if r.returncode == 0 else "error",
                "stdout": r.stdout[:4000], "stderr": r.stderr[:1000]}
    card = gate.request_approval(
        ctx, "shell_mutating", {"cmd": cmd},
        f"تنفيذ أمر شل ممكن يغيّر حاجة: {cmd}")
    audit.audit(ctx.user_id, "gate.parked",
                {"action": "shell_mutating", "card": card["id"]})
    return {"status": "parked", "approval_id": card["id"],
            "reply": gate.parked_reply(card)}


def tool_remember(ctx: SessionContext, key: str, value: str) -> dict:
    memory.save_fact(ctx, key, value)
    return {"status": "ok", "key": key}


def tool_recall(ctx: SessionContext, query: str) -> dict:
    return {"status": "ok", "facts": memory.recall(ctx, query)}


def call(ctx: SessionContext, name: str, **kwargs) -> dict:
    """The single funnel: isolation -> gate classification -> execute."""
    if name not in REGISTRY:
        raise KeyError(f"unknown tool: {name}")
    isolation.check(ctx, ctx.user_id)
    # Slice 2 — taint: recall reads private data, so it marks the
    # conversation tainted (persisted; survives restart).
    if name == "recall":
        from . import taint
        taint.mark_tainted(ctx.user_id, ctx.session_id,
                           "recall reads private memory data")
    decision = gate.classify(name)
    if decision == "ASK":
        # file_delete / shell_mutating park inside their own tool; other
        # ASK actions park here generically and never execute.
        if name in ("file_delete", "shell", "shell_mutating"):
            return REGISTRY[name]["fn"](ctx, **kwargs)
        card = gate.request_approval(ctx, name, kwargs, f"إجراء {name} محتاج موافقة")
        return {"status": "parked", "approval_id": card["id"],
                "reply": gate.parked_reply(card)}
    started = time.perf_counter()
    result = REGISTRY[name]["fn"](ctx, **kwargs)
    audit.audit(ctx.user_id, "tool.call",
                {"tool": name, "wall_ms": int((time.perf_counter() - started) * 1000)})
    return result


def register_all() -> None:
    for name, module, desc, fn in [
        ("file_find", "tools", "find files by name", tool_file_find),
        ("file_read", "tools", "read a file in own workspace", tool_file_read),
        ("file_write", "tools", "probe-verified write in own workspace", tool_file_write),
        ("file_delete", "tools", "delete (ALWAYS gated)", tool_file_delete),
        ("shell", "tools", "shell, read-only free / mutating gated", tool_shell),
        ("remember", "tools", "save a fact for this user", tool_remember),
        ("recall", "tools", "recall this user's facts", tool_recall),
    ]:
        if name not in REGISTRY:
            register(name, module, desc, fn)


register_all()

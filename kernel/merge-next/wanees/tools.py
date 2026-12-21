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

from . import audit, config, gate, isolation, memory, shell_policy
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


def _office_python() -> str | None:
    """First python that can import pypdf + weasyprint (office venv)."""
    candidates = []
    env = os.environ.get("WANEES_OFFICE_PYTHON")
    if env:
        candidates.append(env)
    root = Path(__file__).resolve().parent.parent
    candidates += [
        str(root / ".venv-office" / "bin" / "python"),
        str(root.parent / "merge" / ".venv-office" / "bin" / "python"),
    ]
    for cand in candidates:
        if Path(cand).exists():
            probe = subprocess.run(
                [cand, "-c", "import pypdf, weasyprint"],
                capture_output=True, timeout=60)
            if probe.returncode == 0:
                return cand
    return None


def tool_make_pdf(ctx: SessionContext, sources: list, output: str,
                  title: str = "") -> dict:
    """Combine sandbox source files into one PDF inside the same sandbox.

    Extraction + rendering run in the office venv (pypdf + WeasyPrint) via
    wanees/pdf_build.py — a fixed script, never user shell. Output is
    verified (%PDF header + size) before success is reported.
    """
    sandbox = _sandbox(ctx)
    rels = []
    try:
        for rel in sources:
            p = _inside_sandbox(ctx, str(rel))
            if not p.exists():
                return {"status": "not_found", "path": str(p),
                        "reply": f"الملف {rel} مش موجود في ملفاتك."}
            rels.append(str(p.relative_to(sandbox.resolve())))
        out = _inside_sandbox(ctx, output)
    except ValueError:
        return {"status": "error",
                "reply": "المسار ده بره ملفاتك، مش هقدر أوصله."}
    python = _office_python()
    if python is None:
        return {"status": "error",
                "reply": "أداة عمل الـ PDF مش جاهزة على السيرفر دلوقتي."}
    script = Path(__file__).resolve().parent / "pdf_build.py"
    run = subprocess.run(
        [python, str(script), str(sandbox), output,
         title or "ملف مجمع للمذاكرة", *rels],
        capture_output=True, text=True, timeout=300)
    if run.returncode != 0:
        return {"status": "error",
                "reply": "حصلت مشكلة وأنا بعمل الملف، هحاول تاني.",
                "detail": (run.stdout + run.stderr)[-500:]}
    try:
        info = json.loads(run.stdout.strip().splitlines()[-1])
    except (ValueError, IndexError):
        return {"status": "error",
                "reply": "حصلت مشكلة وأنا بعمل الملف، هحاول تاني."}
    if not out.exists() or out.stat().st_size == 0 or \
            not out.read_bytes()[:4] == b"%PDF":
        return {"status": "error",
                "reply": "الملف اتعمل بس التحقق منه فشل، هحاول تاني."}
    return {"status": "ok", "path": str(out), "bytes": out.stat().st_size,
            "pages": info.get("pages"), "sources": info.get("sources", []),
            "reply": f"عملت {output} ({info.get('pages')} صفحة)."}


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

    F4: execution is exactly-once. The card is claimed atomically
    (``gate.claim_execution`` — hash + validity + not-yet-executed,
    under the card-store lock) before anything is touched, and the
    outcome is recorded (``gate.finish_execution``) after. A second
    call returns ``blocked`` (already executed); an expired or
    hash-mismatched card never deletes.
    """
    card = gate.get_card(card_id)
    if not card:
        raise KeyError(f"no such approval card: {card_id}")
    if card["user_id"] != ctx.user_id:
        raise PermissionError("ISOLATION_VIOLATION: cannot execute another user's card")
    claim = gate.claim_execution(card_id, ctx.user_id)
    if not claim["claimed"]:
        return {"status": "blocked", "deleted": False,
                "reason": claim["reason"]}
    card = claim["card"]
    try:
        rel = Path(str((card.get("args") or {}).get("path", "")))
        _inside_sandbox(ctx, rel.name if rel.is_absolute() else str(rel))
        # The card must name a path inside this user's sandbox.
        base = _sandbox(ctx).resolve()
        target = Path(str((card.get("args") or {}).get("path", ""))).resolve()
        if base not in target.parents and target != base:
            raise ValueError("card path escapes the user workspace")
    except ValueError as exc:
        gate.finish_execution(card_id, False,
                              f"refused before delete: {exc}")
        raise
    if not target.exists():
        gate.finish_execution(card_id, False,
                              f"target not found: {target}")
        return {"status": "not_found", "deleted": False, "path": str(target)}
    try:
        target.unlink()
    except OSError as exc:
        gate.finish_execution(card_id, False, f"unlink failed: {exc}")
        return {"status": "error", "deleted": False,
                "reason": f"unlink failed: {exc}"[:300],
                "path": str(target)}
    gate.finish_execution(card_id, True, f"deleted {target}")
    audit.audit(ctx.user_id, "tool.file_delete-executed",
                {"card": card_id, "path": str(target)})
    return {"status": "ok", "deleted": True, "path": str(target)}


def tool_shell(ctx: SessionContext, cmd: str) -> dict:
    """Shell, classified for real before anything runs (F1 fix).

    ``shell_policy.classify_shell_command`` parses the command and
    decides: ALLOW runs the parsed argv with ``shell=False`` inside
    the sandbox; ASK parks on a ``shell_mutating`` card (nothing
    runs); DENY (secret paths, sudo) is refused outright with no
    card. The old first-token + ``shell=True`` path — which let
    ``find -delete``, ``echo >`` and sandbox escapes through — is gone.
    """
    sandbox = _sandbox(ctx)
    verdict = shell_policy.classify_shell_command(cmd, sandbox)
    decision = verdict["decision"]
    reasons = verdict["reasons"]
    if decision == "DENY":
        audit.audit(ctx.user_id, "tool.shell-blocked",
                    {"cmd": (cmd or "")[:200], "reasons": reasons})
        return {"status": "blocked", "reason": "; ".join(reasons),
                "reasons": reasons, "stdout": "", "stderr": ""}
    if decision == "ASK":
        card = gate.request_approval(
            ctx, "shell_mutating", {"cmd": cmd},
            f"تنفيذ أمر شل ممكن يغيّر حاجة: {cmd} — {'; '.join(reasons)}")
        audit.audit(ctx.user_id, "gate.parked",
                    {"action": "shell_mutating", "card": card["id"]})
        return {"status": "parked", "approval_id": card["id"],
                "reply": gate.parked_reply(card)}
    try:
        r = subprocess.run(verdict["argv"], shell=False,
                           cwd=str(sandbox), capture_output=True,
                           text=True, timeout=10)
    except subprocess.TimeoutExpired:
        return {"status": "error", "stdout": "",
                "stderr": "shell command timed out after 10s"}
    except OSError as exc:
        return {"status": "error", "stdout": "",
                "stderr": str(exc)[:1000]}
    return {"status": "ok" if r.returncode == 0 else "error",
            "stdout": r.stdout[:4000], "stderr": r.stderr[:1000]}


def tool_remember(ctx: SessionContext, key: str, value: str) -> dict:
    # §D-a: a contradicting fact is surfaced, never silently coexisting.
    try:
        from .memory_conflicts import save_with_conflict_check
        out = save_with_conflict_check(ctx, key, value)
        if out.get("status") == "conflict":
            return {"status": "conflict", "key": key,
                    "conflict_id": out.get("conflict_id"),
                    "reply": out.get("message_ar", ""),
                    "detail": out.get("detail") or out}
        return {"status": "ok", "key": key}
    except Exception:
        memory.save_fact(ctx, key, value)
        return {"status": "ok", "key": key}


def tool_recall(ctx: SessionContext, query: str) -> dict:
    return {"status": "ok", "facts": memory.recall(ctx, query)}


# --------------------------------------------------------------------------
# Slice 3.5: phone capabilities (brain knows + drives the app)
# --------------------------------------------------------------------------
def tool_app_capabilities(ctx: SessionContext, device_id: str = "") -> dict:
    """Read-only: what the user's phone can do (registry details)."""
    from . import capabilities
    reg = capabilities.registry()
    return {"status": "ok",
            "details": reg.details(ctx.user_id, device_id or None),
            "summary_ar": reg.summary_ar(ctx.user_id),
            "context": reg.context_block(ctx.user_id)}


def tool_device_tool(ctx: SessionContext, tool_id: str,
                     args: dict | None = None,
                     device_id: str = "") -> dict:
    """Run one phone capability. Gated capabilities park on a card
    (executed only after approval, exactly once); ungated run now.
    Unknown capability / denied permission / offline phone all answer
    honestly in Arabic — never a faked success."""
    from . import capabilities
    args = dict(args or {})
    try:
        rec, cap = capabilities.resolve_capability(
            ctx, tool_id, device_id or None)
    except capabilities.DeviceError as exc:
        return {"status": "error", "error": exc.code, "reply": exc.message_ar}
    err = capabilities._validate_args(cap, args)
    if err:
        return {"status": "error", "error": "missing_args", "reply": err}
    try:
        capabilities.check_runnable(rec, cap)
    except capabilities.DeviceError as exc:
        return {"status": "error", "error": exc.code, "reply": exc.message_ar}
    if cap.get("gated"):
        return capabilities.park_device_tool(ctx, tool_id, args, rec, cap)
    return capabilities.execute_device_tool(
        ctx, tool_id, args, device_id=rec["device_id"])


def execute_approved_device_tool(ctx: SessionContext, card: dict) -> dict:
    """Second half of a gated device tool: the card is approved and
    claimed by card_execution; send the hub call now (direct in the
    hub process, via the request queue elsewhere)."""
    from . import capabilities
    args = card.get("args") or {}
    tool_id = str(args.get("tool_id") or "")
    tool_args = args.get("args") if isinstance(args.get("args"), dict) else {}
    return capabilities.execute_device_tool(
        ctx, tool_id, tool_args,
        device_id=str(args.get("device_id") or "") or None,
        approved_card_id=str(card.get("id") or ""))


def tool_open_screen(ctx: SessionContext, screen_id: str,
                     device_id: str = "") -> dict:
    """Open one app screen on the phone (navigation: logged, ungated)."""
    from . import capabilities
    return capabilities.execute_open_screen(
        ctx, screen_id, device_id or None)


def _hub_cancelled(ctx: SessionContext) -> bool:
    """Slice 3: a hub `stop` cancels the run between tool steps.

    No-op unless the hub client registered this (user, session) run —
    WhatsApp/Telegram turns never register, so their behavior is
    unchanged."""
    try:
        from . import hub_client
        return hub_client.is_cancelled(ctx.user_id, ctx.session_id)
    except Exception:  # noqa: BLE001 — the hook must never break a tool
        return False


def _hub_progress(ctx: SessionContext, name: str, phase: str,
                  ok=None, summary: str = "") -> None:
    """Slice 3: stream tool/tool_result events to the asking phone."""
    try:
        from . import hub_client
        hub_client.progress(ctx.user_id, ctx.session_id, name, phase,
                            ok, summary)
    except Exception:  # noqa: BLE001 — progress must never break a tool
        pass


def call(ctx: SessionContext, name: str, **kwargs) -> dict:
    """The single funnel: isolation -> gate classification -> execute."""
    if name not in REGISTRY:
        raise KeyError(f"unknown tool: {name}")
    isolation.check(ctx, ctx.user_id)
    if _hub_cancelled(ctx):
        return {"status": "cancelled",
                "reply": "اتوقفت المهمة قبل ما تكمل."}
    _hub_progress(ctx, name, "tool")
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
        # device_tool (Slice 3.5) enforces its per-capability gate
        # inside its tool function, like shell.
        if name in ("file_delete", "shell", "shell_mutating", "device_tool"):
            result = REGISTRY[name]["fn"](ctx, **kwargs)
            _hub_progress(ctx, name, "tool_result",
                          ok=result.get("status") == "ok",
                          summary=("مستني موافقة" if result.get("status") == "parked"
                                   else ""))
            return result
        card = gate.request_approval(ctx, name, kwargs, f"إجراء {name} محتاج موافقة")
        _hub_progress(ctx, name, "tool_result", ok=False, summary="مستني موافقة")
        return {"status": "parked", "approval_id": card["id"],
                "reply": gate.parked_reply(card)}
    started = time.perf_counter()
    result = REGISTRY[name]["fn"](ctx, **kwargs)
    _hub_progress(ctx, name, "tool_result", ok=result.get("status") == "ok")
    audit.audit(ctx.user_id, "tool.call",
                {"tool": name, "wall_ms": int((time.perf_counter() - started) * 1000)})
    return result


def register_all() -> None:
    for name, module, desc, fn in [
        ("file_find", "tools", "find files by name", tool_file_find),
        ("file_read", "tools", "read a file in own workspace", tool_file_read),
        ("file_write", "tools", "probe-verified write in own workspace", tool_file_write),
        ("file_delete", "tools", "delete (ALWAYS gated)", tool_file_delete),
        ("make_pdf", "tools", "combine sandbox files into one PDF", tool_make_pdf),
        ("shell", "tools", "shell, read-only free / mutating gated", tool_shell),
        ("remember", "tools", "save a fact for this user", tool_remember),
        ("recall", "tools", "recall this user's facts", tool_recall),
        ("app_capabilities", "capabilities",
         "what the user's phone app can do (read-only)", tool_app_capabilities),
        ("device_tool", "capabilities",
         "run a phone capability (gated ones park on a card)", tool_device_tool),
        ("open_screen", "capabilities",
         "open an app screen on the phone", tool_open_screen),
    ]:
        if name not in REGISTRY:
            register(name, module, desc, fn)


register_all()

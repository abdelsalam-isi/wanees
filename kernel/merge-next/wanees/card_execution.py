"""Approved-card execution — the second half of the approval gate.

``gate.decide`` records the human decision; this module is what runs
AFTER an approval, exactly once per card. It is the single executor
shared by the WhatsApp card-reply handler (``card_replies``) and the
dashboard approve route, so both doors execute identically.

Exactly-once contract (security track, gate.py): when
``gate.claim_execution(card_id, user_id)`` exists it is the atomic
claim and ``gate.finish_execution(card_id, ok, summary)`` records the
outcome. Until that lands, the local fallback below claims via card
fields (``execution_status`` / ``executed_at``) in the same card
store, keeping ``status == "approved"`` so existing executors
(``tools.execute_approved_delete``) still pass their own checks.
The coordinator reconciles the fallback away once the gate claim is
live; the public surface (``execute_card``) does not change.

Dispatch by card action:
- ``file_delete``    -> ``tools.execute_approved_delete``. When the
  gate claim exists, that executor is left to claim itself (no
  double-claim here); a post-hoc marker check records the finish if
  it left none. In fallback mode the claim is taken here first.
- ``delegate_hermes`` -> ``sentinel_gate.approve_delegation`` stores
  the conversation grant, then the claim, then
  ``delegate.delegate_hermes(..., gate_checked=False)`` — the grant
  should ALLOW; a re-park is reported honestly as ``parked``.
- ``shell_mutating`` -> only through ``shell_policy`` classification:
  DENY (secret/sudo/path-escape) refuses; otherwise argv runs with
  ``shell=False`` in the user sandbox, 30 s timeout. No policy
  module = refuse (fail closed).
- ``external_send`` / ``publish`` / ``spend`` / ``password_change`` /
  unknown -> ``unsupported``: no executor is wired, nothing is sent
  or spent, and success is never faked.

Returns ``{status, card_id, action, detail}`` (+ executor extras).
Statuses: executed | blocked | expired | parked | refused |
unsupported | not_found | error. Foreign cards raise
``PermissionError`` (isolation hard stop).
"""
from __future__ import annotations

import shlex
import subprocess
import time
from pathlib import Path

from . import audit, gate, grants, isolation, tools
from .isolation import SessionContext

UNSUPPORTED_ACTIONS = {"external_send", "publish", "spend", "password_change"}
_CLAIMED_MARKERS = {"executing", "claimed", "executed", "done", "completed",
                    "failed", "unsupported", "parked", "refused"}


def _now() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())


def _marker(card: dict) -> str | None:
    m = card.get("execution_status")
    if m:
        return str(m)
    ex = card.get("execution")
    if isinstance(ex, dict) and ex.get("status"):
        return str(ex["status"])
    if card.get("executed_at"):
        return "executed"
    return None


def _already_claimed(card: dict) -> bool:
    m = _marker(card)
    return bool(m) and m.lower() in _CLAIMED_MARKERS


# ------------------------------------------------------------------ claim
def _fallback_claim(card_id: str, user_id: str) -> tuple[bool, dict | None, str]:
    """Claim via card fields until gate.claim_execution lands."""
    cards = gate._load()
    card = cards.get(card_id)
    if not card:
        return False, None, "no such approval card"
    if card["user_id"] != user_id:
        raise PermissionError(
            "ISOLATION_VIOLATION: cannot execute another user's card")
    if card.get("status") != "approved":
        return False, card, f"card is {card.get('status')}, not approved"
    if _already_claimed(card):
        return False, card, f"card already claimed/executed ({_marker(card)})"
    card["execution_status"] = "executing"
    card["execution_claimed_at"] = _now()
    gate._save(cards)
    return True, dict(card), ""


def _claim(ctx: SessionContext, card_id: str) -> tuple[bool, dict | None, str]:
    """Exactly-once claim. Returns (claimed, card, blocked_detail)."""
    claim_fn = getattr(gate, "claim_execution", None)
    if claim_fn is None:
        return _fallback_claim(card_id, ctx.user_id)
    try:
        out = claim_fn(card_id, ctx.user_id)
    except PermissionError:
        raise
    except Exception as exc:  # noqa: BLE001 — a refused claim is a block
        return False, gate.get_card(card_id), f"claim refused: {exc}"
    if isinstance(out, dict):
        if out.get("id") == card_id and out.get("status") in (
                "approved", "executing"):
            return True, out, ""
        if out.get("status") in ("blocked", "expired", "denied") or \
                _already_claimed(out):
            return False, out, str(out.get("detail") or out.get("reason")
                                   or "claim blocked (already executed?)")
        if out.get("id") == card_id:
            return True, out, ""
        return False, out, "claim blocked"
    if out is True:
        return True, gate.get_card(card_id), ""
    return False, gate.get_card(card_id), "claim blocked"


def _finish(ctx: SessionContext, card_id: str, ok: bool, summary: str) -> None:
    finish_fn = getattr(gate, "finish_execution", None)
    if finish_fn is not None:
        try:
            finish_fn(card_id, ok, summary)
            return
        except TypeError:
            try:
                finish_fn(card_id, ok=ok, summary=summary)
                return
            except Exception:  # noqa: BLE001 — fall through to fields
                pass
        except Exception:  # noqa: BLE001 — fall through to fields
            pass
    cards = gate._load()
    card = cards.get(card_id)
    if card is None:
        return
    card["execution_status"] = "executed" if ok else "failed"
    card["executed_at"] = _now()
    card["execution_summary"] = summary[:500]
    gate._save(cards)


def _result(status: str, card: dict, detail: str, **extra) -> dict:
    out = {"status": status, "card_id": card.get("id"),
           "action": card.get("action"), "detail": detail}
    out.update(extra)
    return out


# -------------------------------------------------------------- executors
def _exec_file_delete(ctx: SessionContext, card: dict) -> dict:
    card_id = card["id"]
    gate_claims = getattr(gate, "claim_execution", None) is not None
    if not gate_claims:
        # Fallback mode: claim here first (status stays "approved", so
        # execute_approved_delete's own check still passes).
        claimed, claimed_card, why = _claim(ctx, card_id)
        if not claimed:
            return _result("blocked", card, why or "already executed")
        card = claimed_card or card
    try:
        r = tools.execute_approved_delete(ctx, card_id)
    except PermissionError:
        raise
    except Exception as exc:  # noqa: BLE001 — surfaced, never faked
        _finish(ctx, card_id, False, f"file_delete error: {exc}")
        return _result("error", card, f"الحذف فشل: {exc}")
    status = r.get("status", "")
    name = Path(str(r.get("path", ""))).name or "الملف"
    if status == "ok" and r.get("deleted"):
        detail = f"اتحذف الملف {name}"
        _ensure_finished(ctx, card_id, True, detail)
        return _result("executed", card, detail, path=r.get("path", ""),
                       deleted=True)
    if status == "not_found":
        detail = f"الملف {name} مش موجود أصلًا، فمفيش حاجة اتحذفت"
        _ensure_finished(ctx, card_id, True, detail)
        return _result("not_found", card, detail, deleted=False)
    # blocked (already claimed/executed inside the executor, or the
    # card stopped being approved): never executed late.
    return _result("blocked", card,
                   r.get("reason", "التنفيذ اتمنع — الكارت مش معتمد للتنفيذ"),
                   deleted=False)


def _ensure_finished(ctx: SessionContext, card_id: str, ok: bool,
                     summary: str) -> None:
    """Record the finish if the executor left no execution marker.

    With a gate claim, ``execute_approved_delete`` claims itself; if
    it already marked the card, this is a no-op. If it did not, claim
    + finish here so a second ``execute_card`` blocks instead of
    re-running. (The atomic claim inside the executor, once wired,
    is what closes the concurrent race; this is the record-keeper.)
    """
    card = gate.get_card(card_id) or {}
    marker = _marker(card)
    if marker and marker.lower() in ("executed", "done", "completed",
                                     "failed"):
        return
    if getattr(gate, "claim_execution", None) is not None and not marker:
        claimed, _, _ = _claim(ctx, card_id)
        if not claimed:
            card = gate.get_card(card_id) or {}
            if _marker(card) and _marker(card).lower() in (
                    "executed", "done", "completed", "failed"):
                return
    _finish(ctx, card_id, ok, summary)


def _exec_delegate(ctx: SessionContext, card: dict) -> dict:
    from . import delegate, sentinel_gate

    card_id = card["id"]
    task = str((card.get("args") or {}).get("task", ""))
    # Grant first, claim second: approve_delegation decides + stores
    # the conversation grant; storing it before the claim keeps the
    # grant intact even if a claim implementation moves the card out
    # of "approved". The claim still guards the actual delegate run.
    grant_note = ""
    try:
        approved = sentinel_gate.approve_delegation(
            card_id, ctx.user_id, scope="conversation",
            session_id=ctx.session_id)
        grant_note = approved.get("note", "")
        if not approved.get("grant"):
            # Already-approved card (decided by the reply handler or
            # dashboard first): store the grant directly so the
            # delegation below is covered.
            key = (card.get("args") or {}).get("grant_key") or \
                sentinel_gate._grant_key(task)
            grants.grant(ctx.user_id, key, "conversation",
                         session_id=ctx.session_id)
            grant_note = f"grant {key} (conversation) stored"
    except Exception as exc:  # noqa: BLE001 — reported, then claim decides
        grant_note = f"approve_delegation failed: {exc}"
    claimed, claimed_card, why = _claim(ctx, card_id)
    if not claimed:
        return _result("blocked", card, why or "already executed",
                       grant_note=grant_note)
    card = claimed_card or card
    r = delegate.delegate_hermes(ctx, task=task, gate_checked=False)
    rstatus = r.get("status", "")
    text = (r.get("resultText") or "").strip()
    if rstatus == "done":
        _finish(ctx, card_id, True, text[:500] or "delegation done")
        return _result("executed", card, text or "المهمة اتنفذت",
                       grant_note=grant_note, delegate_status=rstatus)
    if rstatus == "parked":
        _finish(ctx, card_id, False, "delegation re-parked on a new card")
        return _result("parked", card,
                       text or "التنفيذ وقف على موافقة جديدة",
                       grant_note=grant_note, delegate_status=rstatus,
                       approval_id=r.get("approval_id", ""))
    _finish(ctx, card_id, False,
            f"delegation ended {rstatus}: {r.get('note', '')}"[:500])
    return _result("refused" if rstatus in ("refused", "blocked") else "error",
                   card, text or r.get("note", "التفويض ما كملش"),
                   grant_note=grant_note, delegate_status=rstatus)


def _shell_classify(cmd: str, argv: list[str]) -> tuple[str, str]:
    """(decision, reason) from shell_policy; DENY when unavailable."""
    try:
        from . import shell_policy
    except ImportError:
        return "DENY", "shell_policy module absent — fail closed, nothing ran"
    fn = None
    for name in ("classify_command", "classify", "evaluate",
                 "check_command", "assess", "decide"):
        fn = getattr(shell_policy, name, None)
        if callable(fn):
            break
    if fn is None:
        return "DENY", "shell_policy has no classifier — fail closed"
    try:
        out = fn(cmd)
    except TypeError:
        try:
            out = fn(argv)
        except Exception as exc:  # noqa: BLE001
            return "DENY", f"shell_policy classifier failed: {exc}"
    except Exception as exc:  # noqa: BLE001
        return "DENY", f"shell_policy classifier failed: {exc}"
    decision, reason = "", ""
    if isinstance(out, str):
        decision = out
    elif isinstance(out, dict):
        decision = str(out.get("decision") or out.get("status")
                       or out.get("verdict") or "")
        reason = str(out.get("reason") or out.get("note") or "")
        if out.get("path_escape") or out.get("escape"):
            return "DENY", reason or "path escapes the sandbox"
    else:
        decision = str(getattr(out, "decision", "")
                       or getattr(out, "status", ""))
        reason = str(getattr(out, "reason", "") or "")
    d = decision.strip().upper()
    if d in ("DENY", "BLOCK", "BLOCKED", "REFUSE", "REFUSED"):
        return "DENY", reason or "shell_policy denied the command"
    if d in ("ALLOW", "ALLOWED", "OK"):
        return "ALLOW", reason
    if d in ("ASK", "ASK_USER", "CONFIRM"):
        return "ASK", reason  # the approved card is the consent
    return "DENY", reason or f"unrecognised shell_policy decision {decision!r}"


def _exec_shell(ctx: SessionContext, card: dict) -> dict:
    card_id = card["id"]
    args = card.get("args") or {}
    cmd = str(args.get("cmd") or args.get("command") or "")
    argv_in = args.get("argv")
    claimed, claimed_card, why = _claim(ctx, card_id)
    if not claimed:
        return _result("blocked", card, why or "already executed")
    card = claimed_card or card
    if isinstance(argv_in, list) and argv_in:
        argv = [str(a) for a in argv_in]
        cmd = cmd or " ".join(argv)
    else:
        try:
            argv = shlex.split(cmd)
        except ValueError as exc:
            _finish(ctx, card_id, False, f"unparsable shell command: {exc}")
            return _result("refused", card, "الأمر مش قابل للتنفيذ بأمان")
    if not argv:
        _finish(ctx, card_id, False, "empty shell command")
        return _result("refused", card, "الأمر فاضي — مفيش حاجة اتنفذت")
    if any(ch in cmd for ch in (";", "&", "|", ">", "<", "`", "\n")
           ) or "$(" in cmd:
        _finish(ctx, card_id, False, "shell metacharacters refused")
        return _result("refused", card,
                       "الأمر فيه رموز شل مركّبة — اترفض ومفيش حاجة اتنفذت")
    decision, reason = _shell_classify(cmd, argv)
    if decision == "DENY":
        _finish(ctx, card_id, False, f"shell_policy DENY: {reason}")
        return _result("refused", card,
                       f"الأمر اترفض قبل التنفيذ: {reason}")
    sandbox = isolation.user_workspace(ctx).resolve()
    if "/" in argv[0]:
        _finish(ctx, card_id, False, "argv[0] with path refused")
        return _result("refused", card,
                       "الأمر لازم يكون اسم برنامج بسيط — اترفض")
    for tok in argv[1:]:
        value = tok.split("=", 1)[-1] if tok.startswith("-") and "=" in tok else tok
        if tok.startswith("-") and "=" not in tok:
            continue
        if "/" in value or value in ("..", ".") or value.startswith("~"):
            target = Path(value) if value.startswith("/") else (sandbox / value)
            resolved = target.resolve()
            if sandbox not in resolved.parents and resolved != sandbox:
                _finish(ctx, card_id, False,
                        f"path escape refused: {value}")
                return _result("refused", card,
                               "الأمر بيحاول يوصل لبره مساحة شغلك — اترفض")
    try:
        r = subprocess.run(
            argv, shell=False, cwd=str(sandbox), capture_output=True,
            text=True, timeout=30,
            env={"PATH": "/usr/bin:/bin", "HOME": str(sandbox)})
    except subprocess.TimeoutExpired:
        _finish(ctx, card_id, False, "shell command timed out (30s)")
        return _result("error", card, "الأمر خد أكتر من 30 ثانية واتوقف")
    except Exception as exc:  # noqa: BLE001
        _finish(ctx, card_id, False, f"shell run failed: {exc}")
        return _result("error", card, f"الأمر فشل: {exc}")
    out_text = (r.stdout or "").strip()[:1000]
    err_text = (r.stderr or "").strip()[:500]
    if r.returncode == 0:
        detail = out_text or "الأمر اتنفذ"
        _finish(ctx, card_id, True, detail[:500])
        return _result("executed", card, detail, returncode=0)
    _finish(ctx, card_id, False, f"exit {r.returncode}: {err_text}"[:500])
    return _result("error", card,
                   err_text or f"الأمر انتهى بخطأ ({r.returncode})",
                   returncode=r.returncode)


def _exec_device_tool(ctx: SessionContext, card: dict) -> dict:
    """Slice 3.5: an approved gated phone capability. Claim exactly
    once, then send the hub call (direct in the hub process, via the
    device request queue elsewhere). A phone that went offline or
    lost the permission since approval fails honestly."""
    card_id = card["id"]
    claimed, claimed_card, why = _claim(ctx, card_id)
    if not claimed:
        return _result("blocked", card, why or "already executed")
    # the claim result mirrors id/status only; the real card (with
    # args) rides under claim["card"] — never execute from the mirror
    card = (claimed_card or {}).get("card") or card
    try:
        r = tools.execute_approved_device_tool(ctx, card)
    except PermissionError:
        raise
    except Exception as exc:  # noqa: BLE001 — surfaced, never faked
        _finish(ctx, card_id, False, f"device_tool error: {exc}")
        return _result("error", card, f"التنفيذ على الموبايل فشل: {exc}")
    detail = str(r.get("reply") or "")
    if r.get("status") == "ok":
        _finish(ctx, card_id, True, detail[:500] or "device tool executed")
        return _result("executed", card, detail or "اتنفذ على الموبايل",
                       data=r.get("data"))
    _finish(ctx, card_id, False, detail[:500] or "device tool failed")
    return _result("error", card,
                   detail or "التنفيذ على الموبايل فشل",
                   error=r.get("error", ""))


# ------------------------------------------------------------------ entry
def execute_card(ctx: SessionContext, card_id: str) -> dict:
    """Execute one APPROVED card exactly once. See module docstring."""
    card = gate.get_card(card_id)
    if card is None:
        return {"status": "blocked", "card_id": card_id, "action": None,
                "detail": "no such approval card — nothing executed"}
    if card.get("user_id") != ctx.user_id:
        raise PermissionError(
            "ISOLATION_VIOLATION: cannot execute another user's card")
    if _already_claimed(card):
        return _result("blocked", card,
                       f"الكارت متنفذ/محجوز قبل كده ({_marker(card)}) — "
                       "مش هيتنفذ تاني")
    status = card.get("status")
    if status == "expired":
        return _result("expired", card,
                       "الكارت انتهت صلاحيته — مش هيتنفذ متأخر أبدًا")
    if status != "approved":
        return _result("blocked", card,
                       f"الكارت حالته {status} مش approved — مفيش حاجة اتنفذت")
    action = card.get("action", "")
    if action == "file_delete":
        out = _exec_file_delete(ctx, card)
    elif action == "delegate_hermes":
        out = _exec_delegate(ctx, card)
    elif action == "shell_mutating":
        out = _exec_shell(ctx, card)
    elif action == "device_tool":
        out = _exec_device_tool(ctx, card)
    else:
        claimed, claimed_card, why = _claim(ctx, card_id)
        if not claimed:
            out = _result("blocked", card, why or "already executed")
        else:
            _finish(ctx, card_id, False,
                    f"unsupported action {action}: no executor wired")
            out = _result(
                "unsupported", claimed_card or card,
                f"تنفيذ «{action}» لسه مش مربوط — مفيش حاجة اتبعتت "
                "ولا اتصرفت ولا اتنشرت")
    audit.audit(ctx.user_id, "card.execution",
                {"card_id": card_id, "action": action,
                 "status": out.get("status", ""),
                 "detail": str(out.get("detail", ""))[:300]})
    return out

"""Sentinel gate for the delegation call — slice 1 (merge plan §4b).

The one new gated step in the wrapping shape: ``delegate_hermes`` is a
tool in the main loop's registry, declared ``sensitive``. The REAL
nanoMuse Sentinel policy decides it — ``nanomuse/sentinel/policy.py``
``Policy.evaluate()`` with a ``sensitive`` assessment — exactly like any
other sensitive call (plan §4b: ASK in ``ask`` mode unless a grant
covers it). Slice 1 has no standing grants yet (grant scopes per task
type are slice 2), so a delegation asks first; the card shows the task
text, the allowlist and the budget — never a blank "let Hermes work".

If the real nanoMuse package cannot be imported (e.g. the system
python, not the nanoMuse venv), the fallback applies the same rule
directly — sensitive tool in ask mode asks — and says so in the result.
The fallback is weaker (no rule/taint evaluation) and is labelled as
such; the live proof runs in the nanoMuse venv, where the real policy
is the engine.

The gate decides; it never executes. On ASK the caller must get the
user's decision on the card (``gate.decide``) before publishing any
``hermes.delegate-requested`` event. On DENY nothing runs.
"""

from __future__ import annotations

import sys
from pathlib import Path

from . import config, delegation, gate, grants, policy as wanees_policy, taint
from .isolation import SessionContext

_TOOL = "delegate_hermes"

# --- Plan §10 Q6 — DECIDED in slice 2 (owner full delegation, exams) ----
# ``ask`` is the default for chat (user-facing turns); ``auto`` is the
# default for background passes (scheduler / daemon / goal passes) — the
# plan's own framing, confirmed here. Safety conditions that hold in
# BOTH modes (expert input + plan §4d steps 5–6):
#   * tainted conversation + egress outside the allowlist -> ASK, always
#     (auto cannot wave it through);
#   * warning calls (rm -rf, sudo, curl|sh, env reads) escalate ALLOW to
#     ASK; a standing grant never covers a warning call;
#   * money is asked every time; no remembered approval for money;
#   * unattended (no user present) + consequential action -> DENY with a
#     Feed card, never auto-allow; a delegation in unattended mode needs
#     a standing grant covering its key or it is denied with a note.
# A grant covering the delegation key (delegate_hermes:code /
# delegate_hermes:research, scope once|conversation|session|24h|always)
# is what lets a repeat delegation run without a fresh card.
MODE_CHAT = "ask"
MODE_BACKGROUND = "auto"


def _ensure_nanomuse_on_path() -> None:
    """Make the REAL nanoMuse tree importable from any cwd.

    The main host runs from the merge tree, not from the trial tree, so
    ``import nanomuse`` needs the trial tree on ``sys.path`` (read-only
    reference by path — the tree itself is never edited). No-op when the
    package is already importable (e.g. cwd is the trial tree).
    """
    try:
        import nanomuse  # noqa: F401
        return
    except ImportError:
        pass
    tree = Path(config.NANOMUSE_TREE)
    if (tree / "nanomuse" / "__init__.py").exists() and str(tree) not in sys.path:
        sys.path.insert(0, str(tree))


def real_nanomuse_available() -> dict:
    """What of the real nanoMuse loop is importable here (no execution).

    Returns ``policy`` (real Sentinel Policy usable), ``agent`` (real
    ``MuseAgent.run`` importable) and a short detail string. The live
    proof runs this in the nanoMuse venv, where both are True.
    """
    out = {"policy": False, "agent": False, "detail": ""}
    _ensure_nanomuse_on_path()
    try:
        from nanomuse.sentinel.policy import Policy  # noqa: F401
        from nanomuse.tools.base import CallAssessment  # noqa: F401
        out["policy"] = True
    except Exception as exc:  # noqa: BLE001 — import failure is a fact, not a crash
        out["detail"] = f"policy import failed: {type(exc).__name__}"
        return out
    try:
        import inspect

        from nanomuse.agent.core import MuseAgent

        out["agent"] = inspect.iscoroutinefunction(getattr(MuseAgent, "run", None))
        if not out["agent"]:
            out["detail"] = "MuseAgent.run is not an async function"
    except Exception as exc:  # noqa: BLE001
        out["detail"] = f"agent import failed: {type(exc).__name__}"
    return out


def _real_policy_decision(task: str, context_files: list[str] | None):
    """Ask the REAL nanoMuse Policy. Returns (decision, reasons, engine).

    Raises ImportError when the real package is unavailable.
    """
    _ensure_nanomuse_on_path()
    from nanomuse.config import SentinelSettings
    from nanomuse.schema import RiskLevel
    from nanomuse.sentinel.policy import Decision, Policy
    from nanomuse.tools.base import CallAssessment

    settings = SentinelSettings(
        mode="ask",
        always_ask_tools=["delegate_hermes", "send_email", "shell"],
        deny_tools=[],
    )
    policy = Policy(settings)
    assessment = CallAssessment(
        risk=RiskLevel.SENSITIVE,
        reads_private_data=bool(context_files),
        summary=f"delegate task to Hermes: {(task or '')[:120]}",
        target=_grant_key(task),
    )
    result = policy.evaluate(
        _TOOL,
        {"task": (task or "")[:200],
         "allowlist": ",".join(delegation.SLICE1_ALLOWLIST)},
        assessment,
    )
    return result.decision.value, list(result.reasons), "nanomuse-policy"


def _grant_key(task: str) -> str:
    low = (task or "").lower()
    if any(w in low for w in ("code", "كود", "ملف", "file", "debug", "test", "اختبار")):
        return "delegate_hermes:code"
    return "delegate_hermes:research"


def approve_delegation(card_id: str, user_id: str, scope: str = "conversation",
                       session_id: str | None = None) -> dict:
    """Decide a delegation card AND store the grant in one act.

    Approving a card with a scope (default ``conversation``) stores a
    standing grant for the card's grant key, so the next delegation of
    the same kind runs without a fresh card (R6 approval-fatigue
    mitigation). Denying stores nothing. An expired card can never be
    approved late (``gate.decide`` enforces that) — and no grant is
    stored for it.
    """
    card = gate.get_card(card_id)
    if not card:
        raise KeyError(f"no such approval card: {card_id}")
    decided = gate.decide(card_id, "approved", by_user_id=user_id)
    if decided["status"] != "approved":
        return {"card": decided, "grant": None,
                "note": "card was not approved — no grant stored"}
    key = (card.get("args") or {}).get("grant_key") or _grant_key(
        (card.get("args") or {}).get("task", ""))
    stored = grants.grant(user_id, key, scope,
                          session_id=session_id or card.get("session_id"))
    return {"card": decided, "grant": stored,
            "note": f"grant {key} ({scope}) stored"}


def guard_delegation(ctx: SessionContext, task: str,
                     context_files: list[str] | None = None,
                     trigger: str = "user",
                     mode: str | None = None) -> dict:
    """Gate one delegation call. Returns decision + card (if ASK).

    ``trigger`` is the B1 card trigger (``user`` by default — since F4
    user cards expire after their validity, default 900 s; unattended
    triggers expire on the B1 span, see ``approval_expiry``).
    Consequential tasks are flagged in the reason
    so the card shows WHY this delegation needs approval.

    Slice-2 order (plan §4b + §4d + Q6 decision):
    1. a standing grant covering the delegation key -> ALLOW (unless the
       task text carries a warning pattern — grants never cover those;
       money is never grant-covered either, and a DENY-classified
       task — secret read, sudo — is refused before grants);
    2. unattended trigger + consequential task + no grant -> DENY with
       a Feed note (never auto-allow);
    3. tainted conversation + context files (private data) -> ASK even
       in ``auto`` mode (taint cannot be waved through);
    4. otherwise the real nanoMuse Policy decides (sensitive in ask
       mode asks). F3 fix: auto mode waves that ASK to ALLOW **only**
       when ``wanees/policy.py`` classifies the task SAFE — plain
       ``rm`` and undeclared-risk work stay ASK in auto.
    ``mode`` defaults to ``ask`` for user chat, ``auto`` for unattended
    background triggers.
    """
    consequential = delegation.is_consequential(task)
    grant_key = _grant_key(task)
    warning = taint.has_warning(task)
    classification = wanees_policy.classify_delegate_task(task)
    money = wanees_policy.is_money_task(task)
    if mode is None:
        mode = MODE_BACKGROUND if trigger != "user" else MODE_CHAT
    # 0. DENY-classified tasks (secret-path reads, sudo, catastrophic
    # commands) are refused outright — no grant, no card, no run.
    if classification["decision"] == "DENY":
        return {"decision": "DENY", "engine": "wanees-policy",
                "reasons": classification["reasons"],
                "grant_key": grant_key, "consequential": consequential,
                "classification": classification, "card": None}
    # 1. Standing grant (never for warning calls, never for money).
    if not warning and not money:
        covered = grants.covers(ctx.user_id, grant_key, ctx.session_id)
        if covered:
            return {"decision": "ALLOW", "engine": "grant-store",
                    "reasons": [f"standing grant {grant_key} "
                                f"({covered['scope']}) covers this delegation"],
                    "grant_key": grant_key, "consequential": consequential,
                    "classification": classification, "card": None}
    # 2. Unattended + consequential + no grant -> DENY with a note.
    if trigger != "user" and consequential:
        return {"decision": "DENY", "engine": "unattended-rule",
                "reasons": ["unattended delegation of a consequential task "
                            "with no standing grant: denied, card left in "
                            "the Feed — never auto-allowed"],
                "grant_key": grant_key, "consequential": consequential,
                "classification": classification, "card": None}
    # 3. Taint: private data in this conversation -> ASK in every mode.
    tainted = taint.is_tainted(ctx.user_id, ctx.session_id)
    if tainted and context_files:
        card = gate.request_approval(
            ctx, _TOOL,
            {"task": (task or "")[:500],
             "allowlist": delegation.SLICE1_ALLOWLIST,
             "grant_key": grant_key},
            "تفويض مهمة لـ Hermes — المحادثة فيها بيانات خاصة (tainted)، "
            "فالموافقة لازمة حتى في الوضع التلقائي.",
            trigger=trigger)
        return {"decision": "ASK", "engine": "taint-rule",
                "reasons": ["conversation tainted + context files attached: "
                            "ask in every mode"],
                "grant_key": grant_key, "consequential": consequential,
                "classification": classification, "card": card}
    try:
        decision, reasons, engine = _real_policy_decision(task, context_files)
    except Exception:
        # Fallback: the same rule the real policy applies to a sensitive
        # tool in ask mode — ASK. Labelled, not silent.
        decision, reasons, engine = (
            "ask",
            ["fallback: real nanoMuse Policy unavailable here; "
             "sensitive tool in ask mode asks"],
            "fallback-local",
        )
    # 4b. Auto mode (F3 fix): wave the Policy ASK to ALLOW only when
    # the Wanees policy classifies the task SAFE (genuinely read-only
    # research/summary/confined reads). Plain `rm`, write-capable,
    # egress, money and undeclared-risk tasks classify ASK and keep
    # their card in auto mode — the old wave (any non-consequential,
    # non-warning task) let always-ask shell through.
    if (mode == "auto" and decision == "ask" and not warning
            and classification["decision"] == "SAFE"):
        decision, engine = "allow", engine + "+auto-mode-safe"
        reasons = reasons + ["auto mode (background pass): task "
                             "classified SAFE (read-only), non-warning, "
                             "untainted — allowed"]
    out = {
        "decision": decision.upper(),
        "engine": engine,
        "reasons": reasons,
        "grant_key": grant_key,
        "consequential": consequential,
        "classification": classification,
        "card": None,
    }
    if decision == "ask":
        reason = (
            "تفويض مهمة لـ Hermes: " + (task or "")[:200]
            + f" — الأدوات المسموحة: {', '.join(delegation.SLICE1_ALLOWLIST)}"
            + (" — المهمة فيها إجراء مؤثر (حذف/إرسال/نشر/دفع)، فالموافقة "
               "لازمة قبل ما أي حاجة تشتغل." if consequential else "")
        )
        card = gate.request_approval(
            ctx, _TOOL,
            {"task": (task or "")[:500],
             "allowlist": delegation.SLICE1_ALLOWLIST,
             "grant_key": out["grant_key"]},
            reason, trigger=trigger)
        out["card"] = card
    return out

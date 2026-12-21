"""Approval gate — holds before publish / delete / spend / external send.

Semantics (from the merge plan §4, rebuilt clean-room — no Hermes or
nanoMuse code copied): every tool call is classified first. Destructive,
publishing, spending or externally-sending actions are NEVER executed
silently: the turn parks, a card is stored, and the action waits for an
explicit human decision. Deny or expiry means never executed late — the
loop must re-request. Pending cards are marked expired on restart.
"""
from __future__ import annotations

import json
import time
import uuid
from pathlib import Path

from . import approval_expiry, config
from .isolation import SessionContext

# Actions that ALWAYS need approval, whatever the mode. (Hermes' failure
# was pattern-scoped gating: plain `rm important.txt` matched no pattern
# and ran ungated. Here the gate is ACTION-scoped: the act itself asks.)
ALWAYS_ASK = {"file_delete", "publish", "spend", "external_send",
              "shell_mutating", "password_change"}
# Read-only / own-workspace writes run without a card.
ALLOW = {"file_find", "file_read", "file_write_own", "remember", "recall",
         "schedule", "delegate_hermes", "study"}


def _store_path() -> Path:
    p = config.DATA_DIR / "approvals"
    p.mkdir(parents=True, exist_ok=True)
    return p / "cards.json"


def _load() -> dict:
    p = _store_path()
    if not p.exists():
        return {}
    return json.loads(p.read_text(encoding="utf-8"))


def _save(cards: dict) -> None:
    _store_path().write_text(json.dumps(cards, ensure_ascii=False, indent=2),
                             encoding="utf-8")


def classify(action: str) -> str:
    if action in ALWAYS_ASK:
        return "ASK"
    if action in ALLOW:
        return "ALLOW"
    return "ASK"  # unknown action: fail closed, ask


def _fmt(epoch: float | None) -> str | None:
    if epoch is None:
        return None
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(epoch))


def _parse(exp: str | None) -> float | None:
    if not exp:
        return None
    try:
        return time.mktime(time.strptime(exp, "%Y-%m-%dT%H:%M:%SZ"))
    except (ValueError, TypeError):
        return None


def request_approval(ctx: SessionContext, action: str, args: dict,
                     reason: str, trigger: str = "user") -> dict:
    """Park the action. Returns the card; nothing is executed.

    Borrow B1 (trigger-scoped expiry): ``trigger`` decides the expiry.
    Unattended triggers (routine / webhook / bot_message / spawn /
    tickets) expire unanswered after the configured span (default
    30 min); user-chat cards (``user``) stay open until answered —
    ``expires_at`` is None. An expired card is never executed late and
    never re-asked (no re-ask loop).
    """
    cards = _load()
    card_id = "appr-" + uuid.uuid4().hex[:12]
    now = time.time()
    # B1: the configured span comes from the environment (live read in
    # approval_expiry; config.UNATTENDED_APPROVAL_EXPIRE_MS is the
    # default). User-chat cards return None (stay open) regardless.
    expires_epoch = approval_expiry.card_expires_at(trigger, now)
    card = {"id": card_id, "user_id": ctx.user_id, "session_id": ctx.session_id,
            "action": action, "args": args, "reason": reason,
            "trigger": trigger,
            "status": "pending",
            "created_at": _fmt(now),
            "expires_at": _fmt(expires_epoch)}
    cards[card_id] = card
    _save(cards)
    return card


def decide(card_id: str, decision: str, by_user_id: str) -> dict:
    """decision: approved | denied. Only the card's owner may decide it.

    An expired card can never be approved late: deciding one returns it
    with status ``expired`` and nothing executes.
    """
    cards = _load()
    card = cards.get(card_id)
    if not card:
        raise KeyError(f"no such approval card: {card_id}")
    if card["user_id"] != by_user_id:
        raise PermissionError("ISOLATION_VIOLATION: cannot decide another user's card")
    if card["status"] == "pending" and _is_expired(card):
        card["status"] = "expired"
        _save(cards)
        return card
    if card["status"] != "pending":
        return card
    if decision not in ("approved", "denied"):
        raise ValueError("decision must be approved or denied")
    card["status"] = decision
    card["decided_at"] = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    _save(cards)
    return card


def _is_expired(card: dict, now: float | None = None) -> bool:
    """True when a pending card is past its per-card expiry (B1)."""
    if card.get("status") != "pending":
        return False
    return approval_expiry.is_expired(
        card.get("trigger", "user"), _parse(card.get("expires_at")),
        now if now is not None else time.time())


def sweep_expired() -> int:
    """Mark every pending card past its expiry as expired. Returns count."""
    cards = _load()
    n = 0
    for card in cards.values():
        if _is_expired(card):
            card["status"] = "expired"
            n += 1
    if n:
        _save(cards)
    return n


def get_card(card_id: str) -> dict | None:
    return _load().get(card_id)


def list_pending(user_id: str) -> list[dict]:
    """Pending cards for this user; past-expiry cards are marked expired
    first (B1 sweep) and are not returned as pending. User-chat cards
    have no expiry and stay pending until answered."""
    sweep_expired()
    return [c for c in _load().values()
            if c["user_id"] == user_id and c["status"] == "pending"]


def expire_pending_on_restart() -> int:
    """Pending cards never survive a restart as executable. Returns count."""
    cards = _load()
    n = 0
    for card in cards.values():
        if card["status"] == "pending":
            card["status"] = "expired"
            n += 1
    if n:
        _save(cards)
    return n


def parked_reply(card: dict) -> str:
    return (f"مستني موافقتك قبل ما أعمل ده: {card['action']} — {card['reason']} "
            f"(كارت رقم {card['id']}). قول «موافق» أو «لأ» ومش هعمل حاجة من غير موافقتك.")

"""Approval gate — holds before publish / delete / spend / external send.

Semantics (from the merge plan §4, rebuilt clean-room — no Hermes or
nanoMuse code copied): every tool call is classified first. Destructive,
publishing, spending or externally-sending actions are NEVER executed
silently: the turn parks, a card is stored, and the action waits for an
explicit human decision. Deny or expiry means never executed late — the
loop must re-request. Pending cards are marked expired on restart.

F4 (expert 2026-12-01): every card now carries a validity window
(user-chat ≤900 s, unattended the B1 span) AND an action hash binding
the approval to the exact action. Deciding or executing a card whose
stored contents no longer match its hash refuses it
(``hash_mismatch``) — an approval can never be replayed onto a
different action, and a late approval never executes. Execution is
exactly-once: ``claim_execution`` atomically claims an approved card
under a file lock, ``finish_execution`` records the outcome.
"""
from __future__ import annotations

import calendar
import fcntl
import hashlib
import json
import time
import uuid
from contextlib import contextmanager
from pathlib import Path

from . import approval_expiry, config
from .isolation import SessionContext

# Actions that ALWAYS need approval, whatever the mode. (Hermes' failure
# was pattern-scoped gating: plain `rm important.txt` matched no pattern
# and ran ungated. Here the gate is ACTION-scoped: the act itself asks.)
ALWAYS_ASK = {"file_delete", "publish", "spend", "external_send",
              "shell_mutating", "password_change", "device_tool"}
# Read-only / own-workspace writes run without a card.
# Slice 3.5: app_capabilities is a read-only registry lookup and
# open_screen is harmless navigation (logged, never gated).
# device_tool sits in ALWAYS_ASK but its tool function enforces the
# per-capability gate (ungated capabilities run, gated ones park) —
# the same pattern shell uses.
ALLOW = {"file_find", "file_read", "file_write_own", "remember", "recall",
         "schedule", "delegate_hermes", "study", "make_pdf",
         "app_capabilities", "open_screen"}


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


@contextmanager
def _locked():
    """Exclusive file lock around a load-check-save cycle.

    The card store is a JSON file shared by the webhook, dashboard and
    loop processes; the lock makes claim/decide transitions atomic so
    two executors can never both claim one approval.
    """
    store = _store_path()
    lock_path = store.parent / "cards.lock"
    lock_path.parent.mkdir(parents=True, exist_ok=True)
    handle = open(lock_path, "a+", encoding="utf-8")
    try:
        fcntl.flock(handle.fileno(), fcntl.LOCK_EX)
        yield
    finally:
        fcntl.flock(handle.fileno(), fcntl.LOCK_UN)
        handle.close()


def classify(action: str) -> str:
    if action == "file_write":
        action = "file_write_own"  # own-workspace write is the ALLOW class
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
        # _fmt writes UTC (gmtime); parse as UTC too (timegm), never
        # local time — a TZ offset must not extend a card's validity.
        return float(calendar.timegm(
            time.strptime(exp, "%Y-%m-%dT%H:%M:%SZ")))
    except (ValueError, TypeError):
        return None


def _action_hash(user_id, session_id, action, args, trigger) -> str:
    """SHA-256 over the canonical JSON of the exact approved action."""
    payload = {"user_id": user_id, "session_id": session_id,
               "action": action, "args": args, "trigger": trigger}
    canon = json.dumps(payload, sort_keys=True, ensure_ascii=False,
                       separators=(",", ":"), default=str)
    return hashlib.sha256(canon.encode("utf-8")).hexdigest()


def _hash_ok(card: dict) -> bool:
    """True when the card's contents still match its stored hash.

    A card with no hash (legacy pre-F4 row) cannot be verified and
    therefore never verifies: it refuses rather than executes.
    """
    stored = card.get("action_hash")
    if not stored:
        return False
    return stored == _action_hash(
        card.get("user_id"), card.get("session_id"), card.get("action"),
        card.get("args"), card.get("trigger", "user"))


def _expiry_epoch(card: dict) -> float | None:
    """Effective expiry: the earlier of the recorded ``expires_at``
    and ``created_at + validity``. Taking the minimum means editing
    ``expires_at`` later can never extend a card past its validity."""
    candidates: list[float] = []
    expires = _parse(card.get("expires_at"))
    if expires is not None:
        candidates.append(expires)
    created = _parse(card.get("created_at"))
    if created is not None:
        validity = card.get("validity_seconds")
        try:
            validity = (int(validity) if validity is not None
                        else approval_expiry.card_validity_seconds(
                            card.get("trigger", "user")))
        except (TypeError, ValueError):
            validity = approval_expiry.card_validity_seconds(
                card.get("trigger", "user"))
        candidates.append(created + validity)
    return min(candidates) if candidates else None


def request_approval(ctx: SessionContext, action: str, args: dict,
                     reason: str, trigger: str = "user") -> dict:
    """Park the action. Returns the card; nothing is executed.

    Borrow B1 (trigger-scoped expiry) + F4: unattended triggers expire
    after the configured B1 span (default 30 min); user-chat cards
    expire after the F4 validity (default 900 s, clamped 60..900).
    Every card stores ``validity_seconds`` and an ``action_hash``
    binding the approval to this exact action. An expired or
    hash-mismatched card is never executed late and never re-asked
    (no re-ask loop).
    """
    with _locked():
        cards = _load()
        card_id = "appr-" + uuid.uuid4().hex[:12]
        now = time.time()
        validity = approval_expiry.card_validity_seconds(trigger)
        card = {"id": card_id, "user_id": ctx.user_id,
                "session_id": ctx.session_id,
                "action": action, "args": args, "reason": reason,
                "trigger": trigger,
                "status": "pending",
                "created_at": _fmt(now),
                "expires_at": _fmt(now + validity),
                "validity_seconds": validity,
                "action_hash": _action_hash(
                    ctx.user_id, ctx.session_id, action, args, trigger),
                "execution_status": "not_started"}
        cards[card_id] = card
        _save(cards)
        return card


def decide(card_id: str, decision: str, by_user_id: str) -> dict:
    """decision: approved | denied. Only the card's owner may decide it.

    An expired card can never be approved late: deciding one returns it
    with status ``expired`` and nothing executes. A card whose contents
    no longer match its action hash is ``refused``
    (``hash_mismatch``) — never approved.
    """
    with _locked():
        cards = _load()
        card = cards.get(card_id)
        if not card:
            raise KeyError(f"no such approval card: {card_id}")
        if card["user_id"] != by_user_id:
            raise PermissionError(
                "ISOLATION_VIOLATION: cannot decide another user's card")
        if card["status"] != "pending":
            return card
        if decision not in ("approved", "denied"):
            raise ValueError("decision must be approved or denied")
        if not _hash_ok(card):
            card["status"] = "refused"
            card["refusal_reason"] = "hash_mismatch"
            card["decided_at"] = _fmt(time.time())
            _save(cards)
            return card
        if _is_expired(card):
            card["status"] = "expired"
            _save(cards)
            return card
        card["status"] = decision
        card["decided_at"] = time.strftime(
            "%Y-%m-%dT%H:%M:%SZ", time.gmtime())
        _save(cards)
        return card


def claim_execution(card_id: str, user_id: str) -> dict:
    """Atomically claim an approved card for exactly-once execution.

    Requires: the card exists, belongs to ``user_id``, its action hash
    still matches, it is ``approved``, ``now <= expires_at``, and it
    is not already ``executing``/``executed``. On success the card's
    ``execution_status`` becomes ``executing`` under the file lock, so
    a second claim — concurrent or later — is refused. Returns
    ``{"claimed": bool, "reason": str, "card": card, "id": card_id,
    "status": ..., "execution_status": ...}`` — the flat ``id`` /
    ``status`` keys mirror the card so executors that read the claim
    result as a card-shaped dict (card_execution) work unchanged.
    """
    with _locked():
        cards = _load()
        card = cards.get(card_id)
        if not card:
            raise KeyError(f"no such approval card: {card_id}")
        if card["user_id"] != user_id:
            raise PermissionError(
                "ISOLATION_VIOLATION: cannot execute another user's card")

        def blocked(reason: str) -> dict:
            return {"claimed": False, "reason": reason, "card": card,
                    "id": card_id,
                    "status": ("expired" if card.get("status") == "expired"
                               else "blocked"),
                    "execution_status": card.get(
                        "execution_status", "not_started")}

        if not _hash_ok(card):
            if card["status"] in ("pending", "approved"):
                card["status"] = "refused"
                card["refusal_reason"] = "hash_mismatch"
                _save(cards)
            return blocked("hash_mismatch: card contents changed after "
                           "creation; refused, never executed")
        if card["status"] != "approved":
            return blocked(f"card {card_id} is {card['status']}, not "
                           "approved — never executed late")
        now = time.time()
        expiry = _expiry_epoch(card)
        if expiry is not None and now > expiry:
            card["status"] = "expired"
            _save(cards)
            return blocked("expired: the approval validity window "
                           "passed; never executed late")
        execution_status = card.get("execution_status", "not_started")
        if execution_status == "executed":
            return blocked("already executed: exactly-once claim "
                           "refused a second execution")
        if execution_status == "executing":
            return blocked("already executing: exactly-once claim "
                           "refused a concurrent execution")
        card["execution_status"] = "executing"
        card["execution_started_at"] = _fmt(now)
        _save(cards)
        return {"claimed": True, "reason": "claimed", "card": card,
                "id": card_id, "status": card["status"],
                "execution_status": "executing"}


def finish_execution(card_id: str, ok: bool, summary: str = "") -> dict:
    """Record the outcome of a claimed execution (executed | failed)."""
    with _locked():
        cards = _load()
        card = cards.get(card_id)
        if not card:
            raise KeyError(f"no such approval card: {card_id}")
        card["execution_status"] = "executed" if ok else "failed"
        card["executed_at"] = _fmt(time.time())
        card["execution_summary"] = str(summary or "")[:500]
        _save(cards)
        return card


def _is_expired(card: dict, now: float | None = None) -> bool:
    """True when a pending card is past its effective expiry."""
    if card.get("status") != "pending":
        return False
    expiry = _expiry_epoch(card)
    if expiry is None:
        return False
    return (now if now is not None else time.time()) >= expiry


def sweep_expired() -> int:
    """Mark every pending card past its expiry as expired. Returns count."""
    with _locked():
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
    first (sweep) and are not returned as pending. Since F4 user-chat
    cards expire after their validity (default 900 s) too."""
    sweep_expired()
    return [c for c in _load().values()
            if c["user_id"] == user_id and c["status"] == "pending"]


def expire_pending_on_restart() -> int:
    """Pending cards never survive a restart as executable. Returns count."""
    with _locked():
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

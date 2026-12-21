"""Device API — the HTTP device edge for the Wanees phone app (APK v1).

The phone app is a thin client of the kernel hub. This module is the
bearer-authenticated edge the app talks to; the webhook server
(``whatsapp/webhook_server.py``, public door on :3102) mounts these
handlers under ``/api/device/*`` and ``/api/pair/redeem`` so the app
reaches them through the existing public tunnel.

Trust boundary (hub.py F5): every handler here authenticates the
pairing bearer token FIRST (``pairing.authenticate_bearer``) and only
then touches hub/gate/memory. The authenticated ``(user_id,
device_id)`` is authoritative; a caller-supplied device id is only
ever checked against the token, never trusted.

Door-namespace unification: the WhatsApp door runs turns under
``user_id = f"wa-{sender}"`` while pairing mints devices under
``config.OWNER_USER_ID`` (the bare number). So the app and WhatsApp
share ONE memory/cards space, a digits-only token user is mapped to
``f"wa-{user_id}"`` server-side (derived from the token, never from
the request). Cards parked from WhatsApp can then be decided in the
app, and facts saved in the app are recalled on WhatsApp.

Endpoints (all JSON):
- POST /api/pair/redeem          {code, device_name} -> {ok, token, device_id, user_id}
- GET  /api/device/status        Bearer -> {ok, user_id, device_id}
- POST /api/device/chat          Bearer {text, new_conversation?}
                                 -> {ok, task_id, status, reply, cards, wall_ms}
- GET  /api/device/cards         Bearer -> {ok, cards: [pending cards]}
- POST /api/device/cards/decide  Bearer {card_id, decision: approved|denied}
                                 -> {ok, card, execution}
- GET  /api/device/memory?q=     Bearer -> {ok, facts, count}
- GET  /api/device/outbox        Bearer -> {ok, items} (proactive, claim-once)

Chat is synchronous: one turn can take ~20 s on the live model; the
app shows progress and the response carries any cards the turn parked
so approval buttons render immediately.
"""
from __future__ import annotations

import time

from . import audit, gate, hub, memory, outbox, pairing
from .isolation import SessionContext


def _bearer(headers) -> str | None:
    auth = headers.get("Authorization", "") if headers else ""
    return auth[7:].strip() if auth.lower().startswith("bearer ") else None


def _effective_user(user_id: str) -> str:
    """Map a pairing user onto the WhatsApp door namespace (see module
    docstring). Digits-only ids are phone numbers -> wa-<number>."""
    return f"wa-{user_id}" if user_id.isdigit() else user_id


def _auth(headers) -> dict | None:
    """Authenticate the bearer token. Returns {user_id (effective),
    device_id, token_user_id} or None."""
    ident = pairing.authenticate_bearer(_bearer(headers))
    if ident is None:
        return None
    return {"user_id": _effective_user(ident["user_id"]),
            "token_user_id": ident["user_id"],
            "device_id": ident["device_id"]}


def _unauthorized() -> tuple[int, dict]:
    return 401, {"ok": False, "error": "unauthorized"}


def _card_view(card: dict) -> dict:
    """App-facing card shape (no internals beyond what the owner sees
    on the dashboard)."""
    return {
        "id": card.get("id"),
        "action": card.get("action"),
        "reason": card.get("reason"),
        "status": card.get("status"),
        "created_at": card.get("created_at"),
        "expires_at": card.get("expires_at"),
        "args": card.get("args") or {},
    }


def pair_redeem(body: dict) -> tuple[int, dict]:
    try:
        out = pairing.redeem_pairing_code(
            str(body.get("code", "")), str(body.get("device_name", "")))
    except pairing.PairingError:
        return 401, {"ok": False, "error": "invalid pairing code"}
    return 200, {"ok": True, **out}


def device_status(headers) -> tuple[int, dict]:
    ident = _auth(headers)
    if ident is None:
        return _unauthorized()
    return 200, {"ok": True, "user_id": ident["user_id"],
                 "device_id": ident["device_id"]}


def device_chat(headers, body: dict, loop) -> tuple[int, dict]:
    ident = _auth(headers)
    if ident is None:
        return _unauthorized()
    claimed = body.get("device_id")
    if claimed is not None and str(claimed) != ident["device_id"]:
        audit.audit(ident["token_user_id"], "hub.device-mismatch",
                    {"device_id": ident["device_id"]})
        return _unauthorized()
    text = str(body.get("text", "")).strip()
    if not text:
        return 400, {"ok": False, "error": "empty text"}
    ctx = SessionContext(user_id=ident["user_id"],
                         session_id=f"dev-{ident['device_id']}")
    envelope = hub.submit_task(
        ctx, text, device_id=ident["device_id"],
        new_conversation=bool(body.get("new_conversation", False)))
    if envelope.get("status") == "error":
        return 413, {"ok": False, **envelope}
    started = time.monotonic()
    result = loop.turn(ctx, text)
    wall_ms = int((time.monotonic() - started) * 1000)
    audit.audit(ident["user_id"], "hub.task-done",
                {"task_id": envelope["task_id"], "wall_ms": wall_ms,
                 "via": "device-api"})
    return 200, {
        "ok": True,
        "task_id": envelope["task_id"],
        "status": result.get("status", "ok"),
        "reply": result.get("reply", ""),
        "cards": [_card_view(c) for c in gate.list_pending(ident["user_id"])],
        "wall_ms": wall_ms,
    }


def device_cards(headers) -> tuple[int, dict]:
    ident = _auth(headers)
    if ident is None:
        return _unauthorized()
    return 200, {"ok": True,
                 "cards": [_card_view(c)
                           for c in gate.list_pending(ident["user_id"])]}


def device_card_decide(headers, body: dict) -> tuple[int, dict]:
    ident = _auth(headers)
    if ident is None:
        return _unauthorized()
    card_id = str(body.get("card_id", ""))
    decision = str(body.get("decision", ""))
    if decision not in ("approved", "denied"):
        return 400, {"ok": False, "error": "decision must be approved|denied"}
    card = gate.get_card(card_id) if card_id else None
    if not card:
        return 404, {"ok": False, "error": f"no such card: {card_id}"}
    if card.get("user_id") != ident["user_id"]:
        # A device may only decide its own user's cards.
        return 403, {"ok": False, "error": "card belongs to another user"}
    try:
        updated = gate.decide(card_id, decision, ident["user_id"])
    except (KeyError, PermissionError, ValueError) as exc:
        return 400, {"ok": False, "error": str(exc)}
    audit.audit(ident["user_id"], "gate.decision",
                {"card_id": card_id, "decision": decision,
                 "action": card.get("action"), "by": "device-app"})
    execution = None
    if decision == "approved":
        from .card_execution import execute_card
        ctx = SessionContext(user_id=ident["user_id"],
                             session_id=card.get("session_id", "device"))
        try:
            execution = execute_card(ctx, card_id)
        except Exception as exc:  # never 500 on execution failure
            execution = {"status": "error", "detail": str(exc)}
    return 200, {"ok": True, "card": _card_view(updated),
                 "execution": execution}


def device_outbox(headers) -> tuple[int, dict]:
    """Proactive deliveries (Wanees messages first): claim and return
    pending outbox items for the token's user. Claimed once — a second
    poll returns only newer items."""
    ident = _auth(headers)
    if ident is None:
        return _unauthorized()
    items = outbox.deliver_all(ident["user_id"])
    return 200, {"ok": True,
                 "items": [{"id": it.get("id"), "text": it.get("text")}
                           for it in items]}


def device_memory(headers, query: str) -> tuple[int, dict]:
    ident = _auth(headers)
    if ident is None:
        return _unauthorized()
    ctx = SessionContext(user_id=ident["user_id"],
                         session_id=f"dev-{ident['device_id']}")
    facts = memory.recall(ctx, query or "", limit=20)
    return 200, {"ok": True,
                 "facts": [{"key": f.get("key"), "value": f.get("value")}
                           for f in facts],
                 "count": memory.count_facts(ctx)}

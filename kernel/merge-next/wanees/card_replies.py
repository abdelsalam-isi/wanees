"""WhatsApp card replies — «موافق» / «لأ» decide approval cards in chat.

The live-switch §7 gap: heavy/delete cards could only be decided from
the dashboard. This module lets the user decide from the chat itself:

    card = handle_card_reply(ctx, text)   # dict or None

Returns ``None`` when the text is not a decision, or is a decision
word with no pending card for this user — the caller falls through
to normal routing (so a bare «تمام» in ordinary chat stays chat).
Otherwise returns ``{"reply", "status": "ok", "card_id", "decision",
...}`` with an Egyptian-Arabic reply that says exactly what ran.

Rules:
- A named card id (``appr-…``) decides that card (owner-checked by
  the gate; foreign/unknown ids run nothing).
- Exactly one pending card: the decision applies to it.
- Several pending cards and no id: list them and ask which — decide
  nothing.
- Approve: ``gate.decide`` then ``card_execution.execute_card``
  (exactly-once; the reply summarises the real execution result).
- Deny: ``gate.decide`` denied; nothing runs.
- Expired / hash-refused / already-decided: say so honestly, run
  nothing late, offer to re-request.
- Every decision is audited (``gate.decision``, by=whatsapp-reply).

Coordinator hook (main_loop._route, before other routing)::

    from . import card_replies
    handled = card_replies.handle_card_reply(ctx, text)
    if handled is not None:
        return handled["reply"]
"""
from __future__ import annotations

import re
import unicodedata

from . import audit, card_execution, gate
from .isolation import SessionContext

_CARD_ID_RE = re.compile(r"appr-[0-9a-fA-F]+")
_DIACRITICS_RE = re.compile(r"[ً-ٰٟـ]")  # harakat + superscript alef + tatweel
_PUNCT_RE = re.compile(r"[.!؟?،,;:()\[\]{}\"'«»“”‘’|/\\_~^`@#$%*+=<>-]+")

# Variants are matched AFTER normalisation (see _normalize), as token
# sequences. Deny phrases win over approve phrases («مش موافق» denies).
_APPROVE_PHRASES = [
    ("تمام", "موافق"),
    ("موافق",), ("اوافق",), ("موافقه",),
    ("ايوه",), ("ايوا",),
    ("نعم",), ("نفذ",), ("اعملها",),
    ("ok",), ("okay",), ("yes",), ("approve",), ("approved",),
    ("تمام",),
]
_DENY_PHRASES = [
    ("مش", "موافق"),
    ("لا",), ("لاء",), ("لاا",), ("لااا",),
    ("رفض",), ("ارفض",),
    ("بلاش",), ("وقف",),
    ("no",), ("deny",), ("denied",), ("cancel",),
    ("الغاء",),
]
_MAX_DECISION_TOKENS = 6


def _normalize(text: str) -> str:
    """Arabic-aware normalisation for decision matching.

    Strips diacritics/tatweel, unifies إ/أ/آ→ا, ة→ه, ى→ي, ؤ→و, ئ→ي,
    drops punctuation, lowercases Latin, collapses whitespace.
    """
    t = unicodedata.normalize("NFC", text or "")
    t = _DIACRITICS_RE.sub("", t)
    t = (t.replace("إ", "ا").replace("أ", "ا").replace("آ", "ا")
          .replace("ة", "ه").replace("ى", "ي")
          .replace("ؤ", "و").replace("ئ", "ي"))
    t = _PUNCT_RE.sub(" ", t)
    return re.sub(r"\s+", " ", t).strip().lower()


def extract_card_id(text: str) -> str | None:
    m = _CARD_ID_RE.search(text or "")
    return m.group(0).lower() if m else None


def _tokens(text: str) -> list[str]:
    card_id = extract_card_id(text)
    t = text or ""
    if card_id:
        t = _CARD_ID_RE.sub(" ", t)
    norm = _normalize(t)
    return norm.split() if norm else []


def _contains_phrase(tokens: list[str], phrase: tuple[str, ...]) -> bool:
    n = len(phrase)
    return any(tuple(tokens[i:i + n]) == phrase
               for i in range(len(tokens) - n + 1))


def parse_decision(text: str) -> str | None:
    """'approved' | 'denied' | None for a short decision reply.

    «تمام» parses as approved here; ``handle_card_reply`` only acts
    on it when a pending card exists. Long messages are never bare
    decisions (a new request mentioning «نفذ» must not approve a card).
    """
    tokens = _tokens(text)
    if not tokens or len(tokens) > _MAX_DECISION_TOKENS:
        return None
    if any(_contains_phrase(tokens, p) for p in _DENY_PHRASES):
        return "denied"
    if any(_contains_phrase(tokens, p) for p in _APPROVE_PHRASES):
        return "approved"
    return None


def _audit_decision(ctx: SessionContext, card_id: str, decision: str,
                    action: str, outcome: str) -> None:
    audit.audit(ctx.user_id, "gate.decision",
                {"card_id": card_id, "decision": decision,
                 "action": action, "by": "whatsapp-reply",
                 "outcome": outcome})


def _reply(text: str, card_id: str | None, decision: str | None,
           **extra) -> dict:
    out = {"reply": text, "status": "ok", "card_id": card_id,
           "decision": decision}
    out.update(extra)
    return out


def _summarize_execution(card: dict, execution: dict) -> str:
    card_id = card.get("id", "")
    action = card.get("action", "")
    status = execution.get("status", "")
    detail = str(execution.get("detail", "")).strip()
    if status == "executed":
        if action == "file_delete":
            return f"تمام ✔ نفذت اللي وافقت عليه: {detail} (كارت {card_id})."
        return f"تمام ✔ نفذت اللي وافقت عليه (كارت {card_id}): {detail}"
    if status == "not_found":
        return f"وافقت على الكارت {card_id}، بس {detail}."
    if status == "unsupported":
        return (f"وافقت على الكارت {card_id}، بس {detail}. "
                "لو محتاجه يتنفذ، قولي بديل أو نفذه يدويًا.")
    if status == "parked":
        return (f"وافقت على الكارت {card_id}، بس التنفيذ وقف على موافقة "
                f"جديدة: {detail}")
    if status == "blocked":
        return (f"الكارت {card_id} ما اتنفذش تاني: {detail}. "
                "مفيش حاجة اتكررت.")
    if status == "expired":
        return (f"الكارت {card_id} انتهت صلاحيته فمفيش حاجة اتنفذت. "
                "لو لسه عاوز الإجراء، اطلبه تاني وأعملك كارت جديد.")
    if status == "refused":
        return (f"وافقت على الكارت {card_id}، بس التنفيذ اترفض قبل ما "
                f"يشتغل: {detail}. مفيش حاجة اتنفذت.")
    return (f"وافقت على الكارت {card_id}، بس التنفيذ ما كملش: {detail}. "
            "مفيش حاجة اتنفذت جزئيًا من غير ما أقولك.")


def _decide_and_maybe_execute(ctx: SessionContext, card: dict,
                              decision: str) -> dict:
    card_id = card["id"]
    action = card.get("action", "")
    try:
        decided = gate.decide(card_id, decision, ctx.user_id)
    except PermissionError:
        _audit_decision(ctx, card_id, decision, action, "refused-foreign")
        return _reply("مش هقدر أقرر الكارت ده من حسابك، فمفيش حاجة اتنفذت.",
                      card_id, decision, outcome="refused-foreign")
    except (KeyError, ValueError) as exc:
        _audit_decision(ctx, card_id, decision, action, "refused")
        return _reply(
            f"الكارت {card_id} اترفض قراره ({exc}) فمفيش حاجة اتنفذت. "
            "اطلب الإجراء تاني لو لسه عاوزه.",
            card_id, decision, outcome="refused")
    dstatus = decided.get("status", "")
    if dstatus == "expired":
        _audit_decision(ctx, card_id, decision, action, "expired")
        return _reply(
            f"الكارت {card_id} انتهت صلاحيته فمفيش حاجة اتنفذت. "
            "لو لسه عاوز الإجراء، اطلبه تاني وأعملك كارت جديد.",
            card_id, decision, outcome="expired", card=decided)
    if dstatus != decision:
        # Already decided the other way, or the gate refused the
        # decision (e.g. action-hash mismatch on the security track).
        _audit_decision(ctx, card_id, decision, action,
                        f"already-{dstatus}")
        if dstatus == "approved" and decision == "approved":
            execution = card_execution.execute_card(ctx, card_id)
            return _reply(_summarize_execution(decided, execution),
                          card_id, decision, outcome="already-approved",
                          card=decided, execution=execution)
        return _reply(
            f"الكارت {card_id} كان متقرر قبل كده ({dstatus}) فمش هغيّر "
            "قراره ومفيش حاجة جديدة اتنفذت. لو عاوز إجراء جديد، اطلبه تاني.",
            card_id, decision, outcome=f"already-{dstatus}", card=decided)
    _audit_decision(ctx, card_id, decision, action, decision)
    if decision == "denied":
        return _reply(
            f"تمام، رفضت الكارت {card_id} ({action}) ومفيش حاجة اتنفذت.",
            card_id, decision, outcome="denied", card=decided)
    execution = card_execution.execute_card(ctx, card_id)
    return _reply(_summarize_execution(decided, execution),
                  card_id, decision, outcome="approved",
                  card=decided, execution=execution)


def handle_card_reply(ctx: SessionContext, text: str) -> dict | None:
    """Decide a pending card from a chat reply, or None to fall through."""
    decision = parse_decision(text)
    if decision is None:
        return None
    named_id = extract_card_id(text)
    if named_id:
        card = gate.get_card(named_id)
        if card is None:
            _audit_decision(ctx, named_id, decision, "", "not-found")
            return _reply(
                f"مش لاقي كارت برقم {named_id} عندك، فمفيش حاجة اتنفذت. "
                "اتأكد من الرقم أو اطلب الإجراء تاني.",
                named_id, decision, outcome="not-found")
        if card.get("user_id") != ctx.user_id:
            _audit_decision(ctx, named_id, decision, "", "refused-foreign")
            return _reply(
                "مش هقدر أقرر الكارت ده من حسابك، فمفيش حاجة اتنفذت.",
                named_id, decision, outcome="refused-foreign")
        if card.get("status") == "expired":
            _audit_decision(ctx, named_id, decision,
                            card.get("action", ""), "expired")
            return _reply(
                f"الكارت {named_id} انتهت صلاحيته فمفيش حاجة اتنفذت. "
                "لو لسه عاوز الإجراء، اطلبه تاني وأعملك كارت جديد.",
                named_id, decision, outcome="expired", card=card)
        return _decide_and_maybe_execute(ctx, card, decision)
    pending = gate.list_pending(ctx.user_id)
    if not pending:
        return None  # decision word in ordinary chat — fall through
    if len(pending) > 1:
        audit.audit(ctx.user_id, "gate.decision-ambiguous",
                    {"decision": decision, "by": "whatsapp-reply",
                     "pending": [c["id"] for c in pending]})
        lines = "\n".join(
            f"• {c['id']} — {c.get('action', '')}: {c.get('reason', '')}"
            for c in pending)
        return _reply(
            "عندك أكتر من كارت مستني قرارك:\n" + lines +
            "\nقولّي «موافق» أو «لأ» ومعاه رقم الكارت اللي تقصده، "
            "ومش هنفذ حاجة لحد ما تحدد.",
            None, decision, outcome="ambiguous",
            pending=[c["id"] for c in pending])
    return _decide_and_maybe_execute(ctx, pending[0], decision)

"""Channels — slice 6 (nanoMuse ``channels/`` slot, phase 2).

Telegram is the safe chat door — it comes back as a CONNECTOR, not as
a second server (plan §3b). This module wires the existing staging
Telegram adapter (``merge/telegram/adapter.py``) as the channel: inbound
updates -> main-loop turns, outbound deliveries -> the adapter's send.
WhatsApp stays the live v1 kernel channel (proven 30 Nov) and is NOT
re-implemented here.

Staging reality: sending needs a real Telegram bot token (env name
``TELEGRAM_BOT_TOKEN`` — value never read here). Without it, delivery
fail-closes into the outbox (the message is queued, not lost, not
faked as sent). The proof uses the adapter's simulate path, not a live
chat.
"""
from __future__ import annotations

import sys
from pathlib import Path

from . import config, outbox

_MERGE_DIR = Path(__file__).resolve().parent.parent
if str(_MERGE_DIR) not in sys.path:
    sys.path.insert(0, str(_MERGE_DIR))


def telegram_configured() -> bool:
    import os
    return bool(os.environ.get(config.TELEGRAM_TOKEN_ENV))


def deliver(user_id: str, text: str, channel: str = "telegram") -> dict:
    """Deliver a proactive message on a channel. Without a configured
    token the delivery is queued in the outbox (fail-closed, not lost)."""
    if channel == "telegram" and not telegram_configured():
        delivery_id = outbox.enqueue(user_id, text)
        return {"status": "queued", "channel": channel,
                "delivery_id": delivery_id,
                "note": "Telegram token not configured (name: "
                        "TELEGRAM_BOT_TOKEN) — queued in the outbox, "
                        "not sent, not faked as sent"}
    if channel == "telegram":
        try:
            from telegram.adapter import TelegramAdapter
            sent = TelegramAdapter().send_message(user_id, text)
            ok = bool(sent.get("ok") or sent.get("result"))
            return {"status": "sent" if ok else "failed", "channel": channel,
                    "detail": sent}
        except Exception as exc:  # noqa: BLE001 — adapter shape may differ
            delivery_id = outbox.enqueue(user_id, text)
            return {"status": "queued", "channel": channel,
                    "delivery_id": delivery_id,
                    "note": f"Telegram adapter error ({type(exc).__name__}) — queued"}
    return {"status": "error", "error": f"unknown channel: {channel!r}"}

"""Telegram adapter — the chat door, SECOND (the ready fallback door).

WhatsApp is the FIRST door (owner override 18:30 EET, 30 Nov 2026 — build
WhatsApp first; if it gets banned, deal with it then). Telegram is the
ready fallback so a WhatsApp ban does not kill the product.

Why Telegram as fallback: WhatsApp bans a consumer-account bot under Meta's
terms §4.7 (verified by deep research); Telegram's Bot API is built for bots.
This adapter speaks the Bot API with stdlib urllib only — no deps.

Token: read from the TELEGRAM_BOT_TOKEN env var at runtime. NO token is
stored in this repo (config.env.example carries the placeholder only).
Going live needs the owner's bot token from BotFather — nothing here
connects to real Telegram without it.

Flow: update -> handle_update() -> WaneesLoop.turn() with a SessionContext
derived from chat_id (one Telegram chat = one user) -> reply via
sendMessage (real) or, with no token, recorded to the outbox/delivered log
(simulated mode — used by the local verification).
"""
from __future__ import annotations

import json
import os
import urllib.request

from wanees import outbox
from wanees.isolation import SessionContext
from wanees.main_loop import WaneesLoop

API_BASE = "https://api.telegram.org/bot"


class TelegramAdapter:
    def __init__(self, token: str | None = None) -> None:
        self.token = token or os.environ.get("TELEGRAM_BOT_TOKEN", "")
        self.loop = WaneesLoop()
        self.mode = "live" if self.token else "simulated"

    # -- live read-only validation (no message sent) --------------------
    def get_me(self) -> dict:
        """GET getMe — validates the token. Returns the bot's public
        identity (id, first_name, username). Raises on HTTP error."""
        if not self.token:
            raise RuntimeError("no TELEGRAM_BOT_TOKEN — cannot call real Telegram")
        with urllib.request.urlopen(f"{API_BASE}{self.token}/getMe",
                                    timeout=15) as r:
            return json.loads(r.read().decode("utf-8"))

    def get_webhook_info(self) -> dict:
        """GET getWebhookInfo — tells whether a webhook is set (in which
        case getUpdates returns nothing) and the pending update count."""
        if not self.token:
            raise RuntimeError("no TELEGRAM_BOT_TOKEN — cannot call real Telegram")
        with urllib.request.urlopen(f"{API_BASE}{self.token}/getWebhookInfo",
                                    timeout=15) as r:
            return json.loads(r.read().decode("utf-8"))

    def send_message(self, chat_id: str, text: str) -> dict:
        """Send ONE message; returns the parsed Bot API response
        (result.message_id on success). Simulated mode records, no network."""
        return self._reply(chat_id, text)

    def handle_update(self, update: dict) -> dict:
        """One incoming update through the same path live mode uses."""
        msg = update.get("message") or update.get("edited_message") or {}
        chat = msg.get("chat", {})
        chat_id = str(chat.get("id", "unknown"))
        text = msg.get("text", "")
        ctx = SessionContext(user_id=f"tg-{chat_id}",
                             session_id=f"tg-{chat_id}-{update.get('update_id')}",
                             locale="ar")
        result = self.loop.turn(ctx, text)
        self._reply(chat_id, result["reply"])
        return {"chat_id": chat_id, "reply": result["reply"],
                "status": result["status"], "mode": self.mode}

    def _reply(self, chat_id: str, text: str) -> dict:
        if self.mode == "simulated":
            # No token: record the reply where the dashboard + proofs read it.
            outbox.enqueue(f"tg-{chat_id}", f"[Telegram-sim] {text}")
            outbox.deliver_all(f"tg-{chat_id}")
            return {"simulated": True}
        body = json.dumps({"chat_id": chat_id, "text": text},
                          ensure_ascii=False).encode("utf-8")
        req = urllib.request.Request(
            f"{API_BASE}{self.token}/sendMessage", data=body,
            headers={"Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=15) as r:
            return json.loads(r.read().decode("utf-8"))

    def poll_once(self, timeout: int = 30) -> list[dict]:
        """Long-poll getUpdates once. Live mode only; raises without token."""
        if not self.token:
            raise RuntimeError("no TELEGRAM_BOT_TOKEN — cannot poll real Telegram")
        url = f"{API_BASE}{self.token}/getUpdates?timeout={timeout}"
        with urllib.request.urlopen(url, timeout=timeout + 10) as r:
            return json.loads(r.read().decode("utf-8")).get("result", [])

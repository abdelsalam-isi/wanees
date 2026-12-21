"""WhatsApp adapter — the PRIMARY chat door (owner order 18:30 EET).

Shape: the OFFICIAL WhatsApp Business Cloud API (Meta), webhook-based.
This is the compliant way to do WhatsApp-first: a Business account + a
dedicated business number through Meta's Cloud API — NOT a consumer
account, NOT unofficial automation.

BAN RISK (recorded, warned before the order): Meta's WhatsApp terms
§4.7 ban a primary AI assistant on a consumer WhatsApp account, and
unofficial consumer-account automation gets the account banned. The
owner heard the warning and explicitly ordered WhatsApp-first anyway
(18:30 EET: "لما يبقي يتبند نبقي نتكلم" — "if it gets banned, we'll
deal with it then"). The risk stands; the order stands; Telegram stays
built as the READY fallback door so a ban does not kill the product.

Credentials: read from env at runtime, NEVER stored in this repo
(see config.env.example for the placeholder names). The 2026-11-20 host
env backup uses the WHATSAPP_CLOUD_* names (short names still work):
  WHATSAPP_CLOUD_PHONE_NUMBER_ID, WHATSAPP_CLOUD_ACCESS_TOKEN,
  WHATSAPP_CLOUD_VERIFY_TOKEN (for webhook verification),
  WHATSAPP_CLOUD_APP_SECRET (optional, for X-Hub-Signature-256 checks),
  WHATSAPP_CLOUD_WABA_ID, WHATSAPP_CLOUD_WEBHOOK_HOST.
With no credentials the adapter runs in simulated mode: webhook payloads
are handled end-to-end locally and replies are recorded to the
outbox/delivered log instead of sent. No real WhatsApp connection is
made without the owner's credentials.

Flow: Meta POSTs a webhook -> handle_webhook() parses
entry[].changes[].value.messages[] -> one WaneesLoop.turn() per message
(one sender = one user: user_id wa-<sender>) -> reply via Cloud API
POST /<phone-number-id>/messages (live) or simulated record.
GET verification (hub.mode=subscribe) is handled by verify_webhook().
"""
from __future__ import annotations

import hashlib
import hmac
import json
import os
import urllib.request

from wanees import config, outbox
from wanees.isolation import SessionContext
from wanees.main_loop import WaneesLoop

GRAPH_BASE = "https://graph.facebook.com/v21.0"


class WhatsAppAdapter:
    def __init__(self, phone_number_id: str | None = None,
                 access_token: str | None = None,
                 verify_token: str | None = None,
                 app_secret: str | None = None) -> None:
        self.phone_number_id = phone_number_id or config.first_env(
            config.WHATSAPP_PHONE_NUMBER_ID_ENVS)
        self.access_token = access_token or config.first_env(
            config.WHATSAPP_ACCESS_TOKEN_ENVS)
        self.verify_token = verify_token or config.first_env(
            config.WHATSAPP_VERIFY_TOKEN_ENVS)
        self.app_secret = app_secret or config.first_env(
            config.WHATSAPP_APP_SECRET_ENVS)
        self.waba_id = config.first_env(config.WHATSAPP_WABA_ID_ENVS)
        self.webhook_host = config.first_env(config.WHATSAPP_WEBHOOK_HOST_ENVS)
        self.loop = WaneesLoop()
        self.mode = "live" if (self.phone_number_id and self.access_token) else "simulated"

    # -- live read-only validation (no message sent) --------------------
    def check_phone_number(self) -> dict:
        """GET /{phone-number-id} — validates token + number id.
        Returns the Graph fields (id, verified_name, display_phone_number).
        Raises on HTTP error; the token is never in the error text."""
        if not (self.phone_number_id and self.access_token):
            raise RuntimeError("WhatsApp credentials not configured")
        url = (f"{GRAPH_BASE}/{self.phone_number_id}"
               "?fields=id,verified_name,display_phone_number")
        req = urllib.request.Request(
            url, headers={"Authorization": f"Bearer {self.access_token}"})
        with urllib.request.urlopen(req, timeout=15) as r:
            return json.loads(r.read().decode("utf-8"))

    def send_text(self, to: str, text: str) -> dict:
        """Send ONE text message; returns the parsed Graph response
        (messages[0].id on success). Simulated mode records, no network."""
        return self._reply(to, text)

    # -- webhook verification (Meta GET) --------------------------------
    def verify_webhook(self, query: dict) -> tuple[int, str]:
        """Meta calls GET ?hub.mode=subscribe&hub.verify_token=X&hub.challenge=Y.
        Returns (status, challenge-or-error)."""
        if (query.get("hub.mode") == "subscribe"
                and query.get("hub.verify_token") == self.verify_token
                and self.verify_token):
            return 200, query.get("hub.challenge", "")
        return 403, "verification failed"

    # -- signature check (Meta POST header, when app secret is set) -----
    def signature_valid(self, raw_body: bytes, signature_header: str | None) -> bool:
        if not self.app_secret:
            return True  # nothing to check against; simulated mode
        if not signature_header or not signature_header.startswith("sha256="):
            return False
        expected = hmac.new(self.app_secret.encode(), raw_body,
                            hashlib.sha256).hexdigest()
        return hmac.compare_digest(expected, signature_header[7:])

    # -- incoming webhook (Meta POST) ------------------------------------
    def handle_webhook(self, payload: dict) -> list[dict]:
        """Parse a Cloud API webhook payload, answer each text message."""
        results = []
        for entry in payload.get("entry", []):
            for change in entry.get("changes", []):
                value = change.get("value", {})
                for msg in value.get("messages", []):
                    if msg.get("type") != "text":
                        continue  # thin slice: text only
                    sender = str(msg.get("from", "unknown"))
                    text = (msg.get("text") or {}).get("body", "")
                    # Stable per-user session (merge-next): one WhatsApp
                    # sender = one conversation, so conversation-scoped
                    # grants and card replies persist across messages.
                    # The per-message id travels in the result, not the
                    # session (live-switch §5/§7: per-message sessions
                    # made every grant miss).
                    ctx = SessionContext(user_id=f"wa-{sender}",
                                         session_id=f"wa-{sender}",
                                         locale="ar")
                    result = self.loop.turn(ctx, text)
                    send_resp = self._reply(sender, result["reply"])
                    results.append({"from": sender, "reply": result["reply"],
                                    "status": result["status"], "mode": self.mode,
                                    "user_id": ctx.user_id,
                                    "session_id": ctx.session_id,
                                    "message_id": str(msg.get("id", "")),
                                    "send": send_resp})
        return results

    def _reply(self, to: str, text: str) -> dict:
        if self.mode == "simulated":
            outbox.enqueue(f"wa-{to}", f"[WhatsApp-sim] {text}")
            outbox.deliver_all(f"wa-{to}")
            return {"simulated": True}
        body = json.dumps({"messaging_product": "whatsapp", "to": to,
                           "type": "text", "text": {"body": text}},
                          ensure_ascii=False).encode("utf-8")
        req = urllib.request.Request(
            f"{GRAPH_BASE}/{self.phone_number_id}/messages", data=body,
            headers={"Content-Type": "application/json",
                     "Authorization": f"Bearer {self.access_token}"})
        with urllib.request.urlopen(req, timeout=15) as r:
            return json.loads(r.read().decode("utf-8"))

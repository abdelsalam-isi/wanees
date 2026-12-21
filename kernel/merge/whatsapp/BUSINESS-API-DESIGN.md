# WhatsApp — PRIMARY chat door (owner order 18:30 EET)

> **STATUS: PRIMARY DOOR — CREDENTIALS WIRED (2026-11-30, live validation
> run by validate_doors.py; see data/doors.json for the live result).**
> Credentials were recovered by the owner from the 2026-11-20 host env
> backup into v1/.env (WHATSAPP_CLOUD_* names) and wired into the
> adapter (WHATSAPP_CLOUD_* preferred, short names as fallback). The
> adapter no longer runs simulated when they are present.

## The ban risk (warned, on the record)

- Meta's WhatsApp terms §4.7 ban a primary AI assistant running on a
  **consumer** WhatsApp account, and unofficial consumer-account
  automation gets the account banned.
- The compliant way — and the way this adapter is built — is the
  **official WhatsApp Business Cloud API**: a Business account + a
  dedicated business number through Meta's Cloud API, never the owner's
  personal number, never unofficial automation.

## The owner's explicit override (18:30 EET, 2026-11-30)

After the ban warning, the owner ordered WhatsApp FIRST anyway, his
words: **"لما يبقي يتبند نبقي نتكلم"** ("if it gets banned, we'll deal
with it then"). The order stands and is recorded here verbatim.
**Telegram stays built as the READY fallback door** (`v1/telegram/`)
so a ban does not kill the product — if WhatsApp goes down, the same
loop answers on Telegram with no rebuild.

## What the owner must provide to go live on WhatsApp

1. A Meta Business Manager account + business verification.
2. A **dedicated business phone number** (NOT his personal number).
3. In the Meta app dashboard, the WhatsApp product's:
   - Phone Number ID (`WHATSAPP_PHONE_NUMBER_ID`)
   - Permanent access token (`WHATSAPP_ACCESS_TOKEN`)
   - Webhook verify token of his choosing (`WHATSAPP_VERIFY_TOKEN`)
   - App secret (`WHATSAPP_APP_SECRET`, for X-Hub-Signature-256 checks)
4. The webhook URL pointed at the Wanees server, subscribed to `messages`.
5. For proactive sends outside the 24-hour customer-service window:
   approved message templates (Meta requires templates there).
6. Acceptance of Meta's per-message conversation pricing (who pays).

## Technical shape (built)

- Meta GET `?hub.mode=subscribe&hub.verify_token=X&hub.challenge=Y`
  -> `WhatsAppAdapter.verify_webhook()` (200 + challenge on match).
- Meta POST webhook -> `handle_webhook()` parses
  `entry[].changes[].value.messages[]` -> one `WaneesLoop.turn()` per
  text message (one sender = one user: `wa-<sender>`) -> reply via
  Cloud API `POST /<phone-number-id>/messages` (live) or recorded to
  the outbox (simulated mode, no token).
- X-Hub-Signature-256 HMAC check when an app secret is configured.
- Thin slice: text messages only; media/templates in a later slice.

## Still forbidden, even under this order

Using his personal WhatsApp account, or any unofficial automation /
scraping of the WhatsApp Web client. If the Business API path is ever
unavailable, the fallback is Telegram — not a consumer-account bot.

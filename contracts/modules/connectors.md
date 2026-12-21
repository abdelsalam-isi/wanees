# connectors

**Status: EMPTY** — interface only, no implementation. (No merging before live testing finishes, per the owner's rule.)

## Purpose

Per-service OAuth + token storage, one adapter per service (Gmail send/search,
Calendar free-time/create, Drive read/write, WhatsApp/Telegram send/receive),
connections page.

## Source #1

**OpenClaw** — `extensions/google/` + `extensions/whatsapp/` +
`extensions/telegram/` + more; H22 40/50; MIT, CODE.

**Warning: NO project has a live-proven Gmail/Calendar/Drive/WhatsApp connection.**

## Owns

OAuth + tokens, adapters, connections page.

## Talks to (via kernel)

Agent loop, account vault, approval gate.

## Never owns

The chat channel.

## Interface

- Tools: `connector.send` / `connector.search` / `connector.connect`
- Topics: `connector.connected`, `connector.message-received`

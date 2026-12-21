# chat-ui

**Status: EMPTY** — interface only, no implementation. (No merging before live testing finishes, per the owner's rule.)

## Purpose

Page inventory (every route/view), chat surface (compose box, transcript,
approval cards), navigation shell.

## Source #1

**AgentKai** — `dashboard/` SPA (6 hash views) + `channels/webchat.py`; H16
44/50 LIVE (dashboard :8931 + WebChat :18790, all APIs 200; no visual check —
Chromium SIGTRAP); Apache-2.0, LIVE.

## Owns

Page inventory, chat surface, navigation shell.

## Talks to (via kernel)

Backend APIs, design system, quota.

## Never owns

Page content logic.

## Interface

- HTTP routes served by the server shell
- Topics: `chat.message-sent`, `chat.approval-card-shown`

## License flags

Emplio is AGPL-3.0 #2 for this slot — rebuild, never copy.

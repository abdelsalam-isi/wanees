# Wanees merged backend — LICENSE NOTICE

Created 2026-12-01 at merge start (plan §9). The owner accepted the GPL
consequence on 2026-11-28 ("take ALL of nanoMuse incl. code, GPL
consequence accepted") and ordered the merge to start 2026-12-01 00:17 EET.

## The rule

The merged backend is a combined work. The **whole backend — including
the TypeScript kernel written for this project — is distributed under
GPL-3.0-or-later**. There is no "GPL part + closed part" in one backend.
This forecloses a closed backend: if the owner later wants a closed
backend, every nanoMuse-derived mechanism must be rebuilt clean-room.
That door closes the moment nanoMuse code is merged in.

Running it as a hosted service (SaaS) does not by itself trigger
source-sharing under GPLv3 (no AGPL network clause) — but the owner has
already decided Wanees becomes open-source, so the source is published
regardless. The tiers sell hosting, compute and service — not the code.

## Components

- **nanoMuse** — GPL-3.0-or-later (Python runtime, relay, Android app).
  Source: `~/workspace/nanomuse-trial/` (runtime 1.0.9, relay 0.31.1).
  Keep all copyright headers. Third-party notices in
  `THIRD_PARTY_NOTICES.md` (root) and `android/THIRD_PARTY_LICENSES.md`
  (OpenMinis deps: iSH GPL-3.0, proot GPL-2.0, FFmpeg LGPL-2.1-or-later,
  LAME LGPL-2.0-or-later, talloc LGPL-3.0-or-later, cppjieba MIT, Alpine
  minirootfs aggregate).
- **Hermes** — MIT (Copyright (c) 2025 Nous Research). Copy, modify,
  merge, publish, distribute, sublicense, sell — with the copyright +
  permission notice kept in all copies. No copyleft. No conflict.
  Source: `~/workspace/hermes-trial/` (v0.23.4).

## Wrapping note (not a loophole)

The two engines run as separate processes communicating over loopback
IPC (sockets), which the FSF describes as aggregation rather than
combination. That shape preserves a future licensing analysis — but this
project retains the GPL consequence above for the shipped product, and
no slice may rely on the aggregation argument without counsel's say-so.

## Non-base borrows

Anything taken from a project that is NOT nanoMuse or Hermes needs its
own licence recorded here when it is taken — and it is taken ONLY after
the owner is told first ("يا عبدالسلام، حط كذا في كذا") and agrees.
See `BORROW-LIST.md` (pieces NOT taken yet).

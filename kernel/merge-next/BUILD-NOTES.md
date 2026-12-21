# Wanees v1 — thin slice (build notes)

Built 2026-11-30 by the BUILD agent. Thin slice only: working code, not
stubs, but deliberately small. No publish, no deploy, no money spent.

## Base decision (already made, not re-litigated)

nanoMuse main loop (Python 3.12 venv) + Hermes as a `delegate_hermes`
tool (Python 3.14 venv), wrapping plan v3 —
`~/workspace/wanees-trials/runs/hermes-nanomuse-merge-plan.md`.
Rakazo is NOT the base; its best modules (memory, per-user isolation,
approval gate) were taken as reference only.

## LICENCE — read this before shipping anything

- **nanoMuse 1.0.9 is GPL-3.0-or-later** (verified: `LICENSE` in
  `~/workspace/nanomuse-trial/`). **Wanees must be open-source under
  GPL-3.0 if that code ships in it.**
- Hermes v0.23.4 is MIT (Nous Research) — copy with attribution.
- **This thin slice copies NO nanoMuse or Hermes code.** All mechanisms
  (gate, memory, isolation, scheduler, study mode, delegate envelope)
  are clean-room implementations in `v1/wanees/`, stdlib-only. The
  upstream trees are referenced by path only (`wanees/config.py`) and
  the delegate adapter reaches Hermes through a subprocess bridge, not
  by importing its code. So the GPL open-source duty does NOT trigger
  for this slice — but it WILL trigger the moment any nanoMuse code is
  lifted into Wanees. The owner must decide the licence posture before
  that step. (Kernel ARCHITECTURE.md principle 4 says the same thing:
  AGPL/GPL/FSL = rebuild the mechanism, never copy the code.)

## What was built

```
v1/
  wanees/          main loop, bus, audit/meter, isolation, memory (SQLite),
                   approval gate, tools (registry + file/shell/remember),
                   delegate_hermes, scheduler, outbox (proactivity),
                   study mode, Arabic-first, CLI runner
  telegram/        Bot API adapter (token from env, placeholder) +
                   simulated-update verifier (no token, no network)
  dashboard/       ops UI on 127.0.0.1:3101 (tasks, approvals, cost,
                   latency, per-user activity) + /api/status JSON
  whatsapp/        PRIMARY door: Business Cloud API webhook adapter +
                   simulated-webhook verifier + design/go-live doc
                   (ban risk + owner override recorded; Telegram is the
                   ready fallback)
  tests/           unittest: isolation, gate, memory scope, scheduler,
                   study one-at-a-time, duplicate-tool rejection
  proofs/          run_proofs.py + evidence-20261130.json + transcript
  config.env.example   env-var NAMES only, no values
```

## Thin-slice depth per capability (10)

1. Long-task loop with live proof — plan -> tools -> delegate -> VERIFY
   (re-check the result exists) -> report. No "done" without proof.
2. Memory across sessions — SQLite facts, per-user, keyword+recency recall.
3. Proactivity — scheduler tick fires jobs into the durable outbox; the
   loop drains it into the reply; Telegram adapter drains it into chats.
4. Approval gate — ACTION-scoped (not pattern-scoped): delete/publish/
   spend/external-send/mutating-shell ALWAYS park on a card; unknown
   actions fail closed to ASK; cards expire in 1h and on restart.
5. Arabic-first — all user-facing replies Egyptian Arabic; English terms
   verbatim in study.
6. Tool use — registry with duplicate rejection; file_find/read/write
   (probe-verified), shell (read-only free, mutating gated), remember/recall.
7. Scheduling — SQLite jobs; tick() fires due jobs into the outbox.
8. Speed — local deterministic engine; heavy work acked immediately,
   result delivered via outbox. (Latency measured per task in proofs.)
9. Per-user isolation — SessionContext on every call; memory SQL always
   filters user_id; cross-user access = ISOLATION_VIOLATION hard stop.
10. Study mode — facts only from material given; one MCQ at a time;
    oral = understanding only, no numbers; short sticky mnemonics.

## What is NOT proven / still blocked

- **No live LLM.** No provider key is configured in this VM
  (OPENROUTER_API_KEY / NVIDIA_API_KEY / ANTHROPIC_API_KEY all unset).
  The loop runs a local deterministic engine; model cost is $0.00 and
  model_calls is 0, recorded honestly. Latency numbers are real wall
  times for the local engine. A live-model run (nanoMuse loop or Hermes
  delegation) needs a provider key + the owner's go-ahead.
- **Live-model Hermes delegation: NOT PROVEN.** The envelope/allowlist/
  budget/audit path is built and the local executor runs; `run_real()`
  raises NotImplementedError until a key exists. Hermes tree + venv
  (Python 3.14.9) verified present on disk.
- **WhatsApp live: needs the owner's Business API credentials**
  (Business Manager + verified business + dedicated business number +
  Phone Number ID + access token + verify token + app secret —
  see `whatsapp/BUSINESS-API-DESIGN.md`). Adapter + simulated webhook
  verified locally; no real WhatsApp connection was made (no
  credentials exist). **Ban risk + owner override on record:** Meta
  terms §4.7 ban a primary AI assistant on a consumer account and
  unofficial automation gets the account banned; the owner ordered
  WhatsApp-first anyway (18:30 EET: "لما يبقي يتبند نبقي نتكلم").
  Telegram stays built as the ready fallback door.
- **Telegram live: needs the owner's bot token from BotFather.**
  Adapter + simulated update verified locally; no real Telegram
  connection was made (no token exists).
- **Dashboard: loopback only, no auth** (same as the kernel skeleton).
  Do not expose publicly without auth.

## RAM discipline

Free RAM was 118 MB at start (OpenClaw trial batch running), 1040 MB by
build time. No heavy installs, no model downloads, stdlib only. The
dashboard + proofs run as short-lived single processes.

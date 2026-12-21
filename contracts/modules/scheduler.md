# scheduler

**Status: EMPTY** — interface only, no implementation. (No merging before live testing finishes, per the owner's rule.)

## Purpose

Job store (one-shot + recurring, timezone-aware, conditions/exceptions), ticker
that fires on time, delivery (resume session / push unprompted), monitoring jobs.

## Source #1

**OpenDot** — `desktop/src/main/watchers/` (16 sources, 1s tick) +
`watchers/sources/schedule.ts` + `briefing/service.ts`; H2 42/50; MIT, CODE.

**Firing proof owed everywhere** (a routine actually delivering at the scheduled
time).

## Owns

Job store, ticker, delivery, monitors.

## Talks to (via kernel)

Agent loop, approval gate, notifications.

## Never owns

Job content.

## Interface

- Tools: `schedule.create` / `schedule.cancel`
- Topics: `scheduler.job-fired`, `scheduler.job-created`

## License flags

Emplio is AGPL-3.0 #2 for this slot (proactivity) — rebuild, never copy.

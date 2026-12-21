# quota

**Status: EMPTY** — interface only, no implementation. (No merging before live testing finishes, per the owner's rule.)

## Purpose

Usage accounting (per-user/per-day counters, plan limits, quota checks, limit
behaviour incl. block/warning/reset), Usage/Billing surface, redeem codes/plans.

## Source #1

**OpenMausBot** — `server/usage-caps.ts` + `UsageSection.tsx`; H60 44/50;
Apache-2.0, CODE.

## Owns

Counters, limits, checks, Usage/Billing surface.

## Talks to (via kernel)

Model-call path, chat UI, approval gate.

## Never owns

Pricing (config).

## Interface

- Tools: `quota.check` / `quota.record-usage`
- Topics: `quota.exceeded`, `quota.warning`

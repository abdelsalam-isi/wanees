# approval-gate

**Status: EMPTY** — interface only, no implementation. (No merging before live testing finishes, per the owner's rule.)

## Purpose

Per-action policy (allow/ask/deny), pending-approval store with TTL + expiry
resolution + audit, decide path releasing exactly one tool call, receipts.

## Source #1

**OpenDot** — `desktop/src/main/security/approval-broker.ts` (`ApprovalBroker`,
`requestDetailed`, 5-min default TTL, expiry resolves `"expired"`) +
`policy-engine.ts`; H19/H41/H42/H43 44/50 each; MIT, CODE.

Live-proven alternative: OpenFuse hash-bound 30-min gate, H19/H42/H43 32/50 LIVE.

## Owns

Policy table, pending store, decide path, receipts.

## Talks to (via kernel)

Tool execution (block/release), chat cards, audit log.

## Never owns

The tools, the transport.

## Interface

- Tools: `approval.request` / `approval.decide`
- Topics: `approval.requested`, `approval.decided`, `approval.expired`

## License flags

Emplio is AGPL-3.0 #2 for this slot — rebuild, never copy. OpenBot CopilotKit
Intelligence is paid/external, not liftable.

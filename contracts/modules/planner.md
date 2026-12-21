# planner

**Status: EMPTY** — interface only, no implementation. (No merging before live testing finishes, per the owner's rule.)

## Purpose

Plan document (ordered steps, dependencies, owner/reviewer, status per step),
execution tracking surviving turns, replanning record.

## Source #1

**KiloCode** — `packages/opencode/src/kilocode/tool/plan.ts` + `plan-file.ts` +
`plan-followup.ts`; plans 84/100; MIT, CODE.

## Owns

Plan doc, todo state, replan record.

## Talks to (via kernel)

Agent loop, approval gate, storage.

## Never owns

Tool execution, model reasoning.

## Interface

- Tools: `plan.create` / `plan.update` / `plan.replan`
- Topics: `plan.created`, `plan.updated`, `plan.replanned`

## License flags

Dyad `src/pro/` FSL 1.1 covers the plan format only — the file must not be copied.

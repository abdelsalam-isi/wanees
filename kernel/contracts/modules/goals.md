# goals

**Status: EMPTY** — interface only, no implementation. (No merging before live testing finishes, per the owner's rule.)

## Purpose

Goal record (target, cadence, current progress, milestones, status), progress
logging (dated entries, never overwriting history), status queries.

## Source #1

**OpenClaw** — `src/agents/tools/goal-tools.ts`; H64 40/50; MIT, CODE.

## Gap — build new

**No project has a real goal progress data model** — build new.

## Owns

Goal record, progress log, status queries.

## Talks to (via kernel)

Scheduler, memory, chat UI.

## Never owns

The plan to achieve the goal, the reminder.

## Interface

- Tools: `goal.create` / `goal.log-progress` / `goal.status`
- Topics: `goal.created`, `goal.progress-logged`

## License flags

Emplio is AGPL-3.0 #2 for this slot — rebuild, never copy.

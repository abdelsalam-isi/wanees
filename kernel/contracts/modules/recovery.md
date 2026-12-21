# recovery

**Status: EMPTY** — interface only, no implementation. (No merging before live testing finishes, per the owner's rule.)

## Purpose

Failure observation (every tool error returned into the agent loop as a
structured, typed observation — never swallowed, never a bare crash), retry
budget (bounded iteration/step budget with distinct terminal state), replan
record (explicit revised plan + what changed).

## Source #1

**AgentKai** — `agent.py` (`Agent.run` loop, `max_iterations = 25`, error boxed
into observation stream); **LIVE 96/100: H30 48 + H49 48**; Apache-2.0, LIVE.

Take the loop design, not a class — there is no dedicated replan module.

## Owns

Failure observation, retry budget, replan record.

## Talks to (via kernel)

Agent loop, tool layer, user surface.

## Interface

- Error events
- Topics: `recovery.replanned`, `recovery.budget-exhausted`

## License flags

NanoMuse is GPL-3.0 #2 for this slot — rebuild, never copy.

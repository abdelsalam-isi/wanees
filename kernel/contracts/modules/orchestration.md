# orchestration

**Status: EMPTY** — interface only, no implementation. (No merging before live testing finishes, per the owner's rule.)

## Purpose

Fan-out (spawn N workers, cap concurrency, per-worker context), run (each worker
its own session/tools), collect (wait for all, aggregate, stay silent until
reports are in), merge (one synthesised answer with per-worker citations).

## Source #1

**Agent Zero** — `helpers/parallel_tools.py` + `call_subordinate` + `parallel`;
H3 **48/50 LIVE** (parallel 3-way comparison, HTTP 200 in 87 s); MIT, LIVE.

Caveat: drives EXTERNAL CLIs, not in-process sub-agents.

## Owns

Fan-out, run, collect, merge.

## Talks to (via kernel)

Agent runtime, chat UI, approval gate.

## Never owns

The work itself.

## Interface

- Tools: `orchestration.spawn` / `orchestration.collect`
- Topics: `orchestration.worker-done`, `orchestration.merged`

## License flags

Emplio is AGPL-3.0 (orchestration tied) — rebuild, never copy.

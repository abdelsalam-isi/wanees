# isolation

**Status: EMPTY** — interface only, no implementation. (No merging before live testing finishes, per the owner's rule.)

## Purpose

Isolation unit (per-session/per-user/per-bot), memory write/read gate (what may
cross a session boundary), sandbox (private workspace, private network, egress
control).

## Source #1

**NanoMuse** — `tools/memory_tools.py` + `memory/`; H61 **50/50 LIVE**
("The secret did NOT leak across sessions"); **GPL-3.0 — rebuild, never copy**;
LIVE.

## Owns

Isolation unit, memory gate, sandbox.

## Talks to (via kernel)

Memory store, agent runtime, OS/container layer.

## Never owns

Authentication.

## Interface

- Tools: `isolation.check`
- Topics: `isolation.violation`

## License flags

**GPL-3.0 — this is the ONE #1 slot that is rebuild-only. Never copy NanoMuse code; rebuild the mechanism.**

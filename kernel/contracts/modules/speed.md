# speed

**Status: EMPTY** — interface only, no implementation. (No merging before live testing finishes, per the owner's rule.)

## Purpose

Streaming path end-to-end (token streaming, first-token emission, turn
detection/interruption, latency metrics).

## Source #1

**AgentKai** — `channels/webchat.py` (WebChat :18790) + `dashboard/`; H17
**50/50 LIVE** — first token avg 2.91 s; Apache-2.0, LIVE.

Note: 2.91 s is above the owner's <1 s bar — a model problem, not a loop problem.

## Owns

Streaming path, TTFT/full-reply metrics.

## Talks to (via kernel)

Provider layer, chat UI, observability.

## Never owns

Model choice.

## Interface

- Metrics events
- Topics: `speed.ttft-measured`

## License flags

NanoMuse is GPL-3.0 #2 for this slot — rebuild, never copy.

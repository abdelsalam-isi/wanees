# ideas

**Status: EMPTY** — interface only, no implementation. (No merging before live testing finishes, per the owner's rule.)

## Purpose

Idea store (generated ideas with source, status new/accepted/dismissed),
generation (daily/triggered, from memory + briefing + trends), digest rendering
+ delivery, accept path (accepted idea → task/plan).

## Source #1

**None exists — honest gap, build new.** Nearest surfaces: OpenDot briefing
(H65 30/50), OpenFuse ideas refresh/dismiss (H65 25/50 LIVE).

## Owns

Idea store, generation, digest, accept path.

## Talks to (via kernel)

Memory, scheduler, planner.

## Never owns

Factual truth of ideas.

## Interface

- Tools: `idea.generate` / `idea.decide`
- Topics: `idea.generated`, `idea.accepted`, `idea.dismissed`

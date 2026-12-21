# memory

**Status: EMPTY** — interface only, no implementation. (No merging before live testing finishes, per the owner's rule.)

## Purpose

Fact store scoped per user/agent/run with versions, write-time extraction +
read-time recall (ranked retrieval + searchable index), correction/deletion/export.

## Source #1

**OpenClaw** — `extensions/memory-core` + `memory-lancedb` + `memory-wiki` +
`search-api.ts`; H6 44/50; MIT, CODE.

## Gap — build new

**NO project has semantic conflict detection** (best H46 is 34) — must be built new.

## Owns

Fact store + versions, extraction + recall, correction/deletion/export.

## Talks to (via kernel)

Agent loop, conflict surface, storage.

## Never owns

Identity/auth, chat transcript.

## Interface

- Tools: `memory.remember` / `memory.recall` / `memory.correct`
- Topics: `memory.remembered`, `memory.conflict-detected`

## License flags

Emplio is AGPL-3.0 #3 for this slot — rebuild, never copy.

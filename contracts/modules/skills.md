# skills

**Status: EMPTY** — interface only, no implementation. (No merging before live testing finishes, per the owner's rule.)

## Purpose

Skill discovery (`SKILL.md` + frontmatter), loading into context/tool injection,
install/sync (marketplace/catalog/filesystem).

## Source #1

**KiloCode** — `packages/opencode/src/tool/skill.ts` +
`marketplace/installer.ts`; H11 46/50, H66 44/50; MIT, CODE.

## Owns

Discovery, loading, install/sync.

## Talks to (via kernel)

Agent loop, tool registry, storage.

## Never owns

Document rendering.

## Interface

- Tools: `skill.load` / `skill.install`
- Topics: `skill.loaded`, `skill.installed`

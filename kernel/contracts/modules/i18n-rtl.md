# i18n-rtl

**Status: EMPTY** — interface only, no implementation. (No merging before live testing finishes, per the owner's rule.)

## Purpose

Locale bundle (Arabic strings for every UI surface), `dir`/RTL layout switch,
chat rendering shell (Markdown, formatting, themes).

## Source #1

**KiloCode** — `packages/kilo-vscode/src/services/i18n/ar.ts` +
`packages/kilo-i18n/`; H15 37/50; MIT, CODE.

**Honest limit: NO project proved true RTL layout** — strings verified, layout
must be built and live-proven.

## Owns

Locale bundle, RTL switch, rendering shell.

## Talks to (via kernel)

Every page/component, chat UI.

## Never owns

Translation of model replies.

## Interface

- Config: `locale`
- Topics: `i18n.locale-changed`

## License flags

SillyTavern is AGPL-3.0 #3 for Arabic — rebuild, never copy.

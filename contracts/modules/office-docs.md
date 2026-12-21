# office-docs

**Status: EMPTY** — interface only, no implementation. (No merging before live testing finishes, per the owner's rule.)

## Purpose

Structured content → real `.pptx` / `.xlsx` with live formulas and consistent design.

## Source #1

- **pptx: open-design** — 43/50 (`skills/pptx/`, `deck-export.ts`, pptxgenjs), Apache-2.0, CODE.
- **xlsx: AgentKai** — 37/50 LIVE-partial. **Caveat: CSV, not .xlsx** (real `=SUMIF` in CSV, no spreadsheet library); goose 36/50 has the real `xlsx_tool.rs`.

## Owns

Both formats, live formulas, design.

## Talks to (via kernel)

Real libraries (`python-pptx`/`pptxgenjs`, `openpyxl`), file store, viewer.

## Never owns

Design taste; the CSV shortcut.

## Interface

- Tools: `office.make-pptx` / `office.make-xlsx`
- Topics: `office-doc.ready`

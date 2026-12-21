# pdf-gen

**Status: EMPTY** — interface only, no implementation. (No merging before live testing finishes, per the owner's rule.)

## Purpose

Structured data → rendered PDF → read-back (text extraction) → visual check → fix.

## Source #1

**Agent Zero** — `plugins/_office/tools/office_artifact.py` +
`helpers/libreoffice.py`; H5 45/50 **LIVE-PROVEN** (real PDF verified by
`pdftotext`, 25,866 B) — the only live-proven PDF; MIT, LIVE.

**The visual-review loop is missing everywhere** (see-it-and-fix-it end to end
unproven).

## Owns

Data → PDF → read-back → visual check → fix.

## Talks to (via kernel)

Renderer, file store, visual review.

## Interface

- Tools: `pdf.generate` / `pdf.read-back`
- Topics: `pdf.ready`, `pdf.fix-needed`

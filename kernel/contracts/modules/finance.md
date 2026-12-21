# finance

**Status: EMPTY** — interface only, no implementation. (No merging before live testing finishes, per the owner's rule.)

## Purpose

Compute sandbox (Python env where pandas/openpyxl are guaranteed present —
Emplio's auto-install-on-first-use is the mechanism), grounding rule (every
number computed from the file and checkable against it), artifact writer (CSV
stats/tables + real spreadsheet with live formulas, not formulas-as-text in chat).

## Source #1

**AgentKai** — `tools/__init__.py` (`exec` + Python stdlib `csv`/`statistics`);
**LIVE 87/100: H32 50/50 + H53 37** (sales.csv total 19,000 EGP, every number
matched ground truth); Apache-2.0, LIVE.

Honest limit: the module to build ("guaranteed-python-env + compute-then-write
+ report the file") exists whole in none of the three.

## Owns

Compute sandbox, grounding rule, artifact writer.

## Talks to (via kernel)

File tools, python executor, chat.

## Never owns

The model, the data, finance advice.

## Interface

- Tools: `finance.analyse`
- Topics: `finance.artifact-ready`

## License flags

Emplio is AGPL-3.0 #3 for this slot; NanoMuse is GPL-3.0 #2 — both rebuild,
never copy.

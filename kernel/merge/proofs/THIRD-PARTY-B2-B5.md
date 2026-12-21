# Third-party attributions — borrows B2–B5 (for the parent to consolidate into THIRD_PARTY_NOTICES.md)

## B2 — OpenMausBot quota / billing module

- Project: OpenMausBot
- Licence: Apache License 2.0 (verified on disk:
  `~/workspace/openmausbot-trial/LICENSE`)
- What was taken: the DESIGN of the quota/billing module —
  append-only JSONL usage ledger (one file per month), counted-tokens
  rule (fresh input + output, cached input deducted), 80% warn band —
  from `server/usage-caps.ts`, with the Usage page
  (`src/components/UsageSection.tsx`) read for the surface design.
  Rebuilt for this kernel (per-user daily plan quota); no code copied
  verbatim.
- Copyright: Copyright the OpenMausBot authors (see the project's
  LICENSE/NOTICE files). This project is not affiliated with or
  endorsed by OpenMausBot.

## B3 — open-design video-generation provider skills

- Project: open-design
- Licence: Apache License 2.0 (per `BEST-OF-EACH-MERGE-MAP-20261126.md`
  §§13–14; no local tree to verify against)
- What was taken: the provider implementations behind
  `skills/remotion/`, `skills/sora/`, `skills/venice-video/`,
  `skills/fal-video-edit/` + `executeGenerateVideo` — implemented from
  the documented spec + the providers' public API docs (no skill files
  available locally; nothing copied).
- Copyright: Copyright the open-design authors. This project is not
  affiliated with or endorsed by open-design.

## B4 — open-design pptx generation skills

- Project: open-design
- Licence: Apache License 2.0 (per `BEST-OF-EACH-MERGE-MAP-20261126.md`
  §16; no local tree to verify against)
- What was taken: the pptx generation design behind `skills/pptx/`,
  `skills/pptx-generator/` + `apps/daemon/src/deck-export.ts` —
  implemented from the documented spec with python-pptx (no skill
  files available locally; nothing copied).
- Copyright: Copyright the open-design authors. This project is not
  affiliated with or endorsed by open-design.

## B5 — goose xlsx tool design

- Project: goose
- Licence: Apache License 2.0 (per `BEST-OF-EACH-MERGE-MAP-20261126.md`
  §16; no local tree to verify against)
- What was taken: the DESIGN of the real spreadsheet tool (cells,
  worksheets, live formulas) from
  `crates/goose-mcp/src/computercontroller/xlsx_tool.rs`, ported to
  Python/openpyxl. No Rust code copied.
- Copyright: Copyright the goose authors. This project is not
  affiliated with or endorsed by goose.

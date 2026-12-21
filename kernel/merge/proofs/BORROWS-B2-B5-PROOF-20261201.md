# Borrows B2–B5 — proof (taken 1 Dec 2026, owner-approved 00:35 EET)

All four takes are built in staging only (`merge/` + `kernel/`). Live v1
and the live WhatsApp stack were not touched. No file in the source
trees was edited (OpenMausBot was read only; open-design and goose have
no local tree — see the honesty notes below).

## Test results (all green, run 1 Dec 2026)

| Suite | Command | Result |
|---|---|---|
| B2 TS quota | `node kernel/test/quota.ts` | 10/10 checks passed |
| B2 Python client | `python3 -m unittest tests.test_borrows_b2` | 10/10 tests OK |
| B3 video providers | `python3 -m unittest tests.test_borrows_b3` | 16/16 tests OK |
| B4/B5 office-docs | `.venv-office/bin/python -m unittest tests.test_borrows_b4_b5` | 10/10 tests OK |
| B4/B5 TS module | `node kernel/test/office-docs.ts` | 4/4 checks passed |
| Existing TS smoke | `node kernel/test/smoke.ts` | ok (base + slice-0 gaps 1–6) |
| Kernel boot | `WANEES_DATA_DIR=/tmp/wanees-kernel-bootcheck node kernel/run.ts` | boots; both modules start (see log below) |
| Full merge suite, system python | `python3 -m unittest discover -s tests` | 68 tests OK (1 skipped: b4/b5 needs the office venv) |
| Full merge suite, office venv | `.venv-office/bin/python -m unittest discover -s tests` | 77 tests OK |

Kernel boot log (excerpt):
`quota module started (plans FREE 300K / PRO 3M / MAX 9M / ULTRA 27M per UTC day)`
`office-docs module started (builders: python-pptx / openpyxl via merge/.venv-office)`
`Kernel up: http://127.0.0.1:18931 (auth required)`

## B2 — Quota / billing (OpenMausBot, Apache-2.0)

- **Source provenance:** read on disk —
  `~/workspace/openmausbot-trial/server/usage-caps.ts` (ledger + cap
  engine) and `src/components/UsageSection.tsx` (Usage page). Licence
  verified on disk: `openmausbot-trial/LICENSE` is Apache-2.0.
  Rebuilt, NOT copied verbatim: the design taken is the append-only
  JSONL ledger (one file per month, incremental re-read), the counted
  tokens rule (fresh input + output, cached input deducted), and the
  80% warn band. What differs: OpenMausBot caps a server/bot in USD +
  tokens; this module caps ONE USER per UTC day by PLAN. The Usage page
  itself was not ported (no web UI in the kernel yet) — its data is the
  `quota.usage` tool.
- **What was built:**
  - `kernel/src/quota.ts` — `QuotaStore` + module factory. Plans FREE
    300K / PRO 3M / MAX 9M / ULTRA 27M per UTC day; tools
    `quota.check` / `quota.record` / `quota.usage`; bus topics
    `quota.check` / `quota.record` / `quota.usage` with request/response.
    Ledger: `<dataDir>/quota/usage-<YYYY-MM>.jsonl`.
  - `merge/wanees/quota_client.py` — delegate-side client over the SAME
    ledger files (same format, same arithmetic), plus `record_total()`
    for the delegate's single-token-total usage reports.
  - Registered + started in `kernel/run.ts`.
- **Boundary proof (TS + Python, both):** 299,999 used → check(1)
  allowed, remaining 1; 300,000 used → check(1) blocked, reached=true,
  resetsAt = next UTC midnight. PRO 3M / MAX 9M / ULTRA 27M allow at
  exactly the limit, block at limit+1. Cached input: input 1000 /
  cached 400 / output 100 counts 700. Warn band: 240,000/300,000 →
  percent 80, warn=true. UTC day rollover resets the count.
- **Shared-ledger cross-check (run live):** Python recorded 299,999 for
  `u-x` → TS read 299,999 and check(1) allowed → TS recorded 1 more →
  Python read 300,000. Both sides see each other's records.
- **Licence:** Apache-2.0 (OpenMausBot). Attribution in
  `merge/proofs/THIRD-PARTY-B2-B5.md`. No licence change to the backend.
- **Integration point left for the parent (slice 1):** `delegate.py` /
  `run_real()` were NOT edited. The exact hook is documented in the
  `quota_client.py` header (INTEGRATION POINT block) and here:
  1. Top of `run_real()`, after `sandbox.mkdir(...)`: build
     `QuotaClient()`, `check(ctx.user_id, plan, estimated_tokens)`; on
     `allowed == False` return the `blocked` result dict with
     `error_kind: "quota_exceeded"` (exact dict in the docstring).
  2. End of `run_real()`, before the final return:
     `_quota.record_total(ctx.user_id, tokens=result["usage"].get("tokens", 0), model=result.get("model", ""))`.
  `plan` comes from the main loop (owns the user's plan; default FREE
  until a plan store exists). Until wired, the delegate path records
  nothing and the kernel enforces nothing on it — known gap, not a
  silent pass.
- **Test anchor:** `test_borrows_b2.py::TestIntegrationPoint` reads
  `delegate.py` as text (never imports it — slice 1 owns it and may
  leave it mid-edit) and asserts `def run_real`, `def _run_attempt`,
  `sandbox.mkdir` still exist.

## B3 — Video-generation provider skills (open-design, Apache-2.0)

- **Source provenance — HONESTY NOTE:** no open-design tree exists
  locally. Verified with `ls`: no `open-design*` under `~/workspace`
  (the borrow list's method note says the same). The four providers
  were implemented from the merge map's documented spec (merge map
  §§13–14: skill paths + `executeGenerateVideo` boundary) plus the
  providers' public API docs — NOT copied from the skill files. The
  Venice endpoints were verified against Venice's public docs
  (docs.venice.ai: `POST /video/queue` → `queue_id`, `POST
  /video/retrieve` poll, `POST /video/complete`); Sora against OpenAI's
  public Videos API (`POST /v1/videos`, poll, `GET .../content`); fal
  against fal's public queue API (submit → GET status → GET result).
- **What was built** (`merge/wanees/agent/` + `merge/wanees/plugins/video_gen/`):
  - `agent/video_gen_provider.py` — standalone ABC mirroring Hermes'
    `agent/video_gen_provider.py` (same response shape, same
    `generate()` signature, same capability keys) + stdlib `HttpClient`
    (injectable for tests). Imports nothing from the Hermes tree.
  - `agent/video_gen_registry.py` — register/list/get_active_provider
    with Hermes' resolution rule (configured name wins, unknown fails
    closed; else the single available provider auto-selects).
  - `plugins/video_gen/{remotion,sora,venice_video,fal_video_edit}/` —
    one provider each, `PROVIDER` instance + `provider.py`:
    `sora` (OpenAI Videos API, `OPENAI_API_KEY`, models sora-2 /
    sora-2-pro, 4/8/12 s snap), `venice-video` (Venice queue API,
    `VENICE_API_KEY`, Wan 2.5 text/image-to-video),
    `fal-video-edit` (fal queue API, `FAL_KEY`, Veo 3.1 default family,
    image_url → image-to-video endpoint = edit/animate),
    `remotion` (LOCAL renderer, no key: `npx remotion render` against
    a project dir, `WANEES_REMOTION_PROJECT`).
  - The dispatch shell was NOT touched (Hermes
    `tools/video_generation_tool.py` already is the shell); these are
    provider implementations only, per the borrow row.
- **Proof:** `discover()` registers all four; each reports
  capabilities + model list; with no keys, no provider is available
  and `get_active_provider()` is None; with only `OPENAI_API_KEY` set,
  Sora auto-selects; a configured unknown name fails closed. Every
  provider's `generate()` without its key returns `success: false`,
  `error_type: missing_key`, naming the env-var NAME only (never a
  value). The full job → poll → result flow was proven per provider
  against a fake HTTP transport (Sora create→processing→completed→
  content download; Venice queue→PROCESSING→COMPLETED+download_url→
  download→complete; fal submit→IN_PROGRESS→COMPLETED→result→
  download), each writing the exact fake MP4 bytes to disk; duration
  snapping proven (5 s → 4 s). Remotion fails closed naming the missing
  project dir, and renders via a fake runner when a project exists.
- **NOT proven (stated plainly):** no live provider call was made — no
  provider key exists in staging, and no key value was ever handled.
  Endpoint shapes are from public docs; a live generation per provider
  is still owed once keys are wired. Voiceover-sync assembly is
  build-new (no project ships it) and was not attempted here.
- **Licence:** Apache-2.0 (open-design, per merge map). Attribution in
  `merge/proofs/THIRD-PARTY-B2-B5.md`.

## B4 — pptx generation (open-design, Apache-2.0)

- **Source provenance — HONESTY NOTE:** no open-design tree exists
  locally (same `ls` verification as B3). Implemented from the merge
  map's documented spec (merge map §16: `skills/pptx/`,
  `skills/pptx-generator/`, `deck-export.ts` with pptxgenjs) using
  python-pptx, the map's named library for this side. Nothing copied.
- **What was built:**
  - `merge/wanees/office_docs/pptx.py` — deck spec → real .pptx
    (python-pptx), layouts `title` / `bullets` / `table` on the blank
    layout, one consistent design system (navy + gold, FYG identity).
  - `merge/wanees/office_docs/__init__.py` + `cli.py` / `__main__.py`
    — `create_pptx()` + a stdin-spec / one-JSON-line CLI the kernel
    spawns.
  - `kernel/src/office-docs.ts` — kernel module `office-docs`, tools
    `office-docs.create-pptx` / `office-docs.create-xlsx`, bus
    request/response, spawns `merge/.venv-office/bin/python -m
    wanees.office_docs` (spec on stdin, no temp file).
  - `merge/.venv-office/` (new staging venv): python-pptx 1.0.2 +
    openpyxl 3.1.5. Note: system python3 has openpyxl 3.1.2 but user-site
    is disabled (`ENABLE_USER_SITE: False`) and `python-pptx` was not
    installed anywhere — the venv is the durable home for both libs.
    (A `pip install --user` copy of python-pptx 1.0.2 also landed in
    `~/.local` during setup; the venv does not depend on it.)
- **Proof:** deck spec (title + bullets + table slides) builds a real
  .pptx and reads back with all text present (3 slides; "Test Deck",
  "first point", "Rent", "500" all found). Proof artifact:
  `merge/proofs/evidence/borrows-b4-b5-deck.pptx` (31,268 B,
  sha256 `29a9cdb623f403549922921633b4472a0c0c2c355ea961ad0a761f6fdf73f0f8`).
  LibreOffice headless converted it to PDF (28,809 B) — it renders.
  Bad specs fail closed (empty slides, unknown layout).
- **Licence:** Apache-2.0 (open-design, per merge map). Attribution in
  `merge/proofs/THIRD-PARTY-B2-B5.md`.

## B5 — xlsx generation (goose, Apache-2.0)

- **Source provenance — HONESTY NOTE:** no goose tree exists locally
  (same `ls` verification). The TOOL DESIGN was ported from the merge
  map's documented spec (merge map §16: goose `xlsx_tool.rs` — real
  spreadsheet tool: cells, worksheets, formulas) to Python/openpyxl.
  No Rust code was copied (our stack is TS/Python, not Rust) — this is
  a design port, as the borrow row requires.
- **What was built:**
  - `merge/wanees/office_docs/xlsx.py` — workbook spec → real .xlsx
    (openpyxl): named worksheets, typed cells (numbers stay numbers),
    live formulas (any string starting with `=` is stored as a formula,
    plus an explicit `formulas` map), header styling, freeze panes,
    column widths.
  - Same `office-docs` kernel module as B4 (one module owns both
    formats, per the merge-map boundary).
- **Proof:** workbook spec (Budget sheet: Rent 500 / Food 300 /
  Transport 200, `B6 =SUM(B3:B5)`; Notes sheet cross-sheet formula
  `A2 =SUM(Budget!B3:B5)`) builds a real .xlsx; read-back with
  `data_only=False` shows the formulas stored as formulas (`B6`
  `data_type: f`, value `=SUM(B3:B5)`), values typed as numbers.
  LibreOffice headless converted it to CSV and **computed B6 = 1000**
  (500+300+200) — the live formula genuinely computes. Proof artifact:
  `merge/proofs/evidence/borrows-b4-b5-book.xlsx` (5,734 B,
  sha256 `4addd61fe4a5c400f457f78d89a281426306ef6ef822b5e0fbacae176c6ee33e`).
  A formula not starting with `=` fails closed; empty workbook fails closed.
- **Licence:** Apache-2.0 (goose, per merge map). Attribution in
  `merge/proofs/THIRD-PARTY-B2-B5.md`.

## Files changed / added (staging only)

- `kernel/src/quota.ts` (new), `kernel/test/quota.ts` (new)
- `kernel/src/office-docs.ts` (new), `kernel/test/office-docs.ts` (new)
- `kernel/run.ts` (edited: register + start `quota` and `office-docs`)
- `merge/wanees/quota_client.py` (new)
- `merge/wanees/agent/__init__.py`, `agent/video_gen_provider.py`,
  `agent/video_gen_registry.py` (new)
- `merge/wanees/plugins/__init__.py`,
  `plugins/video_gen/__init__.py`,
  `plugins/video_gen/{remotion,sora,venice_video,fal_video_edit}/__init__.py`
  + `provider.py` (new)
- `merge/wanees/office_docs/__init__.py`, `pptx.py`, `xlsx.py`,
  `cli.py`, `__main__.py` (new)
- `merge/tests/test_borrows_b2.py`, `test_borrows_b3.py`,
  `test_borrows_b4_b5.py` (new)
- `merge/.venv-office/` (new staging venv: python-pptx 1.0.2, openpyxl 3.1.5)
- `merge/proofs/BORROWS-B2-B5-PROOF-20261201.md` (this file),
  `merge/proofs/BORROWS-B2-B5-STATUS.md`,
  `merge/proofs/THIRD-PARTY-B2-B5.md`,
  `merge/proofs/evidence/borrows-b4-b5-deck.pptx`,
  `merge/proofs/evidence/borrows-b4-b5-book.xlsx`
- NOT touched: `MERGE-STATUS.md`, `BORROW-LIST.md`,
  `THIRD_PARTY_NOTICES.md`, `merge/wanees/delegate.py`,
  `merge/wanees/main_loop.py`, `merge/wanees/gate.py`, live `v1/`,
  any source tree (`openmausbot-trial`, `hermes-trial`).

## Open / owed (not blockers for these takes)

1. B2 hook into `delegate.py::run_real()` — parent wires after slice 1
   (exact hook documented above + in `quota_client.py`).
2. B3 live generation per provider — needs provider keys; none exist in
   staging and none were handled here.
3. B4/B5: a plan store for user plans (quota defaults to FREE per call
   until one exists); a Usage/Billing UI surface (data exists via
   `quota.usage`, no web UI in the kernel yet — same as the OpenMausBot
   Usage page, which was read for design but not ported).
4. Note for the parent: while working, the slice-1 agent was
   concurrently editing `merge/wanees/delegate.py` (it now imports
   `wanees.delegation`, whose `delegation.py` has a broken `re.compile`
   at import time — `re.error: global flags not at the start of the
   expression`). That is slice-1's in-progress state, not mine; I did
   not touch those files. My B2 integration test reads `delegate.py`
   as text instead of importing it for exactly this reason.

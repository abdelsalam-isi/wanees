# Wanees merged backend — THIRD-PARTY NOTICES

Consolidated 2026-12-01 from the per-borrow fragments in
`merge/proofs/THIRD-PARTY-B1.md` and `merge/proofs/THIRD-PARTY-B2-B5.md`.
Base licence position: `merge/LICENSE-NOTICE.md` — the whole merged
backend is GPL-3.0-or-later (nanoMuse); Hermes is MIT. Every borrow below
is MIT or Apache-2.0 (permissive, copyable with attribution) — no borrow
changes the backend licence.

## Base components

- **nanoMuse** — GPL-3.0-or-later (Python runtime 1.0.9, relay 0.31.1,
  Android app). Source: `~/workspace/nanomuse-trial/`. Keep all copyright
  headers.
- **Hermes** — MIT (Copyright (c) 2025 Nous Research). Source:
  `~/workspace/hermes-trial/` (v0.23.4). Copyright + permission notice
  kept in all copies.

## B1 — Rakazo (Apache License 2.0) — TAKEN 2026-12-01

- Source project: Rakazo (trial tree `~/workspace/rakazo-trial`,
  `LICENSE` verified Apache-2.0). Owner approved 2026-12-01 00:35 EET.
- Borrowed mechanism: trigger-scoped approval expiry — unattended
  approval cards (routine / webhook / bot_message / spawn / tickets)
  expire unanswered after 30 minutes (configurable 1 minute–30 days);
  user-chat cards stay open until answered.
- Source mechanism reference (read-only):
  `packages/core/src/runs/action-approval.ts:253–282`
  (`UNATTENDED_APPROVAL_EXPIRE_AFTER_MS`,
  `unattendedApprovalExpireAfterMs`, `UNATTENDED_TRIGGERS`,
  `approvalCardExpires`).
- Form of the take: REBUILT in Python — no Rakazo code was copied
  (Rakazo is TypeScript/Prisma; the merge is Python). The re-ask-after-
  expiry loop from the source was deliberately NOT copied.
- Destination: `merge/sidecar/nanomuse/sentinel/policy.py`, loaded by
  `merge/wanees/approval_expiry.py`; enforced by the kernel approval-gate
  card store (`merge/wanees/gate.py`, per-card expiry).
- Licence consequence: none — Apache-2.0 is permissive; the merged
  backend stays GPL-3.0-or-later. Attribution is this notice.
- Full Apache-2.0 text: see the Rakazo `LICENSE` in the trial tree and
  https://www.apache.org/licenses/LICENSE-2.0.
- Proof: `merge/proofs/SLICE1-PROOF-20261201.md`.

## B2 — OpenMausBot quota / billing module (Apache License 2.0) — TAKEN 2026-12-01

- Project: OpenMausBot. Licence: Apache License 2.0 (verified on disk:
  `~/workspace/openmausbot-trial/LICENSE`). Owner approved 2026-12-01
  00:35 EET.
- What was taken: the DESIGN of the quota/billing module —
  append-only JSONL usage ledger (one file per month), counted-tokens
  rule (fresh input + output, cached input deducted), 80% warn band —
  from `server/usage-caps.ts`, with the Usage page
  (`src/components/UsageSection.tsx`) read for the surface design.
  Rebuilt for this kernel (per-user daily plan quota); no code copied
  verbatim.
- Destination: `kernel/src/quota.ts` + `merge/wanees/quota_client.py`.
- Copyright: Copyright the OpenMausBot authors (see the project's
  LICENSE/NOTICE files). This project is not affiliated with or
  endorsed by OpenMausBot.
- Proof: `merge/proofs/BORROWS-B2-B5-PROOF-20261201.md`.

## B3 — open-design video-generation provider skills (Apache License 2.0) — TAKEN 2026-12-01

- Project: open-design. Licence: Apache License 2.0 (per
  `BEST-OF-EACH-MERGE-MAP-20261126.md` §§13–14; no local tree to verify
  against). Owner approved 2026-12-01 00:35 EET.
- What was taken: the provider implementations behind
  `skills/remotion/`, `skills/sora/`, `skills/venice-video/`,
  `skills/fal-video-edit/` + `executeGenerateVideo` — implemented from
  the documented spec + the providers' public API docs (no skill files
  available locally; nothing copied).
- Destination: `merge/wanees/agent/video_gen_provider.py`,
  `video_gen_registry.py`, `merge/wanees/plugins/video_gen/`.
- Copyright: Copyright the open-design authors. This project is not
  affiliated with or endorsed by open-design.
- Proof: `merge/proofs/BORROWS-B2-B5-PROOF-20261201.md`.

## B4 — open-design pptx generation skills (Apache License 2.0) — TAKEN 2026-12-01

- Project: open-design. Licence: Apache License 2.0 (per
  `BEST-OF-EACH-MERGE-MAP-20261126.md` §16; no local tree to verify
  against). Owner approved 2026-12-01 00:35 EET.
- What was taken: the pptx generation design behind `skills/pptx/`,
  `skills/pptx-generator/` + `apps/daemon/src/deck-export.ts` —
  implemented from the documented spec with python-pptx (no skill
  files available locally; nothing copied).
- Destination: `merge/wanees/office_docs/pptx.py` +
  `kernel/src/office-docs.ts`.
- Copyright: Copyright the open-design authors. This project is not
  affiliated with or endorsed by open-design.
- Proof: `merge/proofs/BORROWS-B2-B5-PROOF-20261201.md`.

## B5 — goose xlsx tool design (Apache License 2.0) — TAKEN 2026-12-01

- Project: goose. Licence: Apache License 2.0 (per
  `BEST-OF-EACH-MERGE-MAP-20261126.md` §16; no local tree to verify
  against). Owner approved 2026-12-01 00:35 EET.
- What was taken: the DESIGN of the real spreadsheet tool (cells,
  worksheets, live formulas) from
  `crates/goose-mcp/src/computercontroller/xlsx_tool.rs`, ported to
  Python/openpyxl. No Rust code copied.
- Destination: `merge/wanees/office_docs/xlsx.py` (same `office-docs`
  module as B4).
- Copyright: Copyright the goose authors. This project is not
  affiliated with or endorsed by goose.
- Proof: `merge/proofs/BORROWS-B2-B5-PROOF-20261201.md`.

## Expanded-list takes — TAKEN 2026-12-01 (owner full delegation, exams)

Announcements batched into the finish report (one «يا عبدالسلام، حط كذا
في كذا» line per take — see MERGE-STATUS.md). Every take below was
verified against its source tree on disk (pointer checked, licence read
from the source LICENSE file) before building. AGPL/GPL/FSL pieces were
rebuilt as mechanisms, never copied.

### Slice 3

- **OpenClaw memory-core (MIT)** — `extensions/memory-core` +
  `extensions/memory-lancedb` + `extensions/memory-core/search-api.ts`
  (verified: `~/workspace/wanees-trials/projects/openclaw-main/`).
  Taken: the search API + capture/recall shape, rebuilt in Python over
  the ONE product store (`memory.db`). Vector backend is a file-backed
  TF-IDF store (`data/memory_vectors.json`); `lancedb` is not installed
  in staging, so the LanceDB backend is a swappable interface, not a
  live dependency. Destination: `merge/wanees/memory_core.py`.
  Proof: `merge/proofs/SLICE3-PROOF-20261201.md` (tests/test_slice3.py).

### Slice 5

- **OmniParser (CC BY 4.0)** — GUI-grounding model, verified:
  `~/workspace/wanees-trials/projects/OmniParser-master/` (`omnitool/`,
  `util/`). Taken: the grounding adapter shape (screenshot -> elements).
  No model weights exist in staging; the live adapter fail-closes and
  a labelled test detector proves the operator loop. Destination:
  `merge/wanees/grounding.py` (+ `merge/wanees/phone_operator.py`).
  Proof: `merge/proofs/SLICE5-PROOF-20261201.md`.
- **SeeClick (Apache License 2.0)** — GUI-grounding model, verified:
  `~/workspace/wanees-trials/projects/SeeClick-main/` (`agent_tasks/`,
  `synapse/`). Taken: the click-point adapter shape (instruction ->
  click point). Same weights caveat as OmniParser. Destination:
  `merge/wanees/grounding.py` (model=`seeclick`).
  Proof: `merge/proofs/SLICE5-PROOF-20261201.md`.

### Slice 6

- **KiloCode plans (MIT)** — `packages/kilo-memory/src/capture/plan.ts`
  + `packages/core/src/session/todo.ts` (verified:
  `~/workspace/wanees-trials/projects/kilocode-main/`). Taken: the
  plan-file mechanism (write plan to a file, follow step by step, todo
  tracking, saved-plan revision). Its skills + MCP client NOT taken
  (§B N4/N5). Destination: `merge/wanees/plans.py`.
  Proof: `merge/proofs/SLICE6-PROOF-20261201.md`.
- **gemini-cli typed errors + loop detection (Apache License 2.0)** —
  `packages/core/src/tools/tool-error.ts` +
  `packages/core/src/services/loopDetectionService.ts` (verified:
  `~/workspace/wanees-trials/projects/gemini-cli-main/`). Taken: the
  typed-error type, the loop detector (same call 3x = loop), saved-plan
  revision. Its browser agent NOT taken (§B N6). Destination:
  `merge/wanees/error_recovery.py`.
  Proof: `merge/proofs/SLICE6-PROOF-20261201.md`.
- **ADK PlanReActPlanner (Apache License 2.0)** —
  `src/google/adk/planners/plan_re_act_planner.py` (verified:
  `~/workspace/wanees-trials/projects/adk-python-main/`). Taken: the
  replanning planner mechanism (plan -> execute -> replan the remainder,
  max 3 replans) + SequentialAgent step order. Destination:
  `merge/wanees/error_recovery.py` (`ReplanPlanner`).
  Proof: `merge/proofs/SLICE6-PROOF-20261201.md`.
- **opencode-dev video-generate plugin (MIT)** —
  `packages/core/src/tool/plugin/video-generate.ts` (verified:
  `~/workspace/wanees-trials/projects/opencode-dev/`). Taken: ONLY the
  plugin dispatch shell; the providers stay B3's. Destination:
  `merge/wanees/video_plugin.py`.
  Proof: `merge/proofs/SLICE6-PROOF-20261201.md`.
- **Agent Zero PDF generation (MIT)** — `OfficeArtifact` +
  `libreoffice.py` (`find_soffice()`) (verified:
  `~/workspace/agent-zero-trial/`, LICENSE: MIT, Copyright (c) 2025
  Agent Zero, s.r.o). Taken: the mechanism (find LibreOffice, convert,
  verify by reading back with `pdftotext`). Its orchestration NOT taken
  (Hermes delegate slot). Destination: `merge/wanees/office_docs/pdf.py`.
  Proof: `merge/proofs/SLICE6-PROOF-20261201.md` (real PDF, live).
- **MetaGPT local Stable Diffusion (MIT)** — `TextToImage` + `SDEngine`
  (verified: `~/workspace/wanees-trials/projects/MetaGPT-main/`,
  `metagpt/tools/metagpt_text_to_image.py`). Taken: the local-SD adapter
  shape. No weights exist in staging; it fail-closes (no fake image).
  Destination: `merge/wanees/image_local.py`.
  Proof: `merge/proofs/SLICE6-PROOF-20261201.md`.
- **OpenFuse goals API (MIT)** — `POST /goals`,
  `POST /goals/:id/milestones/:milestoneId` + `createGoal`/`updateGoal`
  (verified: `~/workspace/openfuse-trial/apps/server/src/engine/routes.ts`
  + `service.ts`). Taken: the goals API shape. Its approval gate NOT
  taken (§B N12). Destination: `merge/wanees/goals.py`.
  Proof: `merge/proofs/SLICE6-PROOF-20261201.md`.
- **stagehand MCP server (MIT)** — `stagehand-facade` stdio MCP bin
  (`run`/`snapshot`/`screenshot`) + WebMCP (merge-map spec;
  `~/workspace/wanees-trials/projects/stagehand-main/` holds cli/
  extension/protocol/sdk — the exact facade path was NOT found in this
  checkout, so the take is the MCP-server SHAPE from the spec, recorded
  as such). Its browser account story NOT taken (§B N6). Destination:
  `merge/wanees/mcp_server.py` (stagehand tool group).
  Proof: `merge/proofs/SLICE6-PROOF-20261201.md`.
- **browser-use MCP server (MIT)** — CLI `--cli-mcp`, 4 tools
  (`browser_exec`, `browser_screenshot`, `browser_login`,
  `browser_feedback`) (verified:
  `~/workspace/wanees-trials/projects/browser-use/browser_use/mcp/`).
  Taken as the second tool group of the ONE MCP server (the expanded
  list said take only one MCP-server shape; the two tool sets are
  complementary, not duplicates — recorded decision). Destination:
  `merge/wanees/mcp_server.py` (browser-use tool group).
  Proof: `merge/proofs/SLICE6-PROOF-20261201.md`.
- **AgentKai error-recovery loop (Apache License 2.0)** — error-as-
  observation + bounded 25-iteration budget (`max_iterations = 25`)
  (verified: `~/workspace/agentkai-trial/src/agentkai/agent.py`). Taken:
  the loop DESIGN, not a class. Destination:
  `merge/wanees/error_recovery.py` (`run_recovery_loop`).
  Proof: `merge/proofs/SLICE6-PROOF-20261201.md`.
- **SillyTavern Arabic locale (AGPL-3.0 — REBUILD ONLY)** —
  `public/locales/ar-sa.json` (verified:
  `~/workspace/wanees-trials/projects/SillyTavern-release/`). Taken: the
  locale APPROACH only — every string below is written fresh for Wanees;
  `ar-sa.json` was never copied (used as a checklist of which surfaces
  need strings). True RTL layout NOT proven anywhere — build-new, owed.
  Destination: `merge/wanees/locales/ar.py`.
  Proof: `merge/proofs/SLICE6-PROOF-20261201.md`.

### Phase 2

- **emplio self-created agents + self-written skills (AGPL-3.0 — REBUILD
  ONLY)** — verified: `~/workspace/wanees-trials/projects/emplio-main/`
  (README: agents made by itself, skills as `SKILL.md` folders,
  tools saved one file per area, `LESSONS.md` last 40). Taken: the
  MECHANISM rebuilt — agent-authored draft skills (approval-gated,
  forbidden tools refused, passwords never recorded), lessons capped
  at 40. No emplio code copied. Destination: `merge/wanees/self_skills.py`.
  Proof: `merge/proofs/PHASE2-PROOF-20261201.md`.
- **OpenBot voice realtime (MIT template)** — OpenAI realtime WebRTC /
  xAI realtime WS, live captions, interrupt, Voice card transcript
  (verified: `~/workspace/wanees-trials/projects/OpenBot-main/`).
  CopilotKit Intelligence is separately licensed — external dependency,
  never lifted. Taken: the voice plugin interface shape only; the voice
  DECISION is still owed, so it fail-closes. Destination:
  `merge/wanees/voice.py` (provider=`openbot-realtime`).
  Proof: `merge/proofs/PHASE2-PROOF-20261201.md`.
- **LiveKit Agents voice loop (Apache License 2.0)** — `AgentSession` +
  `stt/stt.py` + `tts/tts.py` + plugins (verified:
  `~/workspace/wanees-trials/projects/livekit-agents-main/`). Taken: the
  streaming STT -> LLM -> TTS interface shape with VAD, turn detection,
  interruption. Interface only until the voice decision lands.
  Destination: `merge/wanees/voice.py` (provider=`livekit`).
  Proof: `merge/proofs/PHASE2-PROOF-20261201.md`.
- **pipecat voice pipeline (BSD 2-Clause)** — voice pipeline framework
  (verified: `~/workspace/wanees-trials/projects/pipecat-main/`,
  LICENSE: BSD 2-Clause, Copyright (c) 2024–2026, Daily). Taken: the
  pipeline shape (STT -> LLM -> TTS processors) as the third voice
  provider shape. Interface only until the voice decision lands.
  Destination: `merge/wanees/voice.py` (provider=`pipecat`).
  Proof: `merge/proofs/PHASE2-PROOF-20261201.md`.
- **ToolHive MCP server runner (Apache License 2.0)** — MCP platform /
  server runner (verified:
  `~/workspace/wanees-trials/projects/toolhive-main/`, LICENSE Apache-2.0).
  Taken: the runner shape — register, supervise, route, kill orphans.
  Destination: `merge/wanees/mcp_host.py`.
  Proof: `merge/proofs/PHASE2-PROOF-20261201.md`.

### NOT taken (verified, then deliberately not taken)

- **OpenHands code loop — NOT taken (phase-2 test verdict: NOT NEEDED,
  proven live 2026-12-01).** The §10 Q9 test ran a real bounded code
  task through the Hermes delegate (2 turns, test reported passing —
  «All tests passed»): the delegate already does build -> test -> fix
  -> re-test inside its allowlist, so the OpenHands take adds nothing.
  Evidence: `merge/proofs/evidence-OPENHANDS-20261130-232025.json` (+
  the live H4 run in `merge/proofs/evidence-SLICE2-*.json`).
- **The 25 needs-verification projects** (cline, nod, zed, letta-code,
  bolt.diy, crewAI, openinstinct-merit, smolagents, suparagent,
  SWE-agent, langchain-master, openmanus, agenticseek, flowbots,
  tripmate, mini-swe-agent, Agent-S, langgraph, textgen, pr-agent,
  herdr, AppAgent-main, artemis, nanobot, codex): nothing taken, no
  guessing — as ordered.

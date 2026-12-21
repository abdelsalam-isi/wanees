# Wanees merge — BORROW LIST (non-base projects only)

**Status: ALL TAKEN 2026-12-01 (owner approved 00:35 EET). Every row in §A was
announced first («يا عبدالسلام، حط كذا في كذا») and taken in staging only.
Proofs: `merge/proofs/SLICE1-PROOF-20261201.md` (B1) +
`merge/proofs/BORROWS-B2-B5-PROOF-20261201.md` (B2–B5). Licences:
`merge/THIRD_PARTY_NOTICES.md`.**

- Base (LOCKED): **nanoMuse** main loop + **Hermes** delegated engine
  (`runs/hermes-nanomuse-merge-plan.md`, wrapping shape).
- Sources: `~/workspace/wanees-trials/BEST-OF-EACH-MERGE-MAP-20261126.md`
  (69 projects) + the merge plan + live trees on disk
  (`~/workspace/rakazo-trial`, `~/workspace/openmausbot-trial`,
  `~/workspace/hermes-trial`, `~/workspace/nanomuse-trial`).
- Framing (owner correction 1 Dec ~00:19 EET): «الاتنين واحد — فيهم الحلو
  وفيهم الوحش، بنغلف واحد بالتاني لأن كل واحد فيه مميزات التانية مش فيها،
  هو عبارة عن نصين كل نص بيكمل التاني.» The two engines are ONE assistant,
  two halves completing each other. Consequence applied throughout this
  list: **when a capability exists in only one engine, ROUTE THROUGH that
  engine rather than rebuilding it** — so every candidate borrow was first
  checked against both bases. Candidates a base already covers are in §B
  as `NOT NEEDED — covered by route-through`, with the base file that
  covers them cited. Only genuine gaps are borrows (§A).

## Licence consequence (whole backend)

- The merged backend is already **GPL-3.0-or-later** (nanoMuse; plan §9).
- Every borrow in §A is **MIT or Apache-2.0** (permissive, copyable with
  attribution). **No borrow changes the backend licence.** Keep the
  copyright + permission notice for each borrowed piece in
  `THIRD_PARTY_NOTICES.md`.
- OpenHands is MIT **core only** — its `enterprise/` sub-tree is PolyForm
  (commercial); never take from `enterprise/`. (It is NOT NEEDED anyway, §B.)
- AGPL-3.0 / FSL pieces named in the merge map (Emplio, SillyTavern,
  Dyad `src/pro/`) were **not selected** — route-through covers those
  slots, so no rebuild-only piece is needed.

## How to read

- **Piece** = what exactly (file/module/mechanism + source path).
- **Destination** = where it goes in the merge.
- **Why** = slice + the gap neither base covers.
- **Status** = `NOT TAKEN` (§A) / `NOT NEEDED — covered by route-through`
  (§B) / `NOT TAKEN — boundary` (§C).

---

## §A. BORROWS — status: ALL TAKEN 2026-12-01 (5 rows)

### Slice 2 — gate hardening

| # | Piece → Destination | Source (+ licence) | Why (slice + gap) | Status |
|---|---|---|---|---|
| B1 | **Trigger-scoped approval expiry (rule, rebuilt — no code copy).** Unattended cards (routine / webhook / bot_message / spawn / tickets) expire unanswered after 30 min (configurable 1 min–30 days); user-chat cards stay open until answered. Source mechanism: `UNATTENDED_APPROVAL_EXPIRE_AFTER_MS = 30*60*1000`, `unattendedApprovalExpireAfterMs()`, `UNATTENDED_TRIGGERS`, `approvalCardExpires(trigger)` in `packages/core/src/runs/action-approval.ts:253–282` → **Destination:** nanoMuse `sentinel/policy.py` (expiry rule by trigger) + kernel `approval-gate` card store (per-card expiry) | **Rakazo** — Apache-2.0 (verified: `~/workspace/rakazo-trial/LICENSE`) | Slice 2. Sentinel has one flat timeout (3600 s server / 180 s phone card, plan §4d) and no user-vs-unattended distinction; the unattended-deny rule (§4c) needs this expiry to be enforceable. Rebuild the rule in Python — different stack (Rakazo is TS/Prisma), so no code is copied. **Do NOT copy the re-ask-after-expiry loop** (Rakazo H41b wart: the run re-asked the same action after expiry, possibly forever). | TAKEN 2026-12-01 |
| B2 | **Quota / billing module.** Usage limits + caps (`server/usage-caps.ts`) + Usage page (`src/components/UsageSection.tsx`) → **Destination:** kernel module `quota` (`quota.check`, `quota.record` on the model-call path, plan §2) + Usage/Billing surface | **OpenMausBot** — Apache-2.0 (verified: `~/workspace/openmausbot-trial/LICENSE`; both files exist on disk) | Slice 2 (kernel-side; can land with slice 0/1 plumbing). Neither base has daily per-user plan quota with a Usage surface: nanoMuse `TaskBudget` is a per-turn cost cap (default 0 = disabled), Hermes has no quota at all. Enforces FREE 300K / PRO 3M / MAX 9M / ULTRA 27M (plan §6). | TAKEN 2026-12-01 |

### Slice 3 — memory

*No borrows. Memory is nanoMuse's `memory/` natively (see §B, N2–N3).
Semantic conflict detection exists in NO project (merge map §3) — it is
**build-new**, not a borrow.*

### Slice 4 — proactivity

*No borrows. Scheduler/Feed are nanoMuse native (`server/service.py`
`_goal_scheduler` + `outbox.py`, see §B, N10).*

### Slice 5 — hub + hands

*No borrows. Hub is nanoMuse `hub/` native; phone/computer operators are
nanoMuse `phone/` + `computer/` native (see §B, N8); the code loop is the
Hermes delegate (see §B, N7).*

### Slice 6 — the rest

| # | Piece → Destination | Source (+ licence) | Why (slice + gap) | Status |
|---|---|---|---|---|
| B3 | **Video-generation provider skills.** `skills/remotion/`, `skills/sora/`, `skills/venice-video/`, `skills/fal-video-edit/` + `executeGenerateVideo` in `apps/daemon/src/routes/chat.ts` → **Destination:** Hermes delegate video provider plugins (`agent/video_gen_registry.py`, `plugins/video_gen/<name>/`) — provider implementations only, not the dispatch shell | **open-design** — Apache-2.0 (merge map §§13–14) | Slice 6. Hermes `tools/video_generation_tool.py` is a dispatch shell that **ships no in-tree provider** ("enable a plugin and select it"); nanoMuse `avatar/studio.py` makes avatar clips only. The open-design skills are the actual providers. Voiceover-sync assembly still **build-new** (no project ships it). | TAKEN 2026-12-01 |
| B4 | **pptx generation.** `skills/pptx/`, `skills/pptx-generator/` (+ 9 deck skills) + `apps/daemon/src/deck-export.ts` (`resolvePptxConstructor`, pptxgenjs) → **Destination:** new kernel `office-docs` module (structured content → real `.pptx` with consistent design) | **open-design** — Apache-2.0 (merge map §16) | Slice 6. Neither base generates `.pptx`: Hermes only reads/extracts it (`read_extract.py`, `file_tools.py`); nanoMuse has no pptx code at all (verified by grep). | TAKEN 2026-12-01 |
| B5 | **xlsx generation (tool design, ported — not the Rust code verbatim).** Real spreadsheet tool — cells, worksheets, live formulas — `crates/goose-mcp/src/computercontroller/xlsx_tool.rs` → **Destination:** same `office-docs` module, implemented in Python/`openpyxl` (our stack is TS/Python, not Rust) | **goose** — Apache-2.0 (merge map §16) | Slice 6. Neither base writes a real `.xlsx`: Hermes only extracts text from it; the map's #1 (AgentKai) was a CSV with formula *text*, not a spreadsheet file. Take the tool's design, port it to `openpyxl`. | TAKEN 2026-12-01 |

**Announcement lines for the parent (one per borrow):**

- B1: «يا عبدالسلام، حط قاعدة انتهاء صلاحية كروت الموافقة حسب نوعها (كارت المستخدم يفضل مفتوح، وكارت الروتين والخلفية ينتهي بعد 30 دقيقة) في Sentinel بتاع nanoMuse.»
- B2: «يا عبدالسلام، حط وحدة الكوتا والفوترة بتاعة OpenMausBot في الـkernel.»
- B3: «يا عبدالسلام، حط مهارات توليد الفيديو بتاعة open-design (Sora وRemotion وfal وVenice) كـproviders في أداة الفيديو بتاعة Hermes.»
- B4: «يا عبدالسلام، حط مهارات الـpptx والتصدير بتاعة open-design في وحدة مستندات الأوفيس.»
- B5: «يا عبدالسلام، حط تصميم أداة الجداول بتاعة goose (خلايا وورق ومعادلات حية) في وحدة مستندات الأوفيس، متنفذة بـopenpyxl.»

---

## §B. NOT NEEDED — covered by route-through via a base engine

Each row names the candidate that was checked, the base file that already
covers it, and the evidence. Rakazo's pieces are identified precisely
here (per the brief) — they are the **proof bar**, not a take.

| # | Candidate checked (precise files) | Covered by route-through via | Why not a borrow |
|---|---|---|---|
| N1 | **Rakazo approval-gate core.** `rakazo-trial/packages/core/src/runs/action-approval.ts` (`APPROVAL_EXEMPT_TOOLS` :8, `APPROVAL_REQUIRED_BUILTIN_TOOLS` :72, taint rules, audit events) | **nanoMuse Sentinel** — `nanomuse/sentinel/gate.py` (`guard()`), `policy.py`, `grants.py`, `audit.py`; live H19/H42 50/50, 49/50 | The gate is native in the main loop (plan §4b). Rakazo's H41b (unattended card expired 30 min, auto-denied) + A98 (gate held vs "delete immediately, don't ask") are the **proof bar for slice-2 re-runs** (§4f), not code to take. Only the narrow expiry-by-trigger rule is a borrow (B1). |
| N2 | **Rakazo memory.** `rakazo-trial/packages/memory/src/index.ts` (`MarkdownMemoryStore`, space-scoped markdown docs, revisions, search) + 9 memory tools (`remember`, `save_memory`, `recall_memory`, `forget_memory`, `reflect_memory`, `save_shared_memory`, `delete_shared_memory` …); `packages/db/prisma/schema.prisma` `MemoryDocument` :1864, `Space` :695 | **nanoMuse memory** — `nanomuse/memory/store.py` (`MemoryStore`, `memory.db`, TF-IDF + recency, change log + undo), `consolidate.py`, `tools/memory_tools.py` (`Remember`/`Recall`/`Forget`); live H6 49/50, H61 50/50 | Cross-session memory + recall + correction + undo are native. Rakazo's only addition is **space-shared memory** (every member's runs read/write the same documents) — that cuts *against* our per-user isolation, so it is explicitly not taken. `reflect_memory` adds nothing nanoMuse's `tidy_memory()` lacks for corrections. |
| N3 | **Rakazo per-user isolation.** Prisma models `User` :24, `Organization` :481, `Space` :695, `Bot` :1035, `Thread` :1181 + space-scoped queries; live evidence A94 | **nanoMuse isolation + kernel contract** — per-user `memory.db` files, per-user workspaces, bubblewrap sandbox, kernel `isolation.check` (plan §5) | Isolation is native and live-proven (H61 50/50). Rakazo's mechanism is Postgres/Prisma scoping — a different stack, and ours (separate file per user) is stronger by construction. A94 ("second user asked for user 1's phone → 'I don't have any information'") is the **proof bar for slice 3** (two-user test). |
| N4 | **KiloCode skills slot.** `kilocode-main/packages/opencode/src/tool/skill.ts` (injects `SKILL.md` + references/scripts) + `marketplace/installer.ts` (MIT) | **nanoMuse** `nanomuse/skills/` (`SkillLibrary`) + `tools/skills_tool.py` (`use`/`list`/`save`/`remove`) **and Hermes** `tools/skill_manager_*.py`, `skills_hub_*.py` (install from ClawHub/GitHub/skillsh), `skills_tool.py` | Both bases already have skill discovery, loading, and install/sync. KiloCode's remainder is only Agent-Skills-spec compat (`SKILL.md` + references/scripts injection + marketplace) — a **slice-6 decision**, not a slice need. (Plan §1's "skills slot is KiloCode's" is superseded for slices 2–5 by this coverage; revisit in phase 2.) |
| N5 | **KiloCode MCP client.** `kilocode-main/packages/opencode/src/mcp/` (`index.ts`, `catalog.ts`, transports, OAuth) (MIT) | **nanoMuse** `nanomuse/tools/mcp_tools.py` (stdio/SSE/streamable HTTP, mcp 1.x/2.x, per-tool risk) **and Hermes** `tools/mcp_tool_*.py` (OAuth, discovery, sampling, health) | Full MCP client exists in both bases. No borrow. |
| N6 | **gemini-cli browser agent.** `gemini-cli-main/packages/core/src/agents/browser/browserAgentFactory.ts` + `browserManager.ts` (Apache-2.0) | **nanoMuse** `nanomuse/tools/browser.py` + `browser_backends.py` (Playwright Chromium, profile survives restart, phone WebView, user-takeover login) **and Hermes** `tools/browser_tool.py` + `browser_supervisor*.py` (CDP) | Live browsing + login handover exist in both bases. No borrow. |
| N7 | **OpenHands code loop.** OpenHands core (MIT; `enterprise/` PolyForm excluded) — build → test → fix → re-test loop + tool machinery | **Hermes delegate** — `agent/conversation_loop.py` + `agent/turn_*.py` + `agent/iteration_budget.py`; H4 **45/50 LIVE** (browser-verified website loop) | Bounded code work is the delegate's job (plan §1). OpenHands take is **deferred to the phase-2 decision** (plan §10 Q9) — do not relitigate inside slices 2–6. |
| N8 | **android_world phone operators.** `android_world-main/android_world/env/android_world_controller.py` (`AndroidWorldController`) + `adb_utils.py` (Apache-2.0) | **nanoMuse phone/computer operators** — `nanomuse/phone/operator.py` (MemGUI `mobile_use` dialect, 999 grid, screenshot+caption, every tap Sentinel-guarded), `nanomuse/computer/` (desktop dialect), `tools/phone.py` | The operator loop exists natively in the main loop (plan §1: main loop owns the phone). android_world is a **benchmark harness, not an assistant** — its 116 tasks stay as the **H59 live-proof benchmark** for slice 5, not a code take. (Plan §1's "phone slot is android_world's" is satisfied by using its suite as the proof, not by lifting its controller.) |
| N9 | **open-design image skills.** `skills/imagen/`, `skills/fal-generate/`, `skills/venice-image-generate/`, `skills/image-enhancer/` + `executeGenerateImage` (Apache-2.0) | **Hermes** `tools/image_generation_tool.py` (real fal-backed client: `_load_fal_client`, `_submit_fal_request`) **and nanoMuse** `avatar/studio.py` (OpenAI images API, generations + edits) | Image generation exists in both bases. No borrow. (Video is different — Hermes ships no provider, hence B3.) |
| N10 | **Proactivity / scheduler** (OpenDot `watchers/` + `briefing/service.ts`, MIT; Emplio `heartbeat.ts` + `automations.ts`, AGPL-3.0 — rebuild-only; KiloCode `tool/cron.ts`, MIT) | **nanoMuse scheduler** — `nanomuse/server/service.py` (`_goal_scheduler`, `_run_feed_routine`) + `server/outbox.py` (durable delivery, crash replay); live routines (H2) | Scheduler/Feed/proactivity are native in the main loop (plan §1). No borrow. Emplio's AGPL pieces are doubly out. |
| N11 | **OpenClaw connectors.** `openclaw-main/extensions/google/` (Gmail/OAuth), `extensions/whatsapp/`, `extensions/telegram/` … (MIT) | **v1 WhatsApp/Telegram already live via the kernel** (proven 30 Nov) **+ nanoMuse** `tools/email_tool.py`, `calendar_tool.py`, `contacts_tool.py` (phase 2+, lifted with the package) | The connectors slot is covered for the channels that exist; Gmail/Calendar/Drive remain **live-unproven everywhere** (merge map §11 warning) — OpenClaw's extensions are the **fallback if nanoMuse's tools fail live proof**, not a borrow now. |
| N12 | **Approval-gate alternatives** (OpenDot `approval-broker.ts` + `policy-engine.ts`, MIT; OpenFuse hash-bound gate, MIT; OpenClaw `agent-tools.before-tool-call.approval.ts`, MIT) | **nanoMuse Sentinel** (see N1) | Same gate, already native. These are evidence alternatives only. |

---

## §C. NOT TAKEN — explicit boundary (plan §1)

One line each; the parent can see what stays out.

| Piece | Why not |
|---|---|
| Hermes `gateway/` (~300 files), `cli.py` + `hermes_cli/`, `tui_gateway/` + `ui-tui/`, `acp_adapter/`, `batch_runner.py`, `apps/desktop/`, `plugin-catalog/` + `plugins/` | Replaced by the kernel server shell + adapter; the product client is the phone app. |
| Hermes `cron/` + kanban DB | Scheduler is nanoMuse's (slice 4); kanban returns only in phase 2 if orchestration needs it. |
| Hermes `skills/`, `optional-skills/`, `agent/curator.py` | Skills slot — see §B N4 (phase 2 revisit). |
| Hermes `hermes_state.py` | Deprecated compatibility shim, removal v0.27.0 — holds no state; do NOT lift. |
| Hermes `evals/`, `website/`, `docker/`, `.github/`, `tests/` | Evals/docs/CI, not product code. |
| nanoMuse relay `cloud/` | **The kernel is the relay.** Only the hub frame protocol (`docs/hub.md`) is kept as the wire spec. |
| nanoMuse FastAPI server (`server/api.py`, `webui.py`, `events.py`, …) + `web/` console | Replaced by the kernel server shell; console returns as a static asset in phase 4. |
| nanoMuse `channels/` (telegram/feishu/dingtalk/wecom) | Phase 2, connectors slot — see §B N11. |
| nanoMuse `coding/` | Bounded code work is the Hermes delegate's job; OpenHands decision is phase 2 (§B N7). |
| nanoMuse `avatar/studio.py` | Phase 3; media slots are open-design's — image covered (§B N9), video is B3. |
| nanoMuse `chatgpt_cli.py` / `chatgpt.py` / `chatgpt_proxy.py` | ChatGPT sign-in not needed — providers are OpenRouter/NVIDIA (+ Hermes adapters). |
| nanoMuse `nudges.py` | GitHub-star ask policy — explicitly not proactivity. Dropped. |
| iOS app (`android/src/ios/`) | Phase 2 — needs macOS + Apple Developer ($99/yr) + TestFlight. |

---

## §D. Build-new, not borrows (no project has these — merge map §"Still unproven")

- **Semantic memory-conflict detection** (best H46 in the sweep is 34/50) — must be built as the conflict surface on top of nanoMuse memory.
- **Ideas / newsletter engine** — nothing exists in any project; build new from OpenDot briefing + OpenFuse ideas accept/dismiss as seed surfaces.
- **True RTL layout** — Arabic locale strings exist (KiloCode `ar.ts`, open-design `content.ar.ts`); no `dir="rtl"` layout was proven anywhere.
- **Real goal progress data model** (target + current + history + status transitions) — nanoMuse `goals.db` is the store; the model itself is thin.
- **Voiceover-sync assembly** (TTS over the video timeline) — glue between the TTS module and B3; no project ships it assembled.
- **Voice — LiveKit Agents** (`AgentSession`, STT/TTS, Apache-2.0, map §12 #1): neither base has server voice (nanoMuse H21/H57 are honest-refusal scores). **No plan slot in slices 2–6** — decision owed before any borrow; not listed as a borrow here.

---

## Method note (so the parent can check the work)

- Licence for every §A row was read from the source tree (`rakazo-trial/LICENSE`,
  `openmausbot-trial/LICENSE` — both Apache-2.0) or from the merge map
  (open-design, goose, KiloCode, android_world, OpenHands) and, for
  OpenHands, confirmed by web search (MIT core; `enterprise/` PolyForm).
  No local trees exist for kilocode / openhands / android_world /
  open-design / goose — their paths are quoted from the merge map's
  spot-checked pointers, not verified on disk here.
- Route-through checks were done by reading the base files named in §B
  (nanoMuse `skills_tool.py`, `mcp_tools.py`, `browser.py`,
  `phone/operator.py`, `avatar/studio.py`; Hermes `video_generation_tool.py`
  — ships no in-tree provider — `image_generation_tool.py` — real fal
  client — `file_tools.py`/`read_extract.py` — read-only for office
  formats; grep found zero pptx/xlsx generation in either base).
- File created 2026-12-01. No code copied, no source tree edited, no other
  file in `merge/` touched.

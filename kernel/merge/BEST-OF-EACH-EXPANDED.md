# BEST-OF-EACH — EXPANDED TAKE-LIST (69 projects) — Wanees merge

**Status: COMPILE ONLY — TAKE NOTHING. Nothing on this page has been taken.**
Every takeable row still needs the owner's announcement first
(«يا عبدالسلام، حط كذا في كذا») before anyone takes it. No code, no builds,
no messages to the owner.

- **Sources:** `~/workspace/wanees-trials/BEST-OF-EACH-MERGE-MAP-20261126.md`
  (69 projects, 26 capabilities) + `~/workspace/wanees-trials/FINAL-ROLLUP-20261126.md`
  (FINAL% per project) + `~/workspace/wanees-backend-kernel/merge/BORROW-LIST.md`
  (§A B1–B5 approved, §B route-through, §C boundary, §D build-new).
- **Owner order (1 Dec 00:35 EET):** "from all the projects you have, take the
  best thing in each project and put it in Hermes" as plugins / new tools /
  MCP / skills.
- **Base (LOCKED, excluded here):** nanoMuse main loop + Hermes delegated engine.
- **Rule applied per row:** each project's SINGLE best feature = its strongest
  #1–#3 capability in the merge map (or its strongest cited evidence in the
  rollup). Where that best feature is already covered by a §B route-through,
  an approved B1–B5, or the same slot as an approved borrow, the row is marked
  EXCLUDED with the reason — and where a genuine second-best takeable piece
  exists in the same project, the row takes THAT piece instead and notes the
  excluded best in the same line. Nothing is invented: rows with no #1–#3
  capability and no cited mechanism in either source are marked
  **needs verification** rather than guessed.
- **Slices:** 0 plumbing · 1 delegation · 2 gate · 3 memory · 4 proactivity ·
  5 hub+hands · 6 the rest · phase-2 (needs a decision first / later phase).
- **Licence shorthand:** MIT/Apache-2.0 = copyable with attribution.
  AGPL-3.0 / GPL-3.0 / FSL = rebuild the mechanism, never copy the code.

## Count summary (الخلاصة)

- **69 projects total** (rollup §1; openmuse = OpenFuse, agents-main =
  livekit-agents — each counted once).
- **Takeable: 19** — slice 3: 1 · slice 5: 2 · slice 6: 11 · phase-2: 5 ·
  slices 0, 1, 2, 4: 0 (slice 2 is B1+B2, already approved; slice 4 scheduler
  is nanoMuse-native; slices 0–1 are the base engines themselves).
- **Excluded: 50** — base engines 2 · B1–B5 already approved 4 ·
  §B route-through 13 · same slot as an approved borrow 2 · unmaintained /
  archived 3 · §C boundary 1 · needs verification 25.
- **Build-new (no project has it): 6** — listed in §D below, not as borrows.

## Full table — 69 rows (sorted by rollup FINAL%, highest first)

Format per row: `Project (FINAL%) | Best feature [source] | Form → Slice | Disposition`
followed by its one-line Arabic announcement.

| # | Project (FINAL%) | Best feature | Form → Slice | Disposition |
|---|---|---|---|---|
| 1 | **emplio (80.2%)** | Self-created agents + self-written skills [rollup §3] — AGPL-3.0, rebuild-only | plugin → phase-2 | TAKEABLE (rebuild mechanism, never copy code) |
| 2 | **kilocode (79.8%)** | Plans: `tool/plan.ts` + `plan-file.ts` (plan written to a file and followed) + `todo.ts` — Plans 84/100, #1 [map §2] | plugin → slice 6 | TAKEABLE (MIT). Note: its skills (H11 46/50, #1) + MCP client (H12 46/50, #1) are EXCLUDED — §B N4/N5, covered by nanoMuse `skills/` + `mcp_tools.py` and Hermes `skill_manager_*` / `mcp_tool_*` |
| 3 | **openclaw (78.6%)** | Memory: `extensions/memory-core` + `memory-lancedb` + `memory-wiki` + `search-api.ts` — H6 44/50, #1 [map §3] | plugin → slice 3 | TAKEABLE (MIT). Note: its connectors are EXCLUDED — §B N11; its approval gate EXCLUDED — §B N12 |
| 4 | **gemini-cli (76.6%)** | Error recovery: typed tool errors (`tool-error.ts`) + loop detection (`loopDetectionService.ts`) + saved-plan revision — H30 41 + H49 42, #3 [map §24] | plugin → slice 6 | TAKEABLE (Apache-2.0). Note: its browser agent (H7 43/50, #1) is EXCLUDED — §B N6, covered by nanoMuse `tools/browser.py` + Hermes `browser_tool.py` |
| 5 | **codex (75.9%)** | Approval cards gating execution in code [rollup §6, rank 7] — no #1–#3 capability in the map | — | EXCLUDED — gate slot covered by nanoMuse Sentinel (`sentinel/gate.py`); **needs verification** for any other takeable piece |
| 6 | **OpenBot (74.1%)** | Voice realtime: OpenAI realtime WebRTC / xAI realtime WS, live captions, interrupt, transcript saved as Voice card — H21/H57 36/50, #3 [map §12] | plugin → phase-2 | TAKEABLE, phase-2 — voice decision owed (§D). MIT template; CopilotKit Intelligence separately licensed — treat as external dependency, not liftable code |
| 7 | **cline (73.7%)** | No #1–#3 capability in the map; 92/100 tasks PENDING-LIVE — biggest swing candidate [map §"Still unproven" 1] | — | **needs verification** — no takeable piece identified; do not guess |
| 8 | **OpenHands (73.3%)** | Code loop: build → test → fix → re-test [map §25] | — | EXCLUDED — §B N7, covered by Hermes delegate (`agent/conversation_loop.py`, H4 45/50 LIVE); deferred to phase-2 decision (plan §10 Q9). MIT core only — `enterprise/` is PolyForm, never take from it |
| 9 | **nod (73.2%)** | No #1–#3 capability in the map | — | **needs verification** — no takeable piece identified; do not guess |
| 10 | **adk-python (72.9%)** | Replanning planner: `PlanReActPlanner` (`/*REPLANNING*/` tag) + `SequentialAgent` + workflow graph — H29 42, H30 42, best replanning [map §2] | plugin → slice 6 | TAKEABLE (Apache-2.0) |
| 11 | **goose (72.1%)** | xlsx tool: `crates/goose-mcp/src/computercontroller/xlsx_tool.rs` — real spreadsheet tool (cells, worksheets, formulas), H53 36/50, #2 [map §16] | new tool → slice 6 | EXCLUDED — **B5, already approved** (being taken now). Note: its `goose-mcp` server mode is a phase-2 alternate for the MCP-server slot |
| 12 | **dyad (71.9%)** | Code loop: `run_build` + `run_tests` + `tsc.ts` + `useTestRecorder.ts` + live preview — H4 45/50 (highest H4), H36 45 [map §25] | — | EXCLUDED — code-loop slot covered by Hermes delegate (§B N7 logic, H4 45/50 LIVE). Note: its plan format (`write_plan.ts`, #2 plans) is FSL 1.1 — rebuild-only, phase-2 candidate, never copy |
| 13 | **opendot (71.4%)** | Approval gate #1: `ApprovalBroker` (`ttlMs` 5-min default, expiry → `"expired"`) + `policy-engine.ts` — H19/H41/H42/H43 44/50 [map §1] | — | EXCLUDED — §B N12, covered by nanoMuse Sentinel. Note: its proactivity watchers (16 sources, 1s tick) + briefing are also EXCLUDED — §B N10, covered by nanoMuse scheduler (`server/service.py`) |
| 14 | **opencode-dev (71.3%)** | Video-generate tool plugin: `generate_video` (`tool/plugin/video-generate.ts`) — H24 32, #3 [map §13] | plugin → slice 6 | TAKEABLE (MIT). Caveat: overlaps B3 (open-design providers, approved) — take only if the Hermes dispatch shell needs the plugin shape |
| 15 | **open-design (69.9%)** | Video-generation provider skills: `skills/remotion/`, `skills/sora/`, `skills/venice-video/`, `skills/fal-video-edit/` + `executeGenerateVideo` — H24 43/50, #1 [map §13] | skill → slice 6 | EXCLUDED — **B3, already approved**. Note: its pptx skills are **B4, already approved**; its image skills EXCLUDED — §B N9, covered by Hermes `image_generation_tool.py` + nanoMuse `avatar/studio.py` |
| 16 | **hermes (69.9%)** | — | — | EXCLUDED — **base engine** (delegated engine, LOCKED) |
| 17 | **agent-zero (67.7%)** | PDF generation: `OfficeArtifact` + `libreoffice.py` (`find_soffice()`) — H5 45/50, **LIVE-PROVEN** (real PDF verified by `pdftotext`, 25,866 B) [map §15] | new tool → slice 6 | TAKEABLE (MIT). Note: its orchestration (`parallel_tools.py`, H3 48/50 LIVE, #1) is covered by the Hermes delegate slot |
| 18 | **zed (67.7%)** | No #1–#3 capability in the map (code editor, not an assistant) | — | **needs verification** — no takeable piece identified; do not guess |
| 19 | **openduet (67.2%)** | Connectors #2: `plugins/` (`composio.ts`, `arcade.ts`, `broker.ts`); Gmail + Calendar per-user OAuth, Drive, Notion — H22 39/50 [map §11] | — | EXCLUDED — §B N11 (channels covered by live v1 kernel + nanoMuse `email_tool.py`/`calendar_tool.py`) AND **unmaintained upstream** (moved to OpenBot) |
| 20 | **letta-code (66.9%)** | `memory-conflict-repair.ts` — git-level only, not semantic [map §3]; plans 79/100 | — | **needs verification** — no takeable piece identified; the conflict repair is git-level, not the semantic detection that must be built new (§D) |
| 21 | **bolt.diy (66.8%)** | No #1–#3 capability in the map | — | **needs verification** — no takeable piece identified; do not guess |
| 22 | **openmausbot (66.5%)** | Quota/billing: `server/usage-caps.ts` + `UsageSection.tsx` — H60 44/50, #1 [map §18] | kernel module → slice 2 | EXCLUDED — **B2, already approved**. Note: its isolation #3 (`box.ts` bubblewrap sandbox) is covered by nanoMuse isolation (H61 50/50 LIVE) |
| 23 | **SkyDot (65.0%)** | Quota: `checkQuota(userId, userRole)` + `plan.daily_cost_quota` + `quota_exceeded` block + Usage/Billing pages — H60 38/50, #3 [map §18] | — | EXCLUDED — same slot as **B2** (OpenMausBot quota, approved); its per-role quota check may inform B2 only |
| 24 | **MetaGPT (64.9%)** | Image generation #3: `TextToImage` + `SDEngine` (local Stable Diffusion) — H51 32/50 [map §14] | plugin → slice 6 | TAKEABLE (MIT) — distinct value is LOCAL SD (no provider); provider image generation is covered by §B N9 |
| 25 | **orca (62.8%)** | Connectors #3: `src/main/google/` (~45 files: Gmail/Calendar/Drive/Docs/Sheets/Contacts, OAuth, triggers, free-time) + GitHub/Linear/Jira/Slack + Composio — H22 37/50 [map §11] | — | EXCLUDED — §B N11; fallback only if nanoMuse's email/calendar tools fail live proof |
| 26 | **nanomuse (62.2%)** | — | — | EXCLUDED — **base engine** (main loop, LOCKED) |
| 27 | **crewAI (61.9%)** | No #1–#3 capability in the map (no product surface — terminal chat only) | — | **needs verification** — no takeable piece identified; do not guess |
| 28 | **openinstinct-merit (59.4%)** | No distinct pointer in the map (possibly same tree as open-instinct — unverified) | — | **needs verification** — no takeable piece identified; do not guess |
| 29 | **rakazo (57.8%)** | Trigger-scoped approval expiry (rule, rebuilt): unattended cards expire after 30 min, user-chat cards stay open — `action-approval.ts:253–282` [map §1] | rule → slice 2 | EXCLUDED — **B1, already approved**. Note: its approval layering is the slice-2 proof bar, not a take |
| 30 | **smolagents (57.6%)** | No #1–#3 capability in the map | — | **needs verification** — no takeable piece identified; do not guess |
| 31 | **suparagent (57.2%)** | No #1–#3 capability in the map | — | **needs verification** — no takeable piece identified; do not guess |
| 32 | **open-instinct (56.0%)** | Messaging: WhatsApp via Baileys — H58 38/50, best messaging [map §11] | — | EXCLUDED — §B N11, WhatsApp already live via the kernel (proven 30 Nov) |
| 33 | **SWE-agent (55.4%)** | No #1–#3 capability in the map | — | **needs verification** — no takeable piece identified; do not guess |
| 34 | **langchain-master (54.3%)** | No #1–#3 capability in the map (framework only) | — | **needs verification** — no takeable piece identified; do not guess |
| 35 | **openmanus (54.2%)** | No #1–#3 capability in the map | — | **needs verification** — no takeable piece identified; do not guess |
| 36 | **agenticseek (53.0%)** | No #1–#3 capability in the map | — | **needs verification** — no takeable piece identified; do not guess |
| 37 | **openfuse (52.4%)** | Goals API: `POST /goals`, `POST /goals/:id/milestones/:milestoneId` + `createGoal`/`updateGoal` — H64 29/50, **LIVE**, only live-proven goals implementation [map §5] | new tool/API → slice 6 | TAKEABLE (MIT). Note: its hash-bound expiring approval gate (32/50 LIVE, only live-proven gate) is EXCLUDED — §B N12, covered by Sentinel |
| 38 | **pipecat-main (52.3%)** | Voice pipeline framework (no #1–#3 rank in the map; cited only as a voice framework in the rollup) | — | TAKEABLE-CANDIDATE, phase-2 — voice decision owed (§D); **needs verification** of the exact pointer before any take |
| 39 | **MobileAgent (51.5%)** | Phone control: screenshot → VLM → one GUI action via ADB; v3 Manager→Operator→Reflector loop — H59 28/50, first real phone control [map §17; rollup §4] | — | EXCLUDED — §B N8, covered by nanoMuse `phone/operator.py`; its Manager→Operator→Reflector loop is a slice-5 design note, not a take |
| 40 | **mobile-use-main (51.1%)** | Phone control #2: `android_controller.py` (`launch_app`/`tap`/`swipe`/`input_text`/`screenshot`) — H59 35/50 [map §17] | — | EXCLUDED — §B N8, covered by nanoMuse `phone/operator.py` |
| 41 | **flowbots (49.7%)** | No #1–#3 capability in the map | — | **needs verification** — no takeable piece identified; do not guess |
| 42 | **stagehand (49.6%)** | MCP server #1: `stagehand-facade` stdio MCP bin (`run`/`snapshot`/`screenshot`) + WebMCP — H12 40/50 [map §10] | MCP server → slice 6 | TAKEABLE (MIT). Note: its browser account story (`observe()` selectors, persisted login, H9 38/50 #3) is covered by the browser route-through (§B N6) |
| 43 | **tripmate (48.8%)** | No #1–#3 capability in the map (travel-only) | — | **needs verification** — no takeable piece identified; do not guess |
| 44 | **OpenDots (48.6%)** | Page-review approval card + MCP `approval_required` + 5-min staleness — H19/H42/H43 31/50 [rollup §6, rank 10] | — | EXCLUDED — **unmaintained upstream** (merged into OpenBot) AND gate slot covered by Sentinel |
| 45 | **mini-swe-agent (46.8%)** | No #1–#3 capability in the map (one tool only — bash) | — | **needs verification** — no takeable piece identified; do not guess |
| 46 | **nanobrowser-master (46.4%)** | Browser approval: Ask/Auto + per-site rules + expiring approvals — H19 27/50 [rollup §6, rank 9] | — | EXCLUDED — gate slot covered by Sentinel + browser covered by §B N6 |
| 47 | **SillyTavern (44.7%)** | Arabic locale #3: `public/locales/ar-sa.json` + `message-formatter.js` — H15 36/50 [map §19] | skill/locale → slice 6 | TAKEABLE (AGPL-3.0 — **rebuild the locale approach, never copy `ar-sa.json`**). Note: no project proved true RTL layout — that stays build-new (§D) |
| 48 | **browser-use (44.2%)** | MCP server #3: CLI `--cli-mcp`, 4 tools (`browser_exec`, `browser_screenshot`, `browser_login`, `browser_feedback`) [map §10] | MCP server → slice 6 | TAKEABLE (MIT). Note: alternate to stagehand #1 — take only one MCP-server shape for browser tools |
| 49 | **Agent-S (43.1%)** | No #1–#3 capability in the map (`show_permission_dialog` defined 4×, called 0× — a gap, not a feature) | — | **needs verification** — no takeable piece identified; do not guess |
| 50 | **livekit-agents-main (42.5%)** | Voice #1: `AgentSession` + `stt/stt.py` + `tts/tts.py` + plugins (elevenlabs/cartesia/deepgram/openai) — H21 45/50, H57 45/50, streaming STT → LLM → TTS with VAD, turn detection, interruption [map §12] | plugin → phase-2 | TAKEABLE, phase-2 — **voice decision owed** (§D: no plan slot in slices 2–6). Apache-2.0 |
| 51 | **agentkai (40.1%)** | Error-recovery loop design: error-as-observation + bounded 25-iteration budget (`agent.py`, `max_iterations = 25`) — **LIVE 96/100** (H30 48 + H49 48) [map §24] | plugin → slice 6 | TAKEABLE (Apache-2.0). Take the loop DESIGN, not a class (map §24). Note: its live speed (H17 50/50, TTFT avg 2.91 s), finance (LIVE 87/100), chat UI (H16 44/50 LIVE) and isolation (H61 48/50 LIVE) are secondary live-proven candidates |
| 52 | **langgraph (37.3%)** | No #1–#3 capability in the map (orchestration library, not an app) | — | **needs verification** — no takeable piece identified; do not guess |
| 53 | **Open-AutoGLM-main (37.3%)** | Phone control #3: `ActionHandler` + `device_factory.py` + `adb`/`xctest`/`hdc` (3 platforms) — H59 30/50 [map §17] | — | EXCLUDED — §B N8, covered by nanoMuse `phone/` + `computer/` operators. Note: only project with 3-platform device support — worth a slice-5 design note |
| 54 | **OSWorld (36.1%)** | pptx #3: LibreOffice Impress + `python-pptx` — H52 20/50 [map §16] | — | EXCLUDED — same slot as **B4** (open-design pptx, approved) |
| 55 | **omniparser (36.0%)** | GUI-grounding component (screen parsing) — no pointer in the map; rollup: "GUI-grounding component only" | component → slice 5 | TAKEABLE-CANDIDATE, slice 5 — grounding for the phone operator; **needs verification** of the exact pointer before any take |
| 56 | **textgen (35.8%)** | No #1–#3 capability in the map (LLM frontend only) | — | **needs verification** — no takeable piece identified; do not guess |
| 57 | **pr-agent (35.6%)** | No #1–#3 capability in the map (PR-review tool only) | — | **needs verification** — no takeable piece identified; do not guess |
| 58 | **mem0 (35.1%)** | Memory library: `mem0/memory/main.py` (Apache-2.0) — a library to embed, not agent memory [map §3] | — | EXCLUDED — library, not a capability; memory slot covered by nanoMuse `memory/store.py` (§B N2 logic) |
| 59 | **toolhive (34.7%)** | MCP platform / server runner (no pointer in the map; rollup: "MCP platform only; no chat or memory") | platform → phase-2 | TAKEABLE-CANDIDATE, phase-2 — MCP-server hosting; **needs verification** of the exact pointer before any take |
| 60 | **flow-as (33.1%)** | No #1–#3 capability in the map | — | EXCLUDED — **archived read-only upstream repo** |
| 61 | **herdr (32.4%)** | No #1–#3 capability in the map (TUI host for other agents) | — | **needs verification** — no takeable piece identified; do not guess |
| 62 | **agentgateway (30.1%)** | Infrastructure gateway/proxy (no pointer in the map; rollup: "no agent at all") | — | EXCLUDED — boundary: the kernel IS the relay/gateway (§C logic); nothing to take |
| 63 | **AppAgent-main (29.5%)** | No #1–#3 capability in the map (phone automation, no chat interface) | — | **needs verification** — no takeable piece identified; do not guess |
| 64 | **android_world (26.9%)** | Phone control #1: `AndroidWorldController` + `adb_utils.py`, 116 benchmark tasks — H59 38/50 [map §17] | — | EXCLUDED — §B N8: benchmark harness, not an assistant; its 116 tasks stay as the **H59 live-proof benchmark** for slice 5, not a code take |
| 65 | **seeclick (17.5%)** | GUI-grounding model (one model only; no pointer in the map) | component → slice 5 | TAKEABLE-CANDIDATE, slice 5 — grounding for the phone operator; **needs verification** of the exact pointer before any take |
| 66 | **letta (0.0%)** | Nothing — archived docs-only repo, 3/5000 [rollup §1] | — | EXCLUDED — **archived, zero product code** (the real Letta is letta-code, row 20) |
| 67 | **artemis (no FINAL)** | Device actions + plans 81/100 (joint-best plans) — but NO approval gate, destructive actions unguarded [rollup §4] | — | **needs verification** — no task total in the file (status counts only, no /50 scores); no takeable piece identified |
| 68 | **mobilerun (no FINAL)** | Phone-control agent, plans 73/100 [rollup §4: "module to steal, not a base"] | — | EXCLUDED — §B N8, phone slot covered by nanoMuse `phone/operator.py` |
| 69 | **nanobot (no FINAL)** | "Dream" memory — qualitatively strong but unranked [map §"Still unproven" 4]; only 13/100 tasks scored | — | **needs verification** — no pointer in the map; file forbids a /5000 figure |

---

## Arabic announcement lines — one per project («يا عبدالسلام، حط كذا في كذا»)

Takeable rows (19) — the announcement for each, in rollup order:

1. emplio: «يا عبدالسلام، حط ميزة الوكلاء اللي بيصنعوا نفسهم وبيكتبوا مهاراتهم من emplio في Hermes كـplugin — إعادة بناء مش نسخ.»
2. kilocode: «يا عبدالسلام، حط نظام الخطط بتاع KiloCode (الخطة بتتكتب في ملف وبتتتبع خطوة بخطوة) في وحدة الخطط بتاعة الـkernel.»
3. openclaw: «يا عبدالسلام، حط ذاكرة OpenClaw (memory-core مع البحث الدلالي) في وحدة الذاكرة بتاعة Hermes.»
4. gemini-cli: «يا عبدالسلام، حط نظام أخطاء الأدوات المكتوبة وكشف التكرار بتاع gemini-cli في حلقة الوكيل.»
5. OpenBot: «يا عبدالسلام، حط الصوت المباشر بتاع OpenBot (WebRTC مع الكتابة الحية والمقاطعة) في Hermes كـplugin — بعد ما يتاخد قرار الصوت.»
6. adk-python: «يا عبدالسلام، حط مخطط إعادة التخطيط PlanReActPlanner بتاع ADK في وحدة الخطط.»
7. opencode-dev: «يا عبدالسلام، حط أداة توليد الفيديو بتاعة opencode كـplugin في Hermes.»
8. agent-zero: «يا عبدالسلام، حط توليد الـPDF بتاع Agent Zero (مثبت لايف) في وحدة المستندات.»
9. MetaGPT: «يا عبدالسلام، حط توليد الصور المحلي (Stable Diffusion) بتاع MetaGPT في وحدة الصور.»
10. openfuse: «يا عبدالسلام، حط واجهة الأهداف بتاعة OpenFuse (goals API مع الـmilestones) في وحدة الأهداف.»
11. stagehand: «يا عبدالسلام، حط خادم الـMCP بتاع stagehand (بيعرّض أدوات المتصفح) كـMCP server في Hermes.»
12. browser-use: «يا عبدالسلام، حط خادم الـMCP بتاع browser-use (أربع أدوات متصفح) كـMCP server — بديل stagehand.»
13. livekit-agents: «يا عبدالسلام، حط حلقة الصوت المباشر بتاعة LiveKit Agents (STT وTTS مع المقاطعة) في Hermes — بعد ما يتاخد قرار الصوت.»
14. agentkai: «يا عبدالسلام، حط تصميم استرجاع الأخطاء بتاع AgentKai (الخطأ بيرجع كملاحظة + ميزانية 25 تكرار) في حلقة الوكيل.»
15. SillyTavern: «يا عبدالسلام، حط ترجمة الواجهة العربية بتاعة SillyTavern في حزمة اللغة — إعادة بناء مش نسخ.»
16. omniparser: «يا عبدالسلام، حط نموذج فهم الشاشة OmniParser في مشغّل الهاتف.»
17. seeclick: «يا عبدالسلام، حط نموذج فهم الشاشة SeeClick في مشغّل الهاتف.»
18. pipecat-main: «يا عبدالسلام، حط إطار الصوت Pipecat في Hermes — بعد ما يتاخد قرار الصوت.»
19. toolhive: «يا عبدالسلام، حط مشغّل خوادم الـMCP بتاع ToolHive في Hermes.»

Excluded rows (50) — one line each, stating what is NOT taken and why:

- hermes / nanomuse: «يا عبدالسلام، دول القاعدة نفسها — مش هناخد منهم، هما اللي بنبني عليهم.»
- rakazo (B1): «يا عبدالسلام، قاعدة انتهاء صلاحية الكروت دي اتوافق عليها خلاص وبتتاخد دلوقتي — مش في القايمة دي.»
- openmausbot (B2): «يا عبدالسلام، وحدة الكوتا دي اتوافق عليها خلاص وبتتاخد دلوقتي.»
- open-design (B3/B4): «يا عبدالسلام، مهارات الفيديو والـpptx دي اتوافق عليها خلاص وبتتاخد دلوقتي.»
- goose (B5): «يا عبدالسلام، أداة الجداول دي اتوافق عليها خلاص وبتتاخد دلوقتي.»
- OpenHands: «يا عبدالسلام، حلقة الكود دي مش هناخدها — الـdelegate بتاع Hermes بيعملها أصلاً.»
- dyad: «يا عبدالسلام، حلقة الكود بتاعة dyad مش هناخدها — الـdelegate بيعملها، وصيغة خطتها بس مرشحة لمرحلة تانية.»
- opendot: «يا عبدالسلام، بوابة الموافقة والمراقبة بتاعة opendot مش هناخدها — Sentinel والـscheduler بتوع nanoMuse بيغطوها.»
- openduet: «يا عبدالسلام، موصلات openduet مش هناخدها — القنوات شغالة أصلاً، والمشروع نفسه متوقف.»
- orca: «يا عبدالسلام، موصلات orca مش هناخدها — أدوات nanoMuse بتغطيها، وتبقى بديل لو فشلت لايف.»
- open-instinct: «يا عبدالسلام، واتساب open-instinct مش هناخده — الواتساب شغال لايف من الـkernel.»
- MobileAgent / mobile-use-main / Open-AutoGLM-main / android_world / mobilerun: «يا عبدالسلام، مشغّلات الهاتف دي مش هناخدها ككود — مشغّل nanoMuse بيعملها، ومهام android_world الـ116 هتبقى اختبار الإثبات لايف.»
- nanobrowser-master: «يا عبدالسلام، موافقات المتصفح دي مش هناخدها — Sentinel والمتصفح بتوعنا بيغطوها.»
- mem0: «يا عبدالسلام، مكتبة mem0 مش هناخدها — دي مكتبة مش قدرة، والذاكرة بتاعتنا موجودة.»
- SkyDot: «يا عبدالسلام، كوتا SkyDot مش هناخدها — نفس مكان B2 اللي اتوافق عليه.»
- OSWorld: «يا عبدالسلام، الـpptx بتاع OSWorld مش هناخده — نفس مكان B4 اللي اتوافق عليه.»
- OpenDots: «يا عبدالسلام، OpenDots مش هناخد منها حاجة — المشروع متوقف ومندمج في OpenBot.»
- flow-as: «يا عبدالسلام، flow-as مش هناخد منها حاجة — الريبو مؤرشف للقراءة بس.»
- letta: «يا عبدالسلام، letta مش هناخد منها حاجة — دي مستندات بس، مفيهاش كود.»
- agentgateway: «يا عبدالسلام، الـgateway ده مش هناخده — الـkernel هو الـrelay.»
- codex / cline / nod / zed / letta-code / bolt.diy / crewAI / openinstinct-merit / smolagents / suparagent / SWE-agent / langchain-master / openmanus / agenticseek / flowbots / tripmate / mini-swe-agent / Agent-S / langgraph / textgen / pr-agent / herdr / AppAgent-main / artemis / nanobot (25): «يا عبدالسلام، المشاريع دي مفيهاش حاجة مثبتة في الخريطة تتاخد — لازم تحقق قبل ما يتاخد منها أي حاجة.»

---

## Excluded sections (detail)

### (a) The two base engines — NOT borrows

| Project | Why |
|---|---|
| nanoMuse | Main loop — the base. Everything native to it is route-through, not a borrow. |
| Hermes | Delegated engine — the base. Everything native to it is route-through, not a borrow. |

### (b) B1–B5 — already approved, being taken now (NOT in this list)

| Borrow | Project | Piece |
|---|---|---|
| B1 | rakazo | Trigger-scoped approval expiry (rule, rebuilt) → Sentinel |
| B2 | openmausbot | Quota / billing module → kernel `quota` |
| B3 | open-design | Video-generation provider skills → Hermes video plugins |
| B4 | open-design | pptx generation → kernel `office-docs` |
| B5 | goose | xlsx tool design (ported to openpyxl) → kernel `office-docs` |

### (c) §B route-through — NOT NEEDED (base file that covers each)

| Project | Candidate | Covered by (base file) |
|---|---|---|
| OpenHands | code loop | Hermes `agent/conversation_loop.py` + `agent/turn_*.py` + `agent/iteration_budget.py` |
| dyad | code loop | Hermes delegate (same as above); plan format is FSL rebuild-only, phase-2 |
| opendot | approval gate + proactivity | nanoMuse `sentinel/gate.py` (+ `policy.py`, `grants.py`, `audit.py`); nanoMuse `server/service.py` scheduler |
| openduet | connectors | Live v1 kernel WhatsApp/Telegram + nanoMuse `tools/email_tool.py`, `calendar_tool.py`, `contacts_tool.py` |
| orca | connectors | Same as openduet; fallback if nanoMuse tools fail live proof |
| open-instinct | WhatsApp (Baileys) | Live v1 kernel WhatsApp (proven 30 Nov) |
| MobileAgent | phone control | nanoMuse `phone/operator.py` |
| mobile-use-main | phone control | nanoMuse `phone/operator.py` |
| Open-AutoGLM-main | phone control (3 platforms) | nanoMuse `phone/` + `computer/` operators |
| android_world | phone control | nanoMuse `phone/operator.py`; its 116 tasks = slice-5 H59 proof benchmark, not code |
| mobilerun | phone control | nanoMuse `phone/operator.py` |
| nanobrowser-master | browser approval + browser | nanoMuse `tools/browser.py` + Sentinel |
| mem0 | memory library | nanoMuse `memory/store.py` |

Also covered inside takeable rows (not separate rows): KiloCode skills/MCP
(§B N4/N5), gemini-cli browser (§B N6), open-design image (§B N9),
OpenClaw connectors + gate (§B N11/N12), OpenFuse gate (§B N12),
agent-zero orchestration (Hermes delegate slot), openmausbot isolation
(nanoMuse isolation, H61 50/50 LIVE).

### (d) Same slot as an approved borrow

| Project | Piece | Duplicates |
|---|---|---|
| SkyDot | quota (`checkQuota`, per-role) | B2 (OpenMausBot quota) |
| OSWorld | pptx (LibreOffice Impress + python-pptx) | B4 (open-design pptx) |

### (e) Unmaintained / archived / boundary — NOT taken

| Project | Why |
|---|---|
| OpenDots | Unmaintained — merged into OpenBot as a skin |
| flow-as | Archived read-only upstream repo |
| letta | Archived docs-only repo (3/5000); real Letta is letta-code |
| agentgateway | Boundary — the kernel IS the relay/gateway (§C logic) |

### (f) Needs verification — 25 projects, no takeable piece identified in the map or rollup

cline, nod, zed, letta-code, bolt.diy, crewAI, openinstinct-merit, smolagents,
suparagent, SWE-agent, langchain-master, openmanus, agenticseek, flowbots,
tripmate, mini-swe-agent, Agent-S, langgraph, textgen, pr-agent, herdr,
AppAgent-main, artemis, nanobot, codex. None of these holds a #1–#3 capability
in the merge map and none has a cited mechanism strong enough to name as its
single best feature. artemis / mobilerun / nanobot have no task total at all
(rollup §1, "FINAL not computable"); cline has 92/100 tasks PENDING-LIVE and
is the biggest swing candidate. These need a scored/live pass before any take
is named — do not guess.

---

## §D. Build-new — no project has these (NOT borrows)

From BORROW-LIST §D / merge map §"Still unproven":

1. **Semantic memory-conflict detection** — best H46 in the sweep is 34/50
   (OpenClaw). Build as the conflict surface on top of nanoMuse memory.
2. **Ideas / newsletter engine** — nothing exists in any project; build new
   from OpenDot briefing + OpenFuse ideas accept/dismiss as seed surfaces.
3. **True RTL layout** — Arabic locale strings exist (KiloCode `ar.ts`,
   open-design `content.ar.ts`, SillyTavern `ar-sa.json`); no `dir="rtl"`
   layout was proven anywhere.
4. **Real goal progress data model** (target + current + history + status
   transitions) — nanoMuse `goals.db` is the store; the model itself is thin.
   (OpenFuse goals API, row 37, is a seed — not the model.)
5. **Voiceover-sync assembly** (TTS over the video timeline) — glue between
   the TTS module and B3; no project ships it assembled.
6. **Voice (server voice)** — LiveKit Agents is the #1 mechanism (row 50),
   but per BORROW-LIST §D it has **no plan slot in slices 2–6 — decision owed**
   before any borrow. Same decision covers OpenBot voice (row 6) and
   pipecat-main (row 38).

## §C boundary — reminder (not projects, stays out)

Hermes `gateway/`, `cli.py`, `tui_gateway/`, `acp_adapter/`, `batch_runner.py`,
`apps/desktop/`, `plugin-catalog/`; Hermes `cron/` + kanban DB; Hermes
`skills/` (phase-2 revisit); `hermes_state.py` (deprecated shim); Hermes
`evals/`/`website/`/`docker/`/`.github/`/`tests/`; nanoMuse relay `cloud/`
(kernel is the relay); nanoMuse FastAPI server + `web/` console (phase 4);
nanoMuse `channels/` (phase 2); nanoMuse `coding/` (Hermes delegate's job);
nanoMuse `avatar/studio.py` (phase 3); nanoMuse `chatgpt*.py` (not needed);
nanoMuse `nudges.py` (dropped); iOS app (phase 2).

---

## Notes / things that need verification

1. **agentkai live vs rollup:** the rollup §1 lists agentkai as PENDING (no
   Phase 2 file), but the merge map cites `agentkai-v5-phase2.md` live scores
   (H17 50/50, H30/H49 96/100, H32/H53 87/100, H16 44/50, H61 48/50). The
   map's live numbers are used here; the discrepancy between the two files
   should be checked before agentkai's row is approved.
2. **Three "needs verification" takeable-candidates have no pointer in the
   map:** omniparser (slice 5), seeclick (slice 5), toolhive (phase-2),
   pipecat-main (phase-2) — the rollup names only what they are, not the
   files. Verify the exact module/file before announcing any of these.
3. **openinstinct-merit vs open-instinct:** the rollup lists both as separate
   projects (59.4% / 56.0%); the map cites only open-instinct (Baileys
   WhatsApp). Whether openinstinct-merit is the same tree is unverified.
4. **Slice assignment judgement calls:** plans/recovery/goals/MCP-server/PDF/
   image/voice-candidates are all put in slice 6 ("the rest") because the
   merge plan assigns no slice to them; the parent should confirm slice 6 is
   where the planner, recovery loop, goals module and MCP server land, or
   re-slice them.
5. **emplio is AGPL-3.0** — its row is rebuild-only by design; if the owner
   wants the mechanism copied rather than rebuilt, that needs a separate
   licence decision. Same for SillyTavern (AGPL-3.0) and the Dyad plan format
   (FSL 1.1).
6. **Counts check:** 19 takeable + 50 excluded = 69. Takeable by slice:
   slice 3 = 1, slice 5 = 2, slice 6 = 11, phase-2 = 5, slices 0/1/2/4 = 0.

*Compiled 2026-12-01. Compile only — nothing taken, nothing built, no code
touched, no message sent to the owner.*

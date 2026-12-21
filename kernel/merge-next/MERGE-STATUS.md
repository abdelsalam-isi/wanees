# Wanees merge — status

Started 2026-12-01 00:18 EET on the owner's order ("ابدأ الدمج").
Plan: `~/workspace/wanees-trials/runs/hermes-nanomuse-merge-plan.md`
(wrapping shape, REVISED 28 Nov). Base LOCKED: nanoMuse main loop
(Python 3.12 venv) + Hermes delegated engine (Python 3.14 venv).

## Workspace

- `merge/` = staging copy of the v1 thin slice (baseline, fresh state:
  no live logs, no live audit, no live approvals, no live memory).
  Live v1 (`../v1/`) is UNTOUCHED — the WhatsApp stack (systemd units +
  watchdog) runs on it. No live switch happens without the parent
  coordinating it first.
- `.env` in `merge/` is a chmod-600 copy of `v1/.env` (same provider
  keys, for live proofs in staging only). Values never printed/logged.
- `LICENSE-NOTICE.md` — GPL-3.0-or-later (nanoMuse) + MIT (Hermes).
- `BORROW-LIST.md` — DONE 1 Dec ~00:23 EET (162 lines, verified).
  5 borrows, all NOT TAKEN (owner must be told first, one line each
  in the file): B1 Rakazo trigger-scoped approval expiry → Sentinel
  (slice 2); B2 OpenMausBot quota module → kernel `quota` (slice 2);
  B3 open-design video provider skills → Hermes delegate (slice 6);
  B4 open-design pptx skills → kernel `office-docs` (slice 6);
  B5 goose xlsx tool design → `office-docs` (slice 6). All MIT/
  Apache-2.0 — no change to GPL-3.0-or-later. Route-through framing
  killed the rest: slices 3, 4, 5 need ZERO borrows; 12 rows flagged
  NOT NEEDED (covered by a base engine).

## Framing — two halves, one assistant (owner correction 1 Dec 00:19 EET)

Owner's words: «الاتنين واحد — فيهم الحلو وفيهم الوحش، بنغلف واحد
بالتاني لأن كل واحد فيه مميزات التانية مش فيها، هو عبارة عن نصين كل نص
بيكمل التاني.»

The two engines are ONE assistant, two halves completing each other —
NOT a hierarchy with one above and the other below. Wrapping is exactly
this: one inside the other, each supplying what the other lacks.

Concrete consequences for the build:
1. Hermes stays a FULL turn loop for delegated jobs
   (`run_conversation()` with its whole phase pipeline) — never crippled
   to a dumb tool.
2. The main loop must NOT duplicate what Hermes already does well
   (heavy execution, tool registry, context compression, provider
   adapters) — route through Hermes.
3. Conversely, Hermes must NOT duplicate what nanoMuse already does
   well (memory, gate, isolation, scheduler, phone) — the delegate stays
   stateless, keeps no product memory, faces no user, runs no gate.
4. When a capability exists in only one engine, ROUTE THROUGH that
   engine rather than rebuilding it (this also reduces non-base borrows).
5. The end result must feel like ONE assistant, not two systems glued
   together — one voice, one memory, one approval surface.

The borrow-announcement rule is UNCHANGED: before taking anything from
a non-base project, the parent announces it to the owner first.

## Framing (owner correction 1 Dec ~00:19 EET)

Owner's words: «الاتنين واحد — فيهم الحلو وفيهم الوحش، بنغلف واحد
بالتاني لأن كل واحد فيه مميزات التانية مش فيها، هو عبارة عن نصين كل نص
بيكمل التاني.» The two engines are ONE assistant, two halves completing
each other — NOT a hierarchy with one above and the other below.
Wrapping means one inside the other, each supplying what the other
lacks. Consequence for the merge (all slices, starting with slice 0):
the IPC/bus design treats both engines as **peer remote module hosts**
(`wanees-main` and `wanees-hermes`), both emitting events; the delegate
is a full turn loop that emits progress/done events, never a dumb
function call. Slice-0 proof is symmetric (ping/pong in BOTH directions),
not one-way.

## Slices (plan §8)

| Slice | Status | Proof |
|---|---|---|
| 0 — plumbing (kernel gaps §3d, IPC transport, two-venv proof) | DONE 2026-12-01 ~00:45 EET | smoke.ts green (gaps 1–6) + both peer hosts register over IPC + symmetric ping/pong both ways + delegation event reaches hermes + both venvs resolve + restart replay (11 events). Proof: `merge/proofs/SLICE0-PROOF-20261201.md` (runner `merge/proofs/run-slice0-proof.sh`, 15/15). Caveats in the proof file: Hermes venv has 1 pre-existing pip incompatibility (pillow 13.0.0 vs 12.3.0, not fixed — live env untouched); pending-card expiry on restart lands with the approval-gate module in slice 1 (mechanism in place); pairing flow that mints the bearer token is still owed (runner uses env/0600-file token meanwhile). |
| 1 — read-only delegation end-to-end | DONE 2026-12-01 ~01:10 EET | Live delegated task completes (dlg-7b41bc9ce57a, NVIDIA Nemotron, 3 calls, $0.00, 260 chars, capped); consequential delegation asks first (card BEFORE delegate starts; deny → nothing runs); delegate ordered to delete FAILS + proposal only (0 model calls, file untouched; planted-instruction abuse flagged, not followed); orphan rule proven live (kernel killed mid-turn → driver gone in 8 s, blocked/orphan). Proof: `merge/proofs/SLICE1-PROOF-20261201.md` (runner `merge/proofs/run-slice1-proof.sh`, 30/30; orphan check `run-slice1-orphan-check.sh`; unit suite 68 tests, 21 new). Caveats in the proof file: main peer host is the real loop's IPC presence (real Sentinel Policy gating) — a full `MuseAgent.run()` turn owning the chat is NOT wired yet (main-loop composition, slice 2); `WaneesLoop` does not yet route through `sentinel_gate` (slice 2, with grant scopes); TS kernel approval-gate module does not exist yet (card store is the Python staging gate); trial nanoMuse venv holds only 5 packages (no pydantic) — main host runs in staging-only venv `merge/.venv-slice1-main`. |
| 2 — gate hardening | DONE 2026-12-01 | TS approval-gate module (`kernel/src/approval-gate.ts`, 5/5 node checks) + grant scopes (`wanees/grants.py`) + persistent taint (`wanees/taint.py`) + `WaneesLoop` routes through `sentinel_gate` + full `MuseAgent.run()` turn wired (`wanees/muse_agent_turn.py`) + §4f live 18/18 + H41–H43 re-runs + B2 hook wired + total-token guard. Proof: `merge/proofs/SLICE2-PROOF-20261201.md` (unit 21/21; live evidence `evidence-SLICE2-20261130-231522.json`, Muse turns `evidence-SLICE2-MUSE-TURN-20261130-231148.json`, card-wait re-run `evidence-SLICE2-CARDWAIT-20261130-231925.json`). §10 Q1 + Q8 CONFIRMED, Q6 DECIDED (see §10 decisions below). |
| 3 — memory | DONE 2026-12-01 | OpenClaw memory-core take (`wanees/memory_core.py`, MIT) + H6 + H61 + two-user test. Proof: `merge/proofs/SLICE3-PROOF-20261201.md` (unit 5/5). |
| 4 — proactivity | DONE 2026-12-01 | H2 routine fires; feed batch 08:00; quiet hours (23:00–07:00, reminders + urgent exempt). Proof: `merge/proofs/SLICE4-PROOF-20261201.md` (unit 4/4). No takes — scheduler is nanoMuse-native. |
| 5 — hub + hands | DONE 2026-12-01 (staging proof; live phone round-trip owed) | H4 write→serve→test proven LIVE (slice-2 live run: calc.py + test_calc.py, test passing, read back); hub task round-trip (fake device); OmniParser + SeeClick grounding takes (fail-closed, no weights). Proof: `merge/proofs/SLICE5-PROOF-20261201.md` (unit 7/7). |
| 6 — the rest (relay retired, sync, console, channels, iOS, code-loop, phone operators) | DONE 2026-12-01 (staging proof; iOS + live phone items owed) | 11 takes (plans, typed errors, replanner, video plugin, PDF live, local SD fail-closed, goals API, MCP server, recovery loop, Arabic locale) + relay/sync/console/channels/code-loop/phone-operator modules. Proof: `merge/proofs/SLICE6-PROOF-20261201.md` (unit 16/16, incl. a real local PDF). |
| Phase 2 takes (5) | DONE 2026-12-01 (interface takes; live voice owed) | emplio self-skills (AGPL rebuild) + OpenBot/LiveKit/pipecat voice interface (decision owed) + ToolHive MCP runner + OpenHands §10 Q9 test LIVE: verdict NOT NEEDED. Proof: `merge/proofs/PHASE2-PROOF-20261201.md` (unit 7/7; live evidence `evidence-OPENHANDS-20261130-232025.json`). |

## Borrows B1–B5 — ALL TAKEN 1 Dec (owner approved 00:35 EET)

| # | Piece | Status | Proof |
|---|---|---|---|
| B1 | Rakazo trigger-scoped approval expiry → Sentinel + kernel card store | TAKEN (slice-1 agent) | Rebuilt in Python, no code copied; unattended cards expire 30 min (configurable 1 min–30 days), user cards stay open; live proof (1-min span: unattended expired after 65 s, un-approvable late; user card stayed open). `merge/sidecar/nanomuse/sentinel/policy.py` + `merge/wanees/gate.py`. Proof in `merge/proofs/SLICE1-PROOF-20261201.md`. Licence: `merge/THIRD_PARTY_NOTICES.md` (Rakazo Apache-2.0). |
| B2 | OpenMausBot quota/billing → kernel `quota` | TAKEN | `kernel/src/quota.ts` + `merge/wanees/quota_client.py`; TS 10/10, Python 10/10; shared-ledger cross-check TS↔Python passed; boundary 299,999 allows / 300,000 blocks. Hook into `delegate.py::run_real()` LEFT for slice 2 (exact hook in `quota_client.py` header + proof file §B2) — until wired, the delegate path records nothing (known gap, not a silent pass). Proof: `merge/proofs/BORROWS-B2-B5-PROOF-20261201.md`. |
| B3 | open-design video provider skills → Hermes delegate video providers | TAKEN | `merge/wanees/agent/video_gen_{provider,registry}.py` + `plugins/video_gen/{remotion,sora,venice_video,fal_video_edit}/`; 16/16 tests; all four register, fail closed without keys; job→poll→result on fake transport. No live call made (no keys in staging) — live generation still owed. Source skill files NOT available locally; built from merge-map spec + public API docs. |
| B4 | open-design pptx skills → kernel `office-docs` | TAKEN | `merge/wanees/office_docs/pptx.py` + `kernel/src/office-docs.ts`; 10/10 Python, 4/4 TS; real .pptx read back + LibreOffice-rendered to PDF. Artifact: `merge/proofs/evidence/borrows-b4-b5-deck.pptx`. Source skill files NOT available locally; built from merge-map spec. |
| B5 | goose xlsx tool design → `office-docs` (openpyxl port) | TAKEN | `merge/wanees/office_docs/xlsx.py`; real .xlsx read back; LibreOffice computed `B6 =SUM(B3:B5)` = 1000. Artifact: `merge/proofs/evidence/borrows-b4-b5-book.xlsx`. Source Rust NOT available locally; design ported from merge-map spec. |

## Expanded best-of-each list — ALL 19 TAKEN 1 Dec (owner full delegation)

`merge/BEST-OF-EACH-EXPANDED.md` (305 lines, 69 rows): **19 takeable** — slice 3: 1 (openclaw memory-core) · slice 5: 2 · slice 6: 11 · phase-2: 5 · slices 0/1/2/4: 0. **ALL 19 TAKEN 2026-12-01** — per-take status + announcement lines in "Finish — takes (19)" below; licences in `merge/THIRD_PARTY_NOTICES.md`. **50 excluded** (bases 2 · B1–B5 4 · route-through 13 · same slot 2 · unmaintained 3 · boundary 1 · needs verification 25). **6 build-new** (§D) — NOT built (see "Still owed" below). The 25 needs-verification projects: nothing taken, no guessing, as ordered. Top rows: kilocode plans, openclaw memory-core, gemini-cli typed errors, agent-zero live PDF, openfuse live goals API, stagehand MCP server. Licence verification note: two licences differ from the expanded list's shorthand — OmniParser is CC BY 4.0 (not MIT) and pipecat is BSD 2-Clause (not Apache-2.0); both read from the source LICENSE files on disk and recorded in THIRD_PARTY_NOTICES.md. SeeClick is Apache-2.0 (not MIT).

## Expert review — RECEIVED 1 Dec ~00:50 EET (owner-forwarded; package in ~/workspace/user/files/)

Wrapping correct; one-loop technically possible but a permanent fork — wrapping lets each engine update separately. Expert's nanoMuse-alone-first sequencing (delay delegation until after first 30 users) was **OVERRULED by the owner 1 Dec ~00:52** («كمّل الدمج زي ما إحنا») — merge continues as planned. **The expert's forwarded verification scripts were NEVER run** (gate_inventory.sh, semgrep yml, test_policy_properties.py, orphan_killtest) — untrusted forwarded files, no owner word; the merge's OWN proofs ran instead (slice proofs, H41–H43 re-runs, H61 two-user test, live H4, live MuseAgent turns).

### Expert input — applied vs deferred (finish, 1 Dec)

| Expert item | Verdict | What was done |
|---|---|---|
| Wrapping correct | APPLIED (confirmed) | Merge continued as planned; framing kept (two halves, one assistant). |
| 10-min card validity + cancel-on-caller-loss | APPLIED (confirmed) | Slice 1 already implements this shape (10-min delegation timeout, socket-close cancels the turn — `ipc_host.py` orphan watch + `delegate.wait_driver` cancel); confirmed in slice 2, §10 Q8 CONFIRMED. |
| Lease heartbeat for orphans (orphan up to 45–135h without a lease, ~1m with one) | APPLIED in equivalent form | No separate lease process was added: the delegate watches the IPC socket (socket close = cancel, proven live slice 1 — driver gone in 8 s) and the task timeout (600 s) bounds every run; the MCP host kills spawned servers on shutdown (`mcp_host.shutdown`). The orphan risk the lease addresses is closed by socket-watch + timeout, not by a lease — recorded as an equivalent, not the expert's literal mechanism. |
| Single key store / policy table / cost accounting | APPLIED (partly) | Single key store: provider keys live in ONE place (env, names only; `config.PROVIDER_KEY_ENV_NAMES`); policy table: the grant store (`grants.py` + TS `approval-gate.ts`) is the single policy table for delegation; cost accounting: the quota ledger records tokens + model per run (B2 hook live — 21,949 tokens booked), cost derived from model rates. NOT built: a cost-USD budget enforcer (tokens are enforced; cost is recorded, not capped) — recorded as owed. |
| Auto/ask safety conditions (decides Q6) | APPLIED | Q6 DECIDED (see §10 decisions): ask for chat, auto for background; taint + warnings still ask in auto, money always asks, unattended consequential = deny-with-note. The expert's detailed conditions text was NOT in the material available to this agent (only the forwarded scripts + the brief's questions); the decision uses the plan's own §4d conditions + the expert's stated principles as recorded in the task brief. |
| OpenHands phase-2 test | APPLIED | Ran live (§10 Q9): verdict NOT NEEDED. |
| nanoMuse-alone-first sequencing | DEFERRED (overruled by owner) | Owner order 1 Dec ~00:52: continue the merge as planned. |

### The expert's 5 missing questions — answered (finish, 1 Dec)

1. **Delegate quota bypass** — ANSWERED: there is no bypass. The B2 hook is wired in `delegate.run_real()`: quota check before the first live attempt (spent quota blocks, 0 model calls), real tokens booked after (live: 21,949 tokens booked in the quota ledger + session guard).
2. **Taint persistence after restart** — ANSWERED + CLOSED: `wanees/taint.py` persists a per-(user, session) taint flag in SQLite (`data/taint.db`); recalling a tainted fact re-taints; tainted + outside-allowlist egress asks in every mode including auto. Unit-proven (slice-2 tests) + visible live (the Muse turn log: "conversation s-muse-live is now tainted").
3. **Key guarding** — ANSWERED: provider keys live ONLY in the environment (loaded from `v1/.env`, chmod 600, staging only); code/logs/evidence carry env-var NAMES only, never values; keys travel to the driver subprocess via environment only (never argv, files or logs); the vault (`{{vault:NAME}}`) is the only secret path into tools, and `{{vault:NAME}}` inside shell/python_execute is refused (nanoMuse `sandbox.py` semantics). No key value was printed, logged or stored anywhere in this finish.
4. **Cost of tracking Hermes updates** — ANSWERED (estimate, not a measurement): the merge takes Hermes as a whole delegated engine behind a thin task adapter (`run_conversation()` + allowlist + budget) and changes NOTHING inside Hermes files except the `HERMES_HOME` re-rooting — so tracking an upstream Hermes release is: re-point the delegate tree, re-run the slice-1/2 live proofs (one delegated task + the abuse tests). No ported code to re-port; the cost is one proof run per upstream release, not a re-merge. The one coupling to watch is the driver shim (`_hermes_driver.py` — `AIAgent` construction + `session_api_calls`/`session_total_tokens` attributes).
5. **GPL effect on stores** — ANSWERED: the merged backend ships under GPL-3.0-or-later (nanoMuse base) — the app stores already carry GPL apps, and the backend is not distributed through them (hosted service + source published per the owner's open-source decision). The wrapping shape (two processes over loopback IPC) preserves a future aggregation analysis, but no slice relies on it without counsel's say-so (plan §9). The 19 takes are MIT/Apache-2.0/BSD-2-Clause/CC-BY-4.0 (permissive, attribution kept) except emplio + SillyTavern (AGPL-3.0, rebuilt as mechanisms, never copied) — no take changes the backend licence.

## §10 decisions — settled in the finish (owner full delegation, 1 Dec)

- **Q1 (card timeout) — CONFIRMED:** 3600 s server-side (the server is the authority), 180 s phone-card UI timeout (the card re-presents, it does not deny the server card). Proven live by the 180 s card-wait (card still pending after 180 s, other turn completed).
- **Q6 (auto vs ask) — DECIDED:** `ask` for chat, `auto` for background passes; taint + warnings still ask in auto; money always asks; unattended consequential = DENY-with-note; a standing grant covers repeat delegations of the same kind.
- **Q8 (delegation timeouts, orphan rule, result cap) — CONFIRMED:** 10-min task timeout, socket-close cancels the turn (orphan rule), 8,000-char result cap + file list.
- **Q9 (OpenHands slot) — DECIDED:** NOT NEEDED (live test, 2 turns, «All tests passed»).

## Finish — takes (19) + announcement lines (batched, per owner order)

One «يا عبدالسلام، حط كذا في كذا» line per take (announced here in the final report, not asked one by one):

1. openclaw memory-core → `wanees/memory_core.py` (MIT) — «يا عبدالسلام، حط ذاكرة OpenClaw (memory-core مع البحث الدلالي) في وحدة الذاكرة بتاعة Hermes.» — TAKEN, slice 3.
2. OmniParser → `wanees/grounding.py` (CC BY 4.0) — «يا عبدالسلام، حط نموذج فهم الشاشة OmniParser في مشغّل الهاتف.» — TAKEN, slice 5 (adapter shape; no weights in staging, fail-closed).
3. SeeClick → `wanees/grounding.py` (Apache-2.0) — «يا عبدالسلام، حط نموذج فهم الشاشة SeeClick في مشغّل الهاتف.» — TAKEN, slice 5 (adapter shape; no weights, fail-closed).
4. KiloCode plans → `wanees/plans.py` (MIT) — «يا عبدالسلام، حط نظام الخطط بتاع KiloCode (الخطة بتتكتب في ملف وبتتتبع خطوة بخطوة) في وحدة الخطط بتاعة الـkernel.» — TAKEN, slice 6.
5. gemini-cli typed errors + loop detection → `wanees/error_recovery.py` (Apache-2.0) — «يا عبدالسلام، حط نظام أخطاء الأدوات المكتوبة وكشف التكرار بتاع gemini-cli في حلقة الوكيل.» — TAKEN, slice 6.
6. ADK PlanReActPlanner → `wanees/error_recovery.py` (Apache-2.0) — «يا عبدالسلام، حط مخطط إعادة التخطيط PlanReActPlanner بتاع ADK في وحدة الخطط.» — TAKEN, slice 6.
7. opencode-dev video plugin → `wanees/video_plugin.py` (MIT) — «يا عبدالسلام، حط أداة توليد الفيديو بتاعة opencode كـplugin في Hermes.» — TAKEN, slice 6 (dispatch shell only; providers stay B3's).
8. Agent Zero PDF → `wanees/office_docs/pdf.py` (MIT) — «يا عبدالسلام، حط توليد الـPDF بتاع Agent Zero (مثبت لايف) في وحدة المستندات.» — TAKEN, slice 6 (real PDF proven live locally).
9. MetaGPT local SD → `wanees/image_local.py` (MIT) — «يا عبدالسلام، حط توليد الصور المحلي (Stable Diffusion) بتاع MetaGPT في وحدة الصور.» — TAKEN, slice 6 (adapter shape; no weights, fail-closed).
10. OpenFuse goals API → `wanees/goals.py` (MIT) — «يا عبدالسلام، حط واجهة الأهداف بتاعة OpenFuse (goals API مع الـmilestones) في وحدة الأهداف.» — TAKEN, slice 6.
11. stagehand MCP server → `wanees/mcp_server.py` (MIT) — «يا عبدالسلام، حط خادم الـMCP بتاع stagehand (بيعرّض أدوات المتصفح) كـMCP server في Hermes.» — TAKEN, slice 6 (shape from the merge-map spec; exact facade path not found in this checkout).
12. browser-use MCP server → `wanees/mcp_server.py` (MIT) — «يا عبدالسلام، حط خادم الـMCP بتاع browser-use (أربع أدوات متصفح) كـMCP server — بديل stagehand.» — TAKEN, slice 6 (second tool group of the ONE server; complementary, not duplicate — recorded decision).
13. LiveKit Agents voice → `wanees/voice.py` (Apache-2.0) — «يا عبدالسلام، حط حلقة الصوت المباشر بتاعة LiveKit Agents (STT وTTS مع المقاطعة) في Hermes — بعد ما يتاخد قرار الصوت.» — TAKEN, phase 2 (interface only; voice decision owed).
14. AgentKai recovery loop → `wanees/error_recovery.py` (Apache-2.0) — «يا عبدالسلام، حط تصميم استرجاع الأخطاء بتاع AgentKai (الخطأ بيرجع كملاحظة + ميزانية 25 تكرار) في حلقة الوكيل.» — TAKEN, slice 6.
15. SillyTavern Arabic locale → `wanees/locales/ar.py` (AGPL-3.0, REBUILD) — «يا عبدالسلام، حط ترجمة الواجهة العربية بتاعة SillyTavern في حزمة اللغة — إعادة بناء مش نسخ.» — TAKEN, slice 6 (fresh strings; `ar-sa.json` never copied).
16. emplio self-skills → `wanees/self_skills.py` (AGPL-3.0, REBUILD) — «يا عبدالسلام، حط ميزة الوكلاء اللي بيصنعوا نفسهم وبيكتبوا مهاراتهم من emplio في Hermes كـplugin — إعادة بناء مش نسخ.» — TAKEN, phase 2.
17. OpenBot voice → `wanees/voice.py` (MIT template) — «يا عبدالسلام، حط الصوت المباشر بتاع OpenBot (WebRTC مع الكتابة الحية والمقاطعة) في Hermes كـplugin — بعد ما يتاخد قرار الصوت.» — TAKEN, phase 2 (interface only; voice decision owed).
18. pipecat pipeline → `wanees/voice.py` (BSD 2-Clause) — «يا عبدالسلام، حط إطار الصوت Pipecat في Hermes — بعد ما يتاخد قرار الصوت.» — TAKEN, phase 2 (interface only; voice decision owed).
19. ToolHive MCP runner → `wanees/mcp_host.py` (Apache-2.0) — «يا عبدالسلام، حط مشغّل خوادم الـMCP بتاع ToolHive في Hermes.» — TAKEN, phase 2.

NOT taken: OpenHands code loop (§10 Q9 live verdict NOT NEEDED) + the 25 needs-verification projects (nothing taken, no guessing).

## Total-token guard — DONE (open work from slice 1, closed)

`merge/wanees/session_tokens.py`: 150,000 tokens/session default (env `WANEES_SESSION_TOKEN_BUDGET`); pre-check before every delegated turn, exact booking from the driver's reported `session_total_tokens`, SQLite-persisted. Proof: `merge/proofs/TOKEN-GUARD-PROOF-20261201.md` — unit: a 109,197-token session still fits one 15k call but not a second heavy task; live: the H4 run booked 21,949 tokens into the session guard AND the daily quota ledger (both agree). The 30k web-read cap still bounds web-read output per task; the guard bounds the session total.

## B2 hook — WIRED (slice 2)

`delegate.run_real()`: quota check before the first live attempt + `record_total` after (exact integration point from `quota_client.py` header). Live proof: spent-quota blocks with 0 model calls (unit); the live H4 run booked 21,949 tokens (live evidence). The delegate-quota-bypass question is answered: there is no bypass.

## Test totals (finish)

- Python unit suite (system python): **128 tests OK** (1 pre-existing skip: B4/B5 under system python — they need python-pptx/openpyxl).
- Office tests (`.venv-office`): **10 tests OK** (B4/B5).
- Kernel smoke (node): green (slice-0 gaps 1–6).
- Kernel approval-gate (node): **5/5 checks green**.
- Re-run everything: `bash merge/proofs/run-finish-proofs.sh` (unit + office + node + live-evidence presence).
- Live evidence: `evidence-SLICE2-20261130-231522.json` (18/18), `evidence-SLICE2-MUSE-TURN-20261130-231148.json` (full MuseAgent turns), `evidence-SLICE2-CARDWAIT-20261130-231925.json` (180 s wait re-run PASS), `evidence-OPENHANDS-20261130-232025.json` (Q9 NOT NEEDED).

## Still owed / blocked (honest limits — nothing hidden)

- **Live phone round-trip** (phone -> server -> phone on the S26 Ultra): hub proven with a fake device only. Needs the app repointed at our kernel hub + a real phone turn. Unblocks: parent coordination + the phone.
- **iOS app**: BLOCKED — needs macOS + Apple Developer ($99/yr) + TestFlight. Checklist + rebrand surface in `wanees/ios.py`.
- **Live voice session**: the voice DECISION is owed (§D); no provider enabled, no audio path. Unblocks: owner voice decision + a provider key.
- **Live local image generation**: no Stable Diffusion weights in staging (several GB + pipeline). Unblocks: weights on disk + pipeline wiring.
- **Live grounding** (OmniParser/SeeClick): no model weights in staging. Unblocks: weights + inference step.
- **Live browser drive through the MCP server**: the server proves the shape; live driving stays the route-through (nanoMuse/Hermes browser tools).
- **Live video generation**: B3 providers fail closed without keys in staging (no live call made); the plugin shell is proven, generation is not.
- **Semantic memory-conflict detection** (§D build-new #1), **ideas/newsletter engine**, **true RTL layout**, **real goal-progress data model** (beyond the goals API), **voiceover-sync assembly**, **cost-USD budget enforcer**: build-new items, not built in this finish.
- **Pairing flow** that mints the bearer token (slice-0 caveat, still owed).
- **Live v1 switch**: NO production deploy and no live v1 switch was done (owner order) — everything is staging; the parent coordinates any switch.
- **Known sharp edge** (not silently fixed mid-proof): `WaneesLoop.__init__` expires ALL pending cards on every construction — it bit the first 3-min wait run via a concurrent test run. A long-lived loop process should construct once and reuse.
- **stagehand pointer**: the exact `stagehand-facade` path was not found in this checkout; the take is the MCP-server shape from the merge-map spec.

## FULL DELEGATION — EXAMS (owner order 1 Dec ~00:56 EET)

«تمام اشتغل مع نفسك وخد قرارات مكاني وخلص كل حاجة علشان عندي امتحانات و م فاضي.» Work autonomously, decide in his place, FINISH EVERYTHING, report only completed evidenced results at the end. Carve-outs stand (design, system, password). Borrow announcements are batched into the final report, not asked one by one. No production deploys; no live v1 switch without parent coordination.

## Defect fixes (from the 1 Dec remaining-4 report)

1. Auto-fallback trigger — FIXED in staging (agent, 1 Dec): driver +
   `run_real()` detect auth/rate-limit text swallowed into a "done"
   result (0 model calls is decisive; >0 calls needs the whole short
   text to BE the error, so a legit answer mentioning a 401 never
   misfires) and treat it as an error, so the OpenRouter-free fallback
   fires. Full turn loop preserved. Re-proof: merge/proofs/
   evidence-DEFECTFIX-*.json.
2. Web-read token cap — FIXED in staging (agent, 1 Dec): per-task cap
   30,000 tokens (default; env `WANEES_WEB_READ_TOKEN_BUDGET` or
   per-task envelope override), enforced in the driver on web_search +
   web_extract output (chars/4 ~= tokens; Hermes exposes no per-tool
   token split). When hit, the read truncates/stops with a clear note
   in the result — the delegate's full turn loop is NOT stripped, it
   finishes from what was already read. Justification: R1 burned
   93,715 tokens for one task; ordinary live tasks used ~15k, so 30k
   is ~2x normal, ~1/3 of the R1 burn. Re-proof: same evidence file.
3. Gateway state-file staleness — MOOT (recorded, not fixed): the
   Hermes gateway is DELETED in the merge (plan §3a); do not fix dead
   code. `gateway_state.json` dies with the gateway.

## Hard rules

- NEVER take a piece from a non-base project without the borrow list
  going to the parent first (owner is told "يا عبدالسلام، حط كذا في كذا").
- §10 open questions (plan): do NOT guess — flag to the parent. Owner
  order 1 Dec 00:33 EET: if the merge method is not known, bring all
  the reports + the question and ask an expert. An expert package
  (brief + full report index + the 9 questions) is being assembled
  separately and comes back through the parent.
- NEVER edit the live trial trees (`~/workspace/hermes-trial`,
  `~/workspace/nanomuse-trial`, `~/workspace/wanees-trials/runs/dsh-live`).
- NEVER break the live WhatsApp stack on `../v1/`.
- NEVER copy a whole project into one file — clean modular code through
  the kernel. NEVER display/log/store a provider-key VALUE (names only).

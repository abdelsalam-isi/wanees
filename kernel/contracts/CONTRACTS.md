# Contracts — frozen contract for the Wanees kernel

> Source: kernel coordinator 512befce handoff (2026-11-27 ~14:21 EET), Part 2 —
> reconstructed by the coordinator from the verified merge map
> (`~/workspace/wanees-trials/BEST-OF-EACH-MERGE-MAP-20261126.md`, 656 lines, re-read
> 2026-11-27 ~14:20 EET). Worker A's original contract texts were compacted away;
> this reconstruction is faithful to the map. Every slot: **Status: EMPTY** —
> interface only, zero modules implemented, per the no-merge-before-testing rule.

## Message envelope

Mirrors `KernelMessage`: `{ id, topic, from, to?, kind, correlationId?, replyTo?, at, payload }`.
`kind` is `event | request | response`. `id` is a UUID; `at` is ISO-8601.
Every message carries `from` (a module id or `kernel`); `to` is optional
(broadcast when absent).

## Event taxonomy / topic naming

Topics are lowercase kebab-case, namespaced `<module>.<action>`, e.g.
`approval.requested`, `approval.decided`, `approval.expired`, `memory.remembered`,
`memory.recalled`, `scheduler.job-fired`, `quota.exceeded`, `plan.updated`,
`goal.progress-logged`, `idea.accepted`, `browser.navigated`, `voice.transcript`,
`isolation.violation`. A module may only emit topics listed in its manifest `emits`
and only subscribe to topics listed in `subscribes`. Request/response uses a
per-request reply topic `__reply__/<correlationId>`; a response must carry the
request's `correlationId`.

## Error taxonomy

The 12 `KernelErrorCode` values in `errors.ts` (`TOOL_ERROR`, `APPROVAL_DENIED`,
`APPROVAL_EXPIRED`, `QUOTA_EXCEEDED`, `PROVIDER_ERROR`, `VALIDATION_ERROR`,
`ISOLATION_VIOLATION`, `REQUEST_TIMEOUT`, `MODULE_NOT_FOUND`,
`MODULE_ALREADY_REGISTERED`, `INVALID_TRANSITION`, `INTERNAL_ERROR`). Each error
carries `retryable` (true only for `TOOL_ERROR`, `PROVIDER_ERROR`,
`REQUEST_TIMEOUT`). `APPROVAL_DENIED` vs `APPROVAL_EXPIRED` are distinct states —
an expired approval is never executed late, it must be re-requested.

## Module manifest schema

Mirrors `ModuleManifest`: `{ id, version, provides, emits, subscribes, config? }`.
`id` = lowercase kebab-case; `version` = semver `x.y.z`;
`provides/emits/subscribes` = arrays of strings; `config` = plain data, never
secrets. Duplicate registration is an error; unknown module is an error.

## Lifecycle states

`registered → starting → running → stopping → stopped`, plus `failed`. `stopped`
is terminal (restart = re-register); `failed` allows one retry to `starting` or
a clean move to `stopped`. Illegal transitions throw `INVALID_TRANSITION`.

## Versioning rules

Contracts are versioned with the kernel; additive changes (new optional fields,
new topics) are minor; removing/renaming a field, topic, or error code is a
breaking change requiring a major version bump and a migration note. Modules
declare the contract version they were built against in their manifest. No module
may import another module's code — only `kernel/src/types.ts` and
`kernel/src/errors.ts`.

## Shared context

`SessionContext` (`sessionId`, `userId`, `locale: ar|en`, `computerId?`,
`createdAt`) is passed explicitly with requests; isolation is enforced by the
kernel/isolation slot, never by convention.

## Slot index

| # | Slot | #1 source | Evidence |
|---|---|---|---|
| 1 | approval-gate | OpenDot | H19/H41/H42/H43 44/50 |
| 2 | planner | KiloCode | plans 84/100 |
| 3 | memory | OpenClaw | H6 44/50 |
| 4 | scheduler | OpenDot | H2 42/50 |
| 5 | goals | OpenClaw | H64 40/50 |
| 6 | ideas | none — build new | nearest: OpenDot briefing H65 30/50 |
| 7 | browser | gemini-cli | H7 43/50 |
| 8 | skills | KiloCode | H11 46/50, H66 44/50 |
| 9 | mcp-client | KiloCode | H12 46/50, H67 46/50 |
| 10 | mcp-server | stagehand | H12 40/50 |
| 11 | connectors | OpenClaw | H22 40/50 |
| 12 | voice | LiveKit Agents | H21 45/50, H57 45/50 |
| 13 | video-gen | open-design | H24 43/50 |
| 14 | image-gen | open-design | H51 43/50 |
| 15 | pdf-gen | Agent Zero | H5 45/50 LIVE-PROVEN |
| 16 | office-docs | open-design (pptx) / AgentKai (xlsx) | pptx 43/50; xlsx 37/50 LIVE-partial |
| 17 | phone | android_world | H59 38/50 |
| 18 | quota | OpenMausBot | H60 44/50 |
| 19 | i18n-rtl | KiloCode | H15 37/50 |
| 20 | speed | AgentKai | H17 50/50 LIVE |
| 21 | chat-ui | AgentKai | H16 44/50 LIVE |
| 22 | isolation | NanoMuse | H61 50/50 LIVE (GPL-3.0 — rebuild, never copy) |
| 23 | orchestration | Agent Zero | H3 48/50 LIVE |
| 24 | recovery | AgentKai | H30 48 + H49 48, LIVE 96/100 |
| 25 | code-loop | Dyad | CODE 90/100 (H4 45 + H36 45) |
| 26 | finance | AgentKai | LIVE 87/100 (H32 50/50 + H53 37) |

## License flags (carried into every slot file)

- Emplio AGPL-3.0 — rebuild, never copy (approval #2, memory #3, proactivity #2, goals #2, chat UI #2, finance #3, orchestration tied).
- NanoMuse GPL-3.0 — rebuild, never copy (isolation #1, recovery #2, speed #2, finance #2).
- SillyTavern AGPL-3.0 — Arabic #3 only.
- Dyad `src/pro/` FSL 1.1 — plan format only, file must not be copied.
- OpenBot CopilotKit Intelligence — paid/external, not liftable.
- Everything else ranked MIT/Apache-2.0 — copyable with attribution.
- Only ONE #1 slot is rebuild-only (slot 22, NanoMuse GPL-3.0).

## Capabilities with NO implementation anywhere (build new)

Ideas/newsletter engine; semantic memory-conflict detection; true RTL layout;
real goal progress data model.

## Areas with no live proof anywhere

Video generation, phone control, Gmail/Calendar/Drive/WhatsApp connections,
routine firing.

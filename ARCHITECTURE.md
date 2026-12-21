# Wanees backend architecture

> Source: kernel coordinator 512befce handoff (2026-11-27 ~14:21 EET), Part 3 —
> reconstructed by the coordinator from the verified merge map
> (`~/workspace/wanees-trials/BEST-OF-EACH-MERGE-MAP-20261126.md`) + GOAL.md.
> Worker C's original architecture text was compacted away; this reconstruction
> is faithful to the map and the goal decisions.

## Vision

Wanees backend = ONE unified server. The engines run on the server/cloud, not on
the phone; models come from outside APIs; the phone is a client (remote + local
execution: permissions, alarms, app launching) plus local context. The mobile app
is the client shell — OpenClaw shell is the current pick (by the owner's
quality/control criterion; Rakazo is #1 by modifiability — owner to confirm).

## Principles

1. **Merge model** — for every capability take the strongest implementation from
   whichever project has it; never pick one winner project.
2. **Clean modular code** — separate files talking through the kernel/core, never
   dumped into one file.
3. **Modules talk ONLY through the kernel** (bus + registry + contracts); a
   boundary only where a real one exists.
4. **Take the mechanism, keep it in its own module**; MIT/Apache = copy with
   attribution, AGPL/GPL/FSL = rebuild the mechanism, never copy the code.
5. **Evidence first** — a capability counts only when live-proven; code-level
   scores are provisional until the live round lands.
6. **Selena is frontend only, Hermes is backend** — the same split applies here:
   the app is a shell, the kernel is the foundation.

## Component map

Kernel core owns only the agent loop, the session, the tool registry, and the
message bus between modules. Around it: 26 empty slots (table in
`contracts/CONTRACTS.md`). Server shell: HTTP entry (`/health`, `/modules` only
today), loopback bind by default, config from env + validated defaults. Providers
are external APIs only (OpenRouter / NVIDIA / Zhipu) — the kernel never calls a
model itself.

## Runtime language — PROPOSED, NOT locked (owner decides)

**TypeScript kernel + Python sidecar.**

Tradeoffs:

- **TypeScript** — the strongest trees in the sweep are TS (OpenClaw, KiloCode,
  OpenDot, Emplio, Rakazo); one language for kernel + most modules; Node 24
  type stripping means zero build step; weak spot: Python-native mechanisms
  (Agent Zero, android_world, AgentKai) need a sidecar or port.
- **Python** — strongest for agent loops, data/finance, and phone-control
  harnesses (Agent Zero, AgentKai, android_world); weak spot: most top-ranked
  modules are TS and would need ports; async + packaging heavier.
- **Rust** — best for the sandbox/isolation layer and performance; weak spot:
  almost no ranked module is Rust (goose's xlsx tool is the exception) — nearly
  everything would be a fresh build.
- **Go** — good for a single static server binary and concurrency; weak spot:
  thinnest presence in the sweep, fewest liftable modules.

**Recommendation: TypeScript kernel (the 26 slots' #1s are mostly TS) + a Python
sidecar for the Python-native modules (Agent Zero orchestration, android_world
phone control, AgentKai recovery/finance loops).** This is a proposal for the
owner to decide, not a lock.

## Open decisions (8, owner decides)

1. Runtime language — TS kernel + Python sidecar proposed, not locked.
2. Mobile shell pick — OpenClaw (quality/control) vs Rakazo (modifiability).
3. Per-user computer model — $20 private computer vs free shared computer,
   per-tier message/day limits TBD.
4. Default model provider + key management (OpenRouter/NVIDIA/Zhipu — which
   default, who holds keys).
5. Auth/gateway in front of the kernel server (shell has no auth; loopback only
   today).
6. Persisted storage backend for the event log + memory (in-memory today; a
   storage module is future work).
7. License rebuild plan — Emplio AGPL + NanoMuse GPL + Dyad FSL pieces must be
   rebuilt clean, with effort estimated per piece.
8. Observability — latency metrics (TTFT), usage accounting, and audit trail
   ownership (quota module vs a dedicated observability surface).

## Thin-slice warning (from the Instinct review)

Do not ship a thin slice that looks complete — the skeleton is deliberately
empty; the first shippable backend needs at least approval gate + memory +
scheduler + chat working end to end before it is shown as a product.

## What is NOT in this tree

No capability module (all 26 slots EMPTY); no model calls; no secrets (config
carries env-var names only); no mobile app code (the app is a separate client
tree); no deploy or infra config.

## Known gaps (Worker B's 10, reported by B, not silently redesigned)

1. Event log is unbounded and in-memory only — grows forever, lost on restart; a
   bounded ring or persisted log belongs to a future storage module.
2. Request/response is first-response-wins; late/duplicate responses silently
   dropped; no retry, no at-least-once; zero subscribers = full timeout wait.
3. Bus is in-process only; per-user computers / multi-machine fan-out needs a
   transport module later (`MessageBus` is the seam).
4. No start/stop timeout — a hung module blocks the caller indefinitely.
5. `stopped` is terminal; restart = re-register. `failed → starting` is the only
   retry path.
6. Config proves shape, not liveness — never checks a key is actually set or a
   provider answers.
7. Server shell has no auth; `/health` and `/modules` are open; safety rests
   entirely on the loopback default bind.
8. Tool registry not implemented — only the `ToolDefinition` type exists; nothing
   stops two modules claiming the same tool name.
9. `health()` is best-effort and synchronous; a blocking health check blocks the
   caller.
10. Contract note: `ModuleContext` carries a fourth field, `moduleConfig`,
    alongside bus + config + logger. Still "bus + config + logger" in substance
    (no other module's config visible), but if the parent wants the triple
    literally three fields, drop `moduleConfig` and have modules read their slice
    from `config`.

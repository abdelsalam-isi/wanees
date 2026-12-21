# Wanees backend kernel — skeleton

What this tree is: the Wanees backend kernel skeleton — registry, lifecycle, bus,
contracts, config, server shell. **SKELETON ONLY: interfaces are defined, nothing
is implemented.**

## How to read it

Start at `ARCHITECTURE.md`, then `contracts/CONTRACTS.md`, then `kernel/src/`.

## How a module gets added later

Only after live testing finishes, per the owner's rule: write a manifest,
implement the slot's interface, register it with the kernel — it talks to other
modules only through the bus, never by import.

## Layout

```
~/workspace/wanees-backend-kernel/
  README.md
  ARCHITECTURE.md
  kernel/
    src/types.ts  errors.ts  bus.ts  lifecycle.ts  registry.ts  config.ts  server.ts
    test/smoke.ts
  contracts/
    CONTRACTS.md
    modules/approval-gate.md  planner.md  memory.md  scheduler.md  goals.md
    ideas.md  browser.md  skills.md  mcp-client.md  mcp-server.md  connectors.md
    voice.md  video-gen.md  image-gen.md  pdf-gen.md  office-docs.md  phone.md
    quota.md  i18n-rtl.md  speed.md  chat-ui.md  isolation.md  orchestration.md
    recovery.md  code-loop.md  finance.md
```

## Run the smoke test

```
node kernel/test/smoke.ts
```

Plain Node 24, no build, no dependencies. Proves: registration,
duplicate/unknown errors, start → running, one module reaching the other through
the bus only (including request/response), stop → stopped.

**Smoke-test result (2026-11-28): PASS** — `smoke: ok (2 stub modules, bus
delivery + request/response proven, both stopped)`, exit 0, Node v24.22.1.

## Owner rules restated

- No merging before testing is done.
- Best-of-each per capability.
- Rebuild AGPL/GPL/FSL, never copy.
- Engines on server/cloud.
- One app for everything.

## Provenance

- Kernel code (`kernel/src/*`, `kernel/test/smoke.ts`): Worker B, verbatim from
  its handoff, recovered from the runtime message store 2026-11-28 and verified
  by the passing smoke test.
- Contracts + architecture: kernel coordinator 512befce handoff (2026-11-27
  ~14:21 EET), reconstructed from the verified merge map — Workers A and C's
  original texts were compacted away; the reconstruction is faithful to the map.

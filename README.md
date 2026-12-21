# ونيس — Wanees

**Arabic-first proactive AI assistant — the brain on the server, the phone as hands.**

Wanees is an Arabic-first personal AI assistant designed by **Abdelsalam Mohamed**
(ISI): a cloud-only brain with the phone as a thin client (permissions, alarms,
app launching, local context), B2B first with a free consumer tier. This repo is
the backend kernel: registry, lifecycle, message bus, contracts and server shell.

## Architecture principles

1. **Merge model** — for every capability, take the strongest implementation;
   never pick one winner project.
2. **Clean modular code** — separate files talking through the kernel only,
   never dumped into one file, never by direct import.
3. **Modules talk ONLY through the kernel** — bus + registry + contracts;
   a boundary only where a real one exists.
4. **Take the mechanism, keep it in its own module** — MIT/Apache copy with
   attribution; AGPL/GPL/FSL rebuild the mechanism, never copy the code.
5. **Evidence first** — a capability counts only when live-proven.
6. **Frontend is a shell, the kernel is the foundation** — engines run on
   server/cloud, models come from outside APIs.

## What's here

- `ARCHITECTURE.md` — vision, principles, component map.
- `INTEGRATION-ARCHITECTURE.md` — how the pieces integrate.
- `kernel/src/` — TypeScript kernel: `types`, `errors`, `bus`, `lifecycle`,
  `registry`, `config`, `server`, `tools`, `quota`, `eventlog`, `ipc`,
  `liveness`, `approval-gate`, `office-docs`.
- `kernel/test/smoke.ts` — smoke test proving registration, duplicate/unknown
  errors, start → running, one module reaching another through the bus only
  (including request/response), stop → stopped. **PASS** on plain Node 24,
  no build, no dependencies:

  ```
  node kernel/test/smoke.ts
  ```

- `contracts/` — 26 module contracts (planner, memory, scheduler, goals,
  browser, skills, MCP client/server, connectors, voice, video-gen, image-gen,
  pdf-gen, office-docs, phone, quota, i18n-rtl, speed, chat-ui, isolation,
  orchestration, recovery, code-loop, finance, approval-gate, ideas).

## Repo notes

Curated public snapshot of the kernel and contracts. Runtime configuration,
credentials, channel integrations (WhatsApp/Telegram), user data and deployment
scripts are intentionally excluded — configuration is read from environment
variables only.

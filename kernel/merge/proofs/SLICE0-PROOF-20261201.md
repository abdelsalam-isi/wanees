# Slice-0 proof — plumbing (kernel gaps §3d, IPC transport, two-venv proof)

Date: 2026-12-01 ~00:35–00:45 EET. Runner: `merge/proofs/run-slice0-proof.sh`
(final run: **15 passed, 0 failed**, rc=0). All work in staging only
(`~/workspace/wanees-backend-kernel/merge/` + `kernel/src/`); live v1,
both trial trees and all live services untouched. No provider-key VALUE
appears anywhere in this file (names + set/unset + reachable only); the
kernel token used in the proof was a single-use random value kept in a
shell variable, never printed or stored.

## Result

SLICE 0 DONE — all seven §3d items implemented and proven. Framing
(owner 1 Dec ~00:19 EET) applied: both engines are peer remote module
hosts; the proof round-trips in BOTH directions.

## What changed

Kernel (`~/workspace/wanees-backend-kernel/kernel/`, TypeScript, no deps):
- `src/tools.ts` (new) — ToolRegistry: `<module>.<verb>` names, duplicate
  rejected with `MODULE_ALREADY_REGISTERED` (the contract's duplicate-
  registration code; the 12-code taxonomy is closed). Same verb under a
  different module is a different tool and is allowed.
- `src/eventlog.ts` (new) — PersistentEventLog: append-only JSONL,
  in-memory ring (default 1000), replay of the tail on boot, rotation at
  10 MB, corrupt lines skipped + counted. A failed disk write is counted
  and logged, never fatal (sandbox write gate can EPERM an exec-spawned
  write at any moment); the bus keeps serving from memory.
- `src/liveness.ts` (new) — `probeProviders()`: per provider, key presence
  by env-var NAME only + unauthenticated GET reachability (any HTTP
  response, even 401/404, counts as reachable). No credential is sent.
- `src/ipc.ts` (new) — IpcTransport: Unix-socket (preferred) or loopback-
  TCP carrier of KernelMessage envelopes as NDJSON. Remote hosts register
  with provides/emits/subscribes/tools; the transport routes bus messages
  to subscribed hosts (never echoing back to the sender), tracks
  request/response by correlationId (short calls only, 5 s default), and
  rejects a host that claims another module's tool name. Turns, approvals
  and delegations are events, never requests.
- `src/bus.ts` — `ingest()` (preserve a remote message's own id/at),
  `subscribeAll()` (the IPC routing hook), bounded in-memory ring +
  optional persisted log with replay on construction.
- `src/registry.ts` — tools register at start (a duplicate fails the
  start, module goes to `failed`); start/stop timeouts (defaults 15 s /
  10 s, `REQUEST_TIMEOUT`, per-call override). Timeout is a caller bound,
  not a kill — documented in the file.
- `src/server.ts` — `/health` and `/modules` REQUIRE a bearer token
  (constant-time compare); 401 without/wrong token. The server refuses to
  boot with no/short token. `/health` also serves the cached liveness
  report (names + keySet + reachable only).
- `src/types.ts` — MessageBus gains `ingest()` + `subscribeAll()`.
- `run.ts` (new) — kernel runner: env/file token (0600 file, minted if
  absent), persisted bus, authed server, IPC socket, liveness probe at
  startup + every 60 s, graceful SIGINT/SIGTERM shutdown.
- `test/smoke.ts` — extended: base behaviour + gaps 1–6 (tool duplicates,
  auth, hung-start timeout, bounded/persisted/replayed log, IPC between
  two raw hosts incl. request/response + spoof rejection, liveness shape).

Python sidecar (`merge/wanees/`, stdlib only):
- `ipc_client.py` (new) — IpcClient: register / publish / subscribe /
  request (5 s default) / respond over NDJSON, reader thread, per-
  correlationId futures.
- `probe.py` (new) — provider liveness probe (same shape as the TS one).
- `ipc_host.py` (new) — peer host process: `--role main` (wanees-main)
  / `--role hermes` (wanees-hermes). Symmetric by design: each pings the
  other and answers pings addressed to it; hermes logs a received
  `hermes.delegate-requested` and runs NOTHING in slice 0 (no result
  faked — the delegated turn is slice 1).

Docs:
- `merge/MERGE-STATUS.md` — new "Framing" section (owner correction) +
  slice-0 row → DONE.
- `merge/BORROW-LIST.md` (new) — empty: nothing taken from any non-base
  project in slice 0.

## Proof — exact commands and outputs

### A. Kernel smoke

```
$ cd ~/workspace/wanees-backend-kernel && node kernel/test/smoke.ts
smoke: base ok (2 stub modules, bus delivery + request/response proven, both stopped)
smoke: (1) tool registry ok (duplicate rejected, same verb under another module allowed)
smoke: (3) start timeout ok (hung module failed after 50ms, caller unblocked)
smoke: (4) persisted event log ok (ring bounded to 3, 5/5 JSONL, replay + seq continuity)
smoke: (2) auth ok (/health + /modules 401 without token, 200 with it, no-token boot refused)
smoke: (5) IPC ok (peer-a<->peer-b events both ways, request/response, duplicate tool rejected)
smoke: (6) liveness ok (openrouter key=unset reachable=yes, nvidia key=unset reachable=yes, zhipu key=unset reachable=yes)
smoke: ok (base + slice-0 gaps 1-6 proven)
smoke rc=0
```

### B. Two-venv resolution (separation IS the proof — no single venv)

```
$ cd ~/workspace/hermes-trial && ~/.local/bin/uv lock --check
Resolved 355 packages in 1.75s          # rc=0 — Hermes uv.lock resolves
$ ~/.local/bin/uv pip check --python ~/workspace/hermes-trial/.venv/bin/python
Checked 78 packages in 2ms
Found 1 incompatibility
The package `browser-harness` requires `pillow==12.3.0`, but `13.0.0` is installed
$ cd ~/workspace/nanomuse-trial && ~/.local/bin/uv pip compile pyproject.toml
(writes 231 resolved lines to stdout)    # rc=0 — nanoMuse resolves
$ ~/.local/bin/uv pip check --python ~/workspace/nanomuse-trial/.venv/bin/python
Checked 5 packages in 0.42ms
All installed packages are compatible
$ nanomuse venv python --version  → Python 3.12.3 ; import nanomuse → 1.0.9
$ hermes venv python --version   → Python 3.14.9
```

Notes:
- nanoMuse has NO lockfile upstream (pyproject.toml only, no uv.lock /
  requirements file). Creating one would write into the live trial tree,
  which is forbidden — so resolution is proven with `uv pip compile`
  (stdout only, nothing written) + `uv pip check` on the venv.
- The Hermes `pillow 13.0.0 vs 12.3.0` incompatibility is PRE-EXISTING
  venv drift, not caused by slice 0 (no package was installed or changed
  anywhere). It does not block the IPC proof; the delegate venv still
  runs its host. Flagged for the parent, not fixed here (never raw
  pip/uv into a live env).
- `hermes-trial` git status shows 9 pre-existing deleted files
  (`apps/desktop/...`, `plugins/hermes-achievements/...`, etc.) — also
  pre-existing, untouched by slice 0 (only read-only `uv` commands ran
  there).

### C. Kernel boot + auth (live)

```
$ WANEES_DATA_DIR=merge/data/kernel WANEES_KERNEL_TOKEN=<single-use random, never printed>
$ node kernel/run.ts
[info] Provider liveness: openrouter key=set reachable=yes, nvidia key=set reachable=yes, zhipu key=unset reachable=yes
[info] IPC listening on unix:.../merge/data/kernel/ipc.sock
[info] Kernel listening on 127.0.0.1:3100
$ curl http://127.0.0.1:3100/health            → 401
$ curl -H "Authorization: Bearer <token>" http://127.0.0.1:3100/health
{"ok":true,"status":"ok","modules":0,"tools":0,"busEvents":0,
 "providers":[{"provider":"openrouter","apiKeyEnv":"OPENROUTER_API_KEY","keySet":true,"reachable":true,"httpStatus":404},
              {"provider":"nvidia","apiKeyEnv":"NVIDIA_API_KEY","keySet":true,"reachable":true,"httpStatus":404},
              {"provider":"zhipu","apiKeyEnv":"ZHIPU_API_KEY","keySet":false,"reachable":true,"httpStatus":401}]}
→ 200
```

Staging `.env` was sourced for this run, so openrouter/nvidia report
key=set (zhipu unset — no ZHIPU key in staging `.env`). HTTP 404/401 are
valid answers: the providers respond.

### D. Both peer hosts over IPC (live, symmetric)

```
$ ~/workspace/nanomuse-trial/.venv/bin/python -m wanees.ipc_host --role main   --socket .../ipc.sock --duration 25
[main] python=.../nanomuse-trial/.venv/bin/python version=3.12.3
[main] liveness=[{openrouter key_set=true reachable=true http_status=404}, {nvidia key_set=true reachable=true http_status=404}, {zhipu key_set=false reachable=true http_status=401}]
[main] REGISTERED module=wanees-main
[main] SENT host.hello
[main] SENT peer.ping pingId=main-a4e4b7ef to=wanees-hermes
[main] RECEIVED topic=peer.pong from=wanees-hermes
[main] RECEIVED topic=peer.ping from=wanees-hermes
[main] SENT peer.pong pingId=hermes-f549da5a to=wanees-hermes
[main] SENT hermes.delegate-requested delegationId=slice0-seam-1
[main] SUMMARY received={"peer.pong": 1, "peer.ping": 1}

$ ~/workspace/hermes-trial/.venv/bin/python -m wanees.ipc_host --role hermes --socket .../ipc.sock --duration 25
[hermes] python=.../hermes-trial/.venv/bin/python version=3.14.9
[hermes] liveness=[same as main]
[hermes] REGISTERED module=wanees-hermes
[hermes] SENT host.hello
[hermes] RECEIVED topic=peer.ping from=wanees-main
[hermes] SENT peer.pong pingId=main-a4e4b7ef to=wanees-main
[hermes] SENT peer.ping pingId=hermes-f549da5a to=wanees-main
[hermes] RECEIVED topic=peer.pong from=wanees-main
[hermes] RECEIVED topic=hermes.delegate-requested from=wanees-main
[hermes] DELEGATE-REQUESTED delegationId=slice0-seam-1 (seam check only, no execution in slice 0)
[hermes] SUMMARY received={"peer.ping": 1, "peer.pong": 1, "hermes.delegate-requested": 1}

Kernel events.jsonl (merge/data/kernel/events.jsonl), topics only:
0 ipc.host-joined from=kernel
1 host.hello from=wanees-main
2 ipc.host-joined from=kernel
3 host.hello from=wanees-hermes
4 peer.ping from=wanees-main
5 peer.pong from=wanees-hermes
6 peer.ping from=wanees-hermes
7 peer.pong from=wanees-main
8 hermes.delegate-requested from=wanees-main
9 ipc.host-left from=kernel
10 ipc.host-left from=kernel
```

Both pings AND both pongs arrived at the addressed host — the round-trip
is symmetric, not one-way. The delegation topic reaches the delegate as
an event; no turn ran and no result was faked.

### E. Restart replay (live)

```
$ node kernel/run.ts   (second boot, same data dir)
[info] Event log replayed: 11 events restored {"skippedCorrupt":0}
```

All 11 events from the first run survived the restart; sequence continues
(no reuse — proven at unit level in smoke (4)).

### Final tally

```
=== RESULT: 15 passed, 0 failed ===
PROOF-SCRIPT rc=0
```

## Partial / deferred (honest)

- Pending approval cards marked `expired` on restart: the MECHANISM is
  in place (persisted JSONL + replay on boot, same append-only model as
  nanoMuse's audit.jsonl and the v1 `wanees/audit.py` per-user log), but
  the card store itself is the approval-gate module — slice 1. Slice 1
  owns: card store on this pattern + expire-pending-on-restart.
- The pairing flow that mints the bearer token does not exist yet (plan
  §3c, later slice). Until then the runner loads/mints the token from
  `WANEES_KERNEL_TOKEN` or a 0600 `kernel-token` file under the data dir;
  the server refuses to boot without one.
- Two-venv proof covers the IPC seam + venv resolution. A real delegation
  (a Hermes turn running under the delegate venv) is slice 1, not slice 0.

## Bugs found and fixed during the proof (in slice-0 code only)

1. `withTimeout` used an unref'd timer: a script whose only pending work
   was a hung module start exited silently (code 0) instead of failing
   with REQUEST_TIMEOUT. Fix: the timer is ref'd (registry.ts comment).
2. Smoke asserted `MODULE_ALREADY_REGISTERED` for a remote host claiming
   another module's tool name — the prefix rule rejects that earlier as
   VALIDATION_ERROR (spoof rejection), which is the correct behaviour.
   Test corrected to assert the prefix rejection.
3. First live proof run showed pongs on the bus but NOT received: neither
   host subscribed to `peer.pong`. Fix: both roles now subscribe to
   `peer.pong` with a receipt handler; re-run went 15/15. (The check was
   right to fail — send is not delivery.)

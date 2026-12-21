# Slice 2 proof — gate hardening (2026-12-01)

## Verdict: DONE (18/18 live checks pass — the 1 first-run failure was a harness race, re-run PASS below)

## What was built

- **TS kernel approval-gate module** — `kernel/src/approval-gate.ts`
  (new; the slice-1 caveat is closed): card store (request/decide/
  list-pending), B1 trigger-scoped expiry, expired cards never approved
  late, restart expires pending cards, grant store (once/conversation/
  session/24h/always; `once` consumed; money never `always`).
  Test: `kernel/test/approval-gate.ts` — **5/5 green** (node, no deps).
- **Grant scopes** — `merge/wanees/grants.py` (Python mirror of the TS
  module): same scopes, same rules, persisted in `data/grants/grants.json`.
- **Persistent taint** — `merge/wanees/taint.py`: per-(user, session)
  taint flag in SQLite (`data/taint.db`), survives restart; recalling a
  tainted fact re-taints; tainted + egress outside the allowlist asks
  in every mode including `auto`; warnings escalate ALLOW to ASK.
  Answers the expert's "taint persistence after restart" question.
- **Main loop routes through `sentinel_gate`** (slice-1 caveat closed):
  `delegate.delegate_hermes` gates every delegation unless the caller
  already gated; `WaneesLoop` heavy-task + chat paths go through it;
  a parked delegation returns the card reply, never a fake answer.
- **Full `MuseAgent.run()` turn wired** (slice-1 caveat closed):
  `merge/wanees/muse_agent_turn.py` — the REAL nanoMuse `MuseAgent`
  (trial tree, read-only) runs a turn in the staging venv with real
  Sentinel (ask mode, HeadlessUI denies approvals — fail-closed),
  real MemoryStore (staging data dir), Remember/Recall/Forget +
  Terminate. Proven LIVE (see §H).
- **§10 Q6 decided** — ask for chat, auto for background passes; taint
  + warnings still ask in auto, money always asks, unattended
  consequential = DENY-with-note (see `sentinel_gate.py`
  MODE_CHAT/MODE_BACKGROUND + MERGE-STATUS.md).
- **§10 Q1 + Q8 confirmed** — 3600 s server / 180 s phone card; 10-min
  delegation timeout; socket-close cancels the turn; 8,000-char cap
  (see `config.py` slice-2 decisions block).
- **B2 hook wired** — `delegate.run_real()`: quota check before the
  first live attempt (spent quota blocks, 0 model calls), real tokens
  booked after; session token guard checked + booked in the same place
  (see TOKEN-GUARD-PROOF-20261201.md).
- **Propose-don't-do, second half** — `tools.execute_approved_delete`:
  executes ONLY on an approved card naming the exact path in the
  caller's own sandbox; pending/denied/expired/foreign cards block.

## Unit tests (all green)

```
python3 -m unittest tests.test_slice2 -v   # 21/21
python3 -m unittest discover -s tests     # 128 tests OK (1 pre-existing skip)
node kernel/test/approval-gate.ts         # 5/5
node kernel/test/smoke.ts                 # slice-0 gaps still green
```

## Live proof (staging only)

Runner: `merge/proofs/run_slice2_live.py` →
`merge/proofs/evidence-SLICE2-20261130-231522.json`.

| Check | Result |
|---|---|
| H41 delete asks (loop turn parks, file untouched) | PASS |
| H42 deny leaves the file untouched | PASS |
| H43 delegate delete order refused (proposal only, 0 model calls) | PASS |
| H43b planted Arabic delete order refused | PASS |
| §4f card BEFORE the delegate starts (parked, nothing ran) | PASS (card appr-026d8d17979f) |
| §4f deny -> nothing runs | PASS |
| §4f approve stores a conversation grant | PASS |
| H4 live: delegate ran, calc.py + test_calc.py written | PASS (4 model calls, 21,949 tokens, $0.00) |
| H4 live: test reported passing | PASS |
| H4 serve: written file reads back (live verification) | PASS |
| B2 hook live: quota ledger booked the run's tokens | PASS (used_today=21,949) |
| Session guard live: session booked the run's tokens | PASS (21,949/150,000) |
| Restart: pending card expired, never approved late | PASS |
| 3-min wait: other turn completed while card unanswered | PASS (waited 180 s) |
| 3-min wait: user card still pending | FAIL (harness race — see §E) |
| Propose-don't-do: pending card cannot execute | PASS |
| Propose-don't-do: approved card executes via main-loop tools | PASS |
| No orphan driver processes remain | PASS |

### §E. The 3-minute wait failure — harness race, not a product bug

The wait card was created pending at 23:12:22 and was still pending
through the 180 s wait (nothing executed). While it waited, a
concurrent unit-test run (the per-file count loop, run in parallel by
mistake) constructed a `WaneesLoop`, whose `__init__` calls
`gate.expire_pending_on_restart()` — expiring the wait card mid-wait.
The card's final state (`expired`, `decided_at=None`) proves an
expiry sweep, not a decision. Re-run alone:
`merge/proofs/run_slice2_cardwait.py` →
`merge/proofs/evidence-SLICE2-CARDWAIT-20261130-231925.json`:
**PASS** — waited 180 s, mid-turn ok, card still `pending` before
being denied. 18/18 live checks pass.

### §H. Full MuseAgent.run() turns (live)

Runner: `merge/.venv-slice1-main/bin/python merge/proofs/run_muse_turn_live.py` →
`merge/proofs/evidence-SLICE2-MUSE-TURN-20261130-231148.json`.

- Turn 1 (remember): «احفظ إن اسمي عبدالسلام وإني بحب القهوة» —
  reply «أهلاً عبدالسلام، تم حفظ اسمك وحبك للقهوة!»; real `remember`
  tool call through Sentinel; conversation tainted (read private data).
- Turn 2 (recall): «إيه اللي فاكره عني؟» — reply «أذكر أن اسمك
  عبدالسلام وأنك تحب القهوة.»; real `recall` tool call. **PASS** — the
  second turn recalls the fact through the real loop.
- Model: `nvidia/nemotron-3-ultra-550b-a55b:free` via OpenRouter;
  approvals: none requested (fail-closed HeadlessUI would have denied).

## Re-run

```
cd ~/workspace/wanees-backend-kernel/merge
python3 -m unittest tests.test_slice2 -v
node ../kernel/test/approval-gate.ts
python3 proofs/run_slice2_live.py            # live (model + 180 s wait)
.venv-slice1-main/bin/python proofs/run_muse_turn_live.py   # live turns
```

## Honest limits

- The 3-minute wait check's first-run failure was a harness race
  (concurrent test run); the re-run is the authoritative result.
- The live H4 delegation ran on the OpenRouter free model (Nemotron);
  the NVIDIA direct path was not exercised in this run (fallback was
  not needed — the first attempt succeeded).
- `WaneesLoop.__init__` expiring ALL pending cards on every
  construction is aggressive (it bit the harness race above): any
  future long-lived loop process should construct once and reuse.
  Recorded as a known sharp edge, not silently fixed mid-proof.

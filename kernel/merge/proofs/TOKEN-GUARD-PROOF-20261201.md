# Total session token guard — proof (2026-12-01)

## The open work (from slice 1)

The 30k web-read cap bounds ONE quantity (web-read output per delegated
task). It does NOT bound total session tokens: the cap proof totalled
**109,197 tokens for one task** (Nemotron reasoning + history re-sent
per call). A session could burn the whole daily quota on a few tasks
with no single guard noticing.

## The guard (designed + implemented, slice 2)

`merge/wanees/session_tokens.py` — `SessionTokenGuard`:

- **Budget:** 150,000 tokens per session by default (env
  `WANEES_SESSION_TOKEN_BUDGET`). Rationale: one heavy delegated task
  measured 109,197 tokens, so a session must hold at least one such
  task plus a normal chat turn (~15k); 150k is ~1.4x that worst measured
  task. The DAILY plan quota (FREE 300k, B2) still caps the day on top.
- **Estimate:** ~4 UTF-8 bytes per token, CJK x1.5 (same estimator
  family as nanoMuse `llm/budget.py`). Estimates are advisory.
- **Booking:** the delegate/driver's reported totals
  (`session_total_tokens`) wherever available — exact on the delegate
  path, estimated only where no usage is reported.
- **State:** SQLite `data/session_tokens.db`, per (user, session) —
  persistent across restart.
- **Enforcement:** pre-check before every delegated turn
  (`delegate.run_real` — a spent session returns `blocked` /
  `session_token_budget` before any model call); book after the run.
  A blocked session must be compacted/reset explicitly — reset is a
  deliberate act and does NOT touch the daily plan quota.

## Proof

Unit (tests/test_phase2.py `TestTotalTokenGuard`, green):

- A session that books 109,197 tokens (the measured cap-proof total)
  still has room for one 15k call but NOT another 109k task — the guard
  bounds the session where the 30k web-read cap could not.
- After reset, the session is at 0 and can spend again.

Live (`merge/proofs/evidence-SLICE2-*.json`):

- The live H4 delegation booked **21,949 tokens** into the session
  guard (`session used=21949/150000`) AND into the daily quota ledger
  (`used_today=21949`) — one run, both books agree.
- The live run's usage came from the driver's reported
  `session_total_tokens` (4 model calls), not an estimate.

## Re-run

```
cd ~/workspace/wanees-backend-kernel/merge
python3 -m unittest tests.test_phase2.TestTotalTokenGuard -v
python3 -m unittest tests.test_slice2 -v   # B2 hook + guard wiring
```

## Honest limits

- The guard bounds TOKENS, not cost or wall time (a 150k-token session
  of cheap-model calls costs ~$0.00 on the free tier; cost accounting
  is the expert's "single key store / policy table / cost accounting"
  item — the ledger records tokens + model, and cost is derived from
  the model's rate, not yet enforced as a budget).
- The main-loop chat path (`WaneesLoop._chat`) books through the same
  delegate call, so it is covered; a future non-delegate model path
  must call `SessionTokenGuard.check/record` itself — the guard is a
  library, not a global interceptor.
- Estimate error: a path with no usage report is estimated (chars/4),
  which can over- or under-count by the estimate's error; the delegate
  path (the heavy spender) is exact.

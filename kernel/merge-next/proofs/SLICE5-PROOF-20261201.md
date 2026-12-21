# Slice 5 proof — hub + hands (2026-12-01)

## Verdict: DONE (staging proof; live phone round-trip owed)

## What was built

- **Hub** — `merge/wanees/hub.py`: device task submit -> main-loop
  turn (`run="hub"`) -> hub event frames (`text`/`result`/`error`) ->
  reply. Frame protocol per nanoMuse `docs/hub.md`: frame > 1 MB ->
  `too_large`; >60 frames or 8 MB/s -> `rate_limited`; unanswered call
  -> `timeout` after 15 min.
- **Phone operator** — `merge/wanees/phone_operator.py`: screenshot ->
  ground -> ONE GUI action -> JSONL trace; Manager -> Operator ->
  Reflector loop, bounded (slice-5 design note, not a take — the slot
  is nanoMuse `phone/operator.py`, §B N8).
- **Grounding takes (2)** — `merge/wanees/grounding.py`:
  - OmniParser (CC BY 4.0) — adapter shape (screenshot -> elements).
  - SeeClick (Apache-2.0) — click-point adapter shape.
  Both verified on disk (`OmniParser-master/omnitool`, `SeeClick-main/
  agent_tasks`). NO grounding model weights exist in staging, so both
  fail closed live; a labelled test detector (`test-grid (NOT a model)`)
  proves the operator loop end to end.

## Tests (all green, stdlib unittest, no live model, no network, no device)

```
python3 -m unittest tests.test_slice5 -v   # 7/7
```

- Hub round-trip (fake device): submit -> run -> `result` event -> reply.
- Oversize task rejected (`too_large`); rate check trips at 100 fps and
  at 9 MB/s.
- Grounding fail-closed without weights; test detector returns elements
  + click point, labelled as not-a-model.
- Phone operator: one action recorded to the trace; the loop is bounded.

## Live part — H4 write→serve→test

Proven LIVE by the slice-2 live run (same delegation path):
the delegate wrote `calc.py` + `test_calc.py` in the user sandbox, ran
the test, and reported it passing; the main loop read `calc.py` back
through its own tools (serve step). Evidence:
`merge/proofs/evidence-SLICE2-*.json` (live delegation block).

## Re-run

```
cd ~/workspace/wanees-backend-kernel/merge
python3 -m unittest tests.test_slice5 -v
python3 -m unittest discover -s tests   # full suite: 128 tests OK (1 pre-existing skip)
```

## Honest limits / still owed

- **Live device round-trip (phone -> server -> phone on the S26 Ultra)
  is NOT proven** — the hub proof uses a fake device. It needs the app
  repointed at our kernel hub + a real phone turn. Recorded as owed in
  MERGE-STATUS.md.
- Live grounding needs OmniParser/SeeClick model weights + an inference
  step (nothing downloaded); the adapters fail closed until then.
- The delegate allowlist extension to sandboxed write/shell (plan §8
  slice 5) is the slice-1 allowlist (`file_write` + `shell_readonly`
  inside the sandbox) — already the live H4 path; no new dangerous
  tool was enabled.

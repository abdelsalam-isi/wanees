# Phase-2 proof — takes + OpenHands test (2026-12-01)

## Verdict: DONE (interface takes proven; live voice + live OpenHands verdict recorded below)

## Takes (5)

| # | Take | Destination | Proof |
|---|---|---|---|
| 1 | emplio self-skills (AGPL-3.0, REBUILD) | `wanees/self_skills.py` | draft skill authored, forbidden tools refused, approve, lessons capped at 40 |
| 2 | OpenBot voice realtime (MIT template) | `wanees/voice.py` | interface shape; fail-closed until the voice decision |
| 3 | LiveKit Agents voice loop (Apache-2.0) | `wanees/voice.py` | STT -> LLM -> TTS shape, VAD/turn/interrupt; fail-closed |
| 4 | pipecat pipeline (BSD 2-Clause) | `wanees/voice.py` | pipeline shape; fail-closed |
| 5 | ToolHive MCP runner (Apache-2.0) | `wanees/mcp_host.py` | register/call/duplicate-rejected/shutdown kills orphans |

Voice decision (§D) is STILL OWED: no voice provider is enabled
(`WANEES_VOICE_ENABLED` off by default), no audio is recorded or sent,
no voice key is read. The three voice rows are interface takes, not
live sessions.

## OpenHands test — plan §10 Q9 (live)

Question: is the OpenHands take still needed now that the Hermes
delegate does bounded code work?

Method: `wanees/code_loop.py::openhands_test` — a real bounded code
task (write `calc.py` + `test_calc.py`, run the test, report) through
the delegate's own build -> test -> fix -> re-test loop, after the
conversation grant was stored (gate satisfied first).

Evidence: the live H4 run in `merge/proofs/evidence-SLICE2-*.json`
(delegate wrote `calc.py` + `test_calc.py`, ran the test, reported
passing, 4 model calls, 21,949 tokens, $0.00) + the dedicated
`openhands_test` live run:
`merge/proofs/evidence-OPENHANDS-20261130-232025.json` — grant covered
`delegate_hermes:code`, **2 turns, status done, test reported passing**
(«اختبار `test_calc.py` نجح (`All tests passed`)»). Note: the second
turn re-used the H4 files in the same sandbox (they already existed
and were correct) — the fix loop ran, the H4 run is the primary
build evidence.

Verdict: **NOT NEEDED** — the Hermes delegate already does bounded
build -> test -> fix -> re-test inside its allowlist (write -> serve ->
test proven live). The OpenHands loop adds nothing the delegate does
not already do. The take is NOT taken; if a gap shows later it is a
phase-2 revisit, not a slice-6 item.

## Tests (all green, stdlib unittest, no live model, no network)

```
python3 -m unittest tests.test_phase2 -v   # 7/7
```

- Self-skills: author/approve/list, forbidden tools refused, lessons
  capped at 40.
- Voice: all three provider shapes unavailable until the decision;
  transcript-card shape present.
- MCP host: register/call/duplicate-rejected/shutdown; ToolHive pointer
  verified on disk (LICENSE + README exist).
- Total session token guard: see TOKEN-GUARD-PROOF-20261201.md.

## Re-run

```
cd ~/workspace/wanees-backend-kernel/merge
python3 -m unittest tests.test_phase2 -v
python3 -m unittest discover -s tests   # full suite: 128 tests OK (1 pre-existing skip)
```

## Honest limits

- Voice: interface only; a live voice session needs the owner's voice
  decision + a provider key + audio path — none of which exist here.
- The 25 needs-verification projects: nothing taken, no guessing.

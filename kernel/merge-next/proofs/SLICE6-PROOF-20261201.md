# Slice 6 proof — the rest (2026-12-01)

## Verdict: DONE (staging proof; iOS + live phone items owed — see limits)

## Takes (11) — all verified on disk first, licences in THIRD_PARTY_NOTICES.md

| # | Take | Destination | Proof |
|---|---|---|---|
| 1 | KiloCode plans (MIT) | `wanees/plans.py` | write -> follow -> revise; cross-user plan unreadable |
| 2 | gemini-cli typed errors + loop detection (Apache-2.0) | `wanees/error_recovery.py` | typed kinds, 3x-same-call loop, saved-plan revision |
| 3 | ADK PlanReActPlanner (Apache-2.0) | `wanees/error_recovery.py` (`ReplanPlanner`) | failed step replans remainder, max 3 replans |
| 4 | opencode-dev video plugin (MIT) | `wanees/video_plugin.py` | dispatch shell only; 4 B3 providers register; unknown provider errors; no-key provider fail-closes |
| 5 | Agent Zero PDF (MIT) | `wanees/office_docs/pdf.py` | REAL PDF via local LibreOffice, verified by `pdftotext` (live, local) |
| 6 | MetaGPT local SD (MIT) | `wanees/image_local.py` | fail-closed without weights (no fake image) |
| 7 | OpenFuse goals API (MIT) | `wanees/goals.py` | create / milestones / progress / status |
| 8 | stagehand MCP server (MIT) | `wanees/mcp_server.py` | stdio JSON-RPC; `run`/`snapshot`/`screenshot` |
| 9 | browser-use MCP server (MIT) | `wanees/mcp_server.py` | `browser_exec`/`browser_screenshot`/`browser_login`/`browser_feedback` — one server, two complementary tool groups (recorded decision) |
| 10 | AgentKai recovery loop (Apache-2.0) | `wanees/error_recovery.py` | error-as-observation, 25-iteration budget |
| 11 | SillyTavern Arabic locale (AGPL-3.0, REBUILD) | `wanees/locales/ar.py` | fresh strings, RTL noted; `ar-sa.json` never copied |

## Slice-6 items (plan §8)

- **Relay retired** — `wanees/relay.py`: frame-protocol conformance
  checklist + `validate_frame` (unknown frames/codes rejected). The
  kernel IS the hub; the nanoMuse relay is not merged.
- **Sync** — `wanees/sync.py`: append/fetch_since resume, per-user
  scoped, last-writer-wins per message id.
- **Console** — `wanees/console.py`: static read-only status page
  (served by the kernel shell in production; phone app is the client
  in v1).
- **Channels** — `wanees/channels.py`: Telegram as a connector (existing
  `merge/telegram/adapter.py`); without a token, delivery queues in the
  outbox (fail-closed, not lost). WhatsApp stays the live v1 channel.
- **iOS** — `wanees/ios.py`: BLOCKED (macOS host + Apple Developer +
  TestFlight); checklist + rebrand surface recorded, nothing faked.
- **Code loop** — `wanees/code_loop.py`: build -> test -> fix -> re-test
  via the delegate, bounded (max 2 turns + 25-iteration budget). The
  OpenHands §10 Q9 verdict is in PHASE2-PROOF.
- **Phone operators** — `wanees/phone_operator.py` (slice-5 proof):
  operator loop proven with the test detector; live device owed.

## Tests (all green, stdlib unittest, no live model, no network)

```
python3 -m unittest tests.test_slice6 -v   # 16/16 (incl. a real local PDF)
```

Notable: `test_real_pdf_via_libreoffice` builds a real PDF with local
LibreOffice and reads «اختبار» back with `pdftotext` — the Agent Zero
take proven live (locally).

## Re-run

```
cd ~/workspace/wanees-backend-kernel/merge
python3 -m unittest tests.test_slice6 -v
node ../kernel/test/smoke.ts   # kernel smoke still green
python3 -m unittest discover -s tests   # full suite: 128 tests OK (1 pre-existing skip)
```

## Honest limits / still owed

- iOS: blocked on macOS + Apple Developer ($99/yr) + TestFlight.
- Local SD: no weights in staging — generation not proven live.
- Grounding models (OmniParser/SeeClick): no weights — live grounding owed.
- Voice (phase-2 interface only): decision owed.
- Live phone round-trip (S26 Ultra) + live browser drive through the
  MCP server: owed (route-through proofs exist; this server proves the
  shape).
- stagehand: the exact `stagehand-facade` path was not found in this
  checkout — the take is the MCP-server shape from the merge-map spec.

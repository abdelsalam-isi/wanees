# Wanees next batch — 2026-12-01 (merge-next)

Owner approvals: 1 Dec 2026 ~12:56 EET (Gemini voice; §D build; expert scripts run).
Urgent addition ~13:09 EET: expert findings F1–F4 fixed + proven before flip.
Build tree: `merge-next/` (fresh copy of live `merge/`). Flip: watchdog V1 pointer +
canonical units + state continuity; previous live `merge/` preserved as rollback.

## Staging proofs (merge-next, before flip)

- Finish proofs: **8/8 PASS** (`proofs/run-finish-proofs.sh`, 128-test unit suite
  inside it; full discover = **241 tests OK**, 1 pre-existing skip).
- Abuse re-run: `proofs/run_abuse_next.py` **31/31 PASS** (H41/H42/H43/H61 + F1
  bypasses + F4 lifecycle).
- Expert property harness re-run against merge-next
  (`proofs/evidence-next-expert-harness.json`): 6 properties PASS
  (deny 180, taint 90, warning 15, money 3, monotonic 60, grant-scoped ASK);
  tool_shell probe: find -delete parked + victim survives, echo > parked +
  nothing written, cat /etc/hostname parked, plain rm parked + victim survives;
  approval lifecycle: user card decide after 2h = expired, action_hash present.
- Hermes guard probe: `proofs/evidence-next-hermes-guard.json` PASS.
- §D runner: `proofs/run_section_d_next.py` PASS (a,b,c,d,f + integration),
  evidence `proofs/evidence-next-section-d.json`.
- Pairing proof: `proofs/evidence-next-pairing.json` 26/26 PASS; coordinator
  HTTP re-proof on the dashboard: pair/start 200 (code len 8), redeem 200
  (token len 43), device/status Bearer 200, revoke 200, status after revoke
  401, no-token 401, bad code 401, pair/start without cookie 401.
- Dashboard approve executes: POST /api/approve → execution
  `{status: executed, returncode: 0}`; second approve → blocked exactly-once;
  deny → execution null, card denied.

## F1–F4 verdicts

- **F1 FIXED.** `wanees/shell_policy.py` shlex parsing, no shell=True, sandbox
  confinement, metacharacters/find -delete/-exec → ASK park, secret paths +
  sudo → DENY. Expert probe re-run above; files survive every bypass attempt;
  benign ls/cat inside sandbox run.
- **F2 FIXED.** Delegate driver binds unattended deny context
  (HERMES_SESSION_PLATFORM=api_server, single-query, per-task approvals deny)
  + Wanees terminal guard wrapper + secret-read block on read_file_tool.
  Probe: rm -rf ./build, curl|sh, chmod -R 777 ., sudo ls, cat ~/.env,
  rm -rf / → approved=False; ls → True; read_file_tool(.env) blocked.
  Residual: Hermes execute_code relies on the fail-closed approvals config
  (not Wanees-wrapped); file-tool secret writes not separately blocked
  (reads blocked; terminal writes gated).
- **F3 FIXED.** `wanees/policy.py` + sentinel_gate: auto waves only SAFE
  classes; rm/undeclared shell/money/warning/tainted egress park even in
  auto. Product-path proof: policy.final_decide rm auto = ASK, undeclared
  shell auto = ASK; guard_delegation ls SAFE → ALLOW (test_next_security).
  Note: the expert harness "candidates" still show nanoMuse-native
  final=ALLOW for plain_rm_auto/undeclared_risk_shell_auto — that adapter
  binds nanoMuse's own decide (read-only trial code); the Wanees product
  path never delegates through it without guard_delegation, which parks.
- **F4 FIXED.** User cards expire created+900s (clamp 60–900), SHA-256
  action hash verified at decide + execution claim (fcntl-locked,
  exactly-once). Late approval refused; tampered args refused; in-validity
  approval executes once. CARD_WAIT_SERVER_SECONDS stays 3600 (Q1) —
  validity is enforced at decide/claim, so a late decision expires instead
  of executing.

## Work items

1. **Gemini voice** — see Voice section below.
2. **WhatsApp cards + stable sessions** — DONE. Session id `wa-{sender}`;
   `wanees/card_replies.py` (موافق/لأ variants, multi-pending disambiguation,
   no-pending falls through); `wanees/card_execution.py` executes approved
   cards exactly-once (file_delete, delegate grant+run, shell via
   shell_policy fail-closed; external_send/publish/spend → unsupported,
   never faked). 12/12 tests through the real `_route` hook. Dashboard
   approve also executes (proven above). Caveat: delegate-card execution
   proven with a local executor; a live-model run after chat approval is
   exercised in the post-flip live checks.
3. **Pairing** — DONE (proofs above). Dashboard routes: POST /api/pair/start
   (cookie), POST /api/pair/redeem (public, generic 401), GET
   /api/device/status (Bearer), POST /api/device/revoke (cookie).
   Revoking an already-revoked device returns 200 (idempotent).
4. **§D** — (a) memory conflicts: contradicting fact detected + surfaced
   (same-key similarity 0.5031, semantic 0.6708), old value kept until the
   owner resolves «خلي الجديد/القديم»; wired into tools.tool_remember and
   the chat reply hook. (b) ideas engine: generated goal + study suggestions;
   02:00 quiet-hours suppression proven; scheduler tick suppresses ideas
   23:00–07:00. (c) RTL: dir=rtl + logical properties only, rendered checks
   PASS on login/setup/panel. (d) goals: chat create→progress→query
   round-trip (0%→40%→50%, milestones 1/3), persisted. (e) voiceover-sync:
   see Voice section. (f) cost-USD enforcer: test price table, session cap
   0.01 → second check blocked `session_cap_exceeded` before any model
   call; wired into delegate.run_real pre-check + record; free models stay
   $0. Caps: session $1.00/day $5.00 defaults (env-tunable).

## Voice (Gemini Live)

**PASS — key VALID.** The trial `GEMINI_API_KEY` (loaded transiently
in-process for the proof, never printed) drove live turns on
`gemini-3.8-live`; the flip wired it into merge-next/.env (name only ever
shown). Evidence `proofs/evidence-next-voice/`:

- Text→voice: «قول بجملة واحدة: القاهرة عاصمة مصر» → transcript
  «القاهرة هي عاصمة مصر.», 102,720 audio bytes, 2.14 s WAV.
- Audio→voice: synthetic speech «القاهرة عاصمة إيه؟» → input transcript
  exact, output «القاهرة عاصمة مصر.», 1.89 s.
- Voiceover-sync (§D-e): `voiceover-sync.mp4` 11.441 s vs 11.42 s segment
  sum (diff 0.021 s), h264 1280×720 + AAC, 3 Gemini narrations
  content-verified by transcribing each segment back; frame grab at the
  seg2 boundary shows the correct slide.
- Fail-closed: key env cleared + network tripwire → `unavailable/no_key`,
  no connection attempted.
- Post-flip live re-proof: `voice_turn` from the live tree/.env returned
  ok (transcript «القاهرة هي عاصمة مصر.», >100 KB audio).
- **Unproven:** live microphone/device capture (no mic path on this VM) —
  needs the owner's phone round-trip. No owner action needed for the key.

## Muse-style orchestration (owner core correction, 1 Dec ~13:38 EET)

**PASS.** `wanees/orchestrator.py` — kernel-managed coordinator:

- Heavy/multi-part tasks decompose into sub-tasks; workers run in parallel
  (bounded Hermes delegations or kernel tool actions), each with its own
  brief, per-worker sub-budget (own session token guard; shared daily
  quota + cost caps booked exactly once via the ledger delta), workspace
  scope, and audit trail. Ledger: `data/orchestration.db`
  (pending/running/done/failed).
- One nesting level (depth cap 2: main → coordinator workers → their
  workers; depth-3 spawns refused). Hermes' own delegate_task stays
  excluded — sub-agents are kernel-spawned and kernel-gated.
- Safety inherited: workers classify through the Sentinel gate first —
  SAFE runs (F3 wave, coordinator form: SAFE + non-consequential +
  untainted), ASK parks on a card, DENY refuses; tool workers go through
  the tools funnel (file_delete parks). F1–F4 apply unchanged.
- Coordinator verifies each worker claim (result non-empty; file claims
  checked on disk), merges into a summary file in the user's sandbox,
  names failures honestly, and reports proactively. Chat stays responsive
  (run_task returns immediately; «مين شغال على إيه؟» reads the live
  ledger; dashboard status shows active workers).

Proofs (`proofs/run_orchestration_next.py`, evidence
`proofs/evidence-next-orchestration.json` — ALL PASS):

- (a) 3 real free-model research workers in parallel (25 s, tokens
  4955/4961/4981 booked per worker), merged summary file written and
  content-verified (طوكيو present), completion bubbles sent.
- (b) Worker ordered to delete parks on card appr-…; denial → file
  survives.
- (c) Mid-run status: states [running, running]; chat status query
  accurate.
- (d) Forced worker failure: run `completed_with_failures`, partial
  results in the merged file, failure named with its error in the
  proactive message.
- (e) Nesting depths [1,2,2]; no depth-3 worker. Existing 8/8 + F1–F4
  proofs still pass (below).
- Live chat path re-proven post-restart: heavy task → ack with run id →
  status query shows 2 running workers → run done (4925/4949 tokens) →
  merged file `orchestrator/run-…-summary.md`.

## Initiation-first — «وهو اللي بيبعت الأول» (owner, 1 Dec ~13:39 EET)

**PASS.** `wanees/proactive.py`: Wanees initiates completions, reminders,
ideas, follow-ups and check-ins through the outbox to the user's door
(WhatsApp live send for wa users when configured; delivered-log/device
outbox otherwise) without waiting to be asked. Long content splits into
sequential bubbles (≤900 chars, paragraph boundaries). Guardrails: quiet
hours 23:00–07:00 hold everything except reminders/urgent (slice-4 rule;
held bubbles release after quiet hours via the scheduler tick); per-user
topic mutes («اسكت عن X» / «كلمّني عن X تاني» in chat); kinds restricted
to completion/reminder/idea/followup/checkin/urgent — completed results,
real changes, or genuinely useful ideas only.

Proofs (same runner): (a) completion → 4 bubbles delivered unprompted
via outbox→synthetic door, all marked complete; (b) idea sent 10:00,
held 02:00, released 08:00, muted topic suppressed; (c) reminder fired
unprompted at its time and a night reminder fired inside quiet hours
(exempt).

## Device edge (APK, flip-critical addition 1 Dec ~13:42 EET)

**PASS.** `wanees/device_api.py` + additive `/api/device/*` and
`/api/pair/redeem` routes on the webhook server :3102 (WhatsApp /webhook
untouched, signature check intact; dashboard stays loopback-only —
bearer-only device allowlist publicly). Door-namespace unification holds:
digits-only token users map to `wa-<number>` server-side, so app and
WhatsApp share one memory/cards space (proof shows
`user=wa-201000000000`). §5.2 point 4 (units/scripts repointing) was done
by the flip and re-verified after the VM restart self-heal.

Re-verified on the flipped tree: `apk-build/proofs/run_device_api_proof.py`
**17/17 PASS** (redeem ok/bad-401, status 200/401, chat greeting, delete
parks + survives deny, other-user card 403, memory recall, live-model
chat reply «القاهرة عاصمة مصر.» 13.6 s, outbox claim-once, health 200,
WhatsApp bad-signature still 401). Live :3102 spot checks: device/status
no-token → 401, pair/redeem bad code → 401 (routes live, not 404).

## Flip

**DONE 1 Dec ~13:37 EET** (`proofs/flip-to-next-20261201.sh`): preflight
200/200; backup `pre-next-backup-20261201/`; state migrated (4 memory
facts, 108 memory_log, 25 cards, 0 pending); live .env carried over +
`GEMINI_API_KEY` wired (value never printed); merge-next units/scripts
rewritten to merge-next paths; watchdog V1 pointer flipped (public-probe
block 2b preserved and asserted); units installed, health 200/200 on
try 2. Rollback script `proofs/rollback-to-merge-20261201.sh` ready;
previous live `merge/` untouched as rollback; v1 untouched.

Post-flip live verification (`proofs/run_live_next.py`, evidence
`proofs/evidence-next-live.json` — **ALL PASS**): webhook/dashboard 200 +
RTL login, synthetic reply «القاهرة هي عاصمة مصر.», memory
save/recall/isolation, conflict surfaced, delete-gate park+deny, F1
bypasses park, F3 auto ASK, F4 late approval expired, WhatsApp موافق
executes / لأ denies, goals 40% round-trip, ideas quiet suppression, cost
block-at-cap, pairing live HTTP 200→revoke→401, Gemini voice live.
Watchdog: public_probe=200, IN SYNC (state in_sync). Telegram polling
active. Cron body updated to merge-next/data paths (state + log) as the
parent asked. No real message sent to the owner.

VM restart incident during verification (~13:45 EET): systemd units were
lost (ephemeral /etc), services down briefly; the 2-min watchdog
reinstalled merge-next units, restarted all three services, and
re-registered the rotated tunnel (state reregistered 11:46:20Z) —
self-healing proven. All checks re-run green after: **248 unit tests OK**
(1 pre-existing skip), finish proofs **8/8**, abuse **31/31**, live-next
ALL PASS, device API 17/17, orchestration ALL PASS.

## Still owed

- Owner S26 Ultra phone test (WhatsApp chat + voice mic round-trip +
  APK pairing once the binary lands; pairing code from dashboard
  POST /api/pair/start).
- Telegram /start to @selena_agentbot; dashboard Space first login.
- Durable ingress decision (localhost.run hostname rotates; app needs a
  stable/configurable base URL).
- Hermes execute_code relies on the fail-closed approvals config (not
  Wanees-wrapped); file-tool secret writes not separately blocked
  (reads blocked; terminal writes gated) — noted, low residual.
- iOS/Apple $99 postponed by owner.

# Slice 3 — kernel joins the relay hub (PROOF)

Date: 2026-12-02 (EET). Verdict: **PASS** — the merged kernel is live on
the Wanees relay hub as the brain (computer) device `wanees-brain-01`.
A task typed on the phone reaches the kernel, runs with its tools and
approval gates, streams events back, and approval cards appear on the
phone in plain Arabic. WhatsApp/Telegram doors untouched and healthy.

## What was built

- `merge-next/wanees/hub_client.py` — stdlib-only WebSocket client
  (CONNECT through the egress proxy + TLS; the kernel services run on
  /usr/bin/python3 which has no websocket package) + `HubBrain`:
  hello/welcome, `info`, `task` (persistent turn_id semantics:
  bindings, `accepted` event, dedupe, `busy`, `context_lost`),
  `task.status` (accepted/completed/failed/cancelled/interrupted/
  unknown + events snapshot + pending approvals), `approve`, `stop`.
  Reconnects with backoff; re-reads the relay pointer file on every
  attempt (rotation self-heal); close-code policy (4001/4002 → 60 s,
  4003 → 30 s, else exponential backoff). Turn journal persisted to
  `data/hub-journal.json` (accepted-but-unfinished turns become
  `interrupted` after a restart, never resent).
- Task path: `call{task}` → `WaneesLoop.turn` (same routing as
  WhatsApp) in a worker thread → `thinking` → `tool`/`tool_result`
  events from the `tools.call` funnel → approval events for cards
  parked this turn → wait for the decision (cap 840 s, inside the
  relay's 900 s call TTL) → execute via `card_execution` → final
  `text` + `result`. `stop` sets a cancel flag the tools funnel
  honours between steps; a stopped turn's late text can never flip it
  to completed. Only the asking device may stop/approve its run's
  cards; `any_device` pushed cards may be answered by any device.
- Card watcher: cards parked outside hub tasks (WhatsApp / dashboard
  / scheduled) are pushed as `any_device` approval events when the
  relay advertises `event_push`; decisions made on other doors emit
  `approval_result` pushes. Exactly-once execution is the gate's
  atomic claim, so cross-door races cannot double-execute.
- Plain-Arabic previews (`card_preview_ar`): e.g. file_delete →
  «هحذف الملف «X» من ملفاتك نهائيًا. موافق؟»; unsupported actions
  (external_send/publish/spend/password_change) say honestly that
  execution is not wired yet. No jargon like "external send".
- `merge-next/wanees/hub_service.py` + `systemd/wanees-hub.service`:
  loads `.env` + `data/hub.env` (600); self-provisions the brain key
  on first start via the relay code flow (dev-log sender), bound to
  device `wanees-brain-01`/computer at verify; constructs
  `WaneesLoop` once. Key never printed (prefix only in log).
- Identity mapping: relay account owner@example.com → kernel user
  `wa-201000000000` (the WhatsApp door's `wa-<sender>` id), hub
  session `hub-<conversation>` per phone conversation. Phone tasks
  therefore share the owner's memory facts and sandbox workspace with
  WhatsApp; §36 isolation unchanged (every store filters by user_id).
  A separate service account was rejected: hub routing is per-account,
  so the brain key must sit on the owner's account for his phone to
  pair with it. The key is revocable via sign-out.
- Watchdog: `wanees-hub` added to `ingress-watchdog.sh` UNITS +
  `ensure_hub` (systemd first, direct fallback; unit reinstall after
  VM replacement). NOTE: the cron executes
  `wanees-backend-kernel/v1/ingress-watchdog.sh`; the merge-next copy
  was stale (missing Slice 2's 3102-specific pgrep + pointer
  publishing) — both copies now identical, v1 content preserved.
- Bug found by this proof and fixed: delete-route regex `ال?ملف`
  required the alef, so «احذف ملف X» captured «ملف» as the filename
  (WhatsApp door had the same bug). Fixed to `(?:ال)?ملف` in
  `main_loop.py` + regression test.

## Live proof (public relay URL, phone simulator)

Simulator: `merge-next/proofs/slice3_phone_sim.py`, output
`merge-next/proofs/slice3-sim-output.txt`. All assertions passed:

- **Task round trip**: greeting → accepted/thinking/text → completed.
  File task «اجمع ملفين slice3-a.md و slice3-b.md في ملف pdf واحد» →
  tool events file_find, file_find, make_pdf, file_find (each with
  tool_result) → `combined-study.pdf` (3 pages, 20,952 bytes, %PDF)
  verified in the kernel sandbox. Model chat → live Arabic joke via
  Hermes. Dedupe: repeated turn_id returned the stored result, PDF
  mtime unchanged. `context_lost` on unbound follow-up. `busy` on a
  concurrent turn in the same conversation. `task.status` mid-run →
  accepted + events snapshot.
- **Approval approve**: «احذف ملف slice3-delete-me.txt» → approval
  event preview «هحذف الملف «slice3-delete-me.txt» من ملفاتك نهائيًا.
  موافق؟» (risk high, grant_key file_delete:…, timeout 899) → file
  still present → approve → `approval_result` approved with detail
  «اتحذف الملف slice3-delete-me.txt» → file gone, final text
  «وافقت ✔ اتحذف الملف…».
- **Approval deny**: same flow denied → file intact; late approve
  after denial inert (file still present). Card expiry/hash refusal
  are unit-proven (gate F4 tests); live 900 s expiry not waited out.
- **Stop**: slow model task → stop {call} → stopped:true → result
  `cancelled` → task.status `cancelled` → conversation reusable.
- **Memory sync**: fact seeded WhatsApp-side (user wa-201000000000,
  session wa-201000000000) recalled by a phone task («من اللي فاكره
  عنك: كلمة الإثبات هي زعفران»); WhatsApp-side read-only check saw
  the phone-made PDF via file_find and the same fact via recall.
- **Restart survival**: `systemctl restart wanees-hub` → task.status
  of a pre-restart turn still `completed` (journal persisted) → new
  task round trip OK.
- **Rotation**: relay tunnel killed (3201 only; WhatsApp door
  untouched, /health 200 throughout) → relay watchdog republished
  pointer (769644c0… → ddafc961…) → brain reconnected via pointer,
  welcome received → task round trip OK. A second, organic rotation
  (server-side 502 → e7ca21f9…) self-healed the same way.
- **Watchdog restart path**: `systemctl stop wanees-hub` → watchdog
  run restarted it («hub brain DOWN — restarting» → active, welcome).
- **Final smoke** on the current pointer URL with a fresh session
  key: welcome lists wanees-brain-01, greeting task ok, key revoked
  (sign-out 204; /v1/me 401). Sim keys likewise revoked; seeds and
  generated PDF cleaned up.
- **Regression**: full suite **273 tests OK** (252 prior + 21 new:
  20 hub tests + delete-route regression; 1 pre-existing skip).
  WhatsApp /health 200 and relay public /healthz 200 at every stage.
  No full key in hub.log (grep clean); data/hub.env is 600.

## Honest limits / stubs

- `external_send` / `publish` / `spend` / `password_change` cards
  still have no executor (pre-existing kernel stub): approving one
  records the decision and executes nothing; the phone preview says
  so plainly. Wiring a real sender is a later slice.
- Delegation (`delegate_hermes`) emits no `tool` event (it bypasses
  the tools funnel); the phone sees thinking → approval/text. Tool
  events cover file/shell/remember/recall/make_pdf.
- Heavy orchestrator tasks ack immediately («وزعته على N عامل»);
  async completions surface via the existing outbox/WhatsApp
  proactive drain, not as hub events.
- Approval wait cap is 840 s (relay call TTL 900 s): a card decided
  after that still executes via the pushed-card path and reports by
  `approval_result` push + task.status, but the original call has
  already completed with a "still waiting" text.
- Code issuance is pace-limited by the relay (429 `code_too_often`
  hit during proofs after several sign-ins in an hour); the brain
  key is standing and unaffected. Real e-mail sending remains the
  Slice 2 dev-log sender until SMTP credentials exist.
- The phone app side (Slice 1 rebrand + Slice 4 Arabic) must still
  point at this relay and render these frames; the simulator speaks
  the exact app protocol (HubActions/HubTasks contract, docs/hub.md).

## Ops

- Service: `systemctl status wanees-hub`; log `data/hub.log`; state
  `data/hub-state.json`; journal `data/hub-journal.json`; key
  `data/hub.env` (600). Relay URL: pointer file
  `~/workspace/wanees-relay/data/relay-tunnel-url.txt` (rotates;
  public pointer https://barnda.onegym.dpdns.org/wanees-relay.txt).
- Revoke the brain: sign out its key on the relay (account page /
  admin), then delete `data/hub.env` — the service re-provisions on
  next start. To disable the brain entirely: `systemctl stop
  wanees-hub` and remove it from the watchdog UNITS list.

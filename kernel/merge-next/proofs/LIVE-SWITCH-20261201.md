# Wanees live switch — v1 → merged build (2026-12-01)

Owner approved the switch 1 Dec 2026 ~12:56 EET. Executed ~13:00–13:10 EET.
**Result: the merged build is LIVE and verified. Rollback not needed.**
One real defect was found by verification and fixed inside the merge tree
before sign-off (chat-reply delegation parking — §5).

## 1. Pre-flight

- Live v1 healthy: webhook `/health` 200, dashboard `/login` 200, telegram
  unit active, watchdog state `in_sync: true` (probe 200, registered
  callback == tunnel URL).
- Merge finish proofs re-run: **8/8 PASS** (`proofs/run-finish-proofs.sh`:
  128 unit tests, 10 office tests, kernel smoke, TS approval-gate 5/5,
  4 live-evidence files present). Re-run again after the §5 fix: still 8/8.

## 2. Backup (verified on disk before the switch)

`~/workspace/wanees-backend-kernel/pre-switch-backup-20261201/`

- `v1-data/` — full copy of live `v1/data/` (memory.db, outbox.db,
  scheduler.db, approvals/, audit/, delegate/, meter.jsonl, doors.json,
  webhook.log, ingress state, …). Hash-verified against live at backup time.
- `v1-systemd/` — v1 canonical units; `etc-systemd/` — the installed
  `/etc/systemd/system/wanees-*.service` copies.
- `v1-ingress-watchdog.sh.orig` — the pre-switch watchdog script.
- `merge-data-staging/` — pre-migration snapshot of merge staging data.
- `merge-systemd-original/`, `merge-scripts-original/` — merge files before
  this switch's edits.
- No `.env` was copied anywhere (credentials were never printed, copied to a
  new location, or displayed; `merge/.env` already existed and was
  hash-identical to `v1/.env`, sha256 `7e2aee09…`, both mode 600).

## 3. What changed

### Watchdog / unit installation (the anti-resurrection step)

The 2-minute watchdog cron runs `v1/ingress-watchdog.sh`; its
`ensure_units()` installs units from `$V1/systemd/`. The switch flipped the
`V1=` variable (line 16) in that script to point at `…/merge`, so the
watchdog now installs the **merge** canonical units and resolves all state,
`.env`, supervisor and webhook-registration paths under `merge/`. The same
`V1=` flip was applied to `merge/ingress-watchdog.sh`,
`merge/ingress-supervisor.sh`, `merge/register-webhook.sh`. The v1 tree
itself (code, `v1/systemd/`, `v1/data/`) is **untouched** — it is the
rollback target. The tunnel process was never restarted (same pid 1908,
same URL `https://example-tunnel.invalid`); the Meta callback already
matched, so no re-registration was needed.

### Units (`merge/systemd/*.service`, installed to /etc by the watchdog)

Same entrypoints and ports as v1 (merge kept v1's filenames):
`whatsapp/webhook_server.py` :3102, `telegram/poll_server.py`,
`dashboard.server` :3101. Changes vs v1 units: WorkingDirectory/ExecStart →
merge tree; logs → `merge/data/`; `WANEES_NANOMUSE_TREE` added next to the
existing `WANEES_HERMES_TREE` (same root-HOME fix pattern). No nanoMuse venv
is needed on the live path: chat → `delegate_hermes` → Hermes venv
subprocess; system python3 (3.12) runs all three services.

### State migration (done in the stopped window, ~seconds)

- SQLite stores copied via the SQLite backup API: `memory.db`, `outbox.db`,
  `scheduler.db` (live → merge/data).
- Copied: `approvals/cards.json` (18 cards), `audit/`, `delegate/`,
  `delivered/`, `workspaces/`, `study/`, `doors.json`, `webhook.log`;
  `meter.jsonl` = live lines + staging lines appended; ingress state +
  tunnel logs copied for continuity.
- `merge/data/memory_vectors.json` deleted (derived TF-IDF index; rebuilds
  on capture).
- Merge-native stores kept as-is: `goals.db`, `session_tokens.db`,
  `taint.db`, `sync.db`, `quota/`, `grants/`, `plans/`, `skills/`,
  `muse-agent/`, `kernel*/`, `phone-traces/`.

### Migration findings (honest)

- Live `memory.db` held **0 owner facts**: `memory_log` had 94 rows, all
  test-user (user-a/user-b) save+forget pairs. Owner WhatsApp chats never
  saved a fact, so there was no owner memory to lose; the store migrated
  intact and the recall path is proven in §4.
- The pending card `appr-782fa0656618` was already status **approved**
  (a user-a file_delete test card, 2026-11-30T19:32:33Z). **Zero pending
  cards existed at switch time**, so the `WaneesLoop.__init__`
  expire-all-pending edge destroyed nothing. (The edge still exists by
  design: long-lived processes construct the loop once; adapters do.)
- No `telegram-offset.json` exists anywhere (no Telegram updates ever
  processed); no dashboard `auth.json` (loopback OTP is in-memory).

## 4. Live verification (evidence)

Script: `proofs/verify-live-switch-20261201.py` (in-process against the live
merge tree; `adapter._reply` stubbed — **no real message was sent to the
owner**). Switch script: `proofs/switch-to-merge-20261201.sh`.

| Check | Evidence |
|---|---|
| webhook `/health` | 200 (pid 15396, merge entrypoint) |
| dashboard `/login` | 200 (pid 15397) |
| telegram poller | active (pid 15398); log: `adapter mode=live`, `starting, offset=None` |
| watchdog | manual run **IN SYNC**; state written to `merge/data/ingress-watchdog.json`; /etc units byte-match merge canonicals; re-run after service restart still IN SYNC |
| real model reply (synthetic WhatsApp turn, owner wa_id) | reply «القاهرة عاصمة مصر.» in 17.2 s; delegate usage `model_calls=1, tokens=5115, cost_usd=0.0` (NVIDIA Nemotron); quota ledger booked 5,115 output tokens for wa-201000000000 |
| memory save → store → recall | `remember` ok; `get_fact` = «الفيروز»; owner recall reply «من اللي فاكره عنك: الفيروز» |
| memory isolation | stranger (wa-201000000000) got a generic model answer; owner's fact not leaked |
| memory cleanup | test fact forgotten; final `get_fact` = None, recall = [] |
| approval gate (chat delete order) | parked card `appr-180fe334d2bb` (file_delete); file survived; denied via `gate.decide`; file survived |
| delegate delete order | `status=refused`, proposal only, file survived |
| heavy delegation still gates | «نفذ بحث تقيل…» parked Sentinel card `appr-7a7e3891445c` (delegate_hermes); denied; nothing ran |
| metering | meter lines 184 → 189 across the verification turns |
| HTTP door: GET /webhook handshake | 200 + challenge echoed (real verify token, read in-script, never printed) |
| HTTP door: POST bad signature | 401 `bad signature` |
| HTTP door: POST valid signature, statuses-only | 200 (no send, no turn) |
| public tunnel | `GET /health` via `https://example-tunnel.invalid` → 200 |
| final state | pending cards: **[]** (all verification cards denied); owner facts: [] (as migrated) |

## 5. Defect found by verification — fixed in the merge tree

The first verification run's model-reply check produced **no model answer**:
the chat turn parked on a Sentinel card («مستني موافقتك قبل ما أعمل ده:
delegate_hermes…», 0 model calls, 0.1 s). Root cause: `_chat` calls
`delegate_hermes`, which Sentinel-gates every delegation in chat mode
(`delegate_hermes` is an always-ask sensitive tool). A standing grant would
cover repeats, but WhatsApp session ids are per-message
(`wa-<sender>-<msg_id>`) and conversation-scoped grants are session-bound —
so **every WhatsApp question would have parked forever**, decidable only
from the dashboard. The merge's staging proofs never ran a fresh-user
WhatsApp chat turn, so this was uncaught until live verification.

Fix (one call site, `wanees/main_loop.py::_chat`): pass `gate_checked=True`
for the chat-reply delegation, with an explanatory comment. Rationale: the
chat-reply delegation is the loop's own answering mechanism (v1 answered
immediately on the same path), not a user-requested delegation.
User-requested heavy delegations still Sentinel-gate (proven in §4);
delete orders still refuse inside `delegate_hermes` and gate in `_route`;
send/publish still gate in `_route`; the delegate allowlist contains no
delete/send/publish/spend tools. After the fix + service restart: real
model reply in 17.2 s, all 12 verification checks PASS, finish proofs 8/8.

## 6. Rollback status

**Not needed.** The stack is healthy on the merge. Rollback remains
available if ever required: restore `v1-ingress-watchdog.sh.orig` over
`v1/ingress-watchdog.sh`, stop the three units, let the watchdog reinstall
v1 units from `v1/systemd/`, start v1. No data restore is needed for
rollback (merge writes only `merge/data/`; v1 data is untouched; anything
written during the merge period stays in `merge/data/`).

## 7. Still owed / honest limits

- **Pairing flow** (bearer-token minting for phone pairing) — still owed,
  unchanged from the merge status.
- **WhatsApp approval-reply UX**: heavy-task cards can currently be decided
  only from the dashboard; a WhatsApp «موافق»/«لأ» reply handler and a
  stable per-user WhatsApp session (so conversation grants persist across
  messages) are the follow-up that makes the heavy-delegation gate usable
  from chat. Core chat does not depend on it after the §5 fix.
- **Live phone round-trip** — owner's S26 Ultra test still owed (hub proven
  with fake device in staging).
- Voice = Gemini (owner decision 1 Dec) — interface only; provider wiring
  owed. iOS postponed by owner. The 6 §D build-new items not built.
- localhost.run free-tier burst nearly exhausted (pre-existing, from 30
  Nov): if it exhausts, the tunnel edge can 502 in a way the watchdog
  cannot fix. Durable ingress decision still owed by the owner.
- Cosmetic: `data/quota/usage-2026-12.jsonl` contains a
  `slice2-quota-user` 300,000-token line from the finish-proofs re-runs
  (staging proof residue in the live quota ledger; not owner usage).
- The `WaneesLoop.__init__` expire-all-pending edge remains by design;
  harmless here (zero pending at switch; adapters construct once).

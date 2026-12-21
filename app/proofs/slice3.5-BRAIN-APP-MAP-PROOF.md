# Slice 3.5 — brain knows and drives the app (PROOF)

Date: 2026-12-02 (EET). Verdict: **PASS** — the kernel brain now holds a
persisted capability map of the phone (tools, screens, permission
states), answers «تقدر تعمل إيه على موبايلي؟» from that map in Arabic,
executes ungated phone tools directly, routes gated tools through the
existing approval cards (plain Arabic preview, exactly-once, ≤900 s +
action hash), opens app screens by deep link, and fails honestly in
Arabic when a permission is missing or the phone is offline. Proven
live against the public relay with a simulator phone implementing the
shared contract. WhatsApp/Telegram doors untouched and healthy.

## Contract handling (one relay fact shaped the design)

The relay strips extra hello fields: its `Connection` keeps only
id/name/kind/os/version/actions, and welcome/devices frames carry no
capabilities/screens. The brain therefore **pulls** the map:
whenever a phone comes online it sends `call{capabilities}` and the
phone returns the current list + live permission states. The brain
also ingests an embedded capabilities/screens payload if a device
frame ever carries one, and accepts a phone pushing its map via
`call{capabilities}` with args (used for permission changes). Relay
`_call` does not validate the action against announced actions, so
`device_tool` / `open_screen` / `capabilities` route to any online
non-web target; absent target answers `device_offline`.

## What was built (merge-next)

- `wanees/capabilities.py` (new module):
  - `CapabilityRegistry` — per-(user, device) map persisted to
    `data/capabilities.json` (atomic tmp+replace; reload-before-read
    so the hub/webhook/telegram processes stay consistent). §36:
    keyed by kernel user id; one user's phone map never surfaces for
    another. Offline devices keep last-known capabilities/screens
    with `stale=true` + `updated_at`/`last_seen_at`.
  - Normalization is tolerant (capability/screen/permission variants;
    permission_state ∈ granted/denied/unknown/not_required), Arabic
    permission names (`PERMISSION_AR`: sms → الرسايل, contacts →
    جهات الاتصال, …).
  - Arabic surfaces: `summary_ar` (direct vs needs-approval lists,
    screens, denied-permission note, offline wording «موبايلك مش
    متصل دلوقتي، ودي آخر قدرات عرفتها عنه»), `context_block` (compact
    map injected into model turns), `preview_ar` (sms.send →
    «هبعت رسالة لأحمد: «أهلا بيك» من موبايلك. موافق؟», alarm.set →
    «هحط منبه على موبايلك الساعة 07:00. موافق؟»), `format_result_ar`
    (contacts listed by name+number; never raw JSON at the user).
  - Execution core: `resolve_capability` (unknown → honest Arabic
    error + close matches), arg validation, `check_runnable`
    (offline → «الموبايل مش متصل دلوقتي…», denied → names the missing
    permission, no card parked, nothing faked), `execute_device_tool`
    (gated requires an approved card id), `execute_open_screen`,
    `park_device_tool` (gate card action `device_tool`, preview stored
    on the card).
  - Cross-process request queue (`data/device-requests.json`,
    fcntl-locked, claim/finish/wait, pruned to 200): the hub process
    owns the socket; webhook/telegram processes enqueue and wait, so
    a WhatsApp «ابعت رسالة لأحمد: …» reaches the phone too.
- `wanees/hub_client.py`: `ACTIONS` += `capabilities`; brain-initiated
  call machinery (`call_device` with pending-call table, relay error
  mapping, timeouts); presence tracking from welcome/devices frames →
  registry + capability refresh on phone-online (with retry on
  reconnect and after transient offline); `invoke_device_tool`
  (sends `{tool_id, args, turn_id, approval_id}`, unwraps `data`,
  `ok:false` → `error_ar`); `invoke_open_screen` (screen_id +
  deep_link + turn_id); device-request queue watcher (isolation:
  only requests for the brain's kernel user execute); `call{capabilities}`
  handler (push-update or registry details); synchronous map refresh
  before a task turn when the registry is empty; `device_tool` card
  previews via `card_preview_ar`.
- `wanees/tools.py`: `app_capabilities` (gate ALLOW, read-only —
  details + summary + context), `device_tool` (resolve → validate →
  permission/offline checks → gated parks a card, ungated executes),
  `open_screen` (ungated navigation, logged), `execute_approved_device_tool`
  (card second half). `device_tool` joins the funnel's
  gate-inside-tool special cases (shell pattern).
- `wanees/gate.py`: `ALWAYS_ASK` += `device_tool`; `ALLOW` +=
  `app_capabilities`, `open_screen`.
- `wanees/card_execution.py`: `device_tool` executor — atomic claim,
  then the hub call; failure finishes the card honestly (offline /
  permission lost since approval). Exactly-once unchanged.
- `wanees/main_loop.py`: deterministic device routes (before
  scheduler/find/external_send so «ابعت رسالة لفلان» reaches the
  phone's `sms.send`, not the unsupported external_send stub):
  capability question («تقدر تعمل إيه على موبايلي؟» + variants),
  literal capability id with `key=value` args, SMS («ابعت رسالة
  لأحمد: …»), phone alarm («حط منبه على الموبايل الساعة 7», time via
  the Cairo parser), contacts («دور على أحمد في جهات الاتصال», «رقم
  أحمد»), open screen («افتح شاشة الإعدادات»), app launch («افتح
  تطبيق واتساب»), capability named in Arabic. Args are built from
  each capability's declared params via synonyms. The capability
  `context_block` is injected into `_chat`'s model task with an
  explicit never-claim-execution instruction.

## Bugs found by this proof and fixed

1. Card executor read args from the claim-result mirror (id/status
   only) instead of `claim["card"]` → gated tools executed with an
   empty tool_id. Fixed; regression test asserts exactly-once SMS.
2. Capability refresh never retried after a transient offline or a
   reconnect (per-connection requested set). Fixed: offline→online
   transition and transient failures re-arm the refresh.
3. Default-device selection preferred an online cap-less device over
   the offline phone's map, so the offline summary claimed «لسه
   معرفش». Fixed: selection prefers records carrying a map.
4. Alarm result leaked raw JSON (`{"set": true}`) to the user.
   `format_result_ar` now renders plain Arabic («ظبطت المنبه على
   موبايلك ✔») and never dumps JSON.

## Live proof (public relay, simulator phone)

`python3 proofs/slice35_phone_sim.py` — full output in
`merge-next/proofs/slice35-sim-output.txt`. The simulator signed in
via the code flow (dev-log sender; key prefix only, revoked at the
end), advertised `contacts.read` (ungated), `alarm.set` (gated),
`sms.send` (gated), `app.launch`, screens home/settings/chat, and
answered the brain's calls. Results:

- Registry: brain pulled the map on phone-online; `data/capabilities.json`
  holds 4 caps + 3 screens for the sim phone; hub log:
  `[hub] capabilities slice35-sim-phone: 4 tools, 3 screens`.
- «تقدر تعمل إيه على موبايلي؟» → answered from the registry, split
  into «من غير موافقة إضافية» (قراءة جهات الاتصال، فتح تطبيق) and
  «بحتاج موافقتك الأول» (ضبط منبه، إرسال رسالة), plus the three
  screens by Arabic name.
- Ungated: «دور على أحمد في جهات الاتصال» → brain sent
  `call{device_tool}` contacts.read → reply «لقيت 1 من جهات الاتصال:
  • أحمد — 01000000000».
- Gated approve: «ابعت رسالة لأحمد: أهلا بيك» → approval event
  preview «هبعت رسالة لأحمد: «أهلا بيك» من موبايلك. موافق؟»
  (risk high, timeout 899 s); nothing sent before approval; approve →
  phone executed `sms.send` exactly once → «وافقت ✔ بعت الرسالة من
  موبايلك ✔».
- Gated deny: second SMS denied → «رفضت، فمفيش حاجة اتنفذت.»; phone
  sent nothing.
- Gated alarm: «حط منبه على الموبايل الساعة 7» → preview «هحط منبه
  على موبايلك الساعة 07:00. موافق؟» → approve → phone recorded
  `alarm.set {time: 07:00}` → «ظبطت المنبه على موبايلك ✔».
- Open screen: «افتح شاشة الإعدادات» → phone received
  `open_screen {screen_id: settings, deep_link: wanees://settings}`
  → «فتحت شاشة الإعدادات على موبايلك ✔».
- Permission denied: phone pushed sms=denied → SMS task answered
  «إذن الرسايل لسه مش ممنوح على الموبايل، فمش هقدر أنفذ ده. امنح
  الإذن من إعدادات التطبيق وحاول تاني.» — no card parked, nothing sent.
- Phone offline: from a second device, SMS task →
  «الموبايل مش متصل دلوقتي، فمش هقدر أنفذ ده. افتح تطبيق وانيس على
  الموبايل وحاول تاني.»; capability question → last-known map with
  «موبايلك مش متصل دلوقتي، ودي آخر قدرات عرفتها عنه». Registry after:
  `online=False stale=True caps=4`.
- Regression: WhatsApp `/health` 200, relay public `/healthz` 200;
  all five services active after restart deploy.
- Cleanup: both sim keys revoked (`/v1/me` → 401), sim registry
  entries removed, zero stray sim cards.

## Tests

`tests/test_next_capabilities.py` — 20 new tests: registry
persist/stale/isolation/close-matches/Arabic surfaces, refresh on
welcome + reconnect retry, ungated/gated approve-exactly-once/deny,
permission-denied and offline honesty, unknown capability, open_screen,
queue bridge, main-loop routes (capability question, contacts, SMS
parks, alarm, open screen).

Full suite: **293 tests — 291 pass, 1 skipped, 1 failure**
(`test_next_orchestration.test_run_merges_and_reports`). That failure
is pre-existing and time-dependent, not a Slice 3.5 regression: at
01:18 EET the proactive quiet hours (23:00–07:00) hold the completion
report, so the test's SENT list stays empty; the same test passes
with quiet hours disabled (verified). Slice 3.5 touched no
orchestrator/proactive code. Baseline before this slice: 273 tests.

## Honest limits

- The phone half here is a simulator implementing the shared
  contract; the real app half is being built by the parallel
  app-side coordinator. On-device proof on the owner's S26 Ultra is
  Slice 5 — not yet done.
- WhatsApp-door device execution rides the request queue (unit-proven
  in `TestQueueBridge`); a live WhatsApp-originated phone action was
  not exercised (needs the owner's phone to send).
- Device intents route deterministically: capability question,
  contacts, SMS, phone alarm, open screen, app launch, literal
  capability ids, and capabilities named verbatim in Arabic.
  Free-form phrasings outside these patterns reach the model chat,
  which knows the map (context block) but cannot itself invoke
  device tools — widening routes is future work, stated plainly.
- The brain trusts the phone's reported permission states; the phone
  remains the enforcer at execution time (contract: gated tools run
  only after approval; a phone-side refusal returns `error_ar` and
  surfaces honestly).
- `external_send`/`publish`/`spend`/`password_change` card execution
  remains the pre-existing stub; phone `sms.send` is the real
  messaging path now.
- Relay code issuance is pace-limited (3 codes / 10 min per
  identifier, 10 / hour per IP) — hit during proof reruns; the sim
  now reuses its saved key across runs. First-login code delivery is
  still dev-log only (Slice 2 gap, unchanged).

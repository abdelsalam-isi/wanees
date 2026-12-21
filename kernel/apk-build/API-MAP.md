# Wanees kernel — hub/device HTTP API map (for the Android client)

Mapped 2026-12-01 from the two trees on disk. Read-only mapping; no code was changed.
Env-var **names** only — no secret values appear in this document.

- **Live tree:** `~/workspace/wanees-backend-kernel/merge/` (what runs today)
- **Next-batch tree:** `~/workspace/wanees-backend-kernel/merge-next/` (flips live later)
- Public tunnel today: `https://example-tunnel.invalid` → `127.0.0.1:3102` only (see §5)

**Headline verdict:** there are exactly **two HTTP servers** in either tree (dashboard
`:3101`, WhatsApp webhook `:3102`). Pairing + bearer device auth exist **only in
merge-next**, and only as three small routes on the **dashboard** server. There is
**no HTTP chat/turn endpoint, no task-poll endpoint, no memory-recall endpoint, and
no bearer-authenticated card endpoint in either tree** — the hub (`wanees/hub.py`) is
in-process Python only and no HTTP route calls it. The public tunnel forwards to the
webhook server (`:3102`), which does not serve any device route, so **no device
endpoint is reachable over the public URL today, and the merge-next flip alone does
not change that** (§5 lists what the flip must add).

---

## 1. Servers and ports

### 1.1 HTTP servers that actually bind a port (both trees — identical set)

| Server | Bind | Entrypoint | systemd unit | Evidence |
|---|---|---|---|---|
| Dashboard (ops panel + all `/api/*` JSON) | `127.0.0.1:3101` | `python3 -m dashboard.server` | `wanees-dashboard.service` | `merge/dashboard/server.py:541` `ThreadingHTTPServer((config.DASHBOARD_HOST, config.DASHBOARD_PORT), Handler)`; `merge/wanees/config.py:61-62` `DASHBOARD_HOST="127.0.0.1"`, `DASHBOARD_PORT=3101`; merge-next: `merge-next/dashboard/server.py:696`, `merge-next/wanees/config.py:67` |
| WhatsApp webhook listener | `127.0.0.1:3102` | `python3 whatsapp/webhook_server.py` | `wanees-webhook.service` | `merge/whatsapp/webhook_server.py:34` `PORT=3102`, `:169` `ThreadingHTTPServer(("127.0.0.1", PORT), Handler)` — file is byte-identical in merge-next |
| Telegram poller (**binds nothing** — outbound long-poll only) | — | `python3 telegram/poll_server.py` | `wanees-telegram.service` | `merge/telegram/poll_server.py:5,72,87` — `getUpdates` client loop, no `HTTPServer`/`serve_forever` |

Live check at mapping time: `ss -ltnp` showed `127.0.0.1:3101` and `127.0.0.1:3102`
listening (python3). Nothing listens on `:3100` (the "kernel shell :3100" mentioned in
comments, e.g. `merge/whatsapp/webhook_server.py:18`, has no server code in either tree).

systemd units (`merge/systemd/`, byte-identical copies in `merge-next/systemd/`):
`wanees-dashboard.service`, `wanees-webhook.service`, `wanees-telegram.service`.
**Flip caveat:** the merge-next unit copies still point at the live tree —
`merge-next/systemd/wanees-dashboard.service:12-13` has
`WorkingDirectory=.../merge` (same in the webhook/telegram units). The flip must
repoint `WorkingDirectory`/`ExecStart` to `merge-next/` or the "flipped" services
will keep running live-tree code.

### 1.2 Modules that sound like servers but bind nothing

| Module | What it actually is | Evidence |
|---|---|---|
| `wanees/hub.py` | In-process functions `submit_task` / `run_task` / `check_rate` (+ merge-next `submit_task_authenticated`). No socket, no HTTP. Proven with a fake device in `merge/tests/test_slice5.py:32-40`. | `merge/wanees/hub.py:35,51,77`; `merge-next/wanees/hub.py:58,82,117` |
| `wanees/channels.py` | Telegram connector wiring (`deliver()` → adapter send or outbox queue). No server. | `merge/wanees/channels.py:1-14,38-60` |
| `wanees/console.py` | Renders a static status HTML string / file path. No server (docstring says "served by the kernel shell" — that shell is not in these trees). | `merge/wanees/console.py:1-10,17-32` |
| `wanees/relay.py` | Frame-contract validator + retirement checklist for the old nanoMuse relay. No server. | `merge/wanees/relay.py:1-16,35-58` |
| `wanees/ipc_client.py` / `ipc_host.py` | Kernel IPC over a **Unix socket** (NDJSON frames), peer hosts `wanees-main`/`wanees-hermes`. Not HTTP, not device-facing. (`tcp_port=3102` at `ipc_client.py:42` is an unused-by-default client fallback, not a bind.) | `merge/wanees/ipc_client.py:1-16,61` |
| `wanees/mcp_server.py` | stdio JSON-RPC MCP server shape. No port. | `merge/wanees/mcp_server.py:1-26` |
| `wanees/gemini_voice.py` (merge-next only) | **Outbound** WebSocket client to the Gemini Live API. Not a server a phone can call. | `merge-next/wanees/gemini_voice.py:3,298,423` |
| `wanees/run.py` | Local CLI (`turn`, `tick`, `deliver`, `status`, `approve`, `seed-study-rules`). No network. Useful as a dev harness, not an API. | `merge/wanees/run.py:1-12,30-42` |

The only other bind in the codebase is a test harness:
`merge-next/proofs/run_pairing_next.py:78` serves the dashboard `Handler` on an
ephemeral `127.0.0.1:0` port inside the proof runner.

### 1.3 Auth models in play

| Model | Where | Mechanics |
|---|---|---|
| Dashboard cookie session | Dashboard `:3101`, all routes except `/login`, `/setup` (and the two merge-next exceptions below) | `POST /login` (form field `password`) → `Set-Cookie: wanees_session=<token>; HttpOnly; SameSite=Lax; Path=/`. Server-side in-memory session map, 12 h TTL. First run: one-time password from env name `WANEES_DASHBOARD_OTP` or generated and printed once; permanent password stored as salted PBKDF2 hash in `data/auth.json`. `merge/dashboard/server.py:39-50,90-111,102-111,434-441,479-497` (merge-next same code at `:102-111,547-551,598-614`) |
| Pairing bearer token (merge-next only) | `GET /api/device/status` only | `Authorization: Bearer <token>` → `pairing.authenticate_bearer()` (§4) |
| Pairing code as credential (merge-next only) | `POST /api/pair/redeem` only | No header auth; the single-use 8-char code in the JSON body is the credential |
| Meta webhook signature | `POST /webhook` on `:3102` | `X-Hub-Signature-256: sha256=<hmac>` checked against the app-secret env names `WHATSAPP_CLOUD_APP_SECRET` / `WHATSAPP_APP_SECRET`. If no secret is configured, `signature_valid` returns `True` (simulated mode). `merge/whatsapp/adapter.py:97-105` |
| Meta verify token | `GET /webhook` on `:3102` | Query `hub.mode=subscribe&hub.verify_token=<value>&hub.challenge=<value>`; token compared to env names `WHATSAPP_CLOUD_VERIFY_TOKEN` / `WHATSAPP_VERIFY_TOKEN`. `merge/whatsapp/adapter.py:87-94` |
| None | `GET /health`, `GET /login`, catch-all GET on `:3102` | — |

Cookie-auth failures: JSON routes return `401 {"ok": false, "error": "unauthorized — login required"}`;
HTML routes redirect `303 → /login` (`merge/dashboard/server.py:434-441`).

---

## 2. Endpoint table (live `merge/` vs `merge-next/`)

Paths are matched exactly (`self.path.split("?",1)[0]` on the dashboard,
`urlparse(self.path).path` on the webhook). All dashboard JSON responses use
`Content-Type: application/json; charset=utf-8`. There is no CORS handling, no
`OPTIONS` handler, and no content-type enforcement on JSON bodies
(`_json_body()` parses whatever arrives, `{}` on failure —
`merge/dashboard/server.py:428-433`).

### 2.1 Dashboard server — `127.0.0.1:3101`

| Method + path | Live `merge/` | `merge-next/` | Auth | Request → Response |
|---|---|---|---|---|
| `GET /login` | ✅ | ✅ | none (redirects to `/` if already logged in) | → `200` HTML login page. `merge/dashboard/server.py:445-451` |
| `POST /login` | ✅ | ✅ | password (form) | form `password=<value>` → `303` to `/setup` (first-run OTP) or `/` + `Set-Cookie: wanees_session=…`; wrong password → `401` HTML. `:479-497` |
| `GET /logout` | ✅ | ✅ | cookie (tolerates missing) | → clears session, `303 → /login`. `:452-461` |
| `GET /setup` | ✅ | ✅ | cookie | → `200` HTML set-password page. `:465-467` |
| `POST /setup` | ✅ | ✅ | cookie | form `password`, `confirm` (≥8 chars, must match) → `200` HTML; `400` HTML on mismatch/short. `:500-516` |
| `GET /` , `GET /index.html` | ✅ | ✅ | cookie | → `200` HTML ops panel (Arabic RTL). `:471-475` |
| `GET /api/status` (+ trailing-slash variant) | ✅ | ✅ (extra keys) | **cookie** | → `200` status JSON (§2.3). `401 {"ok":false,"error":"unauthorized — login required"}` without cookie. `:468-470` |
| `POST /api/approve` | ✅ | ✅ (+`execution` field) | **cookie** | `{"card_id": "appr-…"}` → `200 {"ok": true, "card": {…}}` (merge-next adds `"execution": {…} \| null`). Unknown card → `404 {"ok":false,"error":"no such card: <id>"}`; gate refusal → `400 {"ok":false,"error":"<msg>"}`. `merge/dashboard/server.py:517-538`; `merge-next/dashboard/server.py:646-676` |
| `POST /api/deny` | ✅ | ✅ (+`execution: null`) | **cookie** | Same contract as approve, decision `denied`. |
| `POST /api/pair/start` | ❌ 404 | ✅ | **cookie** (owner dashboard session) | `{"device_name": "…"}` (optional, default `""`) → `200 {"ok": true, "code": "<8 chars>", "expires_at": <epoch float>, "user_id": "…"}`. User is always `config.OWNER_USER_ID` (env name `WANEES_OWNER_USER_ID`). `merge-next/dashboard/server.py:677-683` |
| `POST /api/pair/redeem` | ❌ 404 | ✅ | **none** (code is the credential; route is checked *before* the cookie gate) | `{"code": "…", "device_name": "…"}` (`device_name` optional) → `200 {"ok": true, "token": "…", "device_id": "dev-<12 hex>", "user_id": "…"}`; any failure → `401 {"ok": false, "error": "invalid pairing code"}`. `merge-next/dashboard/server.py:615-625` |
| `GET /api/device/status` | ❌ 404 | ✅ | **Bearer** (checked before the cookie gate) | Header `Authorization: Bearer <token>` → `200 {"ok": true, "user_id": "…", "device_id": "dev-…", "device_name": "…"}`; missing/unknown/revoked → `401 {"ok": false, "error": "unauthorized"}`. `merge-next/dashboard/server.py:570-579` |
| `POST /api/device/revoke` | ❌ 404 | ✅ | **cookie** | `{"device_id": "dev-…"}` → `200 {"ok": true}`; not owned/found → `404 {"ok": false, "error": "no such device"}`. `merge-next/dashboard/server.py:684-692` |
| anything else | `404` | `404` | — | GET → `404` text `not found`; POST → `404 {"ok": false, "error": "not found"}`. `merge/dashboard/server.py:476,539` |

Important for the app: **approve/deny and the card list are cookie-only in both
trees.** A paired device's bearer token cannot list or decide cards today — there is
no bearer variant of `/api/status`, `/api/approve`, or `/api/deny`. The dashboard
approve route also decides **as the card's owner** (`gate.decide(card_id, decision,
card["user_id"])`, `merge/dashboard/server.py:524-527`) because the dashboard session
itself is not user-scoped; the panel is an owner-only surface.

### 2.2 WhatsApp webhook server — `127.0.0.1:3102` (identical in both trees)

| Method + path | Auth | Request → Response | Evidence |
|---|---|---|---|
| `GET /health` | none | → `200 {"ok": true, "door": "whatsapp"}` (JSON). The watchdog's liveness probe. | `merge/whatsapp/webhook_server.py:108-111` |
| `GET /webhook?hub.mode=subscribe&hub.verify_token=…&hub.challenge=…` | verify-token env names | → `200` plain-text challenge echo; mismatch → `403 "verification failed"`. Meta's subscription handshake — not app-usable. | `webhook_server.py:112-117`; `merge/whatsapp/adapter.py:87-94` |
| `GET <anything else>` | none | → `200` plain text `wanees whatsapp webhook listener`. **Catch-all:** unknown GET paths on `:3102` return 200 text, not 404 — a client probing `/api/device/status` through the tunnel gets this banner, which must not be mistaken for success. | `webhook_server.py:118` |
| `POST /webhook` | `X-Hub-Signature-256` (when app secret set) | Body: Meta Cloud API payload `{"entry":[{"changes":[{"value":{"messages":[{"from","id","type":"text","text":{"body"}}]}}]}]}`. Bad signature → `401 "bad signature"`; bad JSON → `400 "bad json"`; valid → **`200` with empty body immediately**, turn runs in a background thread, reply is delivered out-of-band via the WhatsApp Cloud API (never in this HTTP response). | `webhook_server.py:120-166`; `merge/whatsapp/adapter.py:107-128` |
| `POST <anything else>` | — | → `404 "not found"` (plain text). | `webhook_server.py:122-124` |

### 2.3 `GET /api/status` response shape (the only card-list surface)

`status()` in `merge/dashboard/server.py:203-264` returns:

```json
{
  "at": "<ISO-8601 UTC>",
  "tasks_run": 0,
  "tasks": [ { "...": "last 20 meter rows (task, user_id, status, wall_ms, model_cost_usd, at, …)" } ],
  "pending_approvals": [ { "card": "see §2.4 — ALL users' pending cards, unfiltered" } ],
  "total_model_cost_usd": 0.0,
  "latency_ms": {"n": 0, "avg": 0, "max": 0},
  "per_user_activity": {"<user_id>": 0},
  "engine": "…",
  "modules": {"arabic": "ok", "…": "ok"},
  "hermes": {"tree": "…", "run_agent_exists": true, "venv_python": "…", "venv_exists": true, "version": "…", "license": "…"},
  "doors": {"whatsapp": {"…": "…"}, "telegram": {"…": "…"}},
  "providers": {"<ENV_NAME>": true},
  "provider_configured": "<ENV_NAME>|null",
  "live_runs": 0,
  "live_runs_note": "…",
  "latency_per_task": [{"task": "…", "user_id": "…", "wall_ms": 0, "at": "…"}],
  "cost_by_user": {"<user_id>": 0.0},
  "all_cards": [ "≤20 most recent cards, any status" ],
  "recent_audit": [ "≤15 audit rows" ],
  "auth": {"setup_required": false}
}
```

merge-next adds three keys (`merge-next/dashboard/server.py:320-326`):
`"section_d"` (cost caps/today's spend, pending memory-conflict count, ideas today,
§D module status), `"pairing"` (counts only: `pairing_codes_total`,
`pairing_codes_active`, `devices_total`, `devices_active`, `devices_revoked` —
`merge-next/wanees/pairing.py:289-308`), and `"voice"`
(`{"provider", "gemini_key_configured", "gemini_model"}`).

`pending_approvals` is read straight from `data/approvals/cards.json` and filtered
only by `status == "pending"` (`merge/dashboard/server.py:212-219`) — it is **not**
scoped to the caller. Fine for the owner panel; a device endpoint must scope by the
token's `user_id` instead (e.g. via `gate.list_pending(user_id)`).

### 2.4 Approval-card shape

Live `merge/` (`merge/wanees/gate.py:89-94`, `request_approval`):

```json
{"id": "appr-<12 hex>", "user_id": "…", "session_id": "…", "action": "file_delete|publish|spend|external_send|…",
 "args": {}, "reason": "…", "trigger": "user|…", "status": "pending|approved|denied|expired",
 "created_at": "<ISO-8601 UTC>", "expires_at": "<ISO-8601 UTC>|null", "decided_at": "<ISO-8601 UTC> (after decide)"}
```

In live `merge/`, user-chat cards (`trigger="user"`) have `expires_at: null` and stay
pending until answered; unattended triggers expire after
`WANEES_UNATTENDED_APPROVAL_EXPIRE_MS` (default 30 min).

merge-next adds F4 fields (`merge-next/wanees/gate.py:163-176`): `"validity_seconds"`
(user cards ≤900 s, env name `WANEES_USER_CARD_VALIDITY_SECONDS`, clamped 60–900),
`"action_hash"` (SHA-256 binding the approval to the exact action), and
`"execution_status"` (`not_started|executing|executed|failed`), plus
`execution_started_at` / `executed_at` / `execution_summary` / `refusal_reason`
(`hash_mismatch`) as execution proceeds. Statuses gain `refused`. A late or
hash-mismatched approval never executes.

merge-next approve also executes: `POST /api/approve` calls
`card_execution.execute_card()` exactly once and returns
`"execution": {"status": "executed|blocked|expired|parked|refused|unsupported|not_found|error", "card_id", "action", "detail", …}`
(`merge-next/wanees/card_execution.py:1-39`; wired at
`merge-next/dashboard/server.py:663-675`). In live `merge/`, approve only records the
decision — nothing executes from the dashboard route.

### 2.5 Device endpoints that do **not** exist (either tree)

| Wanted by an Android client | Status | Closest existing thing |
|---|---|---|
| Submit a chat turn over HTTP | ❌ no route | In-process `WaneesLoop.turn()` / `hub.run_task()` (§3); WhatsApp `POST /webhook` (Meta-shaped, reply out-of-band) |
| Poll a submitted task / fetch its result | ❌ no route, no task store | `hub.submit_task` returns an envelope but persists nothing; `run_task` returns the result synchronously in-process |
| Memory recall over HTTP | ❌ no route | In-process `memory.recall(ctx, query, limit=5)` → `[{"key","value","source"}]` (`merge/wanees/memory.py:95-112`); tool wrapper `tools.tool_recall` → `{"status":"ok","facts":[…]}` (`merge/wanees/tools.py:154-155`) |
| List my pending cards with bearer auth | ❌ | Cookie-only `GET /api/status` → `pending_approvals` (unscoped) |
| Approve/deny a card with bearer auth | ❌ | Cookie-only `POST /api/approve|deny`; merge-next also accepts chat text «موافق»/«لأ» inside a turn (`merge-next/wanees/card_replies.py:1-27`, hooked at `merge-next/wanees/main_loop.py:60-70`) |
| List paired devices over HTTP | ❌ | `pairing.list_devices(user_id)` exists in-process (`merge-next/wanees/pairing.py:268-286`) but has no route |
| Health check for the device API | ⚠️ partial | `GET /health` exists only on the webhook server `:3102` and says nothing about the dashboard/device routes; the dashboard has no `/health` (watchdog probes `GET /login`) |
| Streaming turn events (hub frames over a socket) | ❌ | Hub frames are dicts in a list returned at the end of `run_task`; `relay.py` validates frame shapes but no transport emits them (`merge/wanees/relay.py:35-58`) |

---

## 3. Turn flow — how a chat turn works (and what HTTP would have to wrap)

### 3.1 The turn itself is synchronous, in-process

`WaneesLoop.turn(ctx, text)` (`merge-next/wanees/main_loop.py:38-57`; live
`merge/wanees/main_loop.py:38-57` is the same contract minus the merge-next hooks):

```python
# input:  SessionContext(user_id, session_id, locale="ar")  (wanees/isolation.py:19-22)
#         text: str
# output (success): {"status": "ok", "reply": "<Arabic reply text>", "wall_ms": <int>}
# output (isolation block): {"status": "blocked", "reply": "<no-info text>"}
# output (error): {"status": "error", "reply": "<generic Arabic error text>"}
```

The call blocks until routing finishes: memory recall → intent routing → gated tools
→ optional Hermes delegation → reply. Heavy delegation can take up to
`DELEGATE_TIMEOUT_SECONDS = 600` (`merge/wanees/config.py:64`). There is no job id,
no async handle, and no partial-result channel — a caller either waits for the dict
or doesn't get an answer.

What the response contains:

- **`reply`** — the full user-facing Arabic text. Everything user-visible is folded
  into this one string:
  - a parked approval is rendered as text by `gate.parked_reply(card)` — action,
    reason, and card id inline, asking the user to say «موافق» or «لأ»
    (`merge-next/wanees/gate.py:368-371`);
  - in merge-next, a turn whose text is a card decision («موافق»/«لأ», optionally
    naming an `appr-…` id) is intercepted before routing and the reply describes what
    actually executed (`merge-next/wanees/main_loop.py:60-70`,
    `merge-next/wanees/card_replies.py:1-27`);
  - proactive outbox deliveries are appended to the reply (`"\n\n📬 " + …`,
    `main_loop.py:42-45`).
- **`status`** — `ok` / `blocked` / `error` only. No structured card objects, no
  memory facts, no tool events are returned. Memory influences the reply text (top
  recalled fact is quoted as «من اللي فاكره عنك: …», `main_loop.py:161-163`) but facts
  are never exposed in the turn result.
- **`wall_ms`** — present on success only.

### 3.2 The hub wrapper (slice 5) — submit + run, still in-process

`wanees/hub.py` models the phone protocol but is library code, not a server:

1. **Submit** — `submit_task(ctx, text, device_id, new_conversation=False)`
   (`merge/wanees/hub.py:35-48`) returns the task envelope and audits
   `hub.task-received`. Nothing is queued or persisted:

   ```json
   {"task_id": "hub-<12 hex>", "user_id": "…", "session_id": "…", "device_id": "…",
    "text": "…", "new_conversation": false, "submitted_at": 0.0, "status": "received"}
   ```

   Oversize text (>1 MiB, `FRAME_LIMIT_BYTES`) →
   `{"status": "error", "error": "too_large", "note": "…"}`.

2. **Run** — `run_task(ctx, task, turn_fn)` (`merge/wanees/hub.py:51-72`) calls
   `turn_fn(ctx, task["text"])` **synchronously** and returns the finished result with
   the event frames collected along the way:

   ```json
   {"task_id": "hub-…", "status": "done", "reply": "<reply text>",
    "events": [{"stage": "text", "task_id": "…", "text": "بشغّل المهمة…"},
               {"stage": "result", "task_id": "…", "text": "<reply text>"}],
    "wall_ms": 0}
   ```

   On exception: `{"task_id", "status": "error", "events": […, {"stage": "error", "error": "…"}], "wall_ms"}`.
   Note: `run_task` expects `turn_fn` to return the reply **string** (the slice-5
   proof passes a fake returning a string, `merge/tests/test_slice5.py:36-40`);
   `WaneesLoop.turn` returns a dict, so an HTTP adapter must unwrap `["reply"]`
   (and decide how to surface `status: blocked|error`). The hub docstring's
   `tool` / `tool_result` / `approval` frames are **not emitted by the current code**
   — only `text`, `result`, and `error` stages exist (`hub.py:55-70`).
   `check_rate(frames, bytes, window)` implements the 60 frames/s + 8 MB/s contract
   as a pure function (`hub.py:75-83`); nothing calls it on a live path.

3. **Authenticated submit (merge-next only)** —
   `submit_task_authenticated(token, text, device_id_claimed=None, new_conversation=False)`
   (`merge-next/wanees/hub.py:82-114`) is the device edge: it resolves the bearer
   token via `pairing.authenticate_bearer`, rejects a claimed `device_id` that
   differs from the token's device, builds
   `SessionContext(user_id=<token user>, session_id="dev-<device_id>")`, and returns
   the `submit_task` envelope. Auth failure →
   `{"status": "error", "error": "unauthorized", "http_status": 401}` — the
   `http_status` key is explicitly meant for a future HTTP route to map onto the
   response (`hub.py:97-99`). **No HTTP route calls this function today** — its only
   callers are `merge-next/tests/test_next_pairing.py` and
   `merge-next/proofs/run_pairing_next.py:122-208`.

### 3.3 How turns arrive over HTTP today (WhatsApp only — fire-and-forget)

`POST /webhook` (`:3102`) is the sole HTTP turn ingress, and it is **not**
request/response: the handler validates the signature, answers `200` with an empty
body immediately, and runs the turn in a background thread
(`merge/whatsapp/webhook_server.py:81-90,159-166`). The adapter builds
`SessionContext(user_id="wa-<sender>", session_id="wa-<sender>-<message id>")` —
a fresh session per message — calls `loop.turn()`, and sends `result["reply"]` back
through the WhatsApp Cloud API (`merge/whatsapp/adapter.py:107-128,130-142`). The
HTTP caller (Meta) never sees the reply. Telegram is the same shape via outbound
polling (`merge/telegram/poll_server.py:72-115`).

**Client-design consequence:** an Android client cannot reuse the webhook pattern
(no Meta payload, no Cloud-API callback). The flip must add a device turn route.
The existing code supports two honest shapes, and the choice is a server decision
the app should not guess:

- **Synchronous:** `POST` turn → block → `200 {"status","reply","wall_ms"}` (+ hub
  `events` if wrapped via `run_task`). Simple, but the client must tolerate
  multi-minute waits (delegate timeout 600 s) and tunnel/proxy idle timeouts.
- **Submit + poll:** `POST` → `{"task_id","status":"received"}`, then
  `GET` task → result. Requires new server-side task persistence — `submit_task`
  currently stores nothing, so the `task_id` is not retrievable after the call.

---

## 4. Pairing flow (merge-next only)

Module: `merge-next/wanees/pairing.py`. Store: SQLite `data/pairing.db`
(tables `pairing_codes`, `devices`), created on demand; only SHA-256 hashes of
codes and tokens are stored (`pairing.py:63-94`). The store path follows
`config.DATA_DIR` dynamically, which merge-next lets proofs override with the env
name `WANEES_DATA_DIR` (`merge-next/wanees/config.py:14-16`).

### 4.1 Steps

1. **Owner logs in to the dashboard** (`POST /login`, cookie session — §1.3).
   Pairing-code creation and device revocation sit behind this session.
2. **Create a code** — `POST /api/pair/start` with cookie,
   body `{"device_name": "S26 Ultra"}` (optional). The server mints for
   `config.OWNER_USER_ID` (env name `WANEES_OWNER_USER_ID`,
   `merge-next/wanees/config.py:94`) — the request cannot name another user.
   Response `200`:

   ```json
   {"ok": true, "code": "<8 chars>", "expires_at": 1765000000.0, "user_id": "…"}
   ```

   Code properties (`pairing.py:47-52,108-148`): 8 characters from the unambiguous
   alphabet `ABCDEFGHJKMNPQRSTUVWXYZ23456789` (31 symbols, no `0/O/1/I/L`),
   single-use, default TTL **600 s** (`expires_at` is epoch seconds, float), at most
   **5 active codes per user** (creating a 6th invalidates the oldest). Only the
   SHA-256 hash is stored; the plaintext is returned once for display.
3. **Device redeems** — `POST /api/pair/redeem`, **no auth header**,
   body `{"code": "<as typed>", "device_name": "S26 Ultra"}` (`device_name`
   optional; falls back to the name hint stored with the code). The code is
   normalized before lookup — uppercased, non-alphanumerics stripped — so
   `abcd-efgh` and `ABCDEFGH` are equivalent (`pairing.py:96-99`). Redemption is
   atomic and single-use (`pairing.py:151-204`). Response `200`:

   ```json
   {"ok": true, "token": "<token_urlsafe(32), ~43 chars>", "device_id": "dev-<12 hex>", "user_id": "…"}
   ```

   The token is shown **exactly once**; only its SHA-256 hash is stored. Every
   failure (unknown / used / expired / empty) returns the same
   `401 {"ok": false, "error": "invalid pairing code"}` so the endpoint is not a
   code-existence oracle (`pairing.py:57,151-204`;
   `merge-next/dashboard/server.py:621-622`).
4. **Device calls with the token** — header `Authorization: Bearer <token>`
   (scheme matched case-insensitively, token stripped —
   `merge-next/dashboard/server.py:572-574`). Validation
   (`pairing.authenticate_bearer`, `pairing.py:207-237`): SHA-256 the presented
   token, look up `devices.token_hash`, `hmac.compare_digest` against the stored
   hash, reject revoked rows, update `last_seen` on success. Returns
   `{"user_id", "device_id", "device_name"}` or `None`. The identity from the token
   is authoritative everywhere it is used — e.g. `hub.submit_task_authenticated`
   rejects a mismatched claimed `device_id` with 401
   (`merge-next/wanees/hub.py:101-110`).
5. **Verify pairing** — `GET /api/device/status` with the bearer header →
   `200 {"ok": true, "user_id", "device_id", "device_name"}` (§2.1). This is
   currently the only bearer-authenticated route, so it doubles as the app's
   "am I paired?" probe.
6. **Revoke** — owner `POST /api/device/revoke` (cookie) with
   `{"device_id": "dev-…"}` → `200 {"ok": true}` / `404`. Revocation is
   owner-scoped and takes effect on the next authentication
   (`pairing.py:240-265`). There is no HTTP route to list devices
   (`pairing.list_devices` is in-process only), so the app/owner UI cannot
   enumerate `device_id`s over HTTP today — the `device_id` from the redeem
   response must be kept by the client.

Audit events (`pairing.code-created`, `pairing.device-paired`,
`pairing.redeem-failed`, `pairing.device-revoked`) carry ids only, never code or
token values (`pairing.py:33-36,147,199-203`).

### 4.2 Dev / manual token-mint paths

- **No env-var token, no CLI subcommand, no test backdoor** mints a device token.
  `wanees/run.py` has no pairing command; no `WANEES_*` env name carries a device
  credential.
- The supported dev path is the module API itself, exactly as the proof and tests
  use it (`merge-next/proofs/run_pairing_next.py:101-107`,
  `merge-next/tests/test_next_pairing.py:54-55`):

  ```python
  from wanees import pairing
  created = pairing.create_pairing_code("<user_id>", "<device name>")
  redeemed = pairing.redeem_pairing_code(created["code"], "<device name>")
  # redeemed == {"token": …, "device_id": "dev-…", "user_id": …}
  ```

  Run it from `merge-next/` against the intended `config.DATA_DIR` (set env name
  `WANEES_DATA_DIR` to isolate a throwaway store, as the proof runner does by
  patching `config.DATA_DIR` to a temp dir). A token minted against a temp
  `pairing.db` will not authenticate against the live dashboard's store.
- The end-to-end HTTP path for manual testing is: dashboard cookie login →
  `POST /api/pair/start` → `POST /api/pair/redeem` → `GET /api/device/status`
  with the returned bearer token. All four routes exist only in merge-next and
  only on `:3101` (loopback) — see §5 for reachability.

---

## 5. Tunnel reachability verdict

### 5.1 What the tunnel exposes today

The public ingress is a localhost.run SSH tunnel:
`ssh … -R 80:127.0.0.1:3102 nokey@localhost.run`
(`merge/ingress-supervisor.sh:36`). It forwards **every path** on the public host to
the **webhook server on `:3102`** and nothing else. The watchdog keeps Meta's
callback at `<tunnel>/webhook` (`merge/ingress-watchdog.sh:201-215`;
`merge/data/ingress-watchdog.json` records `tunnel_url` =
`https://example-tunnel.invalid`, `forwards_to: 127.0.0.1:3102`).

Therefore, through `https://example-tunnel.invalid` today (and after a
merge-next flip that changes nothing about ingress):

| Request | Result |
|---|---|
| `GET /health` | `200 {"ok": true, "door": "whatsapp"}` — webhook liveness only |
| `GET /webhook?…`, `POST /webhook` | Meta verification / Meta message ingress (signature-gated) |
| `POST /api/pair/redeem`, `POST /api/approve`, any POST ≠ `/webhook` | `404 "not found"` (webhook handler, `webhook_server.py:122-124`) |
| `GET /api/device/status`, `GET /api/status`, any other GET | `200 "wanees whatsapp webhook listener"` — the webhook catch-all banner, **not** the dashboard. A client must treat non-JSON 200s as failure. |

All device/pairing/dashboard routes live on the **dashboard process (`:3101`)**,
which binds loopback only and has no tunnel. **No device endpoint is reachable
over the public URL today.** (The webhook module docstring still mentions a
Cloudflare tunnel / `wanees.onegym.dpdns.org` — stale; the scripts and watchdog
state above are the live ingress.)

### 5.2 What the flip must change for the app to reach device endpoints

1. **Expose the device surface publicly.** One of:
   - a second tunnel forwarding to `:3101` (separate public hostname), or
   - a reverse proxy / merged handler that routes device paths to the dashboard
     handler while `/webhook` + `/health` stay on the webhook handler, or
   - moving the device routes onto the `:3102` server (not recommended: it mixes
     the Meta-signature surface with bearer auth).
   Whichever is chosen, the app needs **one stable base URL**; the free
   localhost.run hostname rotates and the watchdog only re-registers Meta's
   `/webhook` callback — an app hardcoded to today's hostname will break on
   rotation. A durable ingress (stable hostname) or a configurable base URL in
   the app is required.
2. **Do not expose the raw dashboard.** If `:3101` is tunneled as-is, the public
   internet gains `/login`, `/setup`, `/api/status` (all users' cards, costs,
   audit), and cookie-gated approve/deny. The flip should expose an allowlist
   (the device routes) or a device-only server, keeping the ops panel
   loopback-only.
3. **Add the missing device routes** (§2.5) — the flip alone does not create them:
   - turn submission (wrapping `hub.submit_task_authenticated` + `run_task` with
     a `turn_fn` that unwraps `WaneesLoop.turn`'s dict), with an explicit
     sync-vs-poll contract (§3.3);
   - bearer-scoped card list + approve/deny (scope by token `user_id`, decide as
     that user; on approve, merge-next's `card_execution.execute_card` already
     provides exactly-once execution + an `execution` result to return);
   - memory recall (`memory.recall` under the token's `SessionContext`);
   - device list for the owner UI (`pairing.list_devices`);
   - a device-API health route that proves the **device** surface is up
     (`GET /api/device/status` with a token already works as an authenticated
     probe once reachable).
4. **Repoint the units and scripts.** merge-next's systemd copies and the ingress
   scripts still reference the live tree (`merge-next/systemd/*.service:12`,
   `merge/ingress-supervisor.sh:10` `V1=.../merge`,
   `merge/ingress-watchdog.sh` `V1=.../merge`). The flip must point
   `WorkingDirectory`/`ExecStart`/`V1` at `merge-next/` (or move merge-next into
   place) and restart all three services, or the public surface will keep
   serving live-tree code without pairing.
5. **Keep `/webhook` intact.** Meta's callback must remain
   `<public>/webhook` → `:3102` with signature verification; any proxy merge
   must preserve the raw body for the HMAC check
   (`merge/whatsapp/adapter.py:97-105`).

### 5.3 What works today vs after the flip (client planning summary)

| Capability | Today (live `merge/`, public URL) | Today (loopback only) | After merge-next flip **with §5.2 done** |
|---|---|---|---|
| Health probe | ✅ `GET /health` (webhook only) | ✅ | ✅ |
| Pairing (create/redeem/status/revoke) | ❌ | ❌ (no pairing code in live tree) | ✅ |
| Chat turn from the app | ❌ | ❌ (no HTTP route in either tree) | ✅ only if the turn route is added (§5.2.3) |
| Card list / approve / deny from the app | ❌ | ⚠️ cookie-only via dashboard `:3101` (owner panel semantics, unscoped list) | ✅ only if bearer card routes are added |
| Memory recall from the app | ❌ | ❌ | ✅ only if the recall route is added |
| WhatsApp/Telegram chat | ✅ (unchanged by the app) | ✅ | ✅ |

---

## 6. Quick reference for the client implementer

- **Base URL:** must be configurable; today's tunnel hostname rotates. Device
  routes will live on the dashboard surface (`:3101` handler) unless the flip
  chooses otherwise (§5.2.1).
- **Pairing UX:** owner opens dashboard → `POST /api/pair/start` → 8-char code
  (10 min TTL) → app `POST /api/pair/redeem {"code","device_name"}` → store
  `token` + `device_id` securely (token is shown once; losing it means re-pair).
- **Auth header:** `Authorization: Bearer <token>` on every device call.
  `401 {"ok":false,"error":"unauthorized"}` = token missing/unknown/revoked →
  send the user back to pairing.
- **JSON conventions:** success bodies carry `"ok": true`; errors carry
  `"ok": false, "error": "<message>"`. Dashboard JSON is pretty-printed with
  `ensure_ascii=False` (Arabic text arrives as UTF-8, not `\uXXXX` escapes).
  Webhook errors are plain text — never parse `:3102` error bodies as JSON.
- **Turns are slow:** a turn may run a Hermes delegation bounded at 600 s
  (`DELEGATE_TIMEOUT_SECONDS`). Set client read timeouts accordingly, or use
  the submit+poll contract if the flip adds one.
- **Cards:** treat `reply` text as display-only; card ids (`appr-<12 hex>`)
  appear inside parked-reply text today, but the app should use structured
  card JSON from the (to-be-added) bearer card routes, and must handle
  `expired`/`refused` outcomes — a late approval never executes (merge-next F4,
  ≤900 s user-card validity).
- **Sessions:** device turns run under `session_id = "dev-<device_id>"` with the
  token's `user_id` (`merge-next/wanees/hub.py:111-112`); the app never sends a
  `user_id` — identity comes from the token alone.

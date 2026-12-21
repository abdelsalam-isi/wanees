# Wanees cloud relay (Slice 2)

Our own instance of the upstream relay (`nanomuse_cloud` 0.31.1,
FastAPI + SQLite, GPL-3.0; source in `~/workspace/wanees-app/cloud/`).
The Wanees app signs in here instead of nanoMuse's cloud: e-mail code
sign-in issuing `nm_` keys, the `/v1/hub` device WebSocket, an
OpenAI-shaped model proxy, conversation sync, and the operator admin
API at `/v1/admin/*` (console at `/app/`).

## Layout

- `run-relay.sh` — launcher: loads `relay.env`, builds `CLOUD_MODELS`
  from `models.json`, execs the relay on `127.0.0.1:3201`.
- `relay.env` (600) — secrets and settings. Never print values.
- `models.json` — the admin-editable model menu (see below).
- `data/cloud.db` — SQLite store (accounts, keys, hub devices, sync).
- `data/relay-server.log` — service log. Sign-in codes from the log
  sender appear here (see Sender status).
- `systemd/wanees-relay.service` — canonical unit; `relay-watchdog.sh`
  reinstalls it after a VM replacement wipes `/etc`.
- `relay-supervisor.sh` / `relay-watchdog.sh` — second localhost.run
  tunnel (forward to 3201), public `/healthz` probe, pointer publish
  to `E:/og/barnda/public/wanees-relay.txt` on the gym case
  (public: `https://barnda.onegym.dpdns.org/wanees-relay.txt`).
  Runtime cron `wanees-relay-watchdog` runs the watchdog every 2 min.
- Proof scripts: `auth-proof.py`, `chat-proof.py`, `hub-proof.py`
  (the hub proof contains the Slice 2 stub brain; the merged kernel
  replaces it in Slice 3).

## Admin model control

The model menu the app sees is `models.json` (a `CLOUD_MODELS` list:
`id`, `name`, `upstream`, `input_modalities`, `for` lanes,
`recommended`/`recommended_for`, capacities, prices). To change the
models the owner offers:

1. Edit `models.json`.
2. `systemctl restart wanees-relay`.

Exactly one chat model should be recommended for the `chat` lane and
one for `gui`. The upstream provider is OpenRouter
(`UPSTREAM_BASE=https://openrouter.ai/api/v1`, key wired from the
kernel env as `UPSTREAM_KEY` in `relay.env`). Members (the owner
account is unlimited) may also name any provider model id directly.
Account-level admin (unlimited flag, disable, credits, switches,
health) goes through the upstream admin API with the
`X-Admin-Token` header (token in `relay.env` as `CLOUD_ADMIN_TOKEN`)
or the console at `<relay-url>/app/`.

Voice is not relay-side: Gemini Live (`gemini-3.8-live`) already runs
in the kernel; the relay model pool is chat models only.

## Sender status (honest)

`CODE_SENDER=log` — the dev log sender is LIVE. Sign-in codes are
written to `data/relay-server.log` on this server; no e-mail is sent.
There are no SMTP credentials on this VM, and the Gmail connector is
an agent-side tool, not a service credential, so a real e-mail sender
is NOT wired yet. To go live for real users: set `CODE_SENDER=smtp`
plus `SMTP_HOST/SMTP_PORT/SMTP_USER/SMTP_PASSWORD/SMTP_FROM` in
`relay.env` (needs a mailbox/app-password or a transactional
provider account from the owner), then restart the relay. Until then,
sign-in works end to end but the code must be read from the server
log — fine for owner proof, not for public users.

## Access policy

Private relay: `SIGNUP_OPEN=0`, `ALLOWED_IDENTIFIERS=owner@example.com`.
Only the owner address can request a code; anyone else gets
`403 not_invited`. The owner account exists and is unlimited.
Turn recording is off (`RECORD_TURNS=0`) and contribute defaults off;
conversation sync stores the user's own synced text on this server
(that is how cross-device sync works).

## Operations

- Health: `curl http://127.0.0.1:3201/healthz` and the public URL in
  `data/relay-tunnel-url.txt`.
- State: `data/relay-watchdog.json` (`in_sync` when healthy).
- The tunnel URL rotates (localhost.run free tier); the watchdog
  republishes `wanees-relay.txt` within 2 minutes. The app's
  "Use a different server" field takes the current URL until
  Slice 1/3 wires pointer auto-discovery into the rebranded app.
- The WhatsApp tunnel (3102) and this tunnel (3201) match ssh
  processes by forward port; never loosen those pgrep patterns.

## ngrok static domain — evaluated 2026-12-02, blocked on free plan

Goal was moving the public path to ngrok's free static dev domain
(`example-tunnel.invalid`) to kill the localhost.run
rotation + ~1.7s/request overhead (measured 2 Dec: healthz median
1.741s via localhost.run vs 0.002s local). It cannot run from this VM
on the free plan, proven three ways:

- All VM egress must go through the proxy at 198.19.0.1:3128. The
  ngrok agent reaching auth through an explicit proxy CONNECT was
  rejected: HTTP proxy = Pay-as-you-go feature (`ERR_NGROK_9009`);
  SOCKS5 = not authorized on this account (`ERR_NGROK_9010`). Both
  reached ngrok's auth in ~2s, so the transport itself is fine.
- Direct dial (no proxy declared) establishes a session that dies on
  heartbeat timeout at ~25s, every time: non-proxied egress is
  transparently intercepted and mangles the agent's mux protocol.
- Hiding the proxy from the agent (local CONNECT forwarder) was NOT
  done: it would bypass ngrok's plan gate and risk the account.

Staged but disabled, ready if the plan is upgraded: agent binary
`~/workspace/tools/ngrok` (3.39.13, from ngrok's S3 apt repo —
`bin.equinox.io` is proxy-blocked), `ngrok.yml` (600, authtoken +
proxy_url), `systemd/wanees-relay-ngrok.service` (installed, disabled),
`socks5-bridge.py` (test bridge, not running). To activate on a paid
plan: enable+start `wanees-relay-ngrok`, verify public healthz, then
teach `relay-watchdog.sh` to prefer the ngrok URL and keep
localhost.run as fallback. Until then localhost.run + watchdog remain
the public path, unchanged.

## zrok stable path — staged 2026-12-02, blocked on owner password step

Owner chose zrok free (reserved name = stable URL) after ngrok free
proved unusable. Findings while staging:

- The egress MITM proxy hangs on HTTP/1.1 keep-alive POSTs to
  `api-v2.zrok.io` (request sent, response never arrives; proven with
  curl: GETs fine, POST hangs, `Connection: close` answers in ~1.1s).
  Go clients (zrok CLI) hit the same hang. Workaround in place:
  `zrok-setup/reframe-proxy.py` (systemd `wanees-zrok-reframe`,
  127.0.0.1:8899) — zrok processes use it as HTTPS_PROXY with
  `SSL_CERT_FILE=zrok-setup/certs/bundle.pem`; it rewrites API
  requests to `Connection: close` and blind-relays everything else
  (Ziti edge connections pass through untouched for honest testing).
- Invite sent to owner@example.com (API 201). zrok v2 registration is
  NOT token-by-email: the email link (`api-v2.zrok.io/register/<tok>`)
  opens a console page that requires setting an account PASSWORD,
  then returns the account token. Passwords are the owner's call
  (standing carve-out), so registration stops here until the owner
  sets it. Two invite emails exist; either link works.
- Staged and ready: zrok v2.0.11 (`~/workspace/tools/zrok`), reframe
  proxy service (active), share launcher `zrok-setup/zrok-share.sh`,
  unit `systemd/wanees-relay-zrok.service` (installed, not started),
  and `zrok-setup/finish-setup.sh` — once the account token is in
  `zrok-setup/.zrok-token` (0600) it enables the environment, creates
  the reserved name `wanees-relay`, starts the share, proves public
  healthz + latency + stranger-403, patches `relay-watchdog.sh` to
  prefer zrok (localhost.run fallback, original backed up to
  `relay-watchdog.sh.pre-zrok`), publishes the pointer, and runs the
  discovery e2e. It stops before touching the pointer if the Ziti
  edge cannot traverse the egress MITM (mTLS vs MITM is the open
  question; only a live share can answer it).
- Until then: localhost.run + watchdog remain the public path,
  unchanged. Guaranteed fallback if zrok's edge fails: localhost.run
  stable domain ($9/mo, same proven SSH transport).

## zrok stable address — LIVE (2026-12-02 ~16:44 UTC)
- Fixed public address: https://example-tunnel.invalid (reserved name `wanees-relay`, namespace public).
- Pointer (barnda.onegym.dpdns.org/wanees-relay.txt) serves the zrok URL; watchdog prefers zrok, localhost.run is fallback (original watchdog backed up as relay-watchdog.sh.pre-zrok).
- Proofs: public healthz 200 ×3, stranger auth 403 via zrok and via pointer discovery, watchdog IN SYNC on rerun, WhatsApp ingress untouched/in_sync.
- Latency (healthz, this VM): zrok median ~1.2–1.6s, localhost.run ~0.96s, local 0.002s. zrok is a bit slower per request but the address never rotates.
- Setup obstacles fixed en route: (1) reframe unit was not installed — installed+enabled; (2) finish script's enable guard trusted `zrok status` exit code (0 even with no env) — now checks environment.json; (3) POST /api/v2/enable via reframe got upstream EOF (egress kills slow/large responses) — enable completed via curl through egress (201) and the response replayed to the CLI locally so it wrote its own env files; (4) reframe blind-relay dropped bytes after the egress CONNECT headers (TLS ServerHello) — leftover forwarding added, Ziti edge mTLS then worked; (5) stale shares from failed attempts held the name — deleted via unshare.
- Known watch item: many Ziti edge routers time out from this VM; the SDK holds one working router connection. If it drops, the 2-min watchdog probes zrok, restarts the share, and falls back to localhost.run meanwhile.

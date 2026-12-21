# Slice 2 proof — Wanees own cloud relay

Date: 2026-12-02 ~00:36 EET. Relay: upstream `nanomuse_cloud` 0.31.1
(FastAPI + SQLite) deployed as our instance in `~/workspace/wanees-relay/`,
loopback `127.0.0.1:3201`, systemd unit `wanees-relay`, public via a
second localhost.run tunnel. All proofs below ran against the PUBLIC
tunnel URL unless noted. No secret values in this file (key prefixes
only). Proof keys were revoked at the end of the hub proof.

Current relay URL at proof time: `https://example-tunnel.invalid`
(rotates; live value is always in `data/relay-tunnel-url.txt` and the
gym-case pointer `https://barnda.onegym.dpdns.org/wanees-relay.txt`).

## 1. Health (local + public)

```
$ curl http://127.0.0.1:3201/healthz
{"ok":true,"version":"0.31.1","models":["nvidia/nemotron-3-ultra-550b-a55b:free","nvidia/nemotron-3.5-super-vl:free","google/gemma-4-31b-it:free","openrouter/free"],"paused":[]}
$ curl https://example-tunnel.invalid/healthz
{"ok":true,"version":"0.31.1","models":[...same...],"paused":[]}
```

Note: the app contract health path is `/healthz` (the app's
"Use a different server" check reads `ok`, `version`, `models` there).

## 2. Auth round trip (public) — `auth-proof.py`

```
GET /healthz -> 200 {"ok":true,"version":"0.31.1",...}
POST /v1/auth/code -> 204 (expect 204)
code extracted from relay log (log sender): ******
POST /v1/auth/verify -> 200
api_key issued: prefix=nm_OSHK6iO... created=True
account: id=7a2793ac-f683-4dbc-8072-d1816a3aef53 hint=3b***@gmail.com channel=email member=True
GET /v1/me -> 200 models=4 spend_unlimited=True
POST /v1/admin/unlimited -> 204
GET /v1/me after admin -> member=True unlimited=True
GET /v1/models -> 200 [menu 4 models + member catalog...]
```

Sender: `CODE_SENDER=log` (dev log sender LIVE; code read from
`data/relay-server.log` line `verification code for 3b***@gmail.com
(email): ******`). No SMTP credentials exist on this VM; real e-mail
delivery is NOT wired — see `~/workspace/wanees-relay/README.md`.

Private-relay refusal (stranger address):

```
$ curl -X POST $URL/v1/auth/code -d '{"identifier":"stranger@example.com"}'
{"error":{"message":"This relay is private; that address is not on its list","type":"nanomuse_cloud","code":"not_invited"}}
code=403
```

## 3. Model pool chat (public) — `chat-proof.py`

```
POST /v1/chat/completions model=openrouter/free -> 200 reply='WANEES-RELAY-OK' usage={prompt_tokens: 36, completion_tokens: 42, cost: 0, ...}
streaming chat -> status=200 chunks=156 done=True text='There are **3** numbers: 1, 2, and 3.'
CHAT PROOF PASS
```

Upstream: OpenRouter (`UPSTREAM_BASE=https://openrouter.ai/api/v1`),
key wired from the kernel env (name `OPENROUTER_API_KEY` →
`UPSTREAM_KEY` in `relay.env`, 600). Menu in `models.json`
(admin-editable; restart applies). Free-tier flakes observed and
handled honestly: `nemotron-3-ultra:free` once disconnected
mid-request; the router model answered. Gemini voice stays
kernel-side (`gemini-3.8-live`, already live); the relay pool is
chat models.

## 4. Hub WebSocket (public wss) — `hub-proof.py`

Stub brain device (`brain-stub-01`, computer; actions
info/task/task.status/approve/stop) + phone simulator
(`phone-proof01`). The stub is proof-only; Slice 3 joins the merged
kernel as the brain.

```
brain session key minted: prefix=nm_vlbBDVR...
brain welcome: device_id=brain-stub-01 frame_limit=16777216
phone welcome: device_id=phone-proof01 devices=['phone-proof01', 'brain-stub-01']
brain received call action=task id=proof-task-1 from=phone-proof01
task frames received: events=['thinking', 'text'] result_ok=True text='WANEES-HUB-OK'
brain received call action=task.status id=proof-status-1 from=phone-proof01
task.status -> state=completed
approval push received: stage=approval from=brain-stub-01
brain received call action=approve id=proof-approve-1 from=phone-proof01
approve -> status=approved
brain received call action=stop id=proof-stop-1 from=phone-proof01
stop -> stopped=True
sign-out phone key -> 204
sign-out brain key -> 204
revoked phone key /v1/me -> 401 (expect 401)
HUB PROOF PASS
```

Frames proven: hello→welcome (with device list), call{task}→
event{thinking}→event{text}→result, call{task.status}, approval
push (id-less event) → call{approve} → result, call{stop}.

## 5. Pointer on the gym case

```
$ curl https://barnda.onegym.dpdns.org/wanees-relay.txt
https://example-tunnel.invalid
$ ssh ... Rayan1@ssh.onegym.dpdns.org "type E:\og\barnda\public\wanees-relay.txt"
https://example-tunnel.invalid
```

Published by `relay-watchdog.sh` via the same scp/cloudflared pattern
as `wanees-url.txt`, separate file + separate cache.

## 6. Tunnel rotation self-heal (observed live)

During the proof the tunnel rotated server-side
(`2b980c828df816` → 502 `no tunnel`). One `relay-watchdog.sh` run:

```
tunnel already running pid=11844 url=https://example-tunnel.invalid
public_probe=200 url=https://example-tunnel.invalid
pointer published: https://example-tunnel.invalid
IN SYNC — relay healthy, tunnel public, pointer current
```

Runtime cron `wanees-relay-watchdog` (every 2 min) now does this
continuously, silent while `in_sync`.

## 7. Service restart survival

```
$ systemctl restart wanees-relay; systemctl is-active wanees-relay
active
$ curl http://127.0.0.1:3201/healthz   -> 200 {"ok":true,...}
$ curl $PUBLIC/healthz                 -> 200 {"ok":true,...}
$ relay-watchdog.sh                    -> IN SYNC
```

Final state (`data/relay-watchdog.json`): `status: in_sync`,
relay `pid=13035 /healthz=200`, published == tunnel URL.
WhatsApp stack untouched and `in_sync` throughout (its watchdog
pgrep patterns were tightened to the 3102 forward so the two
tunnels can never be confused; backups `*.bak-slice2` kept).

## Stubbed / not yet real (plainly)

- Code sender: log (dev) sender only. No e-mail is sent. Real
  delivery needs SMTP credentials from the owner.
- Hub brain: stub device in the proof script only. Kernel
  integration (real tasks, approvals, memory sync) is Slice 3.
- The app still needs the relay URL entered via "Use a different
  server" until the rebranded app reads the pointer automatically
  (Slice 1/3 wiring). Pointer is published and current.
- localhost.run free tier: rotations + burst throttling apply to
  this tunnel too; the 2-minute watchdog + pointer absorb rotation,
  not sustained throttling. Durable ingress remains the standing
  open decision.
- Turn recording off (`RECORD_TURNS=0`); conversation sync on.
  Media generation retired upstream (410) and no image/video
  models are on the menu.

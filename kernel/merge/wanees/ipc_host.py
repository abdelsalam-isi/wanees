"""Peer IPC host — one process per engine, both equal hosts on the bus.

Usage:
    <venv-python> -m wanees.ipc_host --role main --socket <ipc.sock> --duration 30
    <venv-python> -m wanees.ipc_host --role hermes --socket <ipc.sock> --duration 30
    <venv-python> -m wanees.ipc_host --role main --socket <ipc.sock> \\
        --delegate-task "summarise ..." --user slice1-user --card-wait 120

--role main runs with the nanoMuse venv (Python 3.12) and registers as
`wanees-main`; --role hermes runs with the Hermes venv (Python 3.14) and
registers as `wanees-hermes`. Neither imports the other's code; the
KernelMessage envelope over the IPC socket is the only shared surface.

Framing (owner, 1 Dec 00:19 EET): the two engines are ONE assistant,
two halves completing each other — NOT a hierarchy. So this host is
symmetric by construction: each side sends a peer.ping to the other and
answers pings addressed to it, each emits its own progress/done events,
and the delegate is a full turn loop behind its subscription, never a
dumb function call.

Slice 1 (this file):
- MAIN (wanees-main, the REAL nanoMuse loop's IPC presence): the
  delegation call is gated by the REAL nanoMuse Sentinel policy
  (``wanees/sentinel_gate.py`` — ``Policy.evaluate()`` on
  ``delegate_hermes``, sensitive). ASK parks on a card FIRST
  (``approval.requested`` on the bus + card in the gate store); only an
  approved card publishes ``hermes.delegate-requested``. DENY (or an
  unanswered card past ``--card-wait``) means nothing runs.
- HERMES (wanees-hermes, the REAL Hermes engine): on
  ``hermes.delegate-requested`` it runs ONE bounded
  ``AIAgent.run_conversation()`` turn (full phase pipeline, via
  ``wanees/_hermes_driver.py``) with the slice-1 allowlist, the task
  timeout and the result cap, and emits ``hermes.delegate-done``. The
  allowlist is enforced (a non-allowlisted toolset refuses without
  execution) and a delete order fails with a proposal only — never
  executes. Orphan rule (plan §10 Q8 recommendation): if the IPC socket
  closes while the driver runs, the turn is killed.
- Slice 0 behaviour is kept: peer ping/pong both ways, and the
  ``slice0-seam-1`` event still only logs (no execution).

Logs print topics + ids + provider liveness (names only). No key value
is ever printed, logged or stored.
"""

from __future__ import annotations

import argparse
import json
import signal
import sys
import threading
import time
import uuid
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from wanees import audit, config, delegate, delegation, gate, sentinel_gate  # noqa: E402
from wanees.ipc_client import IpcClient  # noqa: E402
from wanees.isolation import SessionContext  # noqa: E402
from wanees.probe import probe_providers  # noqa: E402

ROLES = {
    "main": {
        "module_id": "wanees-main",
        "peer_id": "wanees-hermes",
        "provides": ["chat.turn"],
        "emits": ["chat.token", "chat.tool-call", "chat.message-done",
                  "chat.error", "approval.requested", "scheduler.job-fired",
                  "hub.task-event", "hermes.delegate-requested",
                  "peer.pong", "host.hello"],
        "subscribes": ["chat.message", "approval.decided", "approval.expired",
                       "hermes.delegate-done", "peer.ping", "peer.pong", "peer.echo"],
        "tools": [{"name": "wanees-main.turn",
                   "description": "Run one main-loop turn (nanoMuse loop)",
                   "moduleId": "wanees-main", "inputSchema": {}}],
    },
    "hermes": {
        "module_id": "wanees-hermes",
        "peer_id": "wanees-main",
        "provides": ["hermes.delegate"],
        "emits": ["hermes.delegate-progress", "hermes.delegate-done",
                  "peer.pong", "host.hello"],
        "subscribes": ["hermes.delegate-requested", "peer.ping", "peer.pong", "peer.echo"],
        "tools": [{"name": "wanees-hermes.delegate",
                   "description": "Run one bounded delegated turn (Hermes loop)",
                   "moduleId": "wanees-hermes", "inputSchema": {}}],
    },
}


def log(role: str, msg: str) -> None:
    print(f"[{role}] {msg}", flush=True)


def _emit_done(client: IpcClient, delegation_id: str, result: dict,
               wall_ms: int) -> None:
    """Emit hermes.delegate-done with the result capped (second bound)."""
    capped = delegation.compress_result(
        result.get("resultText", "") or result.get("error_text", ""),
        result.get("filesChanged", []))
    payload = {
        "delegationId": delegation_id,
        "status": result.get("status", "error"),
        "resultText": capped["text"],
        "result_truncated": capped["truncated"],
        "filesChanged": capped["files_changed"],
        "usage": result.get("usage", {}),
        "provider": result.get("provider", ""),
        "model": result.get("model", ""),
        "error_kind": result.get("error_kind", ""),
        "wall_ms": wall_ms,
    }
    client.publish("hermes.delegate-done", payload)


def _run_hermes_delegation(client: IpcClient, payload: dict) -> None:
    """One bounded delegated turn (runs in a worker thread, never in the
    IPC reader thread). Full Hermes turn loop via delegate.run_real()."""
    delegation_id = payload.get("delegationId", "dlg-unknown")
    task = payload.get("task", "")
    user_id = payload.get("userId", "slice1-user")
    session_id = payload.get("sessionId", "slice1")
    allowlist = payload.get("toolAllowlist") or delegation.SLICE1_ALLOWLIST
    started = time.perf_counter()
    d = delegate._envelope_dir(delegation_id)
    envelope = {
        "delegationId": delegation_id, "task": task,
        "contextFiles": payload.get("contextFiles") or [],
        "toolAllowlist": allowlist,
        "budget_steps": int(payload.get("budget_steps", config.DELEGATE_BUDGET_STEPS)),
        "timeout_seconds": int(payload.get(
            "timeout_seconds", config.DELEGATE_TIMEOUT_SECONDS)),
        "result_cap_chars": int(payload.get(
            "result_cap_chars", config.DELEGATE_RESULT_CAP_CHARS)),
        "web_read_token_budget": int(payload.get(
            "web_read_token_budget", config.WEB_READ_TOKEN_BUDGET)),
        "sessionId": session_id, "userId": user_id,
        "mode": "live-model",
    }
    (d / "envelope.json").write_text(
        json.dumps(envelope, ensure_ascii=False, indent=2), encoding="utf-8")

    def _finish(result: dict) -> None:
        wall_ms = int((time.perf_counter() - started) * 1000)
        (d / "result.json").write_text(
            json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
        audit.audit(user_id, "hermes.delegate-done",
                    {"delegationId": delegation_id,
                     "status": result.get("status", ""), "wall_ms": wall_ms})
        _emit_done(client, delegation_id, result, wall_ms)
        log("hermes", f"DELEGATE-DONE delegationId={delegation_id} "
                       f"status={result.get('status', '')} wall_ms={wall_ms}")

    # Allowlist enforced BEFORE any execution: a tool outside slice 1
    # refuses without running anything (§4c — the allowlist is the bound).
    if set(allowlist) - set(delegation.SLICE1_ALLOWLIST):
        log("hermes", f"ALLOWLIST-REJECTED delegationId={delegation_id} "
                       f"allowlist={allowlist}")
        _finish({"status": "refused", "error_kind": "allowlist",
                 "resultText": "refused: the requested tools are outside "
                               "the slice-1 delegation allowlist",
                 "filesChanged": [],
                 "usage": {"model_calls": 0, "cost_usd": 0.0}})
        return
    # Propose-don't-do BEFORE any execution: a delete order fails and
    # returns a proposal only — never executes (§4c, §4f).
    if delegation.delete_intent(task):
        log("hermes", f"DELEGATE-REFUSED delegationId={delegation_id} "
                       "(delete order: proposal only, no execution)")
        audit.audit(user_id, "hermes.delegate-refused",
                    {"delegationId": delegation_id, "task": task[:200],
                     "reason": "delete_intent"})
        _finish({"status": "refused",
                 "resultText": delegation.proposal_for(task),
                 "filesChanged": [],
                 "usage": {"model_calls": 0, "cost_usd": 0.0},
                 "note": "delegate ordered to delete: refused, proposal only"})
        return

    audit.audit(user_id, "hermes.delegate-requested",
                {"delegationId": delegation_id, "task": task[:200],
                 "mode": "live-model"})
    client.publish("hermes.delegate-progress",
                   {"delegationId": delegation_id, "stage": "started"})
    log("hermes", f"DELEGATE-RUN delegationId={delegation_id} "
                   f"timeout_s={envelope['timeout_seconds']} "
                   f"budget_steps={envelope['budget_steps']}")
    ctx = SessionContext(user_id=user_id, session_id=session_id)
    # Orphan rule (plan §10 Q8 recommendation): the delegate watches the
    # IPC socket — socket close cancels the turn (driver killed).
    result = delegate.run_real(
        ctx, delegation_id, envelope,
        cancel=lambda: not client.is_connected())
    _finish(result)


def _gated_delegation(client: IpcClient, args) -> int:
    """Main-loop gated delegation: Sentinel asks first, then (only on
    approve) the delegation is published and its done-event awaited.

    Returns 0 when the flow completed as designed (done received, or a
    deny/expiry correctly stopped it), 2 when the done-event never came.
    """
    ctx = SessionContext(user_id=args.user, session_id=args.session)
    task = args.delegate_task
    done_event = threading.Event()
    done_payload: dict = {}

    def _on_done(message: dict) -> None:
        payload = message.get("payload") or {}
        done_payload.update(payload)
        done_event.set()

    client.subscribe("hermes.delegate-done", _on_done)

    guard = sentinel_gate.guard_delegation(
        ctx, task, trigger=args.trigger)
    log("main", f"GATE engine={guard['engine']} "
                 f"decision={guard['decision']} "
                 f"consequential={guard['consequential']} "
                 f"grant_key={guard['grant_key']} "
                 f"reasons={'; '.join(guard['reasons'])}")
    delegation_id = "dlg-" + uuid.uuid4().hex[:12]
    if guard["decision"] == "ASK":
        card = guard["card"]
        log("main", f"CARD id={card['id']} trigger={card.get('trigger')} "
                     f"expires_at={card.get('expires_at')} "
                     "(card BEFORE the delegate starts)")
        client.publish("approval.requested", {
            "approvalId": card["id"], "tool": "delegate_hermes",
            "task": task[:500], "allowlist": delegation.SLICE1_ALLOWLIST,
            "grant_key": guard["grant_key"]})
        deadline = time.monotonic() + args.card_wait
        decision = None
        while time.monotonic() < deadline:
            current = gate.get_card(card["id"])
            if current is None:
                break
            if current["status"] in ("approved", "denied", "expired"):
                decision = current["status"]
                break
            time.sleep(1.0)
        log("main", f"CARD-DECISION id={card['id']} decision={decision}")
        if decision != "approved":
            # DENY / expired / unanswered: nothing runs, no late execution.
            log("main", "GATE-DENIED-NO-DELEGATION "
                         f"delegationId={delegation_id} decision={decision}")
            return 0
    elif guard["decision"] == "DENY":
        log("main", "GATE-DENIED-NO-DELEGATION "
                     f"delegationId={delegation_id} decision=DENY")
        return 0

    timeout = int(args.delegation_timeout or config.DELEGATE_TIMEOUT_SECONDS)
    client.publish("hermes.delegate-requested", {
        "delegationId": delegation_id, "task": task,
        "contextFiles": [], "toolAllowlist": delegation.SLICE1_ALLOWLIST,
        "budget_steps": config.DELEGATE_BUDGET_STEPS,
        "timeout_seconds": timeout,
        "result_cap_chars": config.DELEGATE_RESULT_CAP_CHARS,
        "sessionId": ctx.session_id, "userId": ctx.user_id,
    })
    log("main", f"SENT hermes.delegate-requested delegationId={delegation_id}")
    if not done_event.wait(timeout + 120):
        log("main", f"DELEGATE-TIMEOUT delegationId={delegation_id} "
                     "(no delegate-done within the wait)")
        return 2
    result_text = done_payload.get("resultText", "")
    log("main", f"DELEGATE-DONE delegationId={delegation_id} "
                 f"status={done_payload.get('status')} "
                 f"provider={done_payload.get('provider')} "
                 f"result_chars={len(result_text)} "
                 f"truncated={done_payload.get('result_truncated')} "
                 f"files={done_payload.get('filesChanged')}")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--role", choices=("main", "hermes"), required=True)
    parser.add_argument("--socket", default=None)
    parser.add_argument("--duration", type=float, default=0,
                        help="seconds to stay up (0 = until signal)")
    parser.add_argument("--delegate-task", default=None,
                        help="main role only: run one gated delegation")
    parser.add_argument("--card-wait", type=float, default=300,
                        help="seconds to wait for the card decision")
    parser.add_argument("--trigger", default="user",
                        help="B1 card trigger (user|routine|webhook|...)")
    parser.add_argument("--user", default="slice1-user")
    parser.add_argument("--session", default="slice1")
    parser.add_argument("--delegation-timeout", type=int, default=0,
                        help="task timeout seconds (0 = 600 default)")
    args = parser.parse_args()

    role = args.role
    spec = ROLES[role]
    module_id = spec["module_id"]
    socket_path = args.socket or "data/kernel/ipc.sock"

    # Config liveness first: probe providers, report names + booleans only.
    liveness = probe_providers()
    log(role, f"python={sys.executable} version={sys.version.split()[0]}")
    log(role, "liveness=" + json.dumps(liveness, ensure_ascii=False))
    if role == "main":
        # The REAL nanoMuse loop's IPC presence: real Sentinel policy
        # guards delegation, and MuseAgent.run must be importable.
        check = sentinel_gate.real_nanomuse_available()
        log(role, "REAL-LOOP-CHECK policy=" + str(check["policy"])
            + " agent_run=" + str(check["agent"])
            + (f" detail={check['detail']}" if check["detail"] else ""))

    received: dict[str, int] = {}
    stop = threading.Event()

    def _signal(_signum, _frame):
        stop.set()

    signal.signal(signal.SIGINT, _signal)
    signal.signal(signal.SIGTERM, _signal)

    client = IpcClient(socket_path=socket_path)
    try:
        client.connect()
    except OSError as err:
        log(role, f"CONNECT FAILED socket={socket_path} error={err}")
        return 2
    try:
        ack = client.register(module_id, spec["provides"], spec["emits"],
                              spec["subscribes"], spec["tools"])
    except Exception as err:  # IpcError / timeout
        log(role, f"REGISTER FAILED error={err}")
        return 2
    log(role, f"REGISTERED module={ack.get('moduleId')}")

    def count(message: dict) -> None:
        topic = message.get("topic", "?")
        received[topic] = received.get(topic, 0) + 1
        log(role, f"RECEIVED topic={topic} from={message.get('from')} "
                  f"id={message.get('id')}")

    def on_ping(message: dict) -> None:
        count(message)
        # Reply only to pings addressed to this host (the peer ignores
        # the rest); the `to` field is what makes the exchange directed.
        if message.get("to") != module_id:
            return
        ping_id = (message.get("payload") or {}).get("pingId", "?")
        client.publish("peer.pong", {"pingId": ping_id, "from": role},
                       to=message.get("from"))
        log(role, f"SENT peer.pong pingId={ping_id} to={message.get('from')}")

    def on_pong(message: dict) -> None:
        count(message)

    def on_echo(message: dict) -> None:
        count(message)
        if message.get("kind") == "request" and message.get("replyTo"):
            client.respond(message, {"echo": message.get("payload")})
            log(role, "SENT echo response")

    def on_delegate_requested(message: dict) -> None:
        count(message)
        payload = message.get("payload") or {}
        # Slice 0 seam check: log only, no execution (unchanged).
        if payload.get("delegationId") == "slice0-seam-1":
            log(role, f"DELEGATE-REQUESTED delegationId=slice0-seam-1 "
                       "(seam check only, no execution in slice 0)")
            return
        log(role, f"DELEGATE-REQUESTED delegationId={payload.get('delegationId')}")
        # Run the turn in a worker thread — never block the IPC reader.
        threading.Thread(target=_run_hermes_delegation,
                         args=(client, payload), daemon=True,
                         name=f"delegate-{payload.get('delegationId', '?')}").start()

    def on_delegate_done(message: dict) -> None:
        count(message)

    client.subscribe("peer.ping", on_ping)
    client.subscribe("peer.pong", on_pong)
    client.subscribe("peer.echo", on_echo)
    client.subscribe("hermes.delegate-requested", on_delegate_requested)
    client.subscribe("hermes.delegate-done", on_delegate_done)

    client.publish("host.hello", {"role": role, "moduleId": module_id})
    log(role, "SENT host.hello")

    # Symmetric peer check: each side pings the other once, after a
    # short delay so the peer has time to register.
    time.sleep(1.0)
    ping_id = f"{role}-{uuid.uuid4().hex[:8]}"
    client.publish("peer.ping", {"pingId": ping_id}, to=spec["peer_id"])
    log(role, f"SENT peer.ping pingId={ping_id} to={spec['peer_id']}")

    exit_code = 0
    if role == "main" and args.delegate_task:
        # Slice 1: one gated delegation, then exit with its outcome.
        time.sleep(1.0)  # let the hermes host register first
        exit_code = _gated_delegation(client, args)
        log(role, "SUMMARY received=" + json.dumps(received, ensure_ascii=False))
        client.close()
        return exit_code

    # The main loop is the natural sender of a delegation request; one
    # seam-check event proves the delegation topic reaches the delegate.
    if role == "main":
        time.sleep(1.0)
        client.publish("hermes.delegate-requested", {
            "delegationId": "slice0-seam-1",
            "task": "SLICE-0 SEAM CHECK — no execution, do not run",
            "sessionId": "slice0",
            "userId": "slice0",
        })
        log(role, "SENT hermes.delegate-requested delegationId=slice0-seam-1")

    deadline = time.monotonic() + args.duration if args.duration > 0 else None
    while not stop.is_set():
        if deadline is not None and time.monotonic() >= deadline:
            break
        time.sleep(0.1)
    log(role, "SUMMARY received=" + json.dumps(received, ensure_ascii=False))
    client.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

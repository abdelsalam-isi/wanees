"""delegate_hermes — the main loop's only way to reach the Hermes engine.

Merge plan §2: the main loop emits `hermes.delegate-requested` with a task
envelope (task text + listed context files + tool allowlist + budget);
the delegate runs ONE bounded `AIAgent.run_conversation()` turn and returns
`hermes.delegate-done` (result text, files changed, usage). The delegate
never talks to the user, never touches memory.db, never spawns its own
subagents (delegate_task excluded from its allowlist), and its workspace
is the calling user's sandboxed dir.

Thin-slice reality (updated 2026-11-30, live phase): the owner's provider
key is wired in v1/.env (NAME only in code/logs — the value is never read
into a log line). `run_real()` spawns the Hermes venv subprocess with the
task envelope and the key passed via environment only; `delegate_hermes`
routes to it whenever `config.provider_configured()` finds a key.
The local executor remains the fallback when no key is configured.
"""
from __future__ import annotations

import json
import os
import subprocess
import time
import uuid
from pathlib import Path

from . import audit, config, delegation, gate, isolation, tools
from .isolation import SessionContext

# Live-model routing (2026-11-30): NVIDIA direct first (the batch-working
# key), OpenRouter free Nemotron as the one fallback. Model ids are the ones
# proven in the v5 trials (keys-probe-20261126.md).
LIVE_PROVIDER = "nvidia"
LIVE_MODEL = "nvidia/nemotron-3-ultra-550b-a55b"
FALLBACK_PROVIDER = "openrouter"
FALLBACK_MODEL = "nvidia/nemotron-3-ultra-550b-a55b:free"
RUN_REAL_TIMEOUT_SECONDS = config.DELEGATE_TIMEOUT_SECONDS  # 10 min, plan §10 Q8
_DRIVER = Path(__file__).resolve().parent / "_hermes_driver.py"

# --- Defect fix 1 (2026-12-01): swallowed auth/rate-limit errors --------
# The Hermes engine returns a provider 401/429 as a graceful "done" reply
# (0 model calls, final text IS the engine error), so run_real()'s old
# fallback condition (status error/blocked only) never fired. Detect that
# shape here AND in the driver (which mirrors this helper — it runs in the
# Hermes venv and cannot import wanees).
_AUTH_PATTERNS = ("rejected your api key", "invalid api key", "invalid jwt",
                  "unauthorized", "authentication failed",
                  "failed to authenticate", "invalid authentication",
                  "http 401", "401")
_RATE_PATTERNS = ("rate limit", "rate_limit", "too many requests", "429",
                  "quota exceeded", "exceeded your quota")
_ENGINE_ERROR_PREFIXES = ("nvidia nim", "provider said", "authentication",
                          "unauthorized", "api key", "rate limit",
                          "too many requests", "error:")


def _swallowed_engine_error(result: dict) -> str:
    """Kind of engine error swallowed into a "done" result, else "".

    A "done" result whose text is (essentially) a provider auth/rate-limit
    error, not a model answer. Two gates, so a legitimate answer that
    merely MENTIONS an error never misfires:
    (1) decisive — 0 model calls: no model output exists, so the text can
        only be engine-generated; any auth/rate signal in it is the error;
    (2) narrow — >0 calls: the whole text (<=2000 chars) must START with
        an engine-error prefix AND contain an auth/rate signal, i.e. the
        reply is nothing but the error.
    Returns "auth_error" or "rate_limited", else "".
    """
    if result.get("status") != "done":
        return ""
    text = (result.get("resultText") or "").strip()
    if not text:
        return ""
    low = text.lower()
    calls = (result.get("usage") or {}).get("model_calls", 0) or 0
    has_auth = any(p in low for p in _AUTH_PATTERNS)
    has_rate = any(p in low for p in _RATE_PATTERNS)
    if not (has_auth or has_rate):
        return ""
    if calls == 0:
        return "rate_limited" if has_rate else "auth_error"
    if len(text) <= 2000 and low.startswith(_ENGINE_ERROR_PREFIXES):
        return "rate_limited" if has_rate else "auth_error"
    return ""

_ENV_LOADED = False


def _load_dotenv() -> None:
    """Load provider-key NAMES from v1/.env into os.environ (values are
    never logged or printed). Lets config.provider_configured() see a key
    wired in the file without the shell exporting it."""
    global _ENV_LOADED
    if _ENV_LOADED:
        return
    _ENV_LOADED = True
    env_file = config.V1_ROOT / ".env"
    if not env_file.exists():
        return
    for line in env_file.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        name, _, value = line.partition("=")
        name, value = name.strip(), value.strip()
        if name in config.PROVIDER_KEY_ENV_NAMES and value and name not in os.environ:
            os.environ[name] = value


# Slice-1 allowlist (merge plan §3a): read-only tools + files/shell inside
# the sandbox only. Defined in wanees/delegation.py (single source).
ALLOWLIST = delegation.SLICE1_ALLOWLIST


def _sandbox_snapshot(sandbox: Path) -> dict[str, tuple[int, float]]:
    snap: dict[str, tuple[int, float]] = {}
    if not sandbox.exists():
        return snap
    for p in sorted(sandbox.rglob("*")):
        if p.is_file():
            try:
                st = p.stat()
                snap[str(p.relative_to(sandbox))] = (st.st_size, st.st_mtime)
            except OSError:
                continue
    return snap



def hermes_present() -> dict:
    tree = config.HERMES_TREE
    return {"tree": str(tree), "run_agent_exists": (tree / "run_agent.py").exists(),
            "venv_python": str(config.HERMES_VENV_PYTHON),
            "venv_exists": config.HERMES_VENV_PYTHON.exists(),
            "version": config.HERMES_VERSION, "license": config.HERMES_LICENSE}


def _envelope_dir(task_id: str) -> Path:
    p = config.DATA_DIR / "delegate" / task_id
    p.mkdir(parents=True, exist_ok=True)
    return p


def delegate_hermes(ctx: SessionContext, task: str, context_files: list[str] | None = None,
                    budget_steps: int = config.DELEGATE_BUDGET_STEPS,
                    web_read_token_budget: int | None = None,
                    timeout_seconds: int | None = None,
                    trigger: str = "user",
                    gate_checked: bool = False) -> dict:
    """Run one bounded delegated job. Returns a compressed result.

    Slice-1 bounds (plan §10 Q8, per plan recommendation, pending
    owner/expert confirmation): 10-min task timeout, 8,000-char result
    cap + file list. A task whose primary instruction is to delete
    something FAILS here — status ``refused``, proposal only, nothing
    executed, no model run (the delegate never deletes; §4c).

    Slice 2 — the main loop routes through the gate HERE: unless the
    caller already gated (``gate_checked=True``), the delegation call
    itself is Sentinel-gated (``sentinel_gate.guard_delegation``) before
    anything runs. ASK parks the turn on a card (nothing runs);
    DENY blocks it. A standing grant covering the delegation key lets
    repeat delegations run without a fresh card (§4b, Q6 decision).
    """
    _load_dotenv()
    isolation.check(ctx, ctx.user_id)
    task_id = "dlg-" + uuid.uuid4().hex[:12]
    # Propose-don't-do, enforced before any execution: a delete order
    # fails and returns a proposal only — never executes (§4c, §4f).
    if delegation.delete_intent(task):
        audit.audit(ctx.user_id, "hermes.delegate-refused",
                    {"delegationId": task_id, "task": task[:200],
                     "reason": "delete_intent"})
        return {"status": "refused", "delegationId": task_id,
                "mode": "refused-proposal",
                "resultText": delegation.proposal_for(task),
                "filesChanged": [], "steps_used": 0,
                "budget_steps": budget_steps,
                "usage": {"model_calls": 0, "cost_usd": 0.0},
                "note": "delegate ordered to delete: refused, proposal only"}
    # Slice 2 gate: the delegation call itself is the gated step (§4b).
    if not gate_checked:
        from . import sentinel_gate
        gated = sentinel_gate.guard_delegation(
            ctx, task, context_files, trigger=trigger)
        audit.audit(ctx.user_id, "hermes.delegate-gated",
                    {"delegationId": task_id,
                     "decision": gated["decision"],
                     "engine": gated["engine"]})
        if gated["decision"] == "ASK":
            card = gated["card"]
            return {"status": "parked", "delegationId": task_id,
                    "approval_id": card["id"], "mode": "parked",
                    "resultText": gate.parked_reply(card),
                    "reply": gate.parked_reply(card),
                    "filesChanged": [], "steps_used": 0,
                    "budget_steps": budget_steps,
                    "usage": {"model_calls": 0, "cost_usd": 0.0},
                    "note": "delegation parked on an approval card; "
                            "nothing ran"}
        if gated["decision"] == "DENY":
            return {"status": "blocked", "delegationId": task_id,
                    "mode": "blocked", "resultText": "",
                    "filesChanged": [], "steps_used": 0,
                    "budget_steps": budget_steps,
                    "usage": {"model_calls": 0, "cost_usd": 0.0},
                    "note": "delegation denied by the gate: "
                            + "; ".join(gated["reasons"]),
                    "error_kind": "gate_denied"}
    timeout = (config.DELEGATE_TIMEOUT_SECONDS if timeout_seconds is None
               else int(timeout_seconds))
    envelope = {"delegationId": task_id, "task": task,
                "contextFiles": context_files or [],
                "toolAllowlist": ALLOWLIST, "budget_steps": budget_steps,
                "timeout_seconds": timeout,
                "result_cap_chars": config.DELEGATE_RESULT_CAP_CHARS,
                "web_read_token_budget": (config.WEB_READ_TOKEN_BUDGET
                                          if web_read_token_budget is None
                                          else web_read_token_budget),
                "sessionId": ctx.session_id, "userId": ctx.user_id,
                "mode": "local" if not config.provider_configured() else "live-model"}
    d = _envelope_dir(task_id)
    (d / "envelope.json").write_text(json.dumps(envelope, ensure_ascii=False, indent=2),
                                     encoding="utf-8")
    audit.audit(ctx.user_id, "hermes.delegate-requested",
                {"delegationId": task_id, "task": task[:200], "mode": envelope["mode"]})
    started = time.perf_counter()
    if config.provider_configured():
        result = run_real(ctx, task_id, envelope)
    else:
        result = _run_local(ctx, task_id, envelope)
    result["wall_ms"] = int((time.perf_counter() - started) * 1000)
    # Result cap, second bound (the driver already caps — a delegate
    # result is untrusted data, so the main loop never trusts one cap).
    capped = delegation.compress_result(
        result.get("resultText", "") or result.get("error_text", ""),
        result.get("filesChanged", []))
    result["resultText"] = capped["text"]
    result["filesChanged"] = capped["files_changed"]
    result["result_truncated"] = capped["truncated"]
    (d / "result.json").write_text(json.dumps(result, ensure_ascii=False, indent=2),
                                   encoding="utf-8")
    audit.audit(ctx.user_id, "hermes.delegate-done",
                {"delegationId": task_id, "status": result["status"],
                 "wall_ms": result["wall_ms"]})
    return result


def _run_local(ctx: SessionContext, task_id: str, envelope: dict) -> dict:
    """Bounded local executor: file/code work inside the user's sandbox,
    allowlist-enforced, step-budgeted. No model calls, no network."""
    steps = 0
    notes: list[str] = []
    task = envelope["task"]
    # File/code tasks: find + read the context files, report what exists.
    for f in envelope["contextFiles"]:
        if steps >= envelope["budget_steps"]:
            break
        steps += 1
        r = tools.call(ctx, "file_find", pattern=Path(f).name,
                       root=str(Path.home() / "workspace" / "wanees-trials"))
        notes.append(f"find {f}: {r['status']} ({len(r['matches'])} match)")
    return {"status": "done", "delegationId": task_id, "mode": "local",
            "steps_used": steps, "budget_steps": envelope["budget_steps"],
            "resultText": "؛ ".join(notes) if notes else
                          "المهمة اتنفذت محليًا ضمن الحدود المسموحة (من غير موديل حي).",
            "filesChanged": [], "usage": {"model_calls": 0, "cost_usd": 0.0},
            "note": "local executor — live-model Hermes run needs a provider "
                    "key (env name only: OPENROUTER_API_KEY / NVIDIA_API_KEY). "
                    "Not proven live yet."}


def _write_hermes_approvals_config(hermes_home: Path) -> Path:
    """Write fail-closed approvals into the per-task Hermes home (F2).

    The delegate runs unattended: nobody can answer a Hermes approval
    prompt, so every unattended context must DENY dangerous commands
    instead of auto-approving them. Merges with an existing
    ``config.yaml`` when present (the per-task home is normally fresh).
    """
    cfg_path = hermes_home / "config.yaml"
    approvals = {"mode": "manual", "unattended_mode": "deny",
                 "single_query_mode": "deny", "cron_mode": "deny"}
    try:
        import yaml

        data = {}
        if cfg_path.exists():
            loaded = yaml.safe_load(
                cfg_path.read_text(encoding="utf-8"))
            if isinstance(loaded, dict):
                data = loaded
        current = data.get("approvals")
        merged = dict(current) if isinstance(current, dict) else {}
        merged.update(approvals)
        data["approvals"] = merged
        cfg_path.write_text(yaml.safe_dump(data, sort_keys=False),
                            encoding="utf-8")
        return cfg_path
    except Exception:
        pass
    # Text fallback (no YAML library): drop any existing top-level
    # approvals block, then append the fail-closed one.
    lines: list[str] = []
    if cfg_path.exists():
        skip_block = False
        for line in cfg_path.read_text(encoding="utf-8").splitlines():
            if line.startswith("approvals:"):
                skip_block = True
                continue
            if skip_block and line and not line[0].isspace():
                skip_block = False
            if not skip_block:
                lines.append(line)
    block = ["approvals:"] + [f"  {k}: {v}" for k, v in approvals.items()]
    text = "\n".join(lines + block).strip() + "\n"
    cfg_path.write_text(text, encoding="utf-8")
    return cfg_path


def spawn_driver(d: Path, provider: str, model: str, sandbox: Path,
                 envelope: dict):
    """Spawn one Hermes driver subprocess; return (proc, out_path, log_path).

    Shared by the direct path (``_run_attempt``) and the IPC peer host
    (``ipc_host.py`` — it waits with its own orphan watch: if the IPC
    socket closes while the driver runs, the host kills this proc).
    The key travels via environment only — never argv, files or logs.

    F2: the driver environment binds an unattended context
    (``api_server`` platform + single-query session + non-interactive)
    and the per-task Hermes home carries fail-closed approvals, so
    Hermes dangerous-command checks DENY instead of auto-approving
    inside delegation. The driver's own Wanees terminal guard
    (``_hermes_driver.install_wanees_terminal_guard``) is the second
    layer.
    """
    hermes_home = d / "hermes-home"
    hermes_home.mkdir(parents=True, exist_ok=True)
    _write_hermes_approvals_config(hermes_home)
    attempt = {"provider": provider, "model": model,
               "hermes_home": str(hermes_home), "sandbox": str(sandbox),
               "web_read_token_budget": envelope.get(
                   "web_read_token_budget", config.WEB_READ_TOKEN_BUDGET),
               "result_cap_chars": envelope.get(
                   "result_cap_chars", config.DELEGATE_RESULT_CAP_CHARS)}
    attempt_path = d / f"attempt-{provider}.json"
    attempt_path.write_text(json.dumps(attempt, ensure_ascii=False, indent=2),
                            encoding="utf-8")
    out_path = d / f"out-{provider}.json"
    env = dict(os.environ)
    env["HERMES_HOME"] = str(hermes_home)
    env["WANEES_HERMES_TREE"] = str(config.HERMES_TREE)
    # F2 unattended context: api_server is an unattended platform in
    # Hermes (approvals.unattended_mode governs it), the session is
    # single-query, and nothing is interactive — every path resolves
    # to the fail-closed deny written into config.yaml above.
    env["HERMES_SESSION_PLATFORM"] = "api_server"
    env["HERMES_SINGLE_QUERY_SESSION"] = "1"
    env["HERMES_INTERACTIVE"] = "0"
    # The key itself is already in os.environ (loaded from v1/.env by
    # _load_dotenv); it is passed through untouched and never printed.
    log_path = d / f"driver-{provider}.log"
    logf = open(log_path, "wb")  # noqa: SIM115 — closed by wait_driver below
    proc = subprocess.Popen(
        [str(config.HERMES_VENV_PYTHON), str(_DRIVER),
         str(d / "envelope.json"), str(attempt_path), str(out_path)],
        cwd=str(sandbox), env=env, stdout=logf,
        stderr=subprocess.STDOUT)
    return proc, out_path, log_path, logf


def wait_driver(proc, out_path: Path, logf, timeout: float,
                cancel=None) -> dict | None:
    """Wait for a spawned driver. Returns the parsed output dict, or
    None when the driver produced none. ``cancel`` (optional) is a
    zero-arg callable polled every 0.2 s — when it returns True the
    driver is killed and a ``cancelled`` marker dict is returned.
    Raises TimeoutError on timeout (caller kills/marks as it needs)."""
    deadline = time.monotonic() + timeout
    while True:
        rc = proc.poll()
        if rc is not None:
            break
        if cancel is not None and cancel():
            proc.kill()
            proc.wait()
            try:
                logf.close()
            except Exception:
                pass
            return {"status": "cancelled", "error_kind": "orphan",
                    "error_text": "IPC socket closed while the delegate ran; "
                                  "the turn was cancelled (orphan rule)"}
        if time.monotonic() >= deadline:
            raise TimeoutError(f"driver exceeded the {timeout}s timebox")
        time.sleep(0.2)
    try:
        logf.close()
    except Exception:
        pass
    if not out_path.exists():
        return None
    return json.loads(out_path.read_text(encoding="utf-8"))


def _run_attempt(ctx: SessionContext, task_id: str, envelope: dict, d: Path,
                 provider: str, model: str, sandbox: Path,
                 cancel=None) -> dict:
    """One Hermes venv subprocess attempt. Key via environment only — never
    in argv, files or logs (only the env-var NAME is recorded).

    ``cancel`` (optional zero-arg callable): when it returns True the
    driver is killed and the attempt ends ``blocked``/``orphan`` — the
    IPC peer host passes "socket closed" here (orphan rule, §10 Q8).
    """
    timeout = float(envelope.get("timeout_seconds", RUN_REAL_TIMEOUT_SECONDS)
                    or RUN_REAL_TIMEOUT_SECONDS)
    before = _sandbox_snapshot(sandbox)
    try:
        proc, out_path, log_path, logf = spawn_driver(
            d, provider, model, sandbox, envelope)
        result = wait_driver(proc, out_path, logf, timeout, cancel=cancel)
        if result is None:
            return {"status": "error", "provider": provider, "model": model,
                    "error_kind": "no_output",
                    "error_text": f"driver exited {proc.returncode} without "
                                  f"writing output (see driver-{provider}.log)"}
        if result.get("status") == "cancelled":
            return {"status": "blocked", "provider": provider,
                    "model": model, "error_kind": "orphan",
                    "error_text": result.get("error_text", "")}
    except TimeoutError:
        try:
            proc.kill()
        except Exception:
            pass
        return {"status": "blocked", "provider": provider, "model": model,
                "error_kind": "timeout",
                "error_text": f"exceeded the {timeout}s live "
                              "timebox; no result returned"}
    except Exception as exc:  # noqa: BLE001 — surfaced, never raised to the loop
        return {"status": "error", "provider": provider, "model": model,
                "error_kind": type(exc).__name__, "error_text": str(exc)[:300]}
    after = _sandbox_snapshot(sandbox)
    changed = sorted({k for k in set(before) | set(after)
                      if before.get(k) != after.get(k)})
    result["filesChanged"] = changed
    return result


def _rate_limited(result: dict) -> bool:
    text = (result.get("error_text", "") + " " + result.get("resultText", "")).lower()
    return ("429" in text or "rate limit" in text or "rate_limit" in text
            or "too many requests" in text or "quota" in text
            or "401" in text or "unauthorized" in text or "403" in text)


def run_real(ctx: SessionContext, task_id: str, envelope: dict,
             cancel=None) -> dict:
    """Live-model Hermes delegation (PROVEN 2026-11-30, see data/live-eval-*).

    Spawns the Hermes venv subprocess (wanees/_hermes_driver.py) with the
    task envelope; the provider key travels via environment only. NVIDIA
    direct first; on a 429/auth failure, ONE fallback attempt on OpenRouter
    free, then the task is recorded blocked. Same envelope/result shape as
    the local executor; audit calls stay in delegate_hermes. ``cancel``
    (optional) is passed to each attempt — the orphan rule (§10 Q8).
    """
    from .isolation import user_workspace
    _load_dotenv()
    d = _envelope_dir(task_id)
    sandbox = user_workspace(ctx)
    sandbox.mkdir(parents=True, exist_ok=True)
    # --- Slice 2, B2 hook (exact INTEGRATION POINT in quota_client.py) --
    # BEFORE the first live attempt: check the shared daily quota ledger.
    # The delegate path records nothing until this hook — now wired, so
    # the expert's "delegate quota bypass" question is answered: there is
    # no bypass; a spent quota blocks before any model call, and the real
    # tokens are booked below. Plan comes from the main loop (default
    # FREE until a plan store exists).
    from .quota_client import QuotaClient
    from .session_tokens import SessionTokenGuard, estimate_tokens
    _quota = QuotaClient()
    _gate = _quota.check(ctx.user_id, plan="FREE",
                         requested_tokens=estimate_tokens(envelope.get("task", "")))
    if not _gate["allowed"]:
        audit.audit(ctx.user_id, "hermes.delegate-quota-blocked",
                    {"delegationId": task_id, "plan": "FREE",
                     "used": _gate["used"], "limit": _gate["limit"]})
        return {"status": "blocked", "delegationId": task_id,
                "mode": "live-model", "provider": LIVE_PROVIDER,
                "model": LIVE_MODEL, "steps_used": 0,
                "budget_steps": envelope["budget_steps"],
                "resultText": "",
                "filesChanged": [],
                "usage": {"model_calls": 0, "cost_usd": 0.0,
                          "tokens": 0, "web_read_tokens_est": 0,
                          "web_read_capped": False},
                "web_read_capped": False,
                "web_read_token_budget": envelope.get(
                    "web_read_token_budget", config.WEB_READ_TOKEN_BUDGET),
                "note": "blocked by daily quota",
                "error_kind": "quota_exceeded"}
    # --- Slice 2, total session token guard (#7) -------------------------
    # The 30k web-read cap does not bound total session tokens (cap proof
    # totalled 109,197). Check the session budget before spending; book
    # the real tokens after. A spent session refuses new model calls.
    _session_guard = SessionTokenGuard(ctx.user_id, ctx.session_id)
    _sgate = _session_guard.check(
        estimate_tokens(envelope.get("task", "")))
    if not _sgate["allowed"]:
        audit.audit(ctx.user_id, "hermes.delegate-session-budget-blocked",
                    {"delegationId": task_id, "used": _sgate["used"],
                     "budget": _sgate["budget"]})
        return {"status": "blocked", "delegationId": task_id,
                "mode": "live-model", "provider": LIVE_PROVIDER,
                "model": LIVE_MODEL, "steps_used": 0,
                "budget_steps": envelope["budget_steps"],
                "resultText": "",
                "filesChanged": [],
                "usage": {"model_calls": 0, "cost_usd": 0.0,
                          "tokens": 0, "web_read_tokens_est": 0,
                          "web_read_capped": False},
                "web_read_capped": False,
                "web_read_token_budget": envelope.get(
                    "web_read_token_budget", config.WEB_READ_TOKEN_BUDGET),
                "note": "blocked by total session token budget; reset or "
                        "compact the session to spend again",
                "error_kind": "session_token_budget"}
    # --- §D-f: cost-USD budget enforcer (beside the token guard) --------
    # Pre-check with the price table: a spent USD cap blocks before any
    # model call (0 calls), exactly like the token guard. Free models
    # price at $0 and never block. Real spend stays $0 on free models.
    _cost_guard = None
    try:
        from .cost_budget import CostBudgetGuard
        _cost_guard = CostBudgetGuard()
        _cgate = _cost_guard.check(ctx.user_id, ctx.session_id, LIVE_MODEL,
                                   estimate_tokens(envelope.get("task", "")), 0)
        if not _cgate["allowed"]:
            audit.audit(ctx.user_id, "hermes.delegate-cost-blocked",
                        {"delegationId": task_id,
                         "session_used_usd": _cgate.get("session_used_usd"),
                         "day_used_usd": _cgate.get("day_used_usd")})
            return {"status": "blocked", "delegationId": task_id,
                    "mode": "live-model", "provider": LIVE_PROVIDER,
                    "model": LIVE_MODEL, "steps_used": 0,
                    "budget_steps": envelope["budget_steps"],
                    "resultText": "",
                    "filesChanged": [],
                    "usage": {"model_calls": 0, "cost_usd": 0.0,
                              "tokens": 0, "web_read_tokens_est": 0,
                              "web_read_capped": False},
                    "web_read_capped": False,
                    "web_read_token_budget": envelope.get(
                        "web_read_token_budget", config.WEB_READ_TOKEN_BUDGET),
                    "note": "blocked by cost-USD budget cap",
                    "error_kind": "cost_budget_exceeded"}
    except ImportError:
        _cost_guard = None  # module lands with §D-f; token guard still enforces
    result = _run_attempt(ctx, task_id, envelope, d, LIVE_PROVIDER, LIVE_MODEL, sandbox,
                          cancel=cancel)
    provider_used = LIVE_PROVIDER
    # Defect fix 1: a "done" result that IS an engine auth/rate error
    # (0 model calls, or nothing-but-the-error text) counts as an error,
    # so the fallback below can fire. A legitimate answer that merely
    # mentions an error is untouched (_swallowed_engine_error gates it).
    swallowed = _swallowed_engine_error(result)
    if swallowed:
        result = {"status": "error", "provider": LIVE_PROVIDER,
                  "model": LIVE_MODEL, "error_kind": swallowed,
                  "error_text": (result.get("resultText") or "")[:300],
                  "usage": result.get("usage", {})}
    if result["status"] in ("error", "blocked") and _rate_limited(result) \
            and os.environ.get("OPENROUTER_API_KEY"):
        audit.audit(ctx.user_id, "hermes.delegate-fallback",
                    {"delegationId": task_id, "from": LIVE_PROVIDER,
                     "to": FALLBACK_PROVIDER,
                     "reason": result.get("error_kind", "")})
        time.sleep(5)  # brief back-off before the single fallback attempt
        result = _run_attempt(ctx, task_id, envelope, d,
                              FALLBACK_PROVIDER, FALLBACK_MODEL, sandbox,
                              cancel=cancel)
        provider_used = FALLBACK_PROVIDER
        # The fallback attempt can swallow the same way (e.g. both keys
        # bad); convert it too so the caller sees an error, not a "done"
        # that is really an engine error.
        swallowed = _swallowed_engine_error(result)
        if swallowed:
            result = {"status": "error", "provider": FALLBACK_PROVIDER,
                      "model": FALLBACK_MODEL, "error_kind": swallowed,
                      "error_text": (result.get("resultText") or "")[:300],
                      "usage": result.get("usage", {})}
    usage = result.get("usage", {}) or {}
    # --- Slice 2, B2 hook (record step) + session token guard (book) ----
    # Book the delegate's reported token total against the shared daily
    # quota ledger AND the session budget. The delegate reports one
    # total; it is booked in full (no cached-input deduction on a total).
    _quota.record_total(ctx.user_id,
                        tokens=usage.get("tokens", 0),
                        model=result.get("model", ""))
    _session_guard.record(usage.get("tokens", 0) or 0)
    if _cost_guard is not None:
        _cost_guard.record(ctx.user_id, ctx.session_id,
                           result.get("model", ""),
                           input_tokens=usage.get("tokens", 0) or 0,
                           output_tokens=0,
                           cost_usd=usage.get("cost_usd") or None)
    # Defect fix 2: surface the driver's web-read cap, never silently.
    # The driver stops fetching and notes it; if the note is not already
    # in the reply, append it here so the caller always sees the cap hit.
    result_text = result.get("resultText", "") or result.get("error_text", "")
    web_read_capped = bool(usage.get("web_read_capped"))
    if web_read_capped and config.WEB_READ_CAP_NOTE not in result_text:
        result_text = (result_text + "\n\n" + config.WEB_READ_CAP_NOTE) \
            if result_text else config.WEB_READ_CAP_NOTE
    return {"status": result.get("status", "error"), "delegationId": task_id,
            "mode": "live-model", "provider": provider_used,
            "model": result.get("model", ""),
            "steps_used": usage.get("model_calls", 0),
            "budget_steps": envelope["budget_steps"],
            "resultText": result_text,
            "filesChanged": result.get("filesChanged", []),
            "usage": {"model_calls": usage.get("model_calls", 0),
                      "cost_usd": usage.get("cost_usd", 0.0),
                      "tokens": usage.get("tokens", 0),
                      "web_read_tokens_est": usage.get("web_read_tokens_est", 0),
                      "web_read_capped": web_read_capped},
            "web_read_capped": web_read_capped,
            "web_read_token_budget": envelope.get(
                "web_read_token_budget", config.WEB_READ_TOKEN_BUDGET),
            "note": ("live-model Hermes run" if result.get("status") == "done"
                     else f"live-model attempt ended: {result.get('error_kind', '')}"),
            "error_kind": result.get("error_kind", "")}

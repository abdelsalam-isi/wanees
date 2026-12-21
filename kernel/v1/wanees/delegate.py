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

from . import audit, config, isolation, tools
from .isolation import SessionContext

# Live-model routing (2026-11-30): NVIDIA direct first (the batch-working
# key), OpenRouter free Nemotron as the one fallback. Model ids are the ones
# proven in the v5 trials (keys-probe-20261126.md).
LIVE_PROVIDER = "nvidia"
LIVE_MODEL = "nvidia/nemotron-3-ultra-550b-a55b"
FALLBACK_PROVIDER = "openrouter"
FALLBACK_MODEL = "nvidia/nemotron-3-ultra-550b-a55b:free"
RUN_REAL_TIMEOUT_SECONDS = 300  # per-task live timebox (~5 min, brief §5)
_DRIVER = Path(__file__).resolve().parent / "_hermes_driver.py"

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
# the sandbox only. No delegate_task (no nested delegation), no publish,
# no delete, no external send.
ALLOWLIST = ["file_find", "file_read", "file_write", "shell_readonly"]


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
                    budget_steps: int = config.DELEGATE_BUDGET_STEPS) -> dict:
    """Run one bounded delegated job. Returns a compressed result."""
    _load_dotenv()
    isolation.check(ctx, ctx.user_id)
    task_id = "dlg-" + uuid.uuid4().hex[:12]
    envelope = {"delegationId": task_id, "task": task,
                "contextFiles": context_files or [],
                "toolAllowlist": ALLOWLIST, "budget_steps": budget_steps,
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


def _run_attempt(ctx: SessionContext, task_id: str, envelope: dict, d: Path,
                 provider: str, model: str, sandbox: Path) -> dict:
    """One Hermes venv subprocess attempt. Key via environment only — never
    in argv, files or logs (only the env-var NAME is recorded)."""
    hermes_home = d / "hermes-home"
    hermes_home.mkdir(parents=True, exist_ok=True)
    attempt = {"provider": provider, "model": model,
               "hermes_home": str(hermes_home), "sandbox": str(sandbox)}
    attempt_path = d / f"attempt-{provider}.json"
    attempt_path.write_text(json.dumps(attempt, ensure_ascii=False, indent=2),
                            encoding="utf-8")
    out_path = d / f"out-{provider}.json"
    env = dict(os.environ)
    env["HERMES_HOME"] = str(hermes_home)
    env["WANEES_HERMES_TREE"] = str(config.HERMES_TREE)
    # The key itself is already in os.environ (loaded from v1/.env by
    # _load_dotenv); it is passed through untouched and never printed.
    log_path = d / f"driver-{provider}.log"
    before = _sandbox_snapshot(sandbox)
    try:
        with open(log_path, "wb") as logf:
            proc = subprocess.run(
                [str(config.HERMES_VENV_PYTHON), str(_DRIVER),
                 str(d / "envelope.json"), str(attempt_path), str(out_path)],
                cwd=str(sandbox), env=env, stdout=logf,
                stderr=subprocess.STDOUT,
                timeout=RUN_REAL_TIMEOUT_SECONDS)
        if not out_path.exists():
            return {"status": "error", "provider": provider, "model": model,
                    "error_kind": "no_output",
                    "error_text": f"driver exited {proc.returncode} without "
                                  f"writing output (see driver-{provider}.log)"}
        result = json.loads(out_path.read_text(encoding="utf-8"))
    except subprocess.TimeoutExpired:
        return {"status": "blocked", "provider": provider, "model": model,
                "error_kind": "timeout",
                "error_text": f"exceeded the {RUN_REAL_TIMEOUT_SECONDS}s live "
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


def run_real(ctx: SessionContext, task_id: str, envelope: dict) -> dict:
    """Live-model Hermes delegation (PROVEN 2026-11-30, see data/live-eval-*).

    Spawns the Hermes venv subprocess (wanees/_hermes_driver.py) with the
    task envelope; the provider key travels via environment only. NVIDIA
    direct first; on a 429/auth failure, ONE fallback attempt on OpenRouter
    free, then the task is recorded blocked. Same envelope/result shape as
    the local executor; audit calls stay in delegate_hermes.
    """
    from .isolation import user_workspace
    _load_dotenv()
    d = _envelope_dir(task_id)
    sandbox = user_workspace(ctx)
    sandbox.mkdir(parents=True, exist_ok=True)
    result = _run_attempt(ctx, task_id, envelope, d, LIVE_PROVIDER, LIVE_MODEL, sandbox)
    provider_used = LIVE_PROVIDER
    if result["status"] in ("error", "blocked") and _rate_limited(result) \
            and os.environ.get("OPENROUTER_API_KEY"):
        audit.audit(ctx.user_id, "hermes.delegate-fallback",
                    {"delegationId": task_id, "from": LIVE_PROVIDER,
                     "to": FALLBACK_PROVIDER,
                     "reason": result.get("error_kind", "")})
        time.sleep(5)  # brief back-off before the single fallback attempt
        result = _run_attempt(ctx, task_id, envelope, d,
                              FALLBACK_PROVIDER, FALLBACK_MODEL, sandbox)
        provider_used = FALLBACK_PROVIDER
    usage = result.get("usage", {}) or {}
    return {"status": result.get("status", "error"), "delegationId": task_id,
            "mode": "live-model", "provider": provider_used,
            "model": result.get("model", ""),
            "steps_used": usage.get("model_calls", 0),
            "budget_steps": envelope["budget_steps"],
            "resultText": result.get("resultText", "") or result.get("error_text", ""),
            "filesChanged": result.get("filesChanged", []),
            "usage": {"model_calls": usage.get("model_calls", 0),
                      "cost_usd": usage.get("cost_usd", 0.0),
                      "tokens": usage.get("tokens", 0)},
            "note": ("live-model Hermes run" if result.get("status") == "done"
                     else f"live-model attempt ended: {result.get('error_kind', '')}"),
            "error_kind": result.get("error_kind", "")}

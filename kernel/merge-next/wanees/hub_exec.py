"""Cloud execution for the phone app (Slice 1.8, 2026-12-02).

Owner order: nothing executes on the user's phone; every feature stays,
execution moves to our server. The phone app therefore sends its shell
and file work here over the hub (actions ``shell`` and ``files``) and
shows the results. This module is that server side: it runs commands
and file operations inside the caller's per-user workspace
(``isolation.user_workspace`` — the same sandbox the kernel's own
tools use), under the same policy and approval gates as the agent
loop:

- ``shell_policy.classify_shell_command`` judges every command first.
  DENY (secret paths, sudo, sandbox escapes) never runs and never
  cards. ASK parks on a ``shell_mutating`` approval card for
  agent-initiated calls; commands the person typed themselves in the
  terminal (source ``terminal``) or already approved on the phone's
  own risk card (source ``agent_gated``) run after the DENY check.
- Approved cards execute exactly once through
  ``gate.claim_execution`` / ``gate.finish_execution`` (900 s validity
  + action hash — a late approval never executes).
- File deletes by the agent park on a ``file_delete`` card; the
  person's own file-browser deletes (source ``terminal``) run direct.
- Paths speak the app's Linux surface (``/var/minis/...``, ``/root``)
  and map into the workspace: per-session dirs under ``sessions/``,
  shared dirs under ``global/``. ``/var/minis/mounts/...`` stays on
  the phone (user-picked phone folders) and is refused here.
- The workspace carries the guest tools the app expects on PATH:
  ``minis-open`` (+ xdg-open aliases) and ``minis-mcp-cli`` (the same
  Python client the phone sandbox shipped, installed from
  ``wanees/assets/minis-mcp-cli`` with workspace-local config).
"""
from __future__ import annotations

import base64
import json
import os
import re
import shutil
import signal
import subprocess
import tarfile
import threading
import time
from pathlib import Path

from . import audit, gate, isolation, shell_policy
from .isolation import SessionContext

ASSETS = Path(__file__).resolve().parent / "assets"
BOOTSTRAP_VERSION = "1"
MAX_TIMEOUT_S = 900
RELAY_BUDGET_S = 860           # finish inside the relay's 900 s call TTL
STDOUT_CAP = 512 * 1024
STDERR_CAP = 128 * 1024
READ_CAP = 2 * 1024 * 1024
WRITE_CAP = 4 * 1024 * 1024
B64_CAP = 4 * 1024 * 1024
CWD_MARKER = "__WANEES_CWD__"

PER_SESSION_SUBDIRS = ("workspace", "attachments", "offloads", "browser")
GLOBAL_SUBDIRS = ("memory", "skills", "shared", "mcp-servers", "feed", "config")
READ_ONLY_SUBDIRS = ("feed",)

_SID_RE = re.compile(r"[^A-Za-z0-9._-]")
_ENV_KEY_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")
_ENV_DENY = {"LD_PRELOAD", "LD_LIBRARY_PATH", "LD_AUDIT", "BASH_ENV", "ENV",
             "PROMPT_COMMAND", "SHELLOPTS", "BASHOPTS", "IFS", "CDPATH",
             "GLOBIGNORE", "PYTHONSTARTUP", "PYTHONPATH", "RUBYOPT",
             "NODE_OPTIONS", "PERL5OPT"}


class ExecError(Exception):
    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code


# --------------------------------------------------------------------------
# paths
# --------------------------------------------------------------------------

def clean_session_id(raw: str) -> str:
    sid = _SID_RE.sub("_", str(raw or "")).strip("._")[:80]
    return sid or "default"


def workspace(ctx: SessionContext) -> Path:
    return isolation.user_workspace(ctx)


def _session_dir(ws: Path, sid: str, sub: str) -> Path:
    return ws / "sessions" / sid / sub


def map_path(ws: Path, sid: str, linux_path: str) -> Path:
    """App Linux path -> workspace path (confined; may not exist)."""
    p = str(linux_path or "").strip()
    if not p or p == "~":
        return _session_dir(ws, sid, "workspace")
    if p.startswith("~/"):
        p = "/root/" + p[2:]
    if p.startswith("minis://"):
        p = "/var/minis/" + p[len("minis://"):]
    if not p.startswith("/"):
        return _confine(ws, _session_dir(ws, sid, "workspace") / p)
    if p == "/var/minis" or p == "/var/minis/":
        return ws
    if p.startswith("/var/minis/"):
        rest = p[len("/var/minis/"):]
        sub, _, tail = rest.partition("/")
        if sub == "mounts":
            raise ExecError("mounts_on_phone",
                            "المجلدات المربوطة من الموبايل بتتفتح بأدوات الملفات، مش من شل السيرفر.")
        if sub in PER_SESSION_SUBDIRS:
            base = _session_dir(ws, sid, sub)
        elif sub in GLOBAL_SUBDIRS:
            base = ws / "global" / sub
        elif sub == "":
            return ws
        else:
            base = ws / "global" / sub
        return _confine(ws, base / tail if tail else base)
    if p == "/root" or p.startswith("/root/"):
        return _confine(ws, ws / "root" / p[len("/root"):].lstrip("/"))
    if p.startswith("/home/"):
        rest = p[len("/home/"):]
        _, _, tail = rest.partition("/")
        return _confine(ws, ws / "root" / tail)
    if p == "/tmp" or p.startswith("/tmp/"):
        return _confine(ws, ws / "tmp" / p[len("/tmp"):].lstrip("/"))
    return _confine(ws, ws / "system" / p.lstrip("/"))


def _confine(ws: Path, target: Path) -> Path:
    root = ws.resolve()
    resolved = (root / target.relative_to(root)).resolve() \
        if str(target).startswith(str(root)) else (root / "system").resolve()
    # Resolve without requiring existence, then verify containment.
    candidate = Path(os.path.normpath(str(target)))
    try:
        candidate.resolve().relative_to(root)
    except ValueError:
        raise ExecError("path_escape", "المسار ده بره مساحة الشغل المسموحة.")
    return candidate


def linux_path_of(ws: Path, sid: str, host: Path) -> str:
    """Workspace path -> app Linux path (inverse of map_path)."""
    try:
        rel = Path(host).resolve().relative_to(ws.resolve())
    except ValueError:
        return str(host)
    parts = rel.parts
    if not parts:
        return "/var/minis"
    if parts[0] == "sessions" and len(parts) >= 3 and parts[2] in PER_SESSION_SUBDIRS:
        tail = "/".join(parts[3:])
        return f"/var/minis/{parts[2]}" + (f"/{tail}" if tail else "")
    if parts[0] == "global" and len(parts) >= 2:
        tail = "/".join(parts[2:])
        return f"/var/minis/{parts[1]}" + (f"/{tail}" if tail else "")
    if parts[0] == "root":
        tail = "/".join(parts[1:])
        return "/root" + (f"/{tail}" if tail else "")
    if parts[0] == "tmp":
        tail = "/".join(parts[1:])
        return "/tmp" + (f"/{tail}" if tail else "")
    if parts[0] == "system":
        return "/" + "/".join(parts[1:])
    return "/var/minis/" + "/".join(parts)


def _rewrite_paths(ws: Path, sid: str, command: str) -> str:
    """Point the app's Linux paths in a command at the workspace.

    Single pass: replaced text is never re-scanned, so a workspace
    that itself lives under /tmp (tests) is not rewritten twice."""
    mapping = {f"/var/minis/{sub}": str(_session_dir(ws, sid, sub))
               for sub in PER_SESSION_SUBDIRS}
    mapping.update({f"/var/minis/{sub}": str(ws / "global" / sub)
                    for sub in GLOBAL_SUBDIRS})
    mapping["/root"] = str(ws / "root")
    mapping["/tmp"] = str(ws / "tmp")
    prefixes = sorted(mapping, key=len, reverse=True)
    pattern = re.compile(
        r"(?<![\w./-])(" + "|".join(re.escape(p) for p in prefixes)
        + r")(?=/|[\s\"';&|<>)\]}]|$)")
    return pattern.sub(lambda m: mapping[m.group(1)], command)


def _is_read_only(ws: Path, host: Path) -> bool:
    try:
        rel = Path(host).resolve().relative_to(ws.resolve())
    except ValueError:
        return True
    return len(rel.parts) >= 2 and rel.parts[0] == "global" \
        and rel.parts[1] in READ_ONLY_SUBDIRS


# --------------------------------------------------------------------------
# workspace bootstrap (guest tools on PATH)
# --------------------------------------------------------------------------

def ensure_workspace(ws: Path) -> None:
    for sub in GLOBAL_SUBDIRS:
        (ws / "global" / sub).mkdir(parents=True, exist_ok=True)
    for d in ("root", "tmp", "bin", "backups", "sessions", "system"):
        (ws / d).mkdir(parents=True, exist_ok=True)
    marker = ws / ".wanees-bootstrap"
    try:
        if marker.read_text(encoding="utf-8").strip() == BOOTSTRAP_VERSION:
            return
    except OSError:
        pass
    _install_guest_tools(ws)
    marker.write_text(BOOTSTRAP_VERSION + "\n", encoding="utf-8")


def _install_guest_tools(ws: Path) -> None:
    bin_dir = ws / "bin"
    bin_dir.mkdir(parents=True, exist_ok=True)
    opener_src = ASSETS / "minis-open"
    if opener_src.exists():
        opener = bin_dir / "minis-open"
        shutil.copyfile(opener_src, opener)
        opener.chmod(0o755)
        for alias in ("xdg-open", "sensible-browser", "www-browser",
                      "x-www-browser", "gnome-open", "kde-open"):
            link = bin_dir / alias
            try:
                link.unlink()
            except OSError:
                pass
            try:
                link.symlink_to("minis-open")
            except OSError:
                shutil.copyfile(opener, link)
                link.chmod(0o755)
    mcp_src = ASSETS / "minis-mcp-cli"
    if mcp_src.is_dir():
        lib_dst = ws / "lib" / "minis-mcp-cli"
        if lib_dst.exists():
            shutil.rmtree(lib_dst)
        shutil.copytree(mcp_src, lib_dst)
        wrapper = bin_dir / "minis-mcp-cli"
        wrapper.write_text(
            "#!/bin/sh\n"
            "# minis-mcp-cli on the Wanees server workspace (Slice 1.8).\n"
            f'export MINIS_MCP_DIR="{ws}/global/mcp-servers"\n'
            f'export MINIS_MCP_TMP="{ws}/tmp/mcp"\n'
            'mkdir -p "$MINIS_MCP_DIR" "$MINIS_MCP_TMP" 2>/dev/null\n'
            f'PY="{ws}/.venv/bin/python3"\n'
            '[ -x "$PY" ] || PY=python3\n'
            f'exec "$PY" "{lib_dst}/main.py" "$@"\n',
            encoding="utf-8")
        wrapper.chmod(0o755)
        _ensure_venv(ws)


def _ensure_venv(ws: Path) -> None:
    """A workspace venv with httpx for the MCP HTTP transport."""
    py = ws / ".venv" / "bin" / "python3"
    if py.exists():
        return
    env = dict(os.environ)
    try:
        subprocess.run(["/usr/bin/python3", "-m", "venv", str(ws / ".venv")],
                       env=env, capture_output=True, timeout=120)
        subprocess.run([str(py), "-m", "pip", "install", "--quiet", "httpx"],
                       env=env, capture_output=True, timeout=300)
    except Exception:
        pass  # stdio MCP still works; HTTP reports httpx unavailable


# --------------------------------------------------------------------------
# approval cards (shared wait; the brain owns announce/approve plumbing)
# --------------------------------------------------------------------------

def _await_decision(brain, run, card: dict, emit) -> str:
    """Announce a card on this call and wait. Returns the card status:
    approved | denied | expired | cancelled."""
    from .hub_client import _card_remaining_s, card_preview_ar

    card_id = card["id"]
    preview, risk, grant_key = card_preview_ar(card)
    with brain._lock:
        brain._relayed[card_id] = run.call_id
        brain._announced[card_id] = {"via": "call", "call_id": run.call_id,
                                     "result_sent": False}
        run.cards[card_id] = {"preview": preview}
    emit({"stage": "approval", "approval_id": card_id, "preview": preview,
          "risk": risk, "reason": str(card.get("reason") or "")[:300],
          "device": "ونيس", "timeout": _card_remaining_s(card),
          "grant_key": grant_key})
    emit({"stage": "text", "interim": True, "text": f"مستني موافقتك: {preview}"})
    deadline = min(time.time() + _card_remaining_s(card),
                   run.started + 840)
    while time.time() < deadline:
        if run.handle is not None and run.handle.cancel.is_set():
            return "cancelled"
        current = gate.get_card(card_id) or {}
        if current.get("status") != "pending":
            return str(current.get("status") or "denied")
        time.sleep(0.5)
    current = gate.get_card(card_id) or {}
    status = str(current.get("status") or "expired")
    return status if status != "pending" else "expired"


def _emit_approval_result(brain, emit, card_id: str, status: str, detail: str) -> None:
    emit({"stage": "approval_result", "approval_id": card_id,
          "status": status, "detail": detail[:500]})
    with brain._lock:
        info = brain._announced.get(card_id)
        if info is not None:
            info["result_sent"] = True


# --------------------------------------------------------------------------
# shell
# --------------------------------------------------------------------------

_FEED_WRITE_WORDS = re.compile(
    r"(>>?|\btee\b|\bcp\b|\bmv\b|\brm\b|\btouch\b|\bmkdir\b|\bdd\b|"
    r"\bsed\s+-i\b|\bchmod\b|\bchown\b|\bln\b|\binstall\b|\btruncate\b|"
    r"\brsync\b|\bpython3?\b[^|;&]*\bopen\s*\([^)]*['\"][wa])")


def _feed_write_attempt(command: str) -> bool:
    """A shell command that would write into the read-only Feed view."""
    if "/var/minis/feed" not in command:
        return False
    return bool(_FEED_WRITE_WORDS.search(command))


def run_shell(brain, run, args: dict) -> None:
    def emit(body: dict) -> None:
        run.events.append(body)
        if len(run.events) > 40:
            run.events = run.events[-40:]
        brain._event(run.call_id, body)

    ctx: SessionContext = run.ctx
    command = str(args.get("command") or "")
    if not command.strip():
        brain._fail(run.call_id, "usage", "a command is required")
        return
    sid = clean_session_id(args.get("session_id") or "")
    source = str(args.get("source") or "agent")
    ws = workspace(ctx)
    ensure_workspace(ws)
    for sub in PER_SESSION_SUBDIRS:
        _session_dir(ws, sid, sub).mkdir(parents=True, exist_ok=True)

    rewritten = _rewrite_paths(ws, sid, command)
    if _feed_write_attempt(command):
        audit.audit(ctx.user_id, "hub.shell-blocked",
                    {"cmd": command[:200], "reasons": ["feed read-only"]})
        brain._result(run.call_id, {
            "status": "blocked", "exit_code": 126, "stdout": "",
            "stderr": "مساحة الفييد للقراءة بس ومش بتتعدل.",
            "reasons": ["feed read-only"], "timed_out": False,
            "duration_ms": 0, "cwd": _cwd_linux(ws, sid, args)})
        return
    verdict = shell_policy.classify_shell_command(rewritten, ws)
    decision = verdict["decision"]
    reasons = verdict.get("reasons") or []
    if decision == "DENY":
        audit.audit(ctx.user_id, "hub.shell-blocked",
                    {"cmd": command[:200], "reasons": reasons})
        brain._result(run.call_id, {
            "status": "blocked", "exit_code": 126, "stdout": "",
            "stderr": "الأمر ده اترفض لأسباب أمان: " + "; ".join(reasons),
            "reasons": reasons, "timed_out": False, "duration_ms": 0,
            "cwd": _cwd_linux(ws, sid, args)})
        return

    if decision == "ASK" and source == "agent":
        card = gate.request_approval(
            ctx, "shell_mutating", {"cmd": command},
            f"تنفيذ أمر شل ممكن يغيّر حاجة: {command} — {'; '.join(reasons)}")
        audit.audit(ctx.user_id, "gate.parked",
                    {"action": "shell_mutating", "card": card["id"]})
        status = _await_decision(brain, run, card, emit)
        if status != "approved":
            _emit_approval_result(brain, emit, card["id"],
                                  status if status in ("denied", "expired") else "denied", "")
            brain._result(run.call_id, {
                "status": status, "exit_code": 126, "stdout": "",
                "stderr": "مفيش حاجة اتنفذت: الموافقة ما جاتش.",
                "timed_out": False, "duration_ms": 0,
                "cwd": _cwd_linux(ws, sid, args)})
            return
        claim = gate.claim_execution(card["id"], ctx.user_id)
        if not claim.get("claimed"):
            _emit_approval_result(brain, emit, card["id"], "denied",
                                  str(claim.get("reason") or ""))
            brain._result(run.call_id, {
                "status": "blocked", "exit_code": 126, "stdout": "",
                "stderr": "التنفيذ اترفض لأسباب أمان.",
                "timed_out": False, "duration_ms": 0,
                "cwd": _cwd_linux(ws, sid, args)})
            return
        result = _exec_shell(brain, run, ws, sid, rewritten, args, emit)
        gate.finish_execution(card["id"], result["exit_code"] == 0,
                              f"exit {result['exit_code']}")
        _emit_approval_result(brain, emit, card["id"], "approved",
                              f"خلص (exit {result['exit_code']})")
        brain._result(run.call_id, result)
        return

    result = _exec_shell(brain, run, ws, sid, rewritten, args, emit)
    brain._result(run.call_id, result)


def _cwd_linux(ws: Path, sid: str, args: dict) -> str:
    cwd = str(args.get("cwd") or "").strip()
    return cwd if cwd else "/var/minis/workspace"


def _exec_shell(brain, run, ws: Path, sid: str, command: str,
                args: dict, emit) -> dict:
    started = time.time()
    try:
        cwd_host = map_path(ws, sid, _cwd_linux(ws, sid, args))
    except ExecError:
        cwd_host = _session_dir(ws, sid, "workspace")
    cwd_host.mkdir(parents=True, exist_ok=True)

    timeout_s = int(args.get("timeout") or 120)
    timeout_s = max(1, min(timeout_s, MAX_TIMEOUT_S))
    remaining = int(run.started + RELAY_BUDGET_S - time.time())
    timeout_s = max(1, min(timeout_s, remaining))

    env = _shell_env(ws, sid, args)
    wrapped = (f"trap 'printf \"\\n{CWD_MARKER}%s\\n\" \"$PWD\"' EXIT\n"
               + command)
    stdin_data = args.get("stdin")
    proc = subprocess.Popen(
        ["/bin/bash", "-c", wrapped], cwd=str(cwd_host), env=env,
        stdin=subprocess.PIPE, stdout=subprocess.PIPE,
        stderr=subprocess.PIPE, start_new_session=True, text=True,
        bufsize=1)
    out_chunks: list[str] = []
    err_chunks: list[str] = []
    state = {"out_bytes": 0, "err_bytes": 0, "truncated": False}

    def reader(stream, chunks, key, cap, stage):
        pending = ""
        last_emit = time.time()
        try:
            for line in stream:
                if state[key] < cap:
                    chunks.append(line)
                    state[key] += len(line.encode("utf-8", "replace"))
                else:
                    state["truncated"] = True
                pending += line
                if len(pending) >= 8192 or time.time() - last_emit > 0.3:
                    emit({"stage": stage, "text": pending})
                    pending = ""
                    last_emit = time.time()
        except Exception:
            pass
        if pending:
            emit({"stage": stage, "text": pending})

    threads = [
        threading.Thread(target=reader, args=(
            proc.stdout, out_chunks, "out_bytes", STDOUT_CAP, "stdout"),
            daemon=True),
        threading.Thread(target=reader, args=(
            proc.stderr, err_chunks, "err_bytes", STDERR_CAP, "stderr"),
            daemon=True),
    ]
    for t in threads:
        t.start()
    try:
        if isinstance(stdin_data, str) and stdin_data:
            proc.stdin.write(stdin_data)
        proc.stdin.close()
    except Exception:
        pass

    timed_out = False
    cancelled = False
    deadline = started + timeout_s
    while proc.poll() is None:
        if run.handle is not None and run.handle.cancel.is_set():
            cancelled = True
            _kill_group(proc)
            break
        if time.time() > deadline:
            timed_out = True
            _kill_group(proc)
            break
        time.sleep(0.1)
    try:
        proc.wait(timeout=5)
    except Exception:
        _kill_group(proc, hard=True)
    for t in threads:
        t.join(timeout=2)

    stdout = "".join(out_chunks)
    stderr = "".join(err_chunks)
    cwd_linux = _cwd_linux(ws, sid, args)
    lines = stdout.split("\n")
    for i in range(len(lines) - 1, -1, -1):
        if lines[i].startswith(CWD_MARKER):
            host_cwd = lines[i][len(CWD_MARKER):].strip()
            cwd_linux = linux_path_of(ws, sid, Path(host_cwd))
            del lines[i]
            if i > 0 and lines[i - 1] == "":
                del lines[i - 1]
            stdout = "\n".join(lines)
            break
    exit_code = proc.returncode if proc.returncode is not None else -1
    if timed_out:
        exit_code = 124
    status = "cancelled" if cancelled else ("ok" if exit_code == 0 else "error")
    audit.audit(run.ctx.user_id, "hub.shell",
                {"exit": exit_code, "ms": int((time.time() - started) * 1000)})
    return {"status": status, "exit_code": exit_code, "stdout": stdout,
            "stderr": stderr, "timed_out": timed_out,
            "truncated": state["truncated"], "cwd": cwd_linux,
            "duration_ms": int((time.time() - started) * 1000)}


def _kill_group(proc: subprocess.Popen, hard: bool = False) -> None:
    try:
        os.killpg(proc.pid, signal.SIGKILL if hard else signal.SIGTERM)
    except Exception:
        try:
            proc.kill()
        except Exception:
            pass
    if not hard:
        time.sleep(0.5)
        if proc.poll() is None:
            _kill_group(proc, hard=True)


def _shell_env(ws: Path, sid: str, args: dict) -> dict:
    env = {
        "PATH": f"{ws}/bin:/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin",
        "HOME": str(ws / "root"),
        "USER": "wanees", "LOGNAME": "wanees",
        "LANG": "C.UTF-8", "TERM": "dumb",
        "TMPDIR": str(ws / "tmp"),
        "MINIS_CHAT_SESSION_ID": sid,
        "BROWSER": str(ws / "bin" / "minis-open"),
        "TZ": str(args.get("tz") or "Africa/Cairo"),
    }
    for key in ("https_proxy", "http_proxy", "HTTPS_PROXY", "HTTP_PROXY",
                "NO_PROXY", "no_proxy"):
        if os.environ.get(key):
            env[key] = os.environ[key]
    mirrors = _read_mirrors(ws)
    if mirrors.get("pip"):
        env["PIP_INDEX_URL"] = mirrors["pip"]
    if mirrors.get("npm"):
        env["npm_config_registry"] = mirrors["npm"]
    user_env = args.get("env")
    if isinstance(user_env, dict):
        for key, value in list(user_env.items())[:64]:
            key = str(key)
            if not _ENV_KEY_RE.match(key) or key in _ENV_DENY:
                continue
            value = str(value)[:4096]
            if key == "PATH":
                env["PATH"] = f"{ws}/bin:" + value
            else:
                env[key] = value
    return env


def _read_mirrors(ws: Path) -> dict:
    try:
        data = json.loads((ws / "global" / "config" / "mirrors.json")
                          .read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


# --------------------------------------------------------------------------
# files
# --------------------------------------------------------------------------

def run_files(brain, run, args: dict) -> None:
    def emit(body: dict) -> None:
        run.events.append(body)
        if len(run.events) > 40:
            run.events = run.events[-40:]
        brain._event(run.call_id, body)

    ctx: SessionContext = run.ctx
    op = str(args.get("op") or "").strip()
    sid = clean_session_id(args.get("session_id") or "")
    ws = workspace(ctx)
    ensure_workspace(ws)
    try:
        if op == "list":
            result = _files_list(ws, sid, args)
        elif op == "read":
            result = _files_read(ws, sid, args)
        elif op == "write":
            result = _files_write(ws, sid, args)
        elif op == "edit":
            result = _files_edit(ws, sid, args)
        elif op == "mkdir":
            result = _files_mkdir(ws, sid, args)
        elif op == "stat":
            result = _files_stat(ws, sid, args)
        elif op == "delete":
            result = _files_delete(brain, run, ws, sid, args, emit)
            if result is None:
                return  # result already sent (card flow)
        elif op == "sysinfo":
            result = _sysinfo(ws)
        elif op == "workspace":
            result = _workspace_op(ws, sid, args)
        else:
            brain._fail(run.call_id, "usage", f"unknown files op: {op}")
            return
    except ExecError as exc:
        brain._result(run.call_id, {"status": "error", "code": exc.code,
                                    "error": str(exc)})
        return
    except Exception as exc:  # noqa: BLE001 — one bad op never kills the socket
        brain._result(run.call_id, {"status": "error", "code": "failed",
                                    "error": f"{type(exc).__name__}: {str(exc)[:300]}"})
        return
    brain._result(run.call_id, result)


def _guard_path(ws: Path, host: Path, linux_path: str) -> None:
    if shell_policy.is_secret_path(str(linux_path), ws) or \
            shell_policy.is_secret_path(str(host), ws):
        raise ExecError("blocked", "المسار ده محمي ومش متاح.")


def _files_list(ws: Path, sid: str, args: dict) -> dict:
    linux = str(args.get("path") or "/var/minis")
    virtual = _virtual_listing(ws, sid, linux)
    if virtual is not None:
        return {"status": "ok", "path": linux, "entries": virtual}
    host = map_path(ws, sid, linux)
    _guard_path(ws, host, linux)
    if not host.exists():
        raise ExecError("not_found", f"المجلد مش موجود: {linux}")
    if not host.is_dir():
        raise ExecError("not_a_directory", f"المسار ده ملف مش مجلد: {linux}")
    entries = []
    for child in sorted(host.iterdir(), key=lambda p: p.name.lower()):
        try:
            st = child.stat()
            entries.append({
                "name": child.name, "is_dir": child.is_dir(),
                "is_symlink": child.is_symlink(),
                "size": st.st_size if child.is_file() else 0,
                "modified_ms": int(st.st_mtime * 1000)})
        except OSError:
            continue
    return {"status": "ok", "path": linux, "entries": entries}


def _virtual_listing(ws: Path, sid: str, linux: str) -> list | None:
    p = linux.rstrip("/") or "/"
    now = int(time.time() * 1000)

    def entry(name: str) -> dict:
        return {"name": name, "is_dir": True, "is_symlink": False,
                "size": 0, "modified_ms": now}

    if p == "/":
        return [entry(n) for n in ("var", "root", "home", "tmp")]
    if p == "/var":
        return [entry("minis")]
    if p == "/var/minis":
        names = list(PER_SESSION_SUBDIRS) + list(GLOBAL_SUBDIRS) + ["mounts"]
        return [entry(n) for n in names]
    if p == "/home":
        return [entry("wanees")]
    return None


def _files_read(ws: Path, sid: str, args: dict) -> dict:
    linux = str(args.get("path") or "")
    if not linux:
        raise ExecError("usage", "path is required")
    host = map_path(ws, sid, linux)
    _guard_path(ws, host, linux)
    if not host.exists():
        raise ExecError("not_found", f"الملف مش موجود: {linux}")
    if host.is_dir():
        raise ExecError("is_directory", f"المسار ده مجلد: {linux}")
    size = host.stat().st_size
    raw = host.read_bytes() if size <= max(READ_CAP, B64_CAP) else None
    if raw is None:
        # Huge file: stream the requested line window only.
        return _read_window(host, linux, args, size)
    binary = b"\x00" in raw[:8192]
    if binary or str(args.get("encoding") or "") == "base64":
        if size > B64_CAP:
            raise ExecError("too_large", f"الملف كبير ({size} بايت).")
        return {"status": "ok", "path": linux, "size": size,
                "binary": binary, "encoding": "base64",
                "data": base64.b64encode(raw).decode("ascii")}
    text = raw.decode("utf-8", "replace")
    # Match the phone reader's line counting (readLines): a trailing
    # newline ends the last line, it does not add an empty one.
    lines = text.split("\n")
    if lines and lines[-1] == "" and text.endswith("\n"):
        lines.pop()
    total = len(lines)
    direction = str(args.get("direction") or "head")
    offset = max(1, int(args.get("offset") or 1))
    count = args.get("lines")
    if direction == "tail":
        n = int(count) if count else total
        start = max(0, total - n)
        chosen = lines[start:]
        show_start = start + 1
    else:
        start = min(offset - 1, total)
        end = min(start + int(count), total) if count else total
        chosen = lines[start:end]
        show_start = start + 1
    content = "\n".join(chosen)
    max_chars = min(int(args.get("max_chars") or READ_CAP), READ_CAP)
    truncated = len(content) > max_chars
    if truncated:
        content = content[:max_chars]
    return {"status": "ok", "path": linux, "size": size, "binary": False,
            "encoding": "utf-8", "content": content, "total_lines": total,
            "showing_start": show_start,
            "showing_end": show_start + len(chosen) - 1 if chosen else show_start,
            "truncated": truncated}


def _read_window(host: Path, linux: str, args: dict, size: int) -> dict:
    offset = max(1, int(args.get("offset") or 1))
    count = int(args.get("lines") or 500)
    direction = str(args.get("direction") or "head")
    chosen: list[str] = []
    total = 0
    with host.open("r", encoding="utf-8", errors="replace") as f:
        for i, line in enumerate(f, start=1):
            total = i
            if direction == "head" and offset <= i < offset + count:
                chosen.append(line.rstrip("\n"))
    if direction == "tail":
        with host.open("r", encoding="utf-8", errors="replace") as f:
            all_lines = f.readlines()
        chosen = [ln.rstrip("\n") for ln in all_lines[-count:]]
        total = len(all_lines)
    return {"status": "ok", "path": linux, "size": size, "binary": False,
            "encoding": "utf-8", "content": "\n".join(chosen),
            "total_lines": total, "showing_start": offset,
            "showing_end": offset + len(chosen) - 1, "truncated": True}


def _files_write(ws: Path, sid: str, args: dict) -> dict:
    linux = str(args.get("path") or "")
    if not linux:
        raise ExecError("usage", "path is required")
    host = map_path(ws, sid, linux)
    _guard_path(ws, host, linux)
    # The Feed view is read-only for the agent; the app syncs its own
    # Feed posts in with source "app_sync" and they land read-only.
    app_sync = str(args.get("source") or "") == "app_sync"
    if _is_read_only(ws, host) and not app_sync:
        raise ExecError("read_only", "المسار ده للقراءة بس.")
    if "content_b64" in args and args.get("content_b64") is not None:
        data = base64.b64decode(str(args["content_b64"]))
    else:
        data = str(args.get("content") or "").encode("utf-8")
    if len(data) > WRITE_CAP:
        raise ExecError("too_large", "المحتوى أكبر من الحد المسموح في مرة واحدة.")
    if app_sync:
        _feed_make_writable(ws, host)
    host.parent.mkdir(parents=True, exist_ok=True)
    if args.get("append"):
        with host.open("ab") as f:
            f.write(data)
    else:
        host.write_bytes(data)
    if app_sync:
        _feed_make_readonly(ws, host)
    return {"status": "ok", "path": linux, "size": host.stat().st_size}


def _feed_dirs(ws: Path, host: Path):
    feed_root = (ws / "global" / "feed").resolve()
    try:
        rel = host.resolve().relative_to(feed_root)
    except ValueError:
        return []
    dirs = [feed_root]
    cur = feed_root
    for part in rel.parts[:-1]:
        cur = cur / part
        dirs.append(cur)
    return dirs


def _feed_make_writable(ws: Path, host: Path) -> None:
    for d in _feed_dirs(ws, host):
        try:
            os.chmod(d, 0o755)
        except OSError:
            pass
    try:
        if host.exists():
            os.chmod(host, 0o644)
    except OSError:
        pass


def _feed_make_readonly(ws: Path, host: Path) -> None:
    try:
        os.chmod(host, 0o444)
    except OSError:
        pass
    for d in _feed_dirs(ws, host):
        try:
            os.chmod(d, 0o555)
        except OSError:
            pass


def _files_edit(ws: Path, sid: str, args: dict) -> dict:
    linux = str(args.get("path") or "")
    old = str(args.get("old") or "")
    new = str(args.get("new") or "")
    if not linux or not old:
        raise ExecError("usage", "path and old are required")
    host = map_path(ws, sid, linux)
    _guard_path(ws, host, linux)
    if _is_read_only(ws, host):
        raise ExecError("read_only", "المسار ده للقراءة بس.")
    if not host.exists() or host.is_dir():
        raise ExecError("not_found", f"الملف مش موجود: {linux}")
    text = host.read_text(encoding="utf-8", errors="replace")
    occurrences = text.count(old)
    if occurrences == 0:
        return {"status": "error", "code": "not_found",
                "error": "النص المطلوب مش موجود في الملف.", "occurrences": 0}
    if args.get("replace_all"):
        text = text.replace(old, new)
        replaced = occurrences
    else:
        text = text.replace(old, new, 1)
        replaced = 1
    host.write_text(text, encoding="utf-8")
    return {"status": "ok", "path": linux, "occurrences": occurrences,
            "replaced": replaced, "size": host.stat().st_size}


def _files_mkdir(ws: Path, sid: str, args: dict) -> dict:
    linux = str(args.get("path") or "")
    host = map_path(ws, sid, linux)
    _guard_path(ws, host, linux)
    app_sync = str(args.get("source") or "") == "app_sync"
    if _is_read_only(ws, host) and not app_sync:
        raise ExecError("read_only", "المسار ده للقراءة بس.")
    if app_sync:
        _feed_make_writable(ws, host)
    host.mkdir(parents=True, exist_ok=True)
    if app_sync:
        _feed_make_readonly(ws, host)
    return {"status": "ok", "path": linux, "created": True}


def _files_stat(ws: Path, sid: str, args: dict) -> dict:
    linux = str(args.get("path") or "")
    if _virtual_listing(ws, sid, linux) is not None:
        return {"status": "ok", "path": linux, "exists": True,
                "is_dir": True, "size": 0, "modified_ms": int(time.time() * 1000)}
    host = map_path(ws, sid, linux)
    if not host.exists():
        return {"status": "ok", "path": linux, "exists": False}
    st = host.stat()
    return {"status": "ok", "path": linux, "exists": True,
            "is_dir": host.is_dir(), "size": st.st_size,
            "modified_ms": int(st.st_mtime * 1000)}


def _files_delete(brain, run, ws: Path, sid: str, args: dict, emit):
    """Returns the result dict, or None when the card flow already sent it."""
    linux = str(args.get("path") or "")
    host = map_path(ws, sid, linux)
    _guard_path(ws, host, linux)
    app_sync = str(args.get("source") or "") == "app_sync"
    if _is_read_only(ws, host) and not app_sync:
        raise ExecError("read_only", "المسار ده للقراءة بس.")
    if not host.exists():
        raise ExecError("not_found", f"المسار مش موجود: {linux}")
    if app_sync:
        _feed_make_writable(ws, host)
        if host.is_dir():
            shutil.rmtree(host)
        else:
            host.unlink()
        return {"status": "ok", "path": linux, "deleted": True}
    source = str(args.get("source") or "agent")
    if source == "agent":
        ctx = run.ctx
        card = gate.request_approval(
            ctx, "file_delete", {"rel": linux},
            f"حذف {linux} من مساحة الشغل على السيرفر")
        status = _await_decision(brain, run, card, emit)
        if status != "approved":
            _emit_approval_result(brain, emit, card["id"],
                                  status if status in ("denied", "expired") else "denied", "")
            brain._result(run.call_id, {
                "status": status, "path": linux, "deleted": False,
                "error": "مفيش حاجة اتحذفت: الموافقة ما جاتش."})
            return None
        claim = gate.claim_execution(card["id"], ctx.user_id)
        if not claim.get("claimed"):
            _emit_approval_result(brain, emit, card["id"], "denied",
                                  str(claim.get("reason") or ""))
            brain._result(run.call_id, {
                "status": "blocked", "path": linux, "deleted": False,
                "error": "الحذف اترفض لأسباب أمان."})
            return None
        _delete_host(host)
        gate.finish_execution(card["id"], True, f"deleted {linux}")
        _emit_approval_result(brain, emit, card["id"], "approved", "اتحذف ✔")
        brain._result(run.call_id, {"status": "ok", "path": linux, "deleted": True})
        return None
    _delete_host(host)
    return {"status": "ok", "path": linux, "deleted": True}


def _delete_host(host: Path) -> None:
    if host.is_dir() and not host.is_symlink():
        shutil.rmtree(host)
    else:
        host.unlink()


def _dir_size(path: Path, cap_files: int = 20000) -> int:
    total = 0
    count = 0
    for root, _dirs, files in os.walk(path):
        for name in files:
            count += 1
            if count > cap_files:
                return total
            try:
                total += (Path(root) / name).stat().st_size
            except OSError:
                continue
    return total


def _sysinfo(ws: Path) -> dict:
    load = {}
    try:
        parts = Path("/proc/loadavg").read_text().split()
        load = {"load1": float(parts[0]), "load5": float(parts[1]),
                "load15": float(parts[2])}
    except Exception:
        pass
    mem = {}
    try:
        for line in Path("/proc/meminfo").read_text().splitlines():
            if line.startswith(("MemTotal:", "MemAvailable:")):
                key, _, rest = line.partition(":")
                mem[key] = int(rest.split()[0])
    except Exception:
        pass
    return {"status": "ok", "load": load, "mem": mem,
            "workspace_bytes": _dir_size(ws),
            "cpu_count": os.cpu_count() or 0}


def _workspace_op(ws: Path, sid: str, args: dict) -> dict:
    action = str(args.get("action") or "status")
    if action == "status":
        sizes = {}
        for name in ("sessions", "global", "root", "tmp", "backups"):
            p = ws / name
            sizes[name] = _dir_size(p) if p.exists() else 0
        backups = sorted((ws / "backups").glob("workspace-*.tar.gz"),
                         key=lambda p: p.stat().st_mtime) \
            if (ws / "backups").exists() else []
        return {"status": "ok", "ready": True, "sizes": sizes,
                "total_bytes": sum(sizes.values()),
                "backups": [{"name": b.name, "size": b.stat().st_size,
                             "modified_ms": int(b.stat().st_mtime * 1000)}
                            for b in backups]}
    if action == "prepare":
        ensure_workspace(ws)
        for sub in PER_SESSION_SUBDIRS:
            _session_dir(ws, sid, sub).mkdir(parents=True, exist_ok=True)
        return {"status": "ok", "ready": True}
    if action == "reset":
        keep = bool(args.get("keep_user_data"))
        backup = _backup_workspace(ws)
        for name in ("root", "tmp", "system"):
            p = ws / name
            if p.exists():
                shutil.rmtree(p)
        if not keep:
            for name in ("sessions", "global"):
                p = ws / name
                if p.exists():
                    shutil.rmtree(p)
        marker = ws / ".wanees-bootstrap"
        try:
            marker.unlink()
        except OSError:
            pass
        ensure_workspace(ws)
        return {"status": "ok", "reset": True, "keep_user_data": keep,
                "backup": backup.name if backup else None}
    if action == "restore":
        backups = sorted((ws / "backups").glob("workspace-*.tar.gz"),
                         key=lambda p: p.stat().st_mtime) \
            if (ws / "backups").exists() else []
        if not backups:
            raise ExecError("no_backup", "مفيش نسخة احتياطية متاحة.")
        latest = backups[-1]
        with tarfile.open(latest, "r:gz") as tar:
            members = [m for m in tar.getmembers()
                       if not m.name.startswith(("backups/", "/"))
                       and ".." not in Path(m.name).parts]
            tar.extractall(ws, members=members)
        return {"status": "ok", "restored": latest.name}
    raise ExecError("usage", f"unknown workspace action: {action}")


def _backup_workspace(ws: Path) -> Path | None:
    backups = ws / "backups"
    backups.mkdir(parents=True, exist_ok=True)
    stamp = time.strftime("%Y%m%d-%H%M%S", time.gmtime())
    target = backups / f"workspace-{stamp}.tar.gz"
    try:
        with tarfile.open(target, "w:gz") as tar:
            for name in ("sessions", "global", "root"):
                p = ws / name
                if p.exists():
                    tar.add(p, arcname=name)
        return target
    except Exception:
        return None

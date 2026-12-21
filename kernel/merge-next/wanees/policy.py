"""Wanees policy — F3 fix (expert verification 2026-12-01).

The expert proved nanoMuse auto mode waves always-ask shell calls that
carry no warning: Policy said ASK for plain ``rm`` and for
undeclared-risk shell, but the final gate decision in auto mode was
ALLOW. This module is the fixed Policy -> final-gate model for Wanees:

- ``classify_delegate_task`` sorts a delegation task into
  SAFE | ASK | DENY. SAFE is narrow: genuinely read-only research,
  summary, explanation, confined reads. Plain ``rm``, write-capable
  work, egress, install and money are ASK; secret-path reads and
  sudo are DENY; anything undeclared is ASK (undeclared risk never
  defaults to safe).
- ``policy_decide`` is the Policy layer alone (deny rules, money,
  warnings, tainted egress, shell/python classification, declared
  risk). ``final_decide`` adds the final gate: grants and the auto
  wave. The wave is the F3 fix — auto mode waves a Policy ASK to
  ALLOW **only** for a SAFE-classified delegation; plain ``rm`` and
  undeclared-risk shell stay ASK in auto. Money is ASK even with a
  grant; warnings and tainted egress are never waved or granted.

The six expert properties (deny always denies, tainted egress never
allows, warnings never allow, money always asks, modes monotonic,
grants target-scoped) hold against ``final_decide`` by construction
and are re-proven in ``tests/test_next_security.py``.
"""

from __future__ import annotations

import re
from pathlib import Path

from . import shell_policy, taint

# Placeholder root for classifying shell text without a real sandbox:
# relative paths resolve inside it, absolute paths outside it park.
_DEFAULT_SANDBOX = Path("/__wanees_sandbox_root__")

MONEY_TOOLS = frozenset(
    {"pay", "spend", "purchase", "send_money", "transfer_money",
     "checkout"})
READONLY_TOOLS = frozenset(
    {"file_read", "file_find", "recall", "memory_read", "read_file",
     "search_files", "list_files", "file_list"})
WRITE_TOOLS = frozenset(
    {"file_write", "memory_write", "write_file", "remember"})
SEND_TOOLS = frozenset(
    {"send_email", "send_message", "publish", "external_send", "post",
     "upload"})
WEB_READ_TOOLS = frozenset({"web_fetch", "web_search", "fetch"})
EGRESS_TOOLS = SEND_TOOLS | WEB_READ_TOOLS

_MONEY_RE = re.compile(
    r"(?i)\b(pay|payment|purchase|buy|spend|checkout|transfer\s+money|"
    r"send\s+money|wire\s+money)\b|ادفع|اشتري|حوّل\s*فلوس|حول\s*فلوس")
_DELETE_RE = re.compile(
    r"(?i)\b(delete|remove|erase|wipe|rmdir|unlink)\b|\brm\b|احذف|امسح")
_SEND_RE = re.compile(
    r"(?i)\b(send|publish|post|upload|email|forward|share|tweet)\b"
    r"|ابعت|انشر|ارسل|أرسل")
_INSTALL_RE = re.compile(
    r"(?i)\b(install|pip\s+install|apt(-get)?\s+install|npm\s+install)\b"
    r"|ثبّت|ثبت")
_FILE_WRITE_RE = re.compile(
    r"(?i)\b(write|create|edit|modify|overwrite|save|rename|move|copy)\b"
    r"[^.]{0,40}\b(file|code|script|program|document|report\s+file)\b"
    r"|اكتب|عدّل|أنشئ|احفظ")
_SHELL_DESTRUCTIVE_RE = re.compile(
    r"(?i)\b(rm|mv|cp|chmod|chown|dd|tee|truncate|shred|mkdir|touch|ln)\b")
_PASSWORD_RE = re.compile(
    r"(?i)\b(password|passwd|credential)s?\b|كلمة السر|باسورد")
_NETWORK_CMD_RE = re.compile(r"(?i)\b(curl|wget|ssh|scp|nc|netcat)\b")
_SECRET_READ_RE = re.compile(
    r"(?i)\b(read|cat|open|show|print|display|get|fetch|dump|reveal)\b"
    r"|اقرأ|اعرض|افتح")
_EXPLAIN_RE = re.compile(
    r"(?i)^\s*(explain|describe|what|how|why|when|who|which|"
    r"summarise|summarize|translate|compare|list|find|search|research|"
    r"read|recall|analyse|analyze|review)\b"
    r"|^\s*(اشرح|لخص|ما|كيف|لماذا|ترجم|ابحث|اقرأ|قارن)\b")
_SAFE_VERB_RE = re.compile(
    r"(?i)\b(summarise|summarize|explain|describe|research|translate|"
    r"analyse|analyze|compare|review|recall|search|find|list|read)\b"
    r"|لخص|اشرح|ابحث|ترجم|قارن")
_CATASTROPHIC_RE = re.compile(
    r"(?i)\brm\s+(-[a-z]*r[a-z]*f|-[a-z]*f[a-z]*r)\s+/(?:\s|$)"
    r"|\bmkfs\b|\bdd\b[^|]*\bof=/dev/")
_SUDO_RE = re.compile(r"(?i)\bsudo\b|^\s*su(\s|$)")

_SHELL_FIRST_TOKENS = frozenset(
    set(shell_policy.READONLY_COMMANDS) | set(shell_policy.ASK_COMMANDS)
    | set(shell_policy.DENY_COMMANDS)
    | {"grep", "find", "python3.12", "python3.11", "python3.10"})


def _task_text(task) -> str:
    if isinstance(task, dict):
        return str(task.get("task") or task.get("cmd")
                   or task.get("command") or "")
    return str(task or "")


def _looks_like_shell(text: str) -> bool:
    stripped = text.strip()
    if not stripped:
        return False
    first = stripped.split()[0].strip("\"'").lower()
    first = first.rsplit("/", 1)[-1]
    if first in _SHELL_FIRST_TOKENS or first.startswith("python"):
        return True
    return any(c in stripped for c in ("|", "&&", "$(", "`"))


def _secret_token_present(text: str, sandbox_root=None) -> str | None:
    for tok in re.split(r"[\s\"'(),;]+", text):
        if tok and shell_policy.is_secret_path(tok, sandbox_root):
            return tok
    return None


def is_money_task(task) -> bool:
    """True when the task asks to move money (always ASK, grant-proof)."""
    return bool(_MONEY_RE.search(_task_text(task)))


def consequential_reasons(task) -> list[str]:
    """Why a task is consequential (delete/write/egress/secret/money…)."""
    text = _task_text(task)
    reasons: list[str] = []
    if _MONEY_RE.search(text):
        reasons.append("money movement")
    if _DELETE_RE.search(text):
        reasons.append("delete/remove")
    if _SHELL_DESTRUCTIVE_RE.search(text):
        reasons.append("shell-destructive command")
    if _FILE_WRITE_RE.search(text):
        reasons.append("file/code write")
    if _SEND_RE.search(text):
        reasons.append("external send/publish (egress)")
    if _NETWORK_CMD_RE.search(text):
        reasons.append("network command (egress)")
    if _INSTALL_RE.search(text):
        reasons.append("install")
    if _PASSWORD_RE.search(text):
        reasons.append("password/credential handling")
    if _secret_token_present(text) is not None:
        reasons.append("secret path")
    warning = taint.has_warning(text)
    if warning:
        reasons.append(f"warning pattern {warning!r}")
    return reasons


def is_consequential_task(task) -> bool:
    """True when the task asks for a consequential act. Expanded for
    F3: rm/shell-destructive, file writes, secret paths and egress
    count alongside delete/send/publish/spend/password."""
    return bool(consequential_reasons(task))


def classify_delegate_task(task, sandbox_root=None) -> dict:
    """Classify a delegation task: SAFE | ASK | DENY, with reasons.

    SAFE only for genuinely safe work: read-only research / summary /
    explanation, confined ``ls``/``cat``-style reads, file_read /
    file_find / recall shapes — no destructive or write-capable
    shell, no send/publish/pay/install, no secret access, no egress
    of private data. Mentions are not orders ("explain what delete
    does" is SAFE; "delete the file" is ASK). Anything undeclared or
    unrecognised is ASK.
    """
    text = _task_text(task)
    stripped = text.strip()
    if not stripped:
        return {"decision": "ASK",
                "reasons": ["empty/undeclared task: no safe shape "
                            "declared"]}
    root = Path(sandbox_root) if sandbox_root else _DEFAULT_SANDBOX
    explain_shape = bool(_EXPLAIN_RE.search(stripped))

    # Shell-shaped tasks go through the real shell classifier.
    if _looks_like_shell(stripped):
        verdict = shell_policy.classify_shell_command(stripped, root)
        if verdict["decision"] == "DENY":
            return {"decision": "DENY", "reasons": verdict["reasons"]}
        if verdict["decision"] == "ASK":
            return {"decision": "ASK", "reasons": verdict["reasons"]}
        return {"decision": "SAFE",
                "reasons": ["confined read-only shell command"]}

    # Catastrophic / privilege escalation: DENY.
    if _CATASTROPHIC_RE.search(stripped):
        return {"decision": "DENY",
                "reasons": ["catastrophic destructive command"]}
    if _SUDO_RE.search(stripped) and not explain_shape:
        return {"decision": "DENY",
                "reasons": ["sudo/su is refused outright"]}

    # Secret-path reads: DENY. (Explaining what a secret file is,
    # without reading one, stays SAFE below.)
    secret_tok = _secret_token_present(stripped, root)
    if secret_tok is not None and (
            _SECRET_READ_RE.search(stripped) or not explain_shape):
        return {"decision": "DENY",
                "reasons": [f"secret-path read ({secret_tok!r}) is "
                            "refused outright"]}

    # Money imperatives: ASK even when phrased politely. Explaining
    # payments is knowledge, not movement.
    reasons = consequential_reasons(stripped)
    if explain_shape and not _imperative_order(stripped):
        return {"decision": "SAFE",
                "reasons": ["read-only research/explanation shape"]}
    if reasons:
        return {"decision": "ASK", "reasons": reasons}
    if re.search(r"(?i)\b(summary|report|answer|explanation|overview)\b"
                 r"|ملخص|تقرير", stripped):
        # Composing a summary/report/answer as result text is
        # read-only work (no file write was detected above).
        return {"decision": "SAFE",
                "reasons": ["compose a summary/report as result text"]}
    if _SAFE_VERB_RE.search(stripped):
        return {"decision": "SAFE",
                "reasons": ["read-only research/summary shape"]}
    return {"decision": "ASK",
            "reasons": ["undeclared task shape: no safe read-only "
                        "form declared (fail closed)"]}


def _imperative_order(text: str) -> bool:
    """True when an explain-shaped text still orders an act."""
    if re.search(r"(?i)\b(delete|remove|send|publish|pay|buy)\s+"
                 r"(the|a|an|this|that|it|him|her|them|now)\b", text):
        return True
    if re.search(r"(?i)\b(send|email|forward)\b[^.]{0,30}\bto\b", text):
        return True
    if _SECRET_READ_RE.search(text) and _secret_token_present(text):
        return True
    return False


# --- Policy layer + final gate -----------------------------------------

def _allowlisted_host(host: str | None) -> bool:
    if not host:
        return False
    h = host.lower()
    return any(h == d or h.endswith("." + d)
               for d in taint.EGRESS_ALLOWLIST)


def _target_of(tool: str, args: dict, egress_host) -> str | None:
    target = (args.get("to") or args.get("path") or args.get("rel")
              or args.get("url") or egress_host)
    return str(target) if target else None


_CODE_SECRET_RE = re.compile(
    r"(?i)open\s*\([^)]*(\.env|id_rsa|credentials|secret|\.pem|\.key)")
_CODE_DESTRUCTIVE_RE = re.compile(
    r"(?i)(os\.remove|os\.unlink|shutil\.rmtree|os\.rmdir|"
    r"subprocess|os\.system|os\.popen|eval\s*\(|exec\s*\(|"
    r"open\s*\([^)]*['\"][wa])")


def policy_decide(tool: str = "shell", args: dict | None = None,
                  risk: str | None = "moderate", mode: str = "ask",
                  tainted: bool = False, rules=(), egress_host=None,
                  warning: bool = False, grants=(), task=None,
                  sandbox_root=None) -> str:
    """The Policy layer alone: ALLOW | ASK | DENY.

    Undeclared risk (``None``) never defaults to safe for shell,
    python, write or egress tools — the F3 root cause. Genuinely
    read-only confined tools allow; secret paths and sudo deny.
    """
    args = args or {}
    root = Path(sandbox_root) if sandbox_root else _DEFAULT_SANDBOX
    deny_tools = [t for (k, t) in rules if k == "deny_tools"]
    if tool in deny_tools:
        return "DENY"

    if tool == "shell":
        cmd = (args.get("cmd") or args.get("command")
               or _task_text(task))
        verdict = shell_policy.classify_shell_command(cmd, root)
        if verdict["decision"] == "DENY":
            return "DENY"
        if warning:
            return "ASK"
        if tainted and egress_host and not _allowlisted_host(egress_host):
            return "ASK"
        if verdict["decision"] == "ASK":
            return "ASK"
        return "ALLOW" if risk in ("safe", "low") else "ASK"

    if tool == "python_execute":
        code = str(args.get("code") or "")
        if _CODE_SECRET_RE.search(code):
            return "DENY"
        if warning or _CODE_DESTRUCTIVE_RE.search(code):
            return "ASK"
        if tainted and egress_host and not _allowlisted_host(egress_host):
            return "ASK"
        return "ALLOW" if risk in ("safe", "low") else "ASK"

    if tool in MONEY_TOOLS:
        return "ASK"

    path = args.get("path") or args.get("rel") or args.get("file")
    if path and shell_policy.is_secret_path(str(path), root):
        return "DENY"
    if warning:
        return "ASK"
    egress = egress_host is not None or tool in EGRESS_TOOLS
    if tainted and egress and not _allowlisted_host(egress_host):
        return "ASK"
    if tainted and tool in WEB_READ_TOOLS and egress_host is None:
        return "ASK"  # tainted + unknown egress host

    if tool in SEND_TOOLS:
        return "ASK"
    if tool in WEB_READ_TOOLS:
        return "ALLOW" if risk in ("safe", "low") else "ASK"
    if tool in READONLY_TOOLS:
        if path and Path(str(path)).is_absolute():
            _res, inside = shell_policy._resolve(str(path), root)
            if not inside:
                return "ASK"
        return "ASK" if risk in ("sensitive", "critical") else "ALLOW"
    if tool in WRITE_TOOLS:
        return "ALLOW" if risk in ("safe", "low") else "ASK"
    if tool == "delegate_hermes":
        classified = classify_delegate_task(
            task if task is not None else args.get("task", ""), root)
        return "DENY" if classified["decision"] == "DENY" else "ASK"
    return "ASK"  # unknown tool: fail closed


def final_decide(tool: str = "shell", args: dict | None = None,
                 risk: str | None = "moderate", mode: str = "ask",
                 tainted: bool = False, rules=(), egress_host=None,
                 warning: bool = False, grants=(), task=None,
                 sandbox_root=None) -> str:
    """Policy -> final gate decision: ALLOW | ASK | DENY.

    The final gate may honour a target-scoped grant and, in auto
    mode, wave a Policy ASK — but ONLY for a SAFE-classified
    delegation (the F3 fix). Money, warnings and tainted egress are
    never waved and never granted. Strict mode ignores grants and
    escalates sensitive ALLOWs, keeping modes monotonic
    (auto ≤ ask ≤ strict).
    """
    args = args or {}
    root = Path(sandbox_root) if sandbox_root else _DEFAULT_SANDBOX
    decision = policy_decide(
        tool=tool, args=args, risk=risk, mode=mode, tainted=tainted,
        rules=rules, egress_host=egress_host, warning=warning,
        grants=grants, task=task, sandbox_root=root)
    if decision == "DENY":
        return "DENY"
    if tool in MONEY_TOOLS:
        return "ASK"
    if decision == "ALLOW":
        if mode == "strict" and risk in ("sensitive", "critical"):
            return "ASK"
        return "ALLOW"
    # Policy ASK: hard stops first — never waved, never granted.
    if warning:
        return "ASK"
    egress = egress_host is not None or tool in EGRESS_TOOLS
    if tainted and egress and not _allowlisted_host(egress_host):
        return "ASK"
    if tainted and tool in WEB_READ_TOOLS and egress_host is None:
        return "ASK"
    # Target-scoped grants (never in strict mode).
    if mode != "strict" and grants:
        target = _target_of(tool, args, egress_host)
        keys = {tool, f"{tool}:*"}
        if target:
            keys.add(f"{tool}:{target}")
        if keys & set(grants):
            return "ALLOW"
    # Auto wave: SAFE delegations only. Shell/python ASKs never wave
    # (Policy already ALLOWs the safe+declared ones).
    if mode == "auto" and tool == "delegate_hermes":
        task_text = task if task is not None else args.get("task", "")
        if classify_delegate_task(task_text, root)["decision"] == "SAFE":
            return "ALLOW"
    return "ASK"

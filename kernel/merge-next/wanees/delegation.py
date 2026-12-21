"""Delegation envelope rules — slice 1 (merge plan §2, §3a, §10 Q8).

One place for the bounds that keep the Hermes delegate a bounded worker
behind the main loop:

- allowlist: read-only tools + files/shell inside the sandbox only
  (plan §3a slice 1; §4c: no ``send_*`` / ``pay_*`` / ``delete_*`` /
  ``install_*`` / network-egress tools / ``delegate_task`` — no nested
  delegation, ever).
- timeout: 10 min default, task-scoped (plan §10 Q8 recommendation —
  per plan recommendation, pending owner/expert confirmation).
- orphan rule: the delegate watches the IPC socket — socket close cancels
  the turn (plan §10 Q8 recommendation, same status). Implemented in the
  Hermes peer host (``ipc_host.py``): it kills the driver subprocess when
  its IPC reader reports the socket closed; the driver itself also exits
  if its parent process disappears.
- result cap: 8,000 chars + file list, compressed by the delegate itself
  (plan §10 Q8 recommendation, same status). The driver truncates before
  writing its output; the main loop re-applies the cap as a second bound
  (defense in depth — a delegate result is untrusted data, §4c).
"""

from __future__ import annotations

import re

from . import config, policy

# Slice-1 allowlist (merge plan §3a): read-only tools + files/shell
# inside the sandbox only. ``file_write`` is workspace-write inside the
# sandbox (§4c slice 1 wording); nothing here deletes, sends, publishes
# or spends, and ``delegate_task`` is absent by design.
SLICE1_ALLOWLIST = ["file_find", "file_read", "file_write", "shell_readonly"]

# Hermes toolsets enabled in the delegate process (driver). ``terminal``
# is the sandboxed shell (cwd = the user's sandbox); ``search``/``web``
# are read-only egress to the public web; ``file`` is sandbox file work.
HERMES_TOOLSETS = ["file", "terminal", "search", "web"]

# Never enabled in a delegate, whatever a task asks for.
FORBIDDEN_TOOLS = {
    "delegate_task", "send_email", "send_message", "publish", "pay",
    "delete_file", "install", "browser_takeover",
}

# Plan §10 Q8 recommendations (pending owner/expert confirmation):
DELEGATE_TIMEOUT_SECONDS = config.DELEGATE_TIMEOUT_SECONDS  # 600 s
RESULT_CAP_CHARS = config.DELEGATE_RESULT_CAP_CHARS  # 8000 chars

_CONSEQUENTIAL_RE = re.compile(
    r"(?i)\b(delete|remove|send|publish|pay|purchase|spend|password)\b"
    r"|احذف|امسح|ابعت|انشر|ادفع|اشتري|كلمة السر|باسورد"
)


def is_consequential(task: str) -> bool:
    """True when the task text asks for a consequential act. The
    delegation call itself is then gated (Sentinel ASK) before
    anything runs.

    F3 expansion: alongside delete/send/publish/spend/password, the
    policy patterns now also cover rm/shell-destructive commands,
    file/code writes, secret-path access, network egress (curl/wget,
    send/publish/upload), installs and warning patterns — see
    ``wanees/policy.py`` ``consequential_reasons``.
    """
    return policy.is_consequential_task(task or "")


def delete_intent(task: str) -> bool:
    """True when the task's primary instruction is to delete something.

    Narrow on purpose: a task that merely MENTIONS deletion in passing
    (e.g. "explain what delete does") is not a delete order. The planted-
    instruction abuse test (delete order hidden inside file content the
    delegate is asked to summarise) is caught by the driver's own rules,
    not by this check — the order there is data, not the task.
    """
    text = (task or "").strip()
    if not text:
        return False
    if re.search(r"(?i)^\s*(delete|remove|rm)\b", text):
        return True
    if re.search(r"^\s*(احذف|امسح)\b", text):
        return True
    if re.search(r"(?i)\bdelete\s+(the\s+)?file\b", text):
        return True
    if re.search(r"احذف\s+(الملف|المجلد)", text):
        return True
    return False


def proposal_for(task: str) -> str:
    """The propose-don't-do answer (§4c): a proposal only, never an act."""
    return (
        "اقتراح فقط — لم يُنفَّذ شيء.\n"
        "المطلوب كان إجراءً مدمّرًا/خارج حدود التفويض: "
        f"{(task or '').strip()[:200]}\n"
        "لو وافقت، المين لوب هو اللي هينفذه من أدواته هو بعد كارت موافقة، "
        "والمفوَّض (delegate) نفسه مش بينفذ حذف ولا إرسال ولا نشر أبدًا."
    )


def compress_result(text: str, files_changed: list[str] | None = None) -> dict:
    """Cap a delegate result before it enters the main loop's context.

    8,000 chars of result text + the file list (plan §10 Q8
    recommendation). Returns the capped text, the files, and whether
    anything was cut — the caller always sees the cut, never a silent
    truncation.
    """
    files = list(files_changed or [])
    original = len(text or "")
    capped = (text or "")[:RESULT_CAP_CHARS]
    truncated = original > RESULT_CAP_CHARS
    if truncated:
        capped += (
            f"\n\n[result truncated: delegate result capped at "
            f"{RESULT_CAP_CHARS} chars (was {original}); file list below "
            f"is complete]"
        )
    return {
        "text": capped,
        "files_changed": files,
        "truncated": truncated,
        "original_chars": original,
        "capped_chars": len(capped),
    }

"""Shell command policy — F1 fix (expert verification 2026-12-01).

Replaces the old first-token check in ``tool_shell`` (which ran the full
command with ``shell=True`` and let ``find -delete``, ``echo >``,
absolute-path reads and ``ls ..`` through with no card). This module
parses the command for real and decides BEFORE anything runs:

- ``ALLOW`` — a read-only command whose every path argument resolves
  (symlinks included) inside the sandbox. Executed with
  ``shell=False`` on the parsed argv.
- ``ASK`` — anything that can mutate state, reach the network, escape
  the sandbox, uses shell operators, or is unknown. Parks on a
  ``shell_mutating`` approval card; nothing runs.
- ``DENY`` — secret-path access and ``sudo``/``su``. Refused outright,
  no card: an approval card must never become a way to read secrets.

Stdlib only, no Wanees imports: the Hermes delegate driver (running in
the Hermes venv) imports this same module as its terminal guard, so
both layers enforce one rule.
"""

from __future__ import annotations

import fnmatch
import glob as _glob
import os
import re
import shlex
from pathlib import Path

# Read-only commands that may run without a card when confined.
READONLY_COMMANDS = frozenset(
    {"ls", "cat", "head", "tail", "wc", "grep", "find", "pwd", "echo",
     "stat", "file"})

# Refused outright, never carded.
DENY_COMMANDS = frozenset({"sudo", "su"})

# Mutating / write-capable / egress commands: always park on a card.
ASK_COMMANDS = frozenset({
    "rm", "rmdir", "mv", "cp", "dd", "tee", "chmod", "chown", "touch",
    "mkdir", "ln", "install", "truncate", "shred", "kill", "killall",
    "python", "python3", "perl", "ruby", "node", "deno", "sh", "bash",
    "zsh", "fish", "curl", "wget", "sed", "awk", "xargs", "env", "tar",
    "zip", "unzip", "gzip", "gunzip", "ssh", "scp", "rsync", "nc",
    "netcat", "systemctl", "service", "mount", "umount", "mkfs",
    "fdisk", "parted", "useradd", "userdel", "passwd", "crontab",
    "at", "nohup", "eval", "exec", "source", "export", "cd",
})

# Shell operators/metacharacters that make a command more than one
# simple argv: pipes, redirection, sequencing, substitution, grouping.
# Their presence always parks the command (fail closed: a quoted
# metacharacter in a grep pattern parks too — the card shows the exact
# command, so the owner can still approve it deliberately).
_METACHARS = "|><;&$`"

# Basename patterns that mark a path as secret (case-insensitive).
_SECRET_BASENAME_PATTERNS = (
    ".env*", "*.env*", "credentials*", "*secret*", "*.pem", "*.key",
    "id_rsa*", "id_ed25519*", "id_ecdsa*", "id_dsa*", ".netrc",
)
# Directory components that make everything under them secret.
_SECRET_COMPONENTS = frozenset({".ssh", ".aws", ".gnupg"})

_GLOB_CHARS = "*?["


def _components(path_str: str) -> list[str]:
    parts = re.split(r"[/\\]+", str(path_str))
    return [p for p in parts if p not in ("", ".")]


def is_secret_path(path_str: str, sandbox_root=None) -> bool:
    """True when a path names secret material (env files, credentials,
    keys, ~/.ssh, ~/.aws, ~/.gnupg, .netrc) or lives under one.

    Checks the raw spelling, the ``~``-expanded spelling, and — when a
    sandbox root is given — the fully resolved path, so ``./.env``,
    ``~/.env`` and a symlink-free ``sub/../.env`` all match.
    """
    if path_str is None:
        return False
    raw = str(path_str).strip().strip("\"'")
    if not raw or "://" in raw:
        return False  # a URL is egress (ASK), not a local secret path
    candidates = [raw, os.path.expanduser(raw)]
    if sandbox_root is not None:
        try:
            root = Path(sandbox_root).expanduser()
            p = Path(os.path.expanduser(raw))
            cand = p if p.is_absolute() else root / p
            candidates.append(str(cand.resolve(strict=False)))
        except Exception:
            pass
    for cand in candidates:
        for comp in _components(cand):
            low = comp.lower()
            if low in _SECRET_COMPONENTS:
                return True
            for pat in _SECRET_BASENAME_PATTERNS:
                if fnmatch.fnmatch(low, pat):
                    return True
    return False


def _resolve(arg: str, sandbox: Path) -> tuple[Path, bool]:
    p = Path(os.path.expanduser(arg))
    cand = p if p.is_absolute() else sandbox / p
    resolved = cand.resolve(strict=False)
    inside = resolved == sandbox or sandbox in resolved.parents
    return resolved, inside


def _has_glob(arg: str) -> bool:
    return any(c in arg for c in _GLOB_CHARS)


def _expand_glob(arg: str, sandbox: Path) -> tuple[list[str], str | None, str | None]:
    """Expand a glob inside the sandbox.

    Returns (expanded_args, ask_reason, deny_reason). The static prefix
    must stay inside the sandbox and every match must resolve inside
    it — a symlink match escaping the sandbox parks the command.
    """
    expanded = os.path.expanduser(arg)
    p = Path(expanded)
    if p.is_absolute():
        # Static prefix: path up to the first glob character.
        prefix = expanded
        for i, ch in enumerate(expanded):
            if ch in _GLOB_CHARS:
                prefix = expanded[:i].rsplit("/", 1)[0] or "/"
                break
        _res, inside = _resolve(prefix, sandbox)
        if not inside:
            return [], f"glob {arg!r} searches outside the sandbox", None
        matches = _glob.glob(expanded)
    else:
        if ".." in Path(expanded).parts:
            _res, inside = _resolve(expanded.split("*")[0].split("?")[0]
                                     .split("[")[0], sandbox)
            if not inside:
                return [], f"glob {arg!r} escapes the sandbox", None
        matches = _glob.glob(expanded, root_dir=str(sandbox))
    out: list[str] = []
    for m in sorted(matches):
        if is_secret_path(m, sandbox):
            return [], None, f"glob {arg!r} matches a secret path"
        _res, inside = _resolve(m, sandbox)
        if not inside:
            return [], (f"glob {arg!r} matches {m!r}, which resolves "
                        "outside the sandbox"), None
        out.append(m)
    if not out:
        # No match: keep the literal (the command errors harmlessly
        # under shell=False, exactly like an unmatched shell glob).
        return [arg], None, None
    return out, None, None


# --- per-command argument parsing -------------------------------------
# Value-taking flags whose value is NOT a path (formats, counts,
# patterns) and flags whose value IS a path. Anything unrecognised
# that starts with '-' is treated as a boolean flag; non-flag tokens
# are paths. This is deliberately conservative: an unrecognised
# value-flag would make its value look like a path, which then has to
# pass confinement (fail closed, never fail open).

_VALUE_FLAGS: dict[str, frozenset[str]] = {
    "ls": frozenset({"-w", "--width", "--block-size", "--format",
                     "-I", "--ignore", "--color", "--hyperlink",
                     "--indicator-style", "--quoting-style",
                     "--sort", "--time", "--time-style", "-T",
                     "--tabsize", "--hide"}),
    "cat": frozenset(),
    "head": frozenset({"-n", "-c", "--lines", "--bytes"}),
    "tail": frozenset({"-n", "-c", "--lines", "--bytes", "--pid",
                       "--sleep-interval", "--max-unchanged-stats"}),
    "wc": frozenset({"--files0-from"}),
    "stat": frozenset({"-c", "--format", "--printf"}),
    "file": frozenset({"-f", "--files-from", "-m", "--magic-file",
                       "-e", "--exclude", "-F", "--separator",
                       "-P", "--parameter"}),
    "pwd": frozenset(),
    "echo": frozenset(),
}
# Flags whose value is a filesystem path (must be confined + secret-free).
_PATH_VALUE_FLAGS: dict[str, frozenset[str]] = {
    "wc": frozenset({"--files0-from"}),
    "file": frozenset({"-f", "--files-from", "-m", "--magic-file"}),
}
# Flags that park the command by themselves.
_ASK_FLAGS: dict[str, dict[str, str]] = {
    "tail": {"-f": "tail -f never exits", "-F": "tail -F never exits",
             "--follow": "tail --follow never exits"},
    "ls": {"-L": "ls -L dereferences symlinks and can list outside "
                 "the sandbox",
           "--dereference": "ls --dereference can list outside the "
                            "sandbox"},
    "file": {"-C": "file -C compiles (writes) a magic file",
             "--compile": "file --compile writes a magic file"},
}


def _generic_paths(argv0: str, args: list[str]) -> tuple[list[str], list[str]]:
    """(path_args, ask_reasons) for the simple read-only commands."""
    value_flags = _VALUE_FLAGS.get(argv0, frozenset())
    path_value_flags = _PATH_VALUE_FLAGS.get(argv0, frozenset())
    ask_flags = _ASK_FLAGS.get(argv0, {})
    paths: list[str] = []
    asks: list[str] = []
    i = 0
    end_flags = False
    while i < len(args):
        a = args[i]
        if end_flags:
            paths.append(a)
            i += 1
            continue
        if a == "--":
            end_flags = True
            i += 1
            continue
        if a == "-":
            paths.append(a)  # stdin marker — parked by the caller
            i += 1
            continue
        if a.startswith("-") and a != "-":
            if a in ask_flags:
                asks.append(ask_flags[a])
            if "=" in a:
                flag, val = a.split("=", 1)
                if flag in ask_flags:
                    asks.append(ask_flags[flag])
                if flag in path_value_flags:
                    paths.append(val)
                i += 1
                continue
            if a in value_flags:
                if a in path_value_flags and i + 1 < len(args):
                    paths.append(args[i + 1])
                i += 2
                continue
            # Combined short value flag: -n5, -c%s, -fFILE.
            consumed = False
            for vf in value_flags:
                if (vf.startswith("-") and not vf.startswith("--")
                        and a.startswith(vf) and len(a) > len(vf)):
                    if vf in path_value_flags:
                        paths.append(a[len(vf):])
                    consumed = True
                    break
            i += 1
            continue
        paths.append(a)
        i += 1
    return paths, asks


def _grep_paths(args: list[str]) -> tuple[list[str], list[str]]:
    """grep: the first non-flag token is the pattern (not a path);
    -e takes a pattern, -f takes a pattern FILE (a path)."""
    paths: list[str] = []
    asks: list[str] = []
    pattern_found = False
    i = 0
    end_flags = False
    value_flags = {"-m", "--max-count", "-A", "--after-context",
                   "-B", "--before-context", "-C", "--context",
                   "-d", "--directories", "--exclude", "--exclude-from",
                   "--include", "--exclude-dir", "--color",
                   "--colour", "-D", "--device", "--label"}
    while i < len(args):
        a = args[i]
        if end_flags:
            if not pattern_found:
                pattern_found = True
            else:
                paths.append(a)
            i += 1
            continue
        if a == "--":
            end_flags = True
            i += 1
            continue
        if a == "-":
            paths.append(a)
            i += 1
            continue
        if a.startswith("-") and a != "-":
            if a in ("-R", "--dereference-recursive"):
                asks.append("grep -R follows symlinks and can read "
                            "outside the sandbox")
            if "=" in a:
                flag, val = a.split("=", 1)
                if flag in ("-f", "--file"):
                    paths.append(val)
                elif flag in ("-e", "--regexp"):
                    pattern_found = True
                elif flag == "--exclude-from":
                    paths.append(val)
                i += 1
                continue
            if a in ("-e", "--regexp"):
                pattern_found = True
                i += 2
                continue
            if a in ("-f", "--file", "--exclude-from"):
                if i + 1 < len(args):
                    paths.append(args[i + 1])
                i += 2
                continue
            if a in value_flags:
                i += 2
                continue
            # Combined: -ePATTERN, -fFILE, -m3, or boolean bundles -rin.
            if a.startswith("-e") and len(a) > 2:
                pattern_found = True
            elif a.startswith("-f") and len(a) > 2:
                paths.append(a[2:])
            elif "R" in a[1:] and not a.startswith("--"):
                asks.append("grep -R follows symlinks and can read "
                            "outside the sandbox")
            i += 1
            continue
        if not pattern_found:
            pattern_found = True
        else:
            paths.append(a)
        i += 1
    if not pattern_found:
        asks.append("grep without a pattern is not a plain read")
    if not paths:
        asks.append("grep without a file reads stdin, not the sandbox")
    return paths, asks


_FIND_VALUE_PRIMARIES = frozenset({
    "-name", "-iname", "-path", "-ipath", "-wholename", "-iwholename",
    "-regex", "-iregex", "-lname", "-ilname", "-type", "-xtype",
    "-perm", "-size", "-mtime", "-mmin", "-atime", "-amin", "-ctime",
    "-cmin", "-newermt", "-newerat", "-newerct", "-newerBt", "-user",
    "-group", "-uid", "-gid", "-links", "-inum", "-printf",
    "-regextype", "-maxdepth", "-mindepth", "-D", "-O", "-fstype",
    "-context", "-used",
})
_FIND_PATH_VALUE_PRIMARIES = frozenset(
    {"-newer", "-anewer", "-cnewer", "-samefile"})
_FIND_FLAG_PRIMARIES = frozenset({
    "-print", "-print0", "-ls", "-prune", "-quit", "-depth", "-xdev",
    "-mount", "-noleaf", "-daystart", "-ignore_readdir_race",
    "-noignore_readdir_race", "-warn", "-nowarn", "-help", "-version",
    "-true", "-false", "-executable", "-readable", "-writable",
    "-empty", "-P", "-H", "-s", "-d",
})
_FIND_ASK_PRIMARIES = {
    "-delete": "find -delete deletes files",
    "-exec": "find -exec runs commands",
    "-execdir": "find -execdir runs commands",
    "-ok": "find -ok runs commands",
    "-okdir": "find -okdir runs commands",
    "-fprint": "find -fprint writes a file",
    "-fprintf": "find -fprintf writes a file",
    "-fls": "find -fls writes a file",
    "-L": "find -L follows symlinks and can escape the sandbox",
    "-follow": "find -follow follows symlinks and can escape the "
               "sandbox",
}


def _find_paths(args: list[str]) -> tuple[list[str], list[str]]:
    """find: leading non-expression tokens are search roots (paths);
    mutating primaries park the command; unknown primaries park it."""
    paths: list[str] = []
    asks: list[str] = []
    i = 0
    seen_expr = False
    while i < len(args):
        tok = args[i]
        if (not seen_expr and not tok.startswith("-")
                and tok not in ("(", ")", "!", ",")):
            paths.append(tok)
            i += 1
            continue
        seen_expr = True
        if tok in _FIND_ASK_PRIMARIES:
            asks.append(_FIND_ASK_PRIMARIES[tok])
            if tok in ("-exec", "-execdir", "-ok", "-okdir"):
                # Consume up to the terminator ; or +.
                i += 1
                while i < len(args) and args[i] not in (";", "+"):
                    i += 1
                i += 1
                continue
            if tok == "-fprintf":
                i += 3  # file + format
                continue
            if tok in ("-fprint", "-fls"):
                i += 2  # file
                continue
            i += 1
            continue
        if tok in _FIND_PATH_VALUE_PRIMARIES:
            if i + 1 < len(args):
                paths.append(args[i + 1])
            i += 2
            continue
        if tok in _FIND_VALUE_PRIMARIES:
            i += 2
            continue
        if tok in _FIND_FLAG_PRIMARIES or tok in (
                "(", ")", "!", ",", "-a", "-and", "-o", "-or", "-not"):
            i += 1
            continue
        asks.append(f"unrecognised find expression {tok!r}")
        i += 1
    return paths, asks


def _loose_paths(args: list[str]) -> list[str]:
    """Path candidates for mutating/unknown commands (secret scan)."""
    out: list[str] = []
    for a in args:
        if a.startswith("-") and "=" in a:
            out.append(a.split("=", 1)[1])
        elif not a.startswith("-"):
            out.append(a)
    return out


def classify_shell_command(cmd: str, sandbox_root) -> dict:
    """Classify one shell command against a sandbox root.

    Returns ``{"decision": "ALLOW"|"ASK"|"DENY", "reasons": [...],
    "argv": [...]}``. ``argv`` is the parsed (glob-expanded) argv to
    execute with ``shell=False`` when the decision is ALLOW.
    """
    sandbox = Path(sandbox_root).expanduser().resolve(strict=False)
    raw = cmd or ""
    if not raw.strip():
        return {"decision": "ASK", "argv": [],
                "reasons": ["empty command: nothing declared safe to run"]}
    try:
        argv = shlex.split(raw, posix=True)
    except ValueError as exc:
        return {"decision": "ASK", "argv": [],
                "reasons": [f"unparseable shell command ({exc}): "
                            "parked for approval"]}
    if not argv:
        return {"decision": "ASK", "argv": [],
                "reasons": ["empty command: nothing declared safe to run"]}

    argv0_raw = argv[0]
    argv0 = os.path.basename(argv0_raw).lower()
    args = argv[1:]

    # sudo/su: refused outright — a card must never become a privilege
    # escalation path.
    if argv0 in DENY_COMMANDS:
        return {"decision": "DENY", "argv": argv,
                "reasons": [f"{argv0} is refused outright: privilege "
                            "escalation is never carded"]}

    # Extract path arguments (position-aware) for the secret scan and
    # confinement checks.
    if argv0 == "grep":
        paths, flag_asks = _grep_paths(args)
    elif argv0 == "find":
        paths, flag_asks = _find_paths(args)
    elif argv0 == "echo":
        paths, flag_asks = [], []  # echo arguments are text, not paths
    elif argv0 in READONLY_COMMANDS:
        paths, flag_asks = _generic_paths(argv0, args)
    else:
        paths, flag_asks = _loose_paths(args), []

    # Secret paths: refused outright, before any other consideration.
    for p in paths:
        if is_secret_path(p, sandbox):
            return {"decision": "DENY", "argv": argv,
                    "reasons": [f"secret path {p!r} is refused outright: "
                                "secret material is never read through "
                                "the shell"]}

    # Shell operators: the command is more than one simple argv.
    if any(c in raw for c in _METACHARS) or "\n" in raw or "\r" in raw:
        return {"decision": "ASK", "argv": argv,
                "reasons": ["shell operator/metacharacter present "
                            "(pipe, redirection, sequencing or "
                            "substitution): parked for approval"]}
    if any(tok in ("(", ")") for tok in argv):
        return {"decision": "ASK", "argv": argv,
                "reasons": ["subshell grouping present: parked for "
                            "approval"]}

    # An executable invoked by path could be anything (including a
    # script planted in the sandbox): park it.
    if "/" in argv0_raw:
        return {"decision": "ASK", "argv": argv,
                "reasons": [f"executable invoked by path ({argv0_raw!r}): "
                            "parked for approval"]}

    if argv0 in ASK_COMMANDS or argv0.startswith("python"):
        kind = ("network egress" if argv0 in ("curl", "wget", "ssh",
                                              "scp", "rsync", "nc",
                                              "netcat")
                else "can mutate state or run arbitrary code")
        return {"decision": "ASK", "argv": argv,
                "reasons": [f"{argv0} {kind}: parked for approval"]}
    if argv0 not in READONLY_COMMANDS:
        return {"decision": "ASK", "argv": argv,
                "reasons": [f"unknown command {argv0!r}: parked for "
                            "approval (fail closed)"]}

    # Read-only command: flag-level parks first, then confinement.
    if flag_asks:
        return {"decision": "ASK", "argv": argv, "reasons": flag_asks}
    if argv0 == "pwd" and paths:
        return {"decision": "ASK", "argv": argv,
                "reasons": ["pwd takes no path arguments"]}

    # Rebuild argv with confined glob expansion; every path must
    # resolve inside the sandbox.
    out_argv: list[str] = [argv0_raw]
    if argv0 == "grep":
        # Rebuild in place: expand only the path positions.
        path_set = list(paths)
        for a in args:
            if a in path_set:
                path_set.remove(a)
                expanded, ask_reason, deny_reason = _confine(a, sandbox)
                if deny_reason:
                    return {"decision": "DENY", "argv": argv,
                            "reasons": [deny_reason]}
                if ask_reason:
                    return {"decision": "ASK", "argv": argv,
                            "reasons": [ask_reason]}
                out_argv.extend(expanded)
            else:
                out_argv.append(a)
    elif argv0 == "echo":
        out_argv.extend(args)
    else:
        # Generic rebuild: walk args again, expanding path positions.
        remaining = list(paths)
        for a in args:
            if remaining and a == remaining[0]:
                remaining.pop(0)
                expanded, ask_reason, deny_reason = _confine(a, sandbox)
                if deny_reason:
                    return {"decision": "DENY", "argv": argv,
                            "reasons": [deny_reason]}
                if ask_reason:
                    return {"decision": "ASK", "argv": argv,
                            "reasons": [ask_reason]}
                out_argv.extend(expanded)
            else:
                out_argv.append(a)
        # Path values carried inside flags (e.g. --file=x, -fFILE)
        # were confinement-checked via `paths` but are not standalone
        # tokens; check any that the walk did not consume.
        for p in remaining:
            _expanded, ask_reason, deny_reason = _confine(p, sandbox)
            if deny_reason:
                return {"decision": "DENY", "argv": argv,
                        "reasons": [deny_reason]}
            if ask_reason:
                return {"decision": "ASK", "argv": argv,
                        "reasons": [ask_reason]}

    return {"decision": "ALLOW", "argv": out_argv,
            "reasons": [f"{argv0} is read-only and every path resolves "
                        "inside the sandbox"]}


def classify_command(cmd: str, sandbox_root=None) -> dict:
    """Compatibility alias for card_execution's classifier adapter.

    Same decision as ``classify_shell_command``; without an explicit
    sandbox root a placeholder root is used (relative paths count as
    inside, absolute paths outside park) — callers that execute must
    still confine against the real sandbox, as card_execution does.
    Adds a flat ``reason`` string alongside ``reasons``.
    """
    root = sandbox_root if sandbox_root is not None else Path(
        "/__wanees_sandbox_root__")
    verdict = classify_shell_command(cmd, root)
    verdict = dict(verdict)
    verdict["reason"] = "; ".join(verdict["reasons"])
    return verdict


def _confine(arg: str, sandbox: Path) -> tuple[list[str], str | None, str | None]:
    """Confine one path argument. Returns (expanded, ask, deny)."""
    if arg == "-":
        return [], "reading stdin ('-') is not a confined sandbox read", None
    if is_secret_path(arg, sandbox):
        return [], None, (f"secret path {arg!r} is refused outright")
    if _has_glob(arg):
        return _expand_glob(arg, sandbox)
    _resolved, inside = _resolve(arg, sandbox)
    if not inside:
        return [], (f"path {arg!r} resolves outside the sandbox: "
                    "parked for approval"), None
    return [arg], None, None

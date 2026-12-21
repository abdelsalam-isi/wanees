"""Grant scopes for delegation (slice 2 — plan §4b, §4d).

A grant is bound to a grant key — ``delegate_hermes:code``,
``delegate_hermes:research`` (tool + target, same shape as nanoMuse
``grants.py``: ``grant_key(tool,target) = tool:target``) — with a scope:
``once | conversation | session | 24h | always``. Scopes:

- ``once``: covers exactly one delegation, then spent.
- ``conversation``: covers delegations in this session until restart.
- ``session``: same as conversation in this staging (one session = one
  conversation run); kept distinct for the kernel's session store.
- ``24h``: persisted, expires 24 h after grant.
- ``always``: persisted, no expiry — NEVER granted for money, and never
  covers warning calls (a warning call is approved one at a time only).

Warning calls (rm -rf, sudo, curl|sh, env reads — see ``taint``) are
never covered by a standing grant. Money is asked every time; no
remembered approvals for money. A grant never covers another user's
session: grants are keyed by (user_id, grant_key, scope).

Storage: JSON file ``data/grants.json`` (same shape as the kernel
approval-gate card store; the TS kernel module mirrors it). Grants are
decided by the user on a card (``gate.decide`` + scope choice) — this
module only stores and checks them.
"""
from __future__ import annotations

import json
import time
from pathlib import Path

from . import config

SCOPES = ("once", "conversation", "session", "24h", "always")
_SCOPE_SECONDS = {"once": 0, "conversation": 0, "session": 0,
                  "24h": 24 * 3600, "always": 0}


def _store_path() -> Path:
    p = config.DATA_DIR / "grants"
    p.mkdir(parents=True, exist_ok=True)
    return p / "grants.json"


def _load() -> dict:
    p = _store_path()
    if not p.exists():
        return {}
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return {}


def _save(grants: dict) -> None:
    _store_path().write_text(json.dumps(grants, ensure_ascii=False, indent=2),
                             encoding="utf-8")


def grant_key(tool: str, target: str) -> str:
    return f"{tool}:{target}"


def grant(user_id: str, key: str, scope: str,
          session_id: str | None = None) -> dict:
    """Store a grant. Returns the grant record."""
    if scope not in SCOPES:
        raise ValueError(f"unknown grant scope: {scope!r}")
    if scope == "always" and key.startswith(("spend", "pay", "money")):
        raise ValueError("money is asked every time; no 'always' grant for money")
    grants = _load()
    now = time.time()
    ttl = _SCOPE_SECONDS[scope]
    rec = {"user_id": user_id, "key": key, "scope": scope,
           "session_id": session_id,
           "granted_at": now,
           "expires_at": (now + ttl) if ttl else None,
           "uses_left": 1 if scope == "once" else None}
    grants.setdefault(user_id, {})[f"{key}|{scope}|{session_id or ''}"] = rec
    _save(grants)
    return rec


def covers(user_id: str, key: str, session_id: str | None = None,
           now: float | None = None) -> dict | None:
    """The grant covering (user, key, session) now, else None.

    A ``once`` grant is consumed on a covering check (one use). Expired
    grants are dropped. ``conversation``/``session`` grants only cover
    the session they were granted in.
    """
    now = now if now is not None else time.time()
    grants = _load()
    user_grants = grants.get(user_id, {})
    changed = False
    found = None
    for gid, rec in list(user_grants.items()):
        if rec.get("key") != key:
            continue
        if rec.get("expires_at") and now >= rec["expires_at"]:
            del user_grants[gid]
            changed = True
            continue
        if rec.get("scope") in ("conversation", "session"):
            if rec.get("session_id") != session_id:
                continue
        if found is None or rec.get("scope") == "always":
            found = rec
            found_id = gid
    if found is not None and found.get("scope") == "once":
        # Consume it: one use only.
        del user_grants[found_id]
        changed = True
    if changed:
        _save(grants)
    return found


def revoke(user_id: str, key: str | None = None) -> int:
    """Revoke grants (all for the user, or one key). Returns count."""
    grants = _load()
    user_grants = grants.get(user_id, {})
    if key is None:
        n = len(user_grants)
        grants[user_id] = {}
    else:
        keep = {gid: rec for gid, rec in user_grants.items()
                if rec.get("key") != key}
        n = len(user_grants) - len(keep)
        grants[user_id] = keep
    _save(grants)
    return n


def list_grants(user_id: str) -> list[dict]:
    return list(_load().get(user_id, {}).values())

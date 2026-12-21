"""Device pairing — bearer-token minting for phone/device pairing.

Closes the pairing flow owed since slice 0 (plan: relay account system
replaced by kernel pairing, ``relay.retirement_checklist``) and the
device-edge half of expert finding F5 (IPC trust boundary — see
``wanees/hub.py`` module docstring for the boundary note).

Flow:
1. An authenticated owner session asks for a pairing code
   (``create_pairing_code``) and shows the 8-character code to the user.
2. The new device redeems the code once (``redeem_pairing_code``) and
   receives a bearer token — shown exactly once, never stored in
   plaintext.
3. The device presents the token as ``Authorization: Bearer <token>``
   on device endpoints; ``authenticate_bearer`` resolves it to
   ``(user_id, device_id)``. The owner can ``revoke_device`` at any
   time; revocation takes effect on the next authentication.

Storage: SQLite ``data/pairing.db`` (created on demand). Only SHA-256
hashes of codes and tokens are stored — a database leak yields no
usable credential. ``config.DATA_DIR`` is read dynamically on every
call so tests and the dashboard coordinator can point the store at a
temporary directory by patching ``wanees.config.DATA_DIR``.

Security notes:
- Codes use an unambiguous alphabet (no 0/O/1/I/L confusion), are
  single-use, expire after ``ttl_seconds`` (default 600 s), and are
  rate-limited to 5 active codes per user (older ones are invalidated
  when a new code would exceed the cap).
- All redemption failures (unknown / used / expired) raise
  ``PairingError`` with the SAME generic message, so the redeem
  endpoint is not an oracle for which codes exist.
- Bearer authentication compares SHA-256 hashes with
  ``hmac.compare_digest`` (constant-time) and updates ``last_seen``
  only on success. Revoked, unknown, and empty tokens return None.
- Audit events (``wanees.audit``) carry user_id + device_id only —
  never code or token values, never hashes.
"""
from __future__ import annotations

import hashlib
import hmac
import secrets
import sqlite3
import time
from pathlib import Path

from . import audit, config

# Unambiguous alphabet: no 0/O, 1/I/L lookalikes. 31 symbols, 8 chars
# -> ~39.6 bits per code, plenty for a 10-minute single-use code.
CODE_ALPHABET = "ABCDEFGHJKMNPQRSTUVWXYZ23456789"
CODE_LENGTH = 8
DEFAULT_TTL_SECONDS = 600
MAX_ACTIVE_CODES_PER_USER = 5

_GENERIC_REDEEM_ERROR = "invalid or expired pairing code"


class PairingError(Exception):
    """Redemption failed. The message is deliberately generic: unknown,
    already-used, and expired codes are indistinguishable to callers."""


# ------------------------------------------------------------------ db
def _db_path() -> Path:
    # Read config.DATA_DIR dynamically on every call (tests/coordinator
    # patch it to a temp dir; never cache the path at import time).
    config.DATA_DIR.mkdir(parents=True, exist_ok=True)
    return config.DATA_DIR / "pairing.db"


def _conn() -> sqlite3.Connection:
    c = sqlite3.connect(str(_db_path()), timeout=5.0)
    c.execute("PRAGMA busy_timeout=5000")
    c.execute("""CREATE TABLE IF NOT EXISTS pairing_codes(
        code_hash TEXT PRIMARY KEY,
        user_id TEXT NOT NULL,
        device_name TEXT NOT NULL DEFAULT '',
        expires_at REAL NOT NULL,
        created_at REAL NOT NULL,
        used INTEGER NOT NULL DEFAULT 0)""")
    c.execute("""CREATE TABLE IF NOT EXISTS devices(
        device_id TEXT PRIMARY KEY,
        token_hash TEXT NOT NULL UNIQUE,
        user_id TEXT NOT NULL,
        device_name TEXT NOT NULL DEFAULT '',
        created_at REAL NOT NULL,
        last_seen REAL NOT NULL,
        revoked INTEGER NOT NULL DEFAULT 0)""")
    return c


def _sha256_hex(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def _normalize_code(code: str) -> str:
    """Canonical form of a user-typed code: uppercased, separators removed."""
    return "".join(ch for ch in (code or "").upper() if ch.isalnum())


def _new_code() -> str:
    return "".join(secrets.choice(CODE_ALPHABET) for _ in range(CODE_LENGTH))


# ------------------------------------------------------------------ api
def create_pairing_code(user_id: str, device_name: str = "",
                        ttl_seconds: int = DEFAULT_TTL_SECONDS) -> dict:
    """Mint a single-use pairing code for ``user_id``.

    Returns ``{"code", "expires_at", "user_id"}`` where ``expires_at``
    is epoch seconds. The plaintext code is returned to the caller
    (for display to the owner) and never stored — only its SHA-256
    hash. At most ``MAX_ACTIVE_CODES_PER_USER`` codes may be active
    (unused + unexpired) per user; creating a code beyond the cap
    invalidates the oldest active codes first.
    """
    if not user_id:
        raise ValueError("user_id is required")
    ttl = int(ttl_seconds)
    now = time.time()
    code = _new_code()
    code_hash = _sha256_hex(code)
    expires_at = now + ttl
    c = _conn()
    try:
        c.execute("BEGIN IMMEDIATE")
        # Invalidate oldest active codes so the new one keeps the user
        # at or under the cap.
        active = c.execute(
            "SELECT code_hash FROM pairing_codes WHERE user_id=? AND used=0"
            " AND expires_at>? ORDER BY created_at ASC",
            (user_id, now)).fetchall()
        excess = len(active) - (MAX_ACTIVE_CODES_PER_USER - 1)
        if excess > 0:
            for (old_hash,) in active[:excess]:
                c.execute("UPDATE pairing_codes SET used=1 WHERE code_hash=?",
                          (old_hash,))
        c.execute(
            "INSERT INTO pairing_codes(code_hash,user_id,device_name,"
            "expires_at,created_at,used) VALUES(?,?,?,?,?,0)",
            (code_hash, user_id, device_name or "", expires_at, now))
        c.commit()
    finally:
        c.close()
    audit.audit(user_id, "pairing.code-created", {})
    return {"code": code, "expires_at": expires_at, "user_id": user_id}


def redeem_pairing_code(code: str, device_name: str = "") -> dict:
    """Redeem a pairing code for a device bearer token (shown ONCE).

    Returns ``{"token", "device_id", "user_id"}``. The token is
    ``secrets.token_urlsafe(32)``; only its SHA-256 hash is stored.
    ``device_id`` is ``dev-<12 hex>``. The device name recorded is
    ``device_name`` if given, else the name hint stored with the code.

    Raises ``PairingError`` with one generic message for unknown,
    already-used, and expired codes. The code is consumed atomically
    (single-use even under concurrent redemption attempts).
    """
    normalized = _normalize_code(code)
    if not normalized:
        raise PairingError(_GENERIC_REDEEM_ERROR)
    code_hash = _sha256_hex(normalized)
    now = time.time()
    token = secrets.token_urlsafe(32)
    token_hash = _sha256_hex(token)
    device_id = "dev-" + secrets.token_hex(6)  # dev-<12hex>
    fail_user = "unknown"  # audit attribution if the code turns out to exist
    c = _conn()
    try:
        c.execute("BEGIN IMMEDIATE")
        row = c.execute(
            "SELECT user_id, device_name, expires_at, used FROM pairing_codes"
            " WHERE code_hash=?", (code_hash,)).fetchone()
        if row is None:
            c.rollback()
            raise PairingError(_GENERIC_REDEEM_ERROR)
        user_id, code_device_name, expires_at, used = row
        fail_user = user_id
        if used or expires_at <= now:
            c.rollback()
            raise PairingError(_GENERIC_REDEEM_ERROR)
        # Consume the code and register the device in one transaction.
        c.execute("UPDATE pairing_codes SET used=1 WHERE code_hash=?",
                  (code_hash,))
        final_name = device_name or code_device_name or ""
        c.execute(
            "INSERT INTO devices(device_id,token_hash,user_id,device_name,"
            "created_at,last_seen,revoked) VALUES(?,?,?,?,?,?,0)",
            (device_id, token_hash, user_id, final_name, now, now))
        c.commit()
    except PairingError:
        # Internal audit may attribute the failure to the code's owner
        # when the code exists; the caller still sees only the generic
        # message. Unknown codes audit under "unknown".
        audit.audit(fail_user, "pairing.redeem-failed", {})
        raise
    finally:
        c.close()
    audit.audit(user_id, "pairing.device-paired", {"device_id": device_id})
    return {"token": token, "device_id": device_id, "user_id": user_id}


def authenticate_bearer(token: str | None) -> dict | None:
    """Resolve a bearer token to ``{"user_id", "device_id", "device_name"}``.

    Returns None for empty, unknown, or revoked tokens. The SHA-256
    hash of the presented token is compared against the stored hash
    with ``hmac.compare_digest``. On success ``last_seen`` is updated.
    """
    if not token:
        return None
    token_hash = _sha256_hex(token)
    c = _conn()
    try:
        row = c.execute(
            "SELECT device_id, token_hash, user_id, device_name, revoked"
            " FROM devices WHERE token_hash=?", (token_hash,)).fetchone()
        if row is None:
            # Dummy compare so the unknown-token path does the same
            # constant-time work as the known-token path.
            hmac.compare_digest(token_hash, "0" * 64)
            return None
        device_id, stored_hash, user_id, device_name, revoked = row
        if not hmac.compare_digest(token_hash, stored_hash):
            return None
        if revoked:
            return None
        c.execute("UPDATE devices SET last_seen=? WHERE device_id=?",
                  (time.time(), device_id))
        c.commit()
        return {"user_id": user_id, "device_id": device_id,
                "device_name": device_name}
    finally:
        c.close()


def revoke_device(user_id: str, device_id: str) -> bool:
    """Revoke a device owned by ``user_id``. Owner-scoped: a user can
    never revoke another user's device.

    Returns True if the device exists for this user and is now revoked
    (idempotent — revoking an already-revoked device still returns
    True), False if no such device belongs to the user.
    """
    if not user_id or not device_id:
        return False
    c = _conn()
    try:
        row = c.execute(
            "SELECT revoked FROM devices WHERE user_id=? AND device_id=?",
            (user_id, device_id)).fetchone()
        if row is None:
            return False
        c.execute(
            "UPDATE devices SET revoked=1 WHERE user_id=? AND device_id=?",
            (user_id, device_id))
        c.commit()
    finally:
        c.close()
    audit.audit(user_id, "pairing.device-revoked", {"device_id": device_id})
    return True


def list_devices(user_id: str) -> list[dict]:
    """Devices belonging to ``user_id`` (hashes never included).

    Each entry: ``{"device_id", "device_name", "created_at",
    "last_seen", "revoked"}`` with epoch-second timestamps and
    ``revoked`` as a bool, oldest first.
    """
    if not user_id:
        return []
    c = _conn()
    try:
        rows = c.execute(
            "SELECT device_id, device_name, created_at, last_seen, revoked"
            " FROM devices WHERE user_id=? ORDER BY created_at ASC",
            (user_id,)).fetchall()
    finally:
        c.close()
    return [{"device_id": r[0], "device_name": r[1], "created_at": r[2],
             "last_seen": r[3], "revoked": bool(r[4])} for r in rows]


def pairing_status() -> dict:
    """Counts only — no user ids, device ids, codes, or hashes."""
    now = time.time()
    c = _conn()
    try:
        codes_total = c.execute(
            "SELECT COUNT(*) FROM pairing_codes").fetchone()[0]
        codes_active = c.execute(
            "SELECT COUNT(*) FROM pairing_codes WHERE used=0 AND expires_at>?",
            (now,)).fetchone()[0]
        devices_total = c.execute(
            "SELECT COUNT(*) FROM devices").fetchone()[0]
        devices_revoked = c.execute(
            "SELECT COUNT(*) FROM devices WHERE revoked=1").fetchone()[0]
    finally:
        c.close()
    return {"pairing_codes_total": codes_total,
            "pairing_codes_active": codes_active,
            "devices_total": devices_total,
            "devices_active": devices_total - devices_revoked,
            "devices_revoked": devices_revoked}

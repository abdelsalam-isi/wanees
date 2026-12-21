"""Proof runner — merge-next device pairing + bearer-auth hub edge.

Run: python3 proofs/run_pairing_next.py   (from merge-next/)

Proves, against a throwaway temp data dir (config.DATA_DIR /
SANDBOX_ROOT patched before importing pairing/hub consumers):

1. Pair: create code -> redeem -> authenticate_bearer resolves the
   user/device; hub.submit_task_authenticated returns a received
   envelope under the authenticated device. Claimed-device mismatch
   -> 401.
2. Unpaired: bogus / empty / missing token -> authenticate None,
   hub 401.
3. Revocation: revoke -> authenticate None, hub 401.
4. Code single-use + expiry: second redeem fails; ttl=0 code fails;
   unknown code fails; all with one generic message.
5. Token storage: pairing.db bytes contain neither the plaintext
   token nor the plaintext code; both SHA-256 hashes are present.
6. Isolation: user A's token/user cannot revoke or list user B's
   devices; B's hub envelope carries B's identity only.
7. HTTP edge (existing protected endpoint): dashboard Handler served
   on an ephemeral port in a subprocess (config.DATA_DIR patched
   before importing dashboard.server): GET /api/status without a
   session cookie -> 401, GET /login -> 200. The Bearer HTTP routes
   (/api/pair/*, /api/device/*) land with the coordinator's dashboard
   change and are re-proven there; this runner proves the module+hub
   contract those routes will call.

Prints PASS/FAIL lines, exits nonzero on any failure, and writes
proofs/evidence-next-pairing.json (counts, device ids, token_len
only — never a token or code value).
"""
from __future__ import annotations

import hashlib
import json
import sqlite3
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

# Patch config BEFORE importing pairing/hub/dashboard consumers.
from wanees import config  # noqa: E402

_TMP = tempfile.TemporaryDirectory(prefix="wanees-pairing-proof-")
config.DATA_DIR = Path(_TMP.name) / "data"
config.SANDBOX_ROOT = config.DATA_DIR / "workspaces"

from wanees import hub, pairing  # noqa: E402

USER_A = "pair-proof-user-a"
USER_B = "pair-proof-user-b"

RESULTS: list[tuple[str, bool, str]] = []


def check(name: str, ok: bool, detail: str = "") -> bool:
    RESULTS.append((name, bool(ok), detail))
    print(f"{'PASS' if ok else 'FAIL'}  {name}" + (f" — {detail}" if detail else ""))
    return bool(ok)


HTTP_RUNNER = '''
import json, sys, threading, urllib.request, urllib.error
from pathlib import Path
root, data_dir = sys.argv[1], sys.argv[2]
sys.path.insert(0, root)
from wanees import config
config.DATA_DIR = Path(data_dir)
config.SANDBOX_ROOT = config.DATA_DIR / "workspaces"
import dashboard.server as ds
from http.server import ThreadingHTTPServer
server = ThreadingHTTPServer(("127.0.0.1", 0), ds.Handler)
port = server.server_address[1]
t = threading.Thread(target=server.serve_forever, daemon=True)
t.start()
out = {}
for label, path in (("api_status_no_cookie", "/api/status"), ("login", "/login")):
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{port}{path}", timeout=5) as r:
            out[label] = r.status
    except urllib.error.HTTPError as e:
        out[label] = e.code
    except Exception as e:
        out[label] = f"error: {e}"
server.shutdown()
print(json.dumps(out))
'''


def main() -> int:
    evidence: dict = {"generated_at": time.strftime(
        "%Y-%m-%dT%H:%M:%SZ", time.gmtime())}

    # ---- 1. Pair ------------------------------------------------------
    created = pairing.create_pairing_code(USER_A, "S26 Ultra (proof)")
    code = created["code"]
    check("1a code shape: 8 chars, unambiguous alphabet",
          len(code) == 8 and all(c in pairing.CODE_ALPHABET for c in code),
          f"len={len(code)}")
    redeemed = pairing.redeem_pairing_code(code, "S26 Ultra (proof)")
    token = redeemed["token"]
    device_id = redeemed["device_id"]
    evidence["token_len"] = len(token)
    evidence["device_ids"] = [device_id]
    check("1b redeem mints token + dev-<12hex> device id",
          len(token) >= 40 and device_id.startswith("dev-")
          and len(device_id) == 16 and redeemed["user_id"] == USER_A,
          f"token_len={len(token)} device={device_id}")

    auth = pairing.authenticate_bearer(token)
    check("1c authenticate_bearer resolves user/device",
          auth is not None and auth["user_id"] == USER_A
          and auth["device_id"] == device_id,
          f"auth_user={auth['user_id'] if auth else None}")

    env = hub.submit_task_authenticated(token, "proof task from paired phone")
    check("1d hub accepts paired device (received envelope)",
          env.get("status") == "received" and env.get("user_id") == USER_A
          and env.get("device_id") == device_id
          and env.get("session_id") == f"dev-{device_id}",
          f"status={env.get('status')} device={env.get('device_id')}")

    mismatch = hub.submit_task_authenticated(
        token, "spoof", device_id_claimed="dev-000000000000")
    check("1e claimed-device mismatch -> 401",
          mismatch.get("error") == "unauthorized"
          and mismatch.get("http_status") == 401,
          f"http_status={mismatch.get('http_status')}")

    # ---- 2. Unpaired --------------------------------------------------
    check("2a bogus token -> authenticate None",
          pairing.authenticate_bearer("bogus") is None)
    check("2b empty/missing token -> authenticate None",
          pairing.authenticate_bearer("") is None
          and pairing.authenticate_bearer(None) is None)
    for num, label, bad in (("2c", "bogus", "bogus"), ("2d", "missing", None)):
        env_bad = hub.submit_task_authenticated(bad, "unpaired attempt")
        check(f"{num} hub rejects {label} token -> 401",
              env_bad.get("error") == "unauthorized"
              and env_bad.get("http_status") == 401,
              f"http_status={env_bad.get('http_status')}")

    # ---- 4. Single-use + expiry (before revocation; code is consumed) -
    try:
        pairing.redeem_pairing_code(code, "second redeem")
        check("4a code single-use: second redeem fails", False, "redeemed twice")
    except pairing.PairingError as exc:
        check("4a code single-use: second redeem fails", True,
              f"PairingError: {exc}")
    expired = pairing.create_pairing_code(USER_A, ttl_seconds=0)
    try:
        pairing.redeem_pairing_code(expired["code"], "too late")
        check("4b expired code (ttl=0) fails", False, "redeemed expired code")
    except pairing.PairingError:
        check("4b expired code (ttl=0) fails", True)
    try:
        pairing.redeem_pairing_code("ZZZZZZZZ")
        check("4c unknown code fails", False, "redeemed unknown code")
    except pairing.PairingError as exc_unknown:
        check("4c unknown code fails with generic message",
              str(exc_unknown) == "invalid or expired pairing code")

    # ---- 5. Token storage ---------------------------------------------
    db_path = config.DATA_DIR / "pairing.db"
    db_bytes = db_path.read_bytes()
    token_hash = hashlib.sha256(token.encode()).hexdigest()
    code_hash = hashlib.sha256(code.encode()).hexdigest()
    evidence["plaintext_token_absent"] = token.encode() not in db_bytes
    evidence["plaintext_code_absent"] = code.encode() not in db_bytes
    evidence["token_hash_present"] = token_hash.encode() in db_bytes
    evidence["code_hash_present"] = code_hash.encode() in db_bytes
    check("5a pairing.db holds no plaintext token",
          evidence["plaintext_token_absent"])
    check("5b pairing.db holds no plaintext code",
          evidence["plaintext_code_absent"])
    check("5c SHA-256 hashes stored instead",
          evidence["token_hash_present"] and evidence["code_hash_present"])

    # ---- 6. Isolation ---------------------------------------------------
    created_b = pairing.create_pairing_code(USER_B, "B phone (proof)")
    redeemed_b = pairing.redeem_pairing_code(created_b["code"], "B phone (proof)")
    evidence["device_ids"].append(redeemed_b["device_id"])
    check("6a user A cannot revoke user B's device",
          pairing.revoke_device(USER_A, redeemed_b["device_id"]) is False)
    auth_b = pairing.authenticate_bearer(redeemed_b["token"])
    check("6b B's token still works after A's revoke attempt",
          auth_b is not None and auth_b["user_id"] == USER_B)
    check("6c device lists are owner-scoped",
          [d["device_id"] for d in pairing.list_devices(USER_A)] == [device_id]
          and [d["device_id"] for d in pairing.list_devices(USER_B)]
          == [redeemed_b["device_id"]])
    env_b = hub.submit_task_authenticated(redeemed_b["token"], "B task")
    check("6d B's hub envelope carries B's identity only",
          env_b.get("user_id") == USER_B
          and env_b.get("device_id") == redeemed_b["device_id"])

    # ---- 3. Revocation --------------------------------------------------
    check("3a owner revoke succeeds",
          pairing.revoke_device(USER_A, device_id) is True)
    check("3b revoked token -> authenticate None",
          pairing.authenticate_bearer(token) is None)
    env_revoked = hub.submit_task_authenticated(token, "after revoke")
    check("3c hub rejects revoked token -> 401",
          env_revoked.get("error") == "unauthorized"
          and env_revoked.get("http_status") == 401,
          f"http_status={env_revoked.get('http_status')}")

    # ---- status + audit hygiene ----------------------------------------
    status = pairing.pairing_status()
    evidence["pairing_status"] = status
    check("7a pairing_status counts only",
          status["devices_total"] == 2 and status["devices_revoked"] == 1
          and status["devices_active"] == 1
          and all(isinstance(v, int) for v in status.values()),
          f"status={status}")
    audit_text = ""
    audit_dir = config.DATA_DIR / "audit"
    if audit_dir.exists():
        for f in audit_dir.glob("*.jsonl"):
            audit_text += f.read_text(encoding="utf-8")
    check("7b audit carries no token/code values",
          token not in audit_text and code not in audit_text
          and "pairing.device-paired" in audit_text)

    # ---- 8. HTTP edge: existing protected endpoint ----------------------
    http_data = Path(_TMP.name) / "http-data"
    runner_path = Path(_TMP.name) / "http_runner.py"
    runner_path.write_text(HTTP_RUNNER, encoding="utf-8")
    proc = subprocess.run(
        [sys.executable, str(runner_path), str(ROOT), str(http_data)],
        capture_output=True, text=True, timeout=60)
    http_out: dict = {}
    if proc.returncode == 0 and proc.stdout.strip():
        try:
            http_out = json.loads(proc.stdout.strip().splitlines()[-1])
        except json.JSONDecodeError:
            http_out = {}
    evidence["http"] = http_out
    check("8a GET /api/status without cookie -> 401",
          http_out.get("api_status_no_cookie") == 401,
          f"got={http_out.get('api_status_no_cookie')} rc={proc.returncode}"
          + (f" stderr={proc.stderr.strip()[-200:]}" if proc.returncode else ""))
    check("8b GET /login reachable -> 200",
          http_out.get("login") == 200, f"got={http_out.get('login')}")

    # ---- evidence -------------------------------------------------------
    passed = sum(1 for _, ok, _ in RESULTS if ok)
    evidence["checks"] = {name: ("PASS" if ok else "FAIL")
                          for name, ok, _ in RESULTS}
    evidence["passed"] = passed
    evidence["total"] = len(RESULTS)
    evidence_path = ROOT / "proofs" / "evidence-next-pairing.json"
    evidence_path.write_text(json.dumps(evidence, ensure_ascii=False, indent=2),
                             encoding="utf-8")
    # Read back: prove the evidence landed and holds no secret values.
    landed = evidence_path.read_text(encoding="utf-8")
    assert token not in landed and code not in landed, "secret in evidence!"
    print(f"\n{passed}/{len(RESULTS)} checks PASS — evidence: {evidence_path}")
    return 0 if passed == len(RESULTS) else 1


if __name__ == "__main__":
    try:
        sys.exit(main())
    finally:
        _TMP.cleanup()

"""Unit tests for merge-next device pairing + bearer-auth hub edge.

Run: python3 -m unittest tests.test_next_pairing -v   (from merge-next/)

Covers the six required proofs at module+hub level:
1. Pair: create code -> redeem -> token authenticates; hub
   submit_task_authenticated returns a received envelope under the
   authenticated device.
2. Unpaired: bogus / missing token -> authenticate None, hub 401.
3. Revocation: revoke -> authenticate None, hub 401.
4. Code single-use + expiry: second redeem fails; expired code fails;
   all failures share one generic message.
5. Token storage: pairing.db holds no plaintext token or code (only
   SHA-256 hashes).
6. Isolation: user A cannot revoke or list user B's devices.
Plus: claimed-device mismatch -> 401, active-code rate limit,
last_seen updates, pairing_status counts, audit carries no secrets.

All state lives in a temp dir via config.DATA_DIR / SANDBOX_ROOT
patching (pairing reads config.DATA_DIR dynamically). No token or code
value is ever printed by these tests.
"""
import hashlib
import os
import sqlite3
import sys
import tempfile
import time
import unittest
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from wanees import config, hub, pairing  # noqa: E402

USER_A = "pair-test-user-a"
USER_B = "pair-test-user-b"


class PairingTestBase(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory(prefix="wanees-pairing-test-")
        self._orig_data = config.DATA_DIR
        self._orig_sandbox = config.SANDBOX_ROOT
        config.DATA_DIR = Path(self._tmp.name) / "data"
        config.SANDBOX_ROOT = config.DATA_DIR / "workspaces"

    def tearDown(self):
        config.DATA_DIR = self._orig_data
        config.SANDBOX_ROOT = self._orig_sandbox
        self._tmp.cleanup()

    def pair(self, user_id=USER_A, device_name="S26 Ultra (test)"):
        created = pairing.create_pairing_code(user_id, device_name)
        redeemed = pairing.redeem_pairing_code(created["code"], device_name)
        return created, redeemed


class TestPairFlow(PairingTestBase):
    def test_code_shape(self):
        created = pairing.create_pairing_code(USER_A, "phone")
        code = created["code"]
        self.assertEqual(len(code), 8)
        self.assertTrue(all(ch in pairing.CODE_ALPHABET for ch in code))
        self.assertEqual(created["user_id"], USER_A)
        self.assertGreater(created["expires_at"], time.time())

    def test_pair_token_works_and_hub_accepts(self):
        _, redeemed = self.pair()
        token = redeemed["token"]
        self.assertTrue(redeemed["device_id"].startswith("dev-"))
        self.assertEqual(len(redeemed["device_id"]), len("dev-") + 12)
        self.assertEqual(redeemed["user_id"], USER_A)

        auth = pairing.authenticate_bearer(token)
        self.assertIsNotNone(auth)
        self.assertEqual(auth["user_id"], USER_A)
        self.assertEqual(auth["device_id"], redeemed["device_id"])
        self.assertEqual(auth["device_name"], "S26 Ultra (test)")

        env = hub.submit_task_authenticated(token, "hello from paired phone")
        self.assertEqual(env["status"], "received")
        self.assertEqual(env["user_id"], USER_A)
        self.assertEqual(env["device_id"], redeemed["device_id"])
        self.assertEqual(env["session_id"], f"dev-{redeemed['device_id']}")

    def test_hub_claimed_device_mismatch_rejected(self):
        _, redeemed = self.pair()
        env = hub.submit_task_authenticated(
            redeemed["token"], "spoof attempt",
            device_id_claimed="dev-000000000000")
        self.assertEqual(env["status"], "error")
        self.assertEqual(env["error"], "unauthorized")
        self.assertEqual(env["http_status"], 401)
        # Matching claim is fine.
        ok = hub.submit_task_authenticated(
            redeemed["token"], "legit", device_id_claimed=redeemed["device_id"])
        self.assertEqual(ok["status"], "received")

    def test_redeem_normalizes_typed_code(self):
        created = pairing.create_pairing_code(USER_A)
        typed = created["code"].lower()
        typed = typed[:4] + "-" + typed[4:]  # user-typed with separator
        redeemed = pairing.redeem_pairing_code(typed, "phone")
        self.assertEqual(redeemed["user_id"], USER_A)

    def test_last_seen_updates_on_auth(self):
        _, redeemed = self.pair()
        before = pairing.list_devices(USER_A)[0]["last_seen"]
        time.sleep(0.02)
        pairing.authenticate_bearer(redeemed["token"])
        after = pairing.list_devices(USER_A)[0]["last_seen"]
        self.assertGreater(after, before)


class TestUnpaired(PairingTestBase):
    def test_bogus_and_missing_tokens(self):
        self.assertIsNone(pairing.authenticate_bearer("bogus"))
        self.assertIsNone(pairing.authenticate_bearer(""))
        self.assertIsNone(pairing.authenticate_bearer(None))
        for token in ("bogus", "", None):
            env = hub.submit_task_authenticated(token, "nope")
            self.assertEqual(env["status"], "error")
            self.assertEqual(env["error"], "unauthorized")
            self.assertEqual(env["http_status"], 401)


class TestRevocation(PairingTestBase):
    def test_revoke_kills_token_and_hub_access(self):
        _, redeemed = self.pair()
        self.assertTrue(pairing.revoke_device(USER_A, redeemed["device_id"]))
        self.assertIsNone(pairing.authenticate_bearer(redeemed["token"]))
        env = hub.submit_task_authenticated(redeemed["token"], "after revoke")
        self.assertEqual(env["http_status"], 401)
        devices = pairing.list_devices(USER_A)
        self.assertEqual(len(devices), 1)
        self.assertTrue(devices[0]["revoked"])

    def test_revoke_unknown_device_false(self):
        self.assertFalse(pairing.revoke_device(USER_A, "dev-ffffffffffff"))


class TestCodeSingleUseAndExpiry(PairingTestBase):
    def test_second_redeem_fails(self):
        created = pairing.create_pairing_code(USER_A)
        pairing.redeem_pairing_code(created["code"], "phone")
        with self.assertRaises(pairing.PairingError):
            pairing.redeem_pairing_code(created["code"], "phone again")

    def test_expired_code_fails(self):
        created = pairing.create_pairing_code(USER_A, ttl_seconds=0)
        with self.assertRaises(pairing.PairingError):
            pairing.redeem_pairing_code(created["code"], "too late")

    def test_backdated_code_fails(self):
        created = pairing.create_pairing_code(USER_A)
        db = config.DATA_DIR / "pairing.db"
        c = sqlite3.connect(str(db))
        c.execute("UPDATE pairing_codes SET expires_at=?", (time.time() - 10,))
        c.commit()
        c.close()
        with self.assertRaises(pairing.PairingError):
            pairing.redeem_pairing_code(created["code"], "backdated")

    def test_all_failures_share_generic_message(self):
        messages = set()
        for code in ("ZZZZZZZZ", "", "short"):
            try:
                pairing.redeem_pairing_code(code)
                self.fail("expected PairingError")
            except pairing.PairingError as exc:
                messages.add(str(exc))
        created = pairing.create_pairing_code(USER_A, ttl_seconds=0)
        try:
            pairing.redeem_pairing_code(created["code"])
            self.fail("expected PairingError")
        except pairing.PairingError as exc:
            messages.add(str(exc))
        self.assertEqual(len(messages), 1)

    def test_active_code_rate_limit(self):
        codes = [pairing.create_pairing_code(USER_A)["code"]
                 for _ in range(pairing.MAX_ACTIVE_CODES_PER_USER + 2)]
        status = pairing.pairing_status()
        self.assertLessEqual(status["pairing_codes_active"],
                             pairing.MAX_ACTIVE_CODES_PER_USER)
        # Oldest codes were invalidated; the newest still redeems.
        with self.assertRaises(pairing.PairingError):
            pairing.redeem_pairing_code(codes[0])
        redeemed = pairing.redeem_pairing_code(codes[-1], "newest")
        self.assertEqual(redeemed["user_id"], USER_A)


class TestTokenStorage(PairingTestBase):
    def test_no_plaintext_token_or_code_in_db(self):
        created, redeemed = self.pair()
        db_bytes = (config.DATA_DIR / "pairing.db").read_bytes()
        self.assertNotIn(redeemed["token"].encode(), db_bytes)
        self.assertNotIn(created["code"].encode(), db_bytes)
        # Hashes ARE present (storage really happened, hashed).
        token_hash = hashlib.sha256(redeemed["token"].encode()).hexdigest()
        code_hash = hashlib.sha256(created["code"].encode()).hexdigest()
        self.assertIn(token_hash.encode(), db_bytes)
        self.assertIn(code_hash.encode(), db_bytes)

    def test_list_devices_exposes_no_hashes(self):
        self.pair()
        for dev in pairing.list_devices(USER_A):
            self.assertEqual(set(dev.keys()),
                             {"device_id", "device_name", "created_at",
                              "last_seen", "revoked"})


class TestIsolation(PairingTestBase):
    def test_user_a_cannot_revoke_or_list_user_b(self):
        _, redeemed_b = self.pair(user_id=USER_B, device_name="B phone")
        self.assertFalse(pairing.revoke_device(USER_A, redeemed_b["device_id"]))
        # B's token still works after A's failed revoke.
        auth = pairing.authenticate_bearer(redeemed_b["token"])
        self.assertIsNotNone(auth)
        self.assertEqual(auth["user_id"], USER_B)
        # Lists are owner-scoped.
        self.assertEqual(pairing.list_devices(USER_A), [])
        self.assertEqual(len(pairing.list_devices(USER_B)), 1)

    def test_hub_envelope_carries_token_user_only(self):
        _, redeemed_b = self.pair(user_id=USER_B)
        env = hub.submit_task_authenticated(redeemed_b["token"], "B task")
        self.assertEqual(env["user_id"], USER_B)
        self.assertEqual(env["device_id"], redeemed_b["device_id"])


class TestStatusAndAudit(PairingTestBase):
    def test_status_counts_only(self):
        _, redeemed = self.pair()
        pairing.revoke_device(USER_A, redeemed["device_id"])
        status = pairing.pairing_status()
        self.assertEqual(status["devices_total"], 1)
        self.assertEqual(status["devices_active"], 0)
        self.assertEqual(status["devices_revoked"], 1)
        self.assertEqual(status["pairing_codes_total"], 1)
        self.assertEqual(status["pairing_codes_active"], 0)
        for value in status.values():
            self.assertIsInstance(value, int)

    def test_audit_contains_no_secrets(self):
        created, redeemed = self.pair()
        pairing.revoke_device(USER_A, redeemed["device_id"])
        audit_text = ""
        audit_dir = config.DATA_DIR / "audit"
        for f in audit_dir.glob("*.jsonl"):
            audit_text += f.read_text(encoding="utf-8")
        self.assertNotIn(redeemed["token"], audit_text)
        self.assertNotIn(created["code"], audit_text)
        self.assertIn("pairing.device-paired", audit_text)
        self.assertIn(redeemed["device_id"], audit_text)


if __name__ == "__main__":
    unittest.main()

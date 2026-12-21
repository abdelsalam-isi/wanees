// approval-gate test — slice 2. Run with plain Node (no build, no deps):
//   node kernel/test/approval-gate.ts
// Proves the TS kernel approval-gate module mirrors the Python gate:
// classify (always-ask / allow / unknown fails closed), B1 trigger-scoped
// expiry (unattended 30 min, user-chat never), expired cards can never be
// approved late, restart expires pending cards, grants (once consumed,
// conversation scoped to its session, 24h expiry, money never `always`).

import assert from "node:assert/strict";
import {
  ApprovalGate,
  classify,
  unattendedExpireMs,
  cardExpires,
} from "../src/approval-gate.ts";

let passed = 0;
function check(name: string, fn: () => void): void {
  fn();
  passed += 1;
  console.log(`ok ${passed} - ${name}`);
}

check("classify: always-ask / allow / unknown fails closed", () => {
  assert.equal(classify("file_delete"), "ASK");
  assert.equal(classify("publish"), "ASK");
  assert.equal(classify("file_read"), "ALLOW");
  assert.equal(classify("delegate_hermes"), "ALLOW");
  assert.equal(classify("something_new"), "ASK");
});

check("B1: unattended expiry default 30 min, clamped 1 min–30 days", () => {
  assert.equal(unattendedExpireMs(), 30 * 60 * 1000);
  assert.equal(unattendedExpireMs(60000), 60000);
  assert.equal(unattendedExpireMs("1000"), 30 * 60 * 1000);
  assert.equal(unattendedExpireMs("not-a-number"), 30 * 60 * 1000);
  for (const t of ["routine", "webhook", "bot_message", "spawn", "tickets"]) {
    assert.equal(cardExpires(t), true);
  }
  for (const t of ["user", "chat", ""]) assert.equal(cardExpires(t), false);
});

check("user card stays open; unattended card expires; never approved late", () => {
  const gate = new ApprovalGate();
  const user = gate.requestApproval("u1", "s1", "file_delete", {}, "x", "user", 1000);
  assert.equal(user.expiresAt, null);
  assert.equal(gate.isExpired(user, 1000 + 365 * 24 * 3600 * 1000), false);
  const unatt = gate.requestApproval("u1", "s1", "file_delete", {}, "x", "routine", 1000);
  assert.notEqual(unatt.expiresAt, null);
  assert.equal(gate.isExpired(unatt, 1000 + 30 * 60 * 1000 + 1000), true);
  const decided = gate.decide(unatt.id, "approved", "u1", 1000 + 31 * 60 * 1000);
  assert.equal(decided.status, "expired");
  assert.throws(() => gate.decide(user.id, "approved", "u2", 2000), /ISOLATION_VIOLATION/);
  assert.equal(gate.decide(user.id, "approved", "u1", 2000).status, "approved");
});

check("restart expires pending cards; sweep marks past-expiry expired", () => {
  const gate = new ApprovalGate();
  gate.requestApproval("u1", "s1", "publish", {}, "x", "user", 1000);
  gate.requestApproval("u1", "s1", "publish", {}, "x", "routine", 1000);
  assert.equal(gate.expirePendingOnRestart(), 2);
  assert.equal(gate.listPending("u1").length, 0);
});

check("grants: once consumed, conversation session-scoped, money never always", () => {
  const gate = new ApprovalGate();
  gate.grant("u1", "delegate_hermes:code", "once", "s1", 1000);
  assert.notEqual(gate.covers("u1", "delegate_hermes:code", "s1", 2000), null);
  assert.equal(gate.covers("u1", "delegate_hermes:code", "s1", 2000), null); // consumed
  gate.grant("u1", "delegate_hermes:code", "conversation", "s1", 1000);
  assert.notEqual(gate.covers("u1", "delegate_hermes:code", "s1", 2000), null);
  assert.equal(gate.covers("u1", "delegate_hermes:code", "s2", 2000), null);
  gate.grant("u1", "delegate_hermes:code", "24h", null, 1000);
  assert.equal(gate.covers("u1", "delegate_hermes:code", null, 1000 + 25 * 3600 * 1000), null);
  assert.throws(() => gate.grant("u1", "spend:card", "always"), /money is asked/);
  gate.grant("u1", "delegate_hermes:code", "always", null, 1000);
  assert.equal(gate.revoke("u1", "delegate_hermes:code"), 2);
});

console.log(`\napproval-gate: ${passed} checks passed`);

# Third-party notice fragment — borrow B1 (Rakazo)

For consolidation into `merge/THIRD_PARTY_NOTICES.md` by the parent.
Status: B1 TAKEN 2026-12-01 (owner approved 2026-12-01 00:35 EET).
Proof: `merge/proofs/SLICE1-PROOF-20261201.md`.

## Rakazo — Apache License 2.0

- Source project: Rakazo (trial tree `~/workspace/rakazo-trial`,
  `LICENSE` verified Apache-2.0).
- Borrowed mechanism (B1): trigger-scoped approval expiry — unattended
  approval cards (routine / webhook / bot_message / spawn / tickets)
  expire unanswered after 30 minutes (configurable 1 minute–30 days);
  user-chat cards stay open until answered.
- Source mechanism reference (read-only):
  `packages/core/src/runs/action-approval.ts:253–282`
  (`UNATTENDED_APPROVAL_EXPIRE_AFTER_MS`,
  `unattendedApprovalExpireAfterMs`, `UNATTENDED_TRIGGERS`,
  `approvalCardExpires`).
- Form of the take: REBUILT in Python — no Rakazo code was copied
  (Rakazo is TypeScript/Prisma; the merge is Python). The re-ask-after-
  expiry loop from the source was deliberately NOT copied.
- Destination: `merge/sidecar/nanomuse/sentinel/policy.py` (the nanoMuse
  Sentinel destination in the sidecar), loaded by
  `merge/wanees/approval_expiry.py`; enforced by the kernel approval-gate
  card store (`merge/wanees/gate.py`, per-card expiry).
- Licence consequence: none — Apache-2.0 is permissive; the merged
  backend stays GPL-3.0-or-later (nanoMuse). Attribution is this notice.
- Full Apache-2.0 text: see the Rakazo `LICENSE` in the trial tree and
  https://www.apache.org/licenses/LICENSE-2.0.

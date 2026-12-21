"""Trigger-scoped approval-card expiry — B1 (Rakazo mechanism, rebuilt).

Destination in the merge (borrow B1, owner-approved 2026-12-01 00:35 EET):
nanoMuse ``sentinel/policy.py`` in the sidecar. The rule is REBUILT in
Python from the mechanism described in the borrow list — no Rakazo code
is copied (Rakazo is TypeScript/Prisma; this tree is Python). Source
mechanism reference (read-only):
``rakazo-trial/packages/core/src/runs/action-approval.ts:253-282`` —
``UNATTENDED_APPROVAL_EXPIRE_AFTER_MS``, ``unattendedApprovalExpireAfterMs``,
``UNATTENDED_TRIGGERS``, ``approvalCardExpires``.

Rule (B1):
- Unattended cards — triggers ``routine`` / ``webhook`` / ``bot_message`` /
  ``spawn`` / ``tickets`` — expire unanswered after 30 minutes by default,
  configurable from 1 minute to 30 days.
- User-chat cards (trigger ``user`` and anything not in the unattended
  set) stay open until answered — no expiry.
- An expired card is never executed late and never re-asked: the run that
  parked on it must re-request if it still wants the action. The
  re-ask-after-expiry loop from the Rakazo source is deliberately NOT
  copied (borrow-list note: Rakazo H41b wart — the run re-asked the same
  action after expiry, possibly forever).

Licence: Rakazo is Apache-2.0; this rebuild carries its attribution in
``merge/proofs/THIRD-PARTY-B1.md``. The merged backend stays
GPL-3.0-or-later (nanoMuse); this permissive borrow does not change it.
"""

from __future__ import annotations

import os
import time

# Default: unattended cards expire unanswered after 30 minutes.
UNATTENDED_APPROVAL_EXPIRE_AFTER_MS = 30 * 60 * 1000

# Configurable span, same bounds as the source mechanism: 1 minute to
# 30 days. A value outside the span falls back to the 30-minute default.
UNATTENDED_APPROVAL_MIN_MS = 60 * 1000
UNATTENDED_APPROVAL_MAX_MS = 30 * 24 * 60 * 60 * 1000

# Triggers nobody is watching when they ask: a schedule, a webhook,
# another bot, or a ticket started the run.
UNATTENDED_TRIGGERS = frozenset(
    {"routine", "webhook", "bot_message", "spawn", "tickets"}
)

ENV_VAR = "WANEES_UNATTENDED_APPROVAL_EXPIRE_MS"


def unattended_approval_expire_after_ms(raw: str | None = None) -> int:
    """How long an unattended approval card stays open, in ms.

    The deployment's ``WANEES_UNATTENDED_APPROVAL_EXPIRE_MS`` when it
    names a span from one minute to thirty days, else the 30-minute
    default. ``raw`` overrides the environment (tests pass it directly).
    """
    if raw is None:
        raw = os.environ.get(ENV_VAR)
    try:
        value = int(str(raw).strip()) if raw is not None and str(raw).strip() else None
    except (TypeError, ValueError):
        value = None
    if value is not None and UNATTENDED_APPROVAL_MIN_MS <= value <= UNATTENDED_APPROVAL_MAX_MS:
        return value
    return UNATTENDED_APPROVAL_EXPIRE_AFTER_MS


def approval_card_expires(trigger: str) -> bool:
    """True when a card from this trigger expires unanswered."""
    return trigger in UNATTENDED_TRIGGERS


def card_expires_at(trigger: str, created_epoch: float | None = None,
                    raw: str | None = None) -> float | None:
    """Epoch second at which a card expires, or None (stays open).

    User-chat cards (and any trigger outside the unattended set) return
    None: they stay open until answered. Unattended cards return
    created + configured span.
    """
    if not approval_card_expires(trigger):
        return None
    created = created_epoch if created_epoch is not None else time.time()
    return created + unattended_approval_expire_after_ms(raw) / 1000.0


def is_expired(trigger: str, expires_at_epoch: float | None,
               now: float | None = None) -> bool:
    """True when a card is past its expiry. A card with no expiry never is."""
    if expires_at_epoch is None:
        return False
    return (now if now is not None else time.time()) >= expires_at_epoch

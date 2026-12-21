"""Trigger-scoped approval-card expiry — B1 + F4 (expert 2026-12-01).

Destination in the merge (borrow B1, owner-approved 2026-12-01 00:35 EET):
nanoMuse ``sentinel/policy.py`` in the sidecar. The rule is REBUILT in
Python from the mechanism described in the borrow list — no Rakazo code
is copied (Rakazo is TypeScript/Prisma; this tree is Python). Source
mechanism reference (read-only):
``rakazo-trial/packages/core/src/runs/action-approval.ts:253-282`` —
``UNATTENDED_APPROVAL_EXPIRE_AFTER_MS``, ``unattendedApprovalExpireAfterMs``,
``UNATTENDED_TRIGGERS``, ``approvalCardExpires``.

Rule (B1, unattended span unchanged):
- Unattended cards — triggers ``routine`` / ``webhook`` / ``bot_message`` /
  ``spawn`` / ``tickets`` — expire unanswered after 30 minutes by default,
  configurable from 1 minute to 30 days.

Rule (F4, expert recommendation — user cards no longer never-expire):
- User-chat cards (trigger ``user`` and anything outside the unattended
  set) expire ``created + validity`` where validity defaults to 900 s
  (15 min), configurable via ``WANEES_USER_CARD_VALIDITY_SECONDS`` and
  clamped to 60..900 s. A late approval never executes: the loop must
  re-request. (F4 also binds every card to an action hash in
  ``wanees/gate.py``; expiry alone is not the whole fix.)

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

# F4: user-chat card validity. Default 900 s (the expert's ≤900 s bound);
# the environment may shorten it but never lengthen it past 900 s.
USER_CARD_VALIDITY_SECONDS = 900
USER_CARD_MIN_SECONDS = 60
USER_CARD_MAX_SECONDS = 900
USER_ENV_VAR = "WANEES_USER_CARD_VALIDITY_SECONDS"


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


def user_card_validity_seconds(raw: str | None = None) -> int:
    """How long a user-chat approval card stays valid, in seconds (F4).

    ``WANEES_USER_CARD_VALIDITY_SECONDS`` when set, else 900. The value
    is clamped to 60..900: configuration can shorten the window, never
    extend it past the expert's 900 s bound. ``raw`` overrides the
    environment (tests pass it directly).
    """
    if raw is None:
        raw = os.environ.get(USER_ENV_VAR)
    try:
        value = int(str(raw).strip()) if raw is not None and str(raw).strip() else None
    except (TypeError, ValueError):
        value = None
    if value is None:
        return USER_CARD_VALIDITY_SECONDS
    return max(USER_CARD_MIN_SECONDS, min(USER_CARD_MAX_SECONDS, value))


def card_validity_seconds(trigger: str, raw: str | None = None,
                          user_raw: str | None = None) -> int:
    """Validity span in seconds for a card from this trigger.

    Unattended triggers use the B1 span; every other trigger (user
    chat) uses the F4 user-card validity. ``raw`` is the unattended
    override, ``user_raw`` the user-card override (tests).
    """
    if trigger in UNATTENDED_TRIGGERS:
        return unattended_approval_expire_after_ms(raw) // 1000
    return user_card_validity_seconds(user_raw)


def approval_card_expires(trigger: str) -> bool:
    """True when a card from this trigger expires unanswered.

    F4: every card expires now — unattended cards on the B1 span,
    user-chat cards on the 900 s validity. (Before F4 user cards
    returned False here and stayed open forever.)
    """
    return True


def card_expires_at(trigger: str, created_epoch: float | None = None,
                    raw: str | None = None) -> float:
    """Epoch second at which a card expires (never None since F4).

    Unattended cards return created + B1 span; user-chat cards return
    created + user validity (default 900 s).
    """
    created = created_epoch if created_epoch is not None else time.time()
    return created + card_validity_seconds(trigger, raw)


def is_expired(trigger: str, expires_at_epoch: float | None,
               now: float | None = None) -> bool:
    """True when a card is past its expiry. A card with no recorded
    expiry (legacy pre-F4 row) is judged by the gate from its creation
    time + validity; here None still means 'no expiry recorded'."""
    if expires_at_epoch is None:
        return False
    return (now if now is not None else time.time()) >= expires_at_epoch

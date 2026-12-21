"""Approval-expiry rule (borrow B1 + F4) — thin loader for the sidecar policy.

Single source of truth: ``merge/sidecar/nanomuse/sentinel/policy.py``
(the nanoMuse Sentinel destination for B1). Loaded by file path so the
sidecar never shadows the real ``nanomuse`` package on ``sys.path``.
If the sidecar file is missing (e.g. a partial checkout), the loader
falls back to the same constants defined here — the rule itself never
silently disappears; the fallback is marked in the returned metadata.

F4 (expert 2026-12-01): user-chat cards expire too — created + 900 s by
default (``WANEES_USER_CARD_VALIDITY_SECONDS``, clamped 60..900). The
unattended B1 span is unchanged.
"""

from __future__ import annotations

import importlib.util
import os
from pathlib import Path

_SIDECAR_POLICY = (
    Path(__file__).resolve().parent.parent
    / "sidecar" / "nanomuse" / "sentinel" / "policy.py"
)

# Fallback constants — identical values to the sidecar policy, used only
# when the sidecar file cannot be loaded.
UNATTENDED_APPROVAL_EXPIRE_AFTER_MS = 30 * 60 * 1000
UNATTENDED_APPROVAL_MIN_MS = 60 * 1000
UNATTENDED_APPROVAL_MAX_MS = 30 * 24 * 60 * 60 * 1000
UNATTENDED_TRIGGERS = frozenset(
    {"routine", "webhook", "bot_message", "spawn", "tickets"}
)
ENV_VAR = "WANEES_UNATTENDED_APPROVAL_EXPIRE_MS"

USER_CARD_VALIDITY_SECONDS = 900
USER_CARD_MIN_SECONDS = 60
USER_CARD_MAX_SECONDS = 900
USER_ENV_VAR = "WANEES_USER_CARD_VALIDITY_SECONDS"

_loaded_from = "fallback-inline"


def _load_sidecar():
    global _loaded_from
    try:
        spec = importlib.util.spec_from_file_location(
            "_wanees_sidecar_sentinel_policy", _SIDECAR_POLICY)
        if spec is None or spec.loader is None:
            return None
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        _loaded_from = str(_SIDECAR_POLICY)
        return module
    except Exception:
        return None


_POLICY = _load_sidecar()


def loaded_from() -> str:
    """Where the live rule came from (sidecar path, or 'fallback-inline')."""
    return _loaded_from


def unattended_approval_expire_after_ms(raw: str | None = None) -> int:
    if _POLICY is not None:
        return _POLICY.unattended_approval_expire_after_ms(raw)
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
    """F4 user-card validity in seconds (default 900, clamp 60..900)."""
    if _POLICY is not None:
        return _POLICY.user_card_validity_seconds(raw)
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
    """Validity span in seconds: B1 span for unattended triggers,
    F4 user validity (≤900 s) for everything else."""
    if _POLICY is not None:
        return _POLICY.card_validity_seconds(trigger, raw, user_raw)
    if trigger in UNATTENDED_TRIGGERS:
        return unattended_approval_expire_after_ms(raw) // 1000
    return user_card_validity_seconds(user_raw)


def approval_card_expires(trigger: str) -> bool:
    """F4: every card expires (unattended B1 span, user ≤900 s)."""
    if _POLICY is not None:
        return _POLICY.approval_card_expires(trigger)
    return True


def card_expires_at(trigger: str, created_epoch: float | None = None,
                    raw: str | None = None) -> float:
    if _POLICY is not None:
        return _POLICY.card_expires_at(trigger, created_epoch, raw)
    import time
    created = created_epoch if created_epoch is not None else time.time()
    return created + card_validity_seconds(trigger, raw)


def is_expired(trigger: str, expires_at_epoch: float | None,
               now: float | None = None) -> bool:
    if _POLICY is not None:
        return _POLICY.is_expired(trigger, expires_at_epoch, now)
    import time
    if expires_at_epoch is None:
        return False
    return (now if now is not None else time.time()) >= expires_at_epoch

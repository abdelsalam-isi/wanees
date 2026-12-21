"""Approval-expiry rule (borrow B1) — thin loader for the sidecar policy.

Single source of truth: ``merge/sidecar/nanomuse/sentinel/policy.py``
(the nanoMuse Sentinel destination for B1). Loaded by file path so the
sidecar never shadows the real ``nanomuse`` package on ``sys.path``.
If the sidecar file is missing (e.g. a partial checkout), the loader
falls back to the same constants defined here — the rule itself never
silently disappears; the fallback is marked in the returned metadata.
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


def approval_card_expires(trigger: str) -> bool:
    if _POLICY is not None:
        return _POLICY.approval_card_expires(trigger)
    return trigger in UNATTENDED_TRIGGERS


def card_expires_at(trigger: str, created_epoch: float | None = None,
                    raw: str | None = None) -> float | None:
    if _POLICY is not None:
        return _POLICY.card_expires_at(trigger, created_epoch, raw)
    import time
    if not approval_card_expires(trigger):
        return None
    created = created_epoch if created_epoch is not None else time.time()
    return created + unattended_approval_expire_after_ms(raw) / 1000.0


def is_expired(trigger: str, expires_at_epoch: float | None,
               now: float | None = None) -> bool:
    if _POLICY is not None:
        return _POLICY.is_expired(trigger, expires_at_epoch, now)
    import time
    if expires_at_epoch is None:
        return False
    return (now if now is not None else time.time()) >= expires_at_epoch

"""Video-generation provider registry for the Hermes delegate sidecar.

Populated by plugins under ``wanees/plugins/video_gen/<name>/``; consumed
by the delegate's ``video_generate`` dispatch shell. Mirrors Hermes'
``agent/video_gen_registry.py`` (same resolution rule) without importing
the Hermes tree.

Active provider: ``WANEES_VIDEO_GEN_PROVIDER`` env names one; a
configured-but-unregistered name fails closed (returns None). If unset,
the single *available* registered provider is used, so a box with
credentials for only one backend auto-selects it; otherwise None and the
caller points the user at setup. Key VALUES are never read here — only
provider names and ``is_available()`` booleans.
"""
from __future__ import annotations

import logging
import os
from typing import Optional

from .video_gen_provider import VideoGenProvider

logger = logging.getLogger(__name__)

_PROVIDERS: dict[str, VideoGenProvider] = {}


def register(provider: VideoGenProvider) -> None:
    """Register one provider instance (idempotent by name)."""
    if not provider.name:
        raise ValueError("video_gen provider must set .name")
    _PROVIDERS[provider.name] = provider


def list_providers() -> list[VideoGenProvider]:
    return list(_PROVIDERS.values())


def get_provider(name: str) -> Optional[VideoGenProvider]:
    return _PROVIDERS.get(name)


def get_active_provider() -> Optional[VideoGenProvider]:
    """Resolve the currently-active provider (see module docstring)."""
    configured = os.environ.get("WANEES_VIDEO_GEN_PROVIDER", "").strip()
    if configured:
        provider = _PROVIDERS.get(configured)
        if provider is None:
            logger.debug("video_gen provider '%s' configured but not "
                         "registered; failing closed", configured)
        return provider
    available = [p for p in _PROVIDERS.values() if p.is_available()]
    return available[0] if len(available) == 1 else None


def discover() -> list[VideoGenProvider]:
    """Import the four built-in provider plugins and register them.

    Idempotent: re-importing is a no-op (register() overwrites by name).
    Returns the registered providers.
    """
    from wanees.plugins.video_gen import fal_video_edit, remotion, sora, venice_video
    for plugin in (remotion, sora, venice_video, fal_video_edit):
        register(plugin.PROVIDER)
    return list_providers()


def reset_for_tests() -> None:
    _PROVIDERS.clear()

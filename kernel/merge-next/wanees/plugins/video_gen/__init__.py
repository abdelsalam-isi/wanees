"""Video-generation provider plugins (borrow B3).

One subpackage per provider, each exposing ``PROVIDER`` (the registered
instance). ``discover()`` imports all four; the registry lives in
``wanees/agent/video_gen_registry.py``.
"""
from __future__ import annotations

from wanees.agent.video_gen_registry import discover, list_providers

__all__ = ["discover", "list_providers"]

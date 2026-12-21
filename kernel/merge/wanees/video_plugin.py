"""Video-generate plugin shell — opencode-dev take (slice 6, MIT).

Source (verified on disk, read-only):
``~/workspace/wanees-trials/projects/opencode-dev/packages/core/src/tool/plugin/video-generate.ts``
(``generate_video`` tool plugin) + its tests. Caveat from the expanded
list: this overlaps B3 (open-design providers, already taken) — take
only the PLUGIN SHAPE, i.e. the dispatch shell the Hermes delegate uses
to call a video provider. The providers themselves stay B3's
(``wanees/agent/video_gen_registry.py`` — module-level registry).

Form of the take (MIT, with attribution): ``VideoGeneratePlugin`` —
``generate(prompt, provider, options)`` validates the request, picks
the B3 provider from the registry, and dispatches to it. No provider
code is duplicated here; unknown providers and providers with no key
fail closed (the B3 provider's own ``is_available`` decides).
"""
from __future__ import annotations

from .agent import video_gen_registry as registry


class VideoGeneratePlugin:
    """Dispatch shell for video generation (opencode plugin shape)."""

    def providers(self) -> list[str]:
        registry.discover()
        return [p.name for p in registry.list_providers()]

    def generate(self, prompt: str, provider: str | None = None,
                 options: dict | None = None) -> dict:
        """Dispatch a video generation to the named B3 provider."""
        if not (prompt or "").strip():
            return {"status": "error", "error": "empty prompt"}
        registry.discover()
        name = provider or "remotion"
        prov = registry.get_provider(name)
        if prov is None:
            return {"status": "error",
                    "error": f"unknown video provider: {name!r} "
                             f"(available: {', '.join(self.providers())})"}
        if not prov.is_available():
            return {"status": "unavailable",
                    "error": f"video provider {name!r} has no key "
                             "configured — fail-closed, no live call made",
                    "provider": name}
        return prov.generate(prompt, **(options or {}))

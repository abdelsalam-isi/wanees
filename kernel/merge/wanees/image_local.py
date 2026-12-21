"""Local image generation — MetaGPT take (slice 6, MIT).

Source (verified on disk, read-only):
``~/workspace/wanees-trials/projects/MetaGPT-main`` — image generation
#3: ``TextToImage`` + ``SDEngine`` (local Stable Diffusion), H51 32/50.
The distinct value is LOCAL SD (no provider); provider image generation
is covered by §B N9 (Hermes ``image_generation_tool.py`` + nanoMuse
``avatar/studio.py``).

Form of the take (MIT, with attribution): the local-SD adapter shape —
a ``LocalImageEngine`` with the same call shape (prompt -> image file),
backed by a local Stable Diffusion pipeline when weights are present.
Staging reality: NO local SD weights exist in this environment and no
model is downloaded by this module (that would be a large unapproved
download). The engine therefore FAILS CLOSED with a clear reason, and
records exactly what would unblock it. The interface + the fail-closed
behaviour are the take; a live local generation is still owed and is
recorded as such in the proof file. Provider image generation is NOT
duplicated here — it stays the route-through (§B N9).
"""
from __future__ import annotations

from pathlib import Path

BLOCKED_REASON = (
    "no local Stable Diffusion weights in staging — a live local "
    "generation needs SD weights on disk (several GB) + a GPU/CPU "
    "pipeline; nothing was downloaded. Provider image generation stays "
    "the route-through (Hermes image_generation_tool.py).")


def weights_present(search_roots: list[Path] | None = None) -> Path | None:
    """Look for local SD weights (diffusers dir or .safetensors file)."""
    roots = search_roots or [
        Path.home() / ".cache" / "huggingface",
        Path.home() / "workspace" / "models",
    ]
    for root in roots:
        if not root.exists():
            continue
        for cand in root.rglob("*.safetensors"):
            return cand
        for cand in root.rglob("model_index.json"):
            return cand.parent
    return None


class LocalImageEngine:
    """Local Stable Diffusion engine (MetaGPT SDEngine shape, rebuilt).

    ``generate`` fail-closes without weights — it never pretends to
    generate, never returns a stock image as if it were generated, and
    never falls back to a provider silently (that would hide the gap).
    """

    def __init__(self, weights: Path | None = None) -> None:
        self.weights = weights or weights_present()
        self.available = self.weights is not None

    def status(self) -> dict:
        return {"available": self.available,
                "weights": str(self.weights) if self.weights else None,
                "blocked_reason": None if self.available else BLOCKED_REASON}

    def generate(self, prompt: str, out_path: str | Path,
                 width: int = 512, height: int = 512) -> dict:
        if not self.available:
            return {"status": "unavailable", "error": BLOCKED_REASON,
                    "prompt": prompt[:200]}
        # Weights present but no pipeline is wired in staging: this is the
        # seam where a diffusers pipeline would run. Fail closed, honestly.
        return {"status": "unavailable",
                "error": "local SD weights found but no inference pipeline "
                         "is wired in staging yet — pipeline wiring owed",
                "weights": str(self.weights)}

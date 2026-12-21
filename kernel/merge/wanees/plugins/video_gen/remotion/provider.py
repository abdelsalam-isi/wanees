"""Remotion video-render provider (borrow B3, open-design `skills/remotion/`).

Remotion is NOT a hosted API: it renders video locally from a React
composition with the Remotion CLI. This provider is therefore a local
renderer, not an HTTP client. Implemented from the merge-map spec (no
local skill files exist).

``is_available()`` is True only when BOTH hold: ``npx`` is on PATH and
a Remotion project dir exists (``WANEES_REMOTION_PROJECT`` env, else
``~/workspace/remotion-project``). Without either, the provider fails
closed with an error naming exactly what is missing — it never pretends
to render. With a project present, ``generate()`` runs
``npx remotion render <entry> <composition> <out.mp4>`` (entry /
composition from ``WANEES_REMOTION_ENTRY`` /
``WANEES_REMOTION_COMPOSITION`` or the ``entry`` / ``composition``
kwargs) and returns the rendered file. The prompt is passed to the
composition as a prop (``--props`` JSON) so the template can render it
as a title/caption.
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
from pathlib import Path
from typing import Any, Callable, Optional

from wanees.agent.video_gen_provider import (
    DEFAULT_ASPECT_RATIO, DEFAULT_RESOLUTION, VideoGenProvider,
    error_response, success_response)

Runner = Callable[..., "subprocess.CompletedProcess[str]"]


class RemotionProvider(VideoGenProvider):
    name = "remotion"
    # No hosted key: rendering is local. key_env stays empty on purpose.
    key_env = ""

    def __init__(self, runner: Optional[Runner] = None) -> None:
        self._runner = runner or subprocess.run

    def project_dir(self) -> Path:
        return Path(os.environ.get(
            "WANEES_REMOTION_PROJECT",
            str(Path.home() / "workspace" / "remotion-project")))

    def is_available(self) -> bool:
        return shutil.which("npx") is not None \
            and self.project_dir().is_dir()

    def capabilities(self) -> dict[str, Any]:
        caps = super().capabilities()
        caps.update({"modalities": ["text"],
                     "aspect_ratios": ["16:9", "9:16", "1:1"],
                     "resolutions": ["720p", "1080p"],
                     "max_duration": 60, "min_duration": 1,
                     "supports_audio": False, "supports_negative_prompt": False,
                     "supports_seed": False, "supports_upscale": False,
                     "max_reference_images": 0})
        return caps

    def list_models(self) -> list[dict[str, Any]]:
        return [{"id": "remotion-local", "display": "Remotion (local render)",
                 "speed": "depends on composition",
                 "strengths": "Deterministic local render; no provider key."}]

    def generate(
        self, prompt: str, *, model: Optional[str] = None,
        image_url: Optional[str] = None,
        reference_image_urls: Optional[list[str]] = None,
        duration: Optional[int] = None,
        aspect_ratio: str = DEFAULT_ASPECT_RATIO,
        resolution: str = DEFAULT_RESOLUTION,
        negative_prompt: Optional[str] = None, audio: Optional[bool] = None,
        seed: Optional[int] = None,
        output_dir: Optional[str | Path] = None,
        **kwargs: Any,
    ) -> dict[str, Any]:
        if not self.is_available():
            missing = []
            if shutil.which("npx") is None:
                missing.append("npx not on PATH (install Node.js)")
            if not self.project_dir().is_dir():
                missing.append(f"no Remotion project at {self.project_dir()} "
                               f"(set WANEES_REMOTION_PROJECT)")
            return error_response(
                error="remotion: unavailable — " + "; ".join(missing),
                error_type="unavailable", provider=self.name,
                model=model or "remotion-local", prompt=prompt)
        if not prompt.strip():
            return error_response(error="remotion: prompt must not be empty",
                                  error_type="invalid_request",
                                  provider=self.name,
                                  model=model or "remotion-local", prompt=prompt)
        entry = str(kwargs.get("entry") or
                    os.environ.get("WANEES_REMOTION_ENTRY", "src/index.ts"))
        composition = str(kwargs.get("composition") or
                          os.environ.get("WANEES_REMOTION_COMPOSITION",
                                         "Main"))
        seconds = self._clamp_duration(duration, 1, 60, 5)
        out = self._output_dir(output_dir) / (
            f"remotion-{abs(hash(prompt)) % 10**8}.mp4")
        argv = ["npx", "remotion", "render", entry, composition, str(out),
                "--props", json.dumps({"prompt": prompt,
                                       "durationInSeconds": seconds,
                                       "aspectRatio": aspect_ratio})]
        try:
            proc = self._runner(argv, cwd=str(self.project_dir()),
                                capture_output=True, text=True, timeout=600)
        except Exception as exc:  # noqa: BLE001 — surfaced as an error dict
            return error_response(error=f"remotion: render failed to start: {exc}",
                                  error_type="provider_error",
                                  provider=self.name,
                                  model=model or "remotion-local", prompt=prompt)
        if proc.returncode != 0 or not out.exists():
            tail = (proc.stderr or proc.stdout or "")[-300:]
            return error_response(
                error=f"remotion: render failed (exit {proc.returncode}): {tail}",
                error_type="provider_error", provider=self.name,
                model=model or "remotion-local", prompt=prompt)
        return success_response(video=str(out), model=model or "remotion-local",
                                prompt=prompt, modality="text",
                                aspect_ratio=aspect_ratio, duration=seconds,
                                provider=self.name)


PROVIDER = RemotionProvider()

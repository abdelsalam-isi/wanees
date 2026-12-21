"""Sora video-generation provider (borrow B3, open-design `skills/sora/`).

Implemented from the merge-map spec + OpenAI's public Videos API docs
(no local skill files exist). Job flow: POST /v1/videos → poll
GET /v1/videos/{id} until ``completed`` → GET /v1/videos/{id}/content
→ save MP4. Auth: ``OPENAI_API_KEY`` (name only; the value is never
logged). No live call has been made (no key in staging) — live proof is
still owed once a key is wired.
"""
from __future__ import annotations

import os
import time
from pathlib import Path
from typing import Any, Optional

from wanees.agent.video_gen_provider import (
    DEFAULT_ASPECT_RATIO, DEFAULT_RESOLUTION, HttpClient, VideoGenProvider,
    error_response, success_response)

_BASE = "https://api.openai.com/v1"

# Sora 2 accepts 4/8/12 s; size follows the aspect ratio.
_SIZES = {"16:9": "1280x720", "9:16": "720x1280", "1:1": "1024x1024"}
_SECONDS = (4, 8, 12)


class SoraProvider(VideoGenProvider):
    name = "sora"
    key_env = "OPENAI_API_KEY"

    def __init__(self, http: Optional[HttpClient] = None,
                 poll_interval_s: float = 10.0, max_polls: int = 120) -> None:
        self._http = http or HttpClient()
        self._poll_interval_s = poll_interval_s
        self._max_polls = max_polls

    def capabilities(self) -> dict[str, Any]:
        caps = super().capabilities()
        caps.update({"modalities": ["text", "image"],
                     "aspect_ratios": ["16:9", "9:16", "1:1"],
                     "resolutions": ["720p", "1080p"],
                     "max_duration": 12, "min_duration": 4,
                     "supports_audio": True, "supports_negative_prompt": True,
                     "max_reference_images": 1})
        return caps

    def list_models(self) -> list[dict[str, Any]]:
        return [
            {"id": "sora-2", "display": "Sora 2", "speed": "~60-120s",
             "strengths": "OpenAI flagship text/image-to-video, native audio."},
            {"id": "sora-2-pro", "display": "Sora 2 Pro", "speed": "~120-300s",
             "strengths": "Higher fidelity, longer generations."},
        ]

    def _headers(self) -> dict[str, str]:
        return {"Authorization": f"Bearer {os.environ[self.key_env]}"}

    def _seconds(self, duration: Optional[int]) -> int:
        wanted = self._clamp_duration(duration, 4, 12, 8)
        return min(_SECONDS, key=lambda s: abs(s - wanted))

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
        missing = self._require_key()
        if missing is not None:
            missing["model"] = model or "sora-2"
            missing["prompt"] = prompt
            return missing
        if not prompt.strip():
            return error_response(error="sora: prompt must not be empty",
                                  error_type="invalid_request",
                                  provider=self.name, model=model or "sora-2",
                                  prompt=prompt)
        chosen_model = model or "sora-2"
        seconds = self._seconds(duration)
        size = _SIZES.get(aspect_ratio, _SIZES["16:9"])
        payload: dict[str, Any] = {"model": chosen_model, "prompt": prompt,
                                   "size": size, "seconds": str(seconds)}
        # Image-to-video: Sora takes the reference image as input_reference.
        reference = image_url or (reference_image_urls or [None])[0]
        if reference:
            payload["input_reference"] = reference
        status, created, _, raw = self._http.post(
            f"{_BASE}/videos", payload, self._headers())
        if status not in (200, 201) or not isinstance(created, dict) or not created.get("id"):
            return error_response(
                error=f"sora: video create failed (HTTP {status})",
                error_type="provider_error", provider=self.name,
                model=chosen_model, prompt=prompt)
        video_id = str(created["id"])
        modality = "image" if reference else "text"
        return self._finish(video_id, chosen_model, prompt, modality,
                            aspect_ratio, seconds, output_dir)

    def _poll_status(self, video_id: str) -> str:
        """Poll until completed/failed; returns the terminal status."""
        for _ in range(self._max_polls):
            status, ctype, raw = self._http.get(
                f"{_BASE}/videos/{video_id}", self._headers())
            if status != 200:
                return "error"
            try:
                import json
                body = json.loads(raw.decode("utf-8")) if raw else {}
            except (ValueError, UnicodeDecodeError):
                return "error"
            state = str(body.get("status", ""))
            if state in ("completed", "failed", "cancelled"):
                return state
            if self._poll_interval_s:
                time.sleep(self._poll_interval_s)
        return "timeout"

    def _finish(self, video_id: str, model: str, prompt: str, modality: str,
                aspect_ratio: str, seconds: int,
                output_dir: Optional[str | Path]) -> dict[str, Any]:
        state = self._poll_status(video_id)
        if state != "completed":
            return error_response(
                error=f"sora: generation ended with status {state!r}",
                error_type="provider_error" if state != "timeout" else "timeout",
                provider=self.name, model=model, prompt=prompt)
        status, _, raw = self._http.get(f"{_BASE}/videos/{video_id}/content",
                                        self._headers())
        if status != 200 or not raw:
            return error_response(
                error=f"sora: content download failed (HTTP {status})",
                error_type="provider_error", provider=self.name,
                model=model, prompt=prompt)
        out = self._output_dir(output_dir) / f"sora-{video_id}.mp4"
        out.write_bytes(raw)
        return success_response(video=str(out), model=model, prompt=prompt,
                                modality=modality, aspect_ratio=aspect_ratio,
                                duration=seconds, provider=self.name)


PROVIDER = SoraProvider()

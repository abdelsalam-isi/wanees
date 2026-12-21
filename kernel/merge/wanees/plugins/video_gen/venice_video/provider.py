"""Venice.ai video-generation provider (borrow B3, open-design
`skills/venice-video/`).

Implemented from the merge-map spec + Venice's public API docs
(docs.venice.ai/guides/media/video-generation): async queue flow —
POST /video/queue → ``queue_id`` → poll POST /video/retrieve until the
response is ``video/mp4`` (or JSON with a ``download_url``) → save MP4
→ best-effort POST /video/complete. Auth: ``VENICE_API_KEY`` (name
only; the value is never logged). No live call has been made (no key in
staging) — live proof is still owed once a key is wired.
"""
from __future__ import annotations

import json
import os
import time
from pathlib import Path
from typing import Any, Optional

from wanees.agent.video_gen_provider import (
    DEFAULT_ASPECT_RATIO, DEFAULT_RESOLUTION, HttpClient, VideoGenProvider,
    error_response, success_response)

_BASE = "https://api.venice.ai/api/v1"


class VeniceVideoProvider(VideoGenProvider):
    name = "venice-video"
    key_env = "VENICE_API_KEY"

    def __init__(self, http: Optional[HttpClient] = None,
                 poll_interval_s: float = 5.0, max_polls: int = 120) -> None:
        self._http = http or HttpClient()
        self._poll_interval_s = poll_interval_s
        self._max_polls = max_polls

    def capabilities(self) -> dict[str, Any]:
        caps = super().capabilities()
        caps.update({"modalities": ["text", "image"],
                     "aspect_ratios": ["16:9", "9:16", "1:1"],
                     "resolutions": ["720p", "1080p"],
                     "max_duration": 10, "min_duration": 1,
                     "supports_audio": True, "supports_negative_prompt": True,
                     "max_reference_images": 1})
        return caps

    def list_models(self) -> list[dict[str, Any]]:
        return [
            {"id": "wan-2.5-preview-text-to-video",
             "display": "Wan 2.5 (text-to-video)", "speed": "~60-180s",
             "strengths": "Venice privacy-first text-to-video."},
            {"id": "wan-2.5-preview-image-to-video",
             "display": "Wan 2.5 (image-to-video)", "speed": "~60-180s",
             "strengths": "Venice privacy-first image-to-video."},
        ]

    def _headers(self) -> dict[str, str]:
        return {"Authorization": f"Bearer {os.environ[self.key_env]}"}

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
            missing["model"] = model or "wan-2.5-preview-text-to-video"
            missing["prompt"] = prompt
            return missing
        if not prompt.strip():
            return error_response(error="venice-video: prompt must not be empty",
                                  error_type="invalid_request",
                                  provider=self.name,
                                  model=model or "wan-2.5-preview-text-to-video",
                                  prompt=prompt)
        reference = image_url or (reference_image_urls or [None])[0]
        modality = "image" if reference else "text"
        chosen_model = model or (
            "wan-2.5-preview-image-to-video" if reference
            else "wan-2.5-preview-text-to-video")
        seconds = self._clamp_duration(duration, 1, 10, 5)
        payload: dict[str, Any] = {
            "model": chosen_model, "prompt": prompt,
            "duration": str(seconds), "resolution": resolution,
        }
        if aspect_ratio in ("16:9", "9:16", "1:1"):
            payload["aspect_ratio"] = aspect_ratio
        if reference:
            payload["image_url"] = reference
        if negative_prompt:
            payload["negative_prompt"] = negative_prompt
        if audio is not None:
            payload["audio"] = bool(audio)
        status, queued, _, _ = self._http.post(
            f"{_BASE}/video/queue", payload, self._headers())
        if status != 200 or not isinstance(queued, dict) or not queued.get("queue_id"):
            return error_response(
                error=f"venice-video: queue failed (HTTP {status})",
                error_type="provider_error", provider=self.name,
                model=chosen_model, prompt=prompt)
        queue_id = str(queued["queue_id"])
        video_bytes = self._poll_for_video(queue_id)
        if video_bytes is None:
            return error_response(
                error="venice-video: generation did not complete in time",
                error_type="timeout", provider=self.name,
                model=chosen_model, prompt=prompt)
        out = self._output_dir(output_dir) / f"venice-{queue_id}.mp4"
        out.write_bytes(video_bytes)
        try:
            self._http.post(f"{_BASE}/video/complete", {"queue_id": queue_id},
                            self._headers())
        except Exception:  # noqa: BLE001 — cleanup is best-effort only
            pass
        return success_response(video=str(out), model=chosen_model, prompt=prompt,
                                modality=modality, aspect_ratio=aspect_ratio,
                                duration=seconds, provider=self.name)

    def _poll_for_video(self, queue_id: str) -> Optional[bytes]:
        """Poll /video/retrieve until MP4 bytes arrive; None on timeout."""
        for _ in range(self._max_polls):
            status, _, ctype, raw = self._http.post(
                f"{_BASE}/video/retrieve", {"queue_id": queue_id},
                self._headers())
            if status != 200:
                return None
            if "video/" in ctype and raw:
                return raw
            try:
                body = json.loads(raw.decode("utf-8")) if raw else {}
            except (ValueError, UnicodeDecodeError):
                return None
            if isinstance(body, dict):
                if body.get("status") in ("FAILED", "ERROR"):
                    return None
                download_url = body.get("download_url")
                if download_url:
                    get_status, _, video_raw = self._http.get(
                        str(download_url), {})
                    if get_status == 200 and video_raw:
                        return video_raw
                    return None
            if self._poll_interval_s:
                time.sleep(self._poll_interval_s)
        return None


PROVIDER = VeniceVideoProvider()

"""fal.ai video-generation / video-edit provider (borrow B3, open-design
`skills/fal-video-edit/`).

Implemented from the merge-map spec + fal's public queue API docs (no
local skill files exist). Job flow: POST https://queue.fal.run/{endpoint}
→ ``request_id`` → poll
GET https://queue.fal.run/{endpoint}/requests/{request_id}/status until
``COMPLETED`` → GET .../result → download the returned video URL.
With ``image_url`` the image-to-video endpoint runs (animate/edit the
image); without it the text-to-video endpoint runs. Auth: ``FAL_KEY``
(name only; the value is never logged). The default family is Veo 3.1;
``model`` selects another fal family endpoint. No live call has been
made (no key in staging) — live proof is still owed once a key is wired.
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

_QUEUE = "https://queue.fal.run"

# family -> (text-to-video endpoint, image-to-video endpoint)
_FAMILIES: dict[str, tuple[str, str]] = {
    "veo3.1": ("fal-ai/veo3.1", "fal-ai/veo3.1/image-to-video"),
    "kling-v3": ("fal-ai/kling-video/v3/standard/text-to-video",
                 "fal-ai/kling-video/v3/standard/image-to-video"),
    "pixverse-v6": ("fal-ai/pixverse/v6/text-to-video",
                    "fal-ai/pixverse/v6/image-to-video"),
}
_DEFAULT_FAMILY = "veo3.1"
# Veo 3.1 takes 4/6/8 s.
_DURATIONS = (4, 6, 8)


class FalVideoEditProvider(VideoGenProvider):
    name = "fal-video-edit"
    key_env = "FAL_KEY"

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
                     "max_duration": 8, "min_duration": 4,
                     "supports_audio": True, "supports_negative_prompt": True,
                     "supports_seed": True, "max_reference_images": 1})
        return caps

    def list_models(self) -> list[dict[str, Any]]:
        return [
            {"id": family, "display": f"{family} (via fal)",
             "speed": "~60-180s", "strengths": "fal-hosted video family."}
            for family in _FAMILIES
        ]

    def _headers(self) -> dict[str, str]:
        return {"Authorization": f"Key {os.environ[self.key_env]}"}

    def _seconds(self, duration: Optional[int]) -> int:
        wanted = self._clamp_duration(duration, 4, 8, 8)
        return min(_DURATIONS, key=lambda s: abs(s - wanted))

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
            missing["model"] = model or _DEFAULT_FAMILY
            missing["prompt"] = prompt
            return missing
        if not prompt.strip():
            return error_response(
                error="fal-video-edit: prompt must not be empty",
                error_type="invalid_request", provider=self.name,
                model=model or _DEFAULT_FAMILY, prompt=prompt)
        family = model or _DEFAULT_FAMILY
        endpoints = _FAMILIES.get(family)
        if endpoints is None:
            return error_response(
                error=f"fal-video-edit: unknown family {family!r}",
                error_type="invalid_request", provider=self.name,
                model=family, prompt=prompt)
        reference = image_url or (reference_image_urls or [None])[0]
        modality = "image" if reference else "text"
        endpoint = endpoints[1] if reference else endpoints[0]
        seconds = self._seconds(duration)
        payload: dict[str, Any] = {"prompt": prompt,
                                   "duration": f"{seconds}s",
                                   "aspect_ratio": aspect_ratio}
        if reference:
            payload["image_url"] = reference
        if negative_prompt:
            payload["negative_prompt"] = negative_prompt
        if audio is not None:
            payload["generate_audio"] = bool(audio)
        if seed is not None:
            payload["seed"] = int(seed)
        status, submitted, _, _ = self._http.post(
            f"{_QUEUE}/{endpoint}", payload, self._headers())
        if status not in (200, 201) or not isinstance(submitted, dict) \
                or not submitted.get("request_id"):
            return error_response(
                error=f"fal-video-edit: submit failed (HTTP {status})",
                error_type="provider_error", provider=self.name,
                model=family, prompt=prompt)
        request_id = str(submitted["request_id"])
        video_url = self._poll_for_url(endpoint, request_id)
        if video_url is None:
            return error_response(
                error="fal-video-edit: generation did not complete in time",
                error_type="timeout", provider=self.name,
                model=family, prompt=prompt)
        get_status, _, raw = self._http.get(video_url, {})
        if get_status != 200 or not raw:
            return error_response(
                error=f"fal-video-edit: download failed (HTTP {get_status})",
                error_type="provider_error", provider=self.name,
                model=family, prompt=prompt)
        out = self._output_dir(output_dir) / f"fal-{request_id}.mp4"
        out.write_bytes(raw)
        return success_response(video=str(out), model=family, prompt=prompt,
                                modality=modality, aspect_ratio=aspect_ratio,
                                duration=seconds, provider=self.name)

    def _poll_for_url(self, endpoint: str, request_id: str) -> Optional[str]:
        for _ in range(self._max_polls):
            status, _, raw = self._http.get(
                f"{_QUEUE}/{endpoint}/requests/{request_id}/status",
                self._headers())
            if status != 200:
                return None
            try:
                body = json.loads(raw.decode("utf-8")) if raw else {}
            except (ValueError, UnicodeDecodeError):
                return None
            state = str(body.get("status", "")) if isinstance(body, dict) else ""
            if state == "COMPLETED":
                _, _, result_raw = self._http.get(
                    f"{_QUEUE}/{endpoint}/requests/{request_id}",
                    self._headers())
                result = None
                if result_raw:
                    try:
                        result = json.loads(result_raw.decode("utf-8"))
                    except (ValueError, UnicodeDecodeError):
                        result = None
                video_url = None
                if isinstance(result, dict):
                    video = result.get("video") or {}
                    if isinstance(video, dict) and video.get("url"):
                        video_url = str(video["url"])
                return video_url
            if state in ("FAILED", "CANCELLED"):
                return None
            if self._poll_interval_s:
                time.sleep(self._poll_interval_s)
        return None


PROVIDER = FalVideoEditProvider()

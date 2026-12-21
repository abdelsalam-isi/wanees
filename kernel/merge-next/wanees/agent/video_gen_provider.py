"""Video-generation provider ABC for the Hermes delegate sidecar (B3).

Borrow B3 (owner-approved 1 Dec 2026): the video-generation provider
skills of open-design (Apache-2.0) — ``skills/remotion/``,
``skills/sora/``, ``skills/venice-video/``, ``skills/fal-video-edit/``.
No open-design tree exists locally (verified by ``ls``: no
``open-design*`` under ``~/workspace``), so these providers are
implemented from the merge map's documented spec (merge map §§13–14)
plus the providers' public API docs — NOT copied from the skill files.
Provenance is recorded per provider in its module docstring.

This module is the standalone equivalent of Hermes'
``agent/video_gen_provider.py`` (same response shape, same
``generate()`` signature, same capability keys) so the delegate's
``video_generate`` dispatch shell can adopt these providers without
change. It imports nothing from the Hermes tree: the sidecar must load
in the merge tree on its own.

Response shape (``success_response`` / ``error_response``): ``success``,
``video`` (URL or absolute path), ``model``, ``prompt``, ``modality``
("text" | "image"), ``aspect_ratio``, ``duration`` (seconds, 0 if n/a),
``provider``; plus ``error`` / ``error_type`` only when ``success`` is
False. Provider-key VALUES are never read into a log line: only the
env-var NAME (``key_env``) is ever named.
"""
from __future__ import annotations

import abc
import json
import logging
import os
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any, Optional

logger = logging.getLogger(__name__)

COMMON_ASPECT_RATIOS: tuple[str, ...] = (
    "16:9", "9:16", "1:1", "4:3", "3:4", "3:2", "2:3", "21:9")
DEFAULT_ASPECT_RATIO = "16:9"

COMMON_RESOLUTIONS: tuple[str, ...] = ("480p", "540p", "720p", "768p", "1080p")
DEFAULT_RESOLUTION = "720p"


def success_response(
    *, video: str, model: str, prompt: str, modality: str = "text",
    aspect_ratio: str = "", duration: int = 0, provider: str,
    extra: Optional[dict[str, Any]] = None,
) -> dict[str, Any]:
    """Uniform success dict; ``extra`` keys never override standard ones."""
    payload: dict[str, Any] = {
        "success": True, "video": video, "model": model, "prompt": prompt,
        "modality": modality, "aspect_ratio": aspect_ratio,
        "duration": duration, "provider": provider,
    }
    for key, value in (extra or {}).items():
        payload.setdefault(key, value)
    return payload


def error_response(
    *, error: str, error_type: str = "provider_error", provider: str,
    model: str = "", prompt: str = "",
) -> dict[str, Any]:
    """Uniform error dict. ``error`` names what is missing, never a secret."""
    return {"success": False, "video": "", "model": model, "prompt": prompt,
            "modality": "text", "aspect_ratio": "", "duration": 0,
            "provider": provider, "error": error, "error_type": error_type}


class HttpClient:
    """Minimal JSON/bytes HTTP client (urllib, stdlib only).

    Providers take an ``http`` instance so tests can inject a fake that
    returns canned job → poll → result sequences without any live call.
    ``post`` returns ``(status, parsed_json_or_None, content_type, raw)``;
    ``get`` returns ``(status, content_type, raw_bytes)``.
    """

    def post(self, url: str, payload: dict[str, Any],
             headers: dict[str, str], timeout: float = 60.0,
             ) -> tuple[int, Any, str, bytes]:
        data = json.dumps(payload).encode("utf-8")
        request = urllib.request.Request(
            url, data=data, method="POST",
            headers={"Content-Type": "application/json", **headers})
        try:
            with urllib.request.urlopen(request, timeout=timeout) as resp:
                raw = resp.read()
                ctype = resp.headers.get("Content-Type", "")
                parsed = None
                if "application/json" in ctype and raw:
                    parsed = json.loads(raw.decode("utf-8"))
                return resp.status, parsed, ctype, raw
        except urllib.error.HTTPError as exc:
            raw = exc.read()
            return exc.code, None, exc.headers.get("Content-Type", ""), raw

    def get(self, url: str, headers: dict[str, str],
            timeout: float = 180.0) -> tuple[int, str, bytes]:
        request = urllib.request.Request(url, method="GET", headers=headers)
        try:
            with urllib.request.urlopen(request, timeout=timeout) as resp:
                return resp.status, resp.headers.get("Content-Type", ""), resp.read()
        except urllib.error.HTTPError as exc:
            return exc.code, exc.headers.get("Content-Type", ""), exc.read()


class VideoGenProvider(abc.ABC):
    """Abstract video-generation backend: implement ``name`` and ``generate``.

    ``key_env`` is the NAME of the env var holding the provider key
    (never the value). ``is_available`` is False when the key is unset
    (or, for local renderers, when the renderer is missing) — a provider
    that cannot run fails closed instead of erroring mid-generation.
    """

    name: str = ""
    key_env: str = ""

    def key_is_set(self) -> bool:
        return bool(os.environ.get(self.key_env, "").strip())

    def is_available(self) -> bool:
        """True when this provider can run a generation right now."""
        return self.key_is_set()

    def capabilities(self) -> dict[str, Any]:
        """Supported features; default fails closed (text-only, 10 s max)."""
        return {
            "modalities": ["text"], "aspect_ratios": list(COMMON_ASPECT_RATIOS),
            "resolutions": list(COMMON_RESOLUTIONS), "max_duration": 10,
            "min_duration": 1, "supports_audio": False,
            "supports_negative_prompt": False, "supports_seed": False,
            "supports_upscale": False, "max_reference_images": 0,
        }

    def list_models(self) -> list[dict[str, Any]]:
        """Model families this provider can generate with."""
        return []

    @abc.abstractmethod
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
        """Generate a video from a prompt, or animate ``image_url`` when
        given; return ``success_response`` / ``error_response``. Unknown
        ``kwargs`` MUST be ignored."""

    def _require_key(self) -> Optional[dict[str, Any]]:
        if not self.key_is_set():
            return error_response(
                error=f"{self.name}: no provider key configured "
                      f"(set {self.key_env})",
                error_type="missing_key", provider=self.name)
        return None

    def _output_dir(self, output_dir: Optional[str | Path]) -> Path:
        target = (Path(output_dir) if output_dir else
                  Path(os.environ.get("WANEES_VIDEO_GEN_DIR", "")) or
                  Path.home() / "workspace" / "wanees-video-gen")
        target.mkdir(parents=True, exist_ok=True)
        return target

    @staticmethod
    def _clamp_duration(duration: Optional[int], minimum: int,
                        maximum: int, default: int) -> int:
        if duration is None:
            return default
        return max(minimum, min(maximum, int(duration)))

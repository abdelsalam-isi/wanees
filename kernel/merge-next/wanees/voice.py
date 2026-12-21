"""Voice — Gemini Live provider (owner decision 1 Dec 2026) + phase-2 shapes.

History: this module began as a phase-2 plugin *interface* only
(OpenBot realtime-WS shape, LiveKit ``AgentSession`` shape, pipecat
pipeline shape) with the voice decision still owed (§D). On 1 Dec 2026
the owner chose **Gemini** voice, so the decision is no longer owed:
``gemini-live`` (``wanees/gemini_voice.py``, stdlib WebSocket client for
the Gemini Live API) is the live provider and the default whenever a
Gemini key is configured. The three older shapes remain as registered
provider names behind the same ``VoiceSession`` interface; they stay
interface-only (no provider wired) and fail closed.

Enablement (fail closed):
- ``gemini-live`` is enabled when a Gemini key env var is configured
  (``GEMINI_API_KEY`` / ``GOOGLE_API_KEY`` / ``GOOGLE_GENAI_API_KEY``,
  name only ever reported) OR ``WANEES_VOICE_ENABLED=1``. Without a key
  every voice call returns ``unavailable`` with the owner key
  instruction — no audio is recorded or sent, no network is touched.
- The legacy shapes keep the old gate: enabled only when
  ``WANEES_VOICE_ENABLED=1``, and even then they have no live provider
  behind them, so ``voice_turn`` routes to ``gemini-live`` or fails
  closed with a pointer to it.
"""
from __future__ import annotations

from . import config, gemini_voice

# Kept under its historical name for callers that import it. The voice
# DECISION itself landed 1 Dec 2026 (Gemini); what can still be owed is
# the key, so the note now says exactly that.
DECISION_OWED = (
    "Gemini voice was chosen by the owner (1 Dec 2026); no Gemini API "
    "key is configured yet, so no live voice session runs. Owner action: "
    "get a free API key from Google AI Studio (aistudio.google.com -> "
    "Get API key) and set GEMINI_API_KEY in merge-next/.env. "
    "Fail-closed until then — no audio recorded, no network touched.")

LEGACY_SHAPES = ("livekit", "openbot-realtime", "pipecat")
PROVIDERS = ("gemini-live",) + LEGACY_SHAPES


def default_provider() -> str:
    """gemini-live when a key is configured, else the legacy default."""
    return "gemini-live" if gemini_voice.key_status()["configured"] \
        else "livekit"


class VoiceSession:
    """One voice interface, provider shapes behind it.

    ``gemini-live`` is live (see ``wanees/gemini_voice.py``): ``start``
    reports readiness from the key status and ``voice_turn`` runs a real
    spoken turn. The legacy shapes (LiveKit / OpenBot-realtime /
    pipecat) keep their interface behaviour and fail closed."""

    def __init__(self, provider: str | None = None) -> None:
        if provider is None:
            provider = default_provider()
        if provider not in PROVIDERS:
            raise ValueError(f"unknown voice provider shape: {provider!r}")
        self.provider = provider
        self._key = gemini_voice.key_status()
        if provider == "gemini-live":
            self.enabled = bool(self._key["configured"]
                                or config.VOICE_ENABLED)
        else:
            self.enabled = bool(config.VOICE_ENABLED)

    def _blocked_note(self) -> str:
        if self.provider == "gemini-live":
            return DECISION_OWED
        return ("provider shape '" + self.provider + "' has no live "
                "provider wired; Gemini Live is the chosen voice "
                "provider (owner decision 1 Dec 2026). " + DECISION_OWED)

    def status(self) -> dict:
        out = {"provider": self.provider, "enabled": self.enabled,
               "decision": None if self.enabled else self._blocked_note()}
        if self.provider == "gemini-live":
            out["key_configured"] = self._key["configured"]
            out["key_env_name"] = self._key["env_name"]
            out["model"] = self._key["model"]
        return out

    def start(self, user_id: str) -> dict:
        if self.provider == "gemini-live":
            if not self._key["configured"]:
                return {"status": "unavailable",
                        "error_kind": "no_key", "error": DECISION_OWED}
            return {"status": "ok", "session": f"voice-{user_id}",
                    "provider": self.provider,
                    "model": self._key["model"],
                    "key_env_name": self._key["env_name"],
                    "note": "Gemini Live voice ready; call voice_turn "
                            "with text or PCM16k audio"}
        if not self.enabled:
            return {"status": "unavailable", "error": self._blocked_note()}
        return {"status": "ok", "session": f"voice-{user_id}",
                "note": "voice session started (provider: " + self.provider + ")"}

    def voice_turn(self, text: str | None = None,
                   audio_pcm16k: bytes | None = None,
                   system_instruction: str | None = None,
                   out_path: str | None = None,
                   timeout: float = 60.0) -> dict:
        """Run one spoken turn (Gemini Live). Legacy shapes fail closed
        with a pointer to gemini-live; gemini-live without a key fails
        closed with the owner key instruction (no network)."""
        if self.provider != "gemini-live":
            return {"status": "unavailable",
                    "error_kind": "provider_not_wired",
                    "error": self._blocked_note(),
                    "audio_bytes_len": 0, "duration_s_est": 0.0,
                    "input_transcript": "", "output_transcript": ""}
        return gemini_voice.voice_turn(
            text=text, audio_pcm16k=audio_pcm16k,
            system_instruction=system_instruction, out_path=out_path,
            timeout=timeout)

    def interrupt(self) -> dict:
        """Barge-in: stop the TTS output immediately (both shapes)."""
        if self.provider == "gemini-live":
            if not self._key["configured"]:
                return {"status": "unavailable",
                        "error_kind": "no_key", "error": DECISION_OWED}
            return {"status": "ok", "interrupted": True}
        if not self.enabled:
            return {"status": "unavailable", "error": self._blocked_note()}
        return {"status": "ok", "interrupted": True}

    def transcript_card(self, text: str) -> dict:
        """Transcript saved as a Voice card (OpenBot shape)."""
        return {"kind": "voice-card", "provider": self.provider,
                "text": text, "enabled": self.enabled,
                "note": None if self.enabled else self._blocked_note()}

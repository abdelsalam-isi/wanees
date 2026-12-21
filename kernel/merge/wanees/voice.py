"""Voice — phase-2 plugin interface (OpenBot + LiveKit + pipecat).

Sources (verified on disk, read-only):
- OpenBot (MIT template): voice realtime — OpenAI realtime WebRTC / xAI
  realtime WS, live captions, interrupt, transcript saved as a Voice
  card (H21/H57 36/50, #3). CopilotKit Intelligence is separately
  licensed — treated as an external dependency, never lifted.
- LiveKit Agents (Apache-2.0): ``AgentSession`` + ``stt/stt.py`` +
  ``tts/tts.py`` + plugins (elevenlabs/cartesia/deepgram/openai) —
  H21 45/50, H57 45/50, streaming STT -> LLM -> TTS with VAD, turn
  detection, interruption. Voice #1 in the sweep.
- pipecat (BSD 2-Clause): voice pipeline framework —
  ``~/workspace/wanees-trials/projects/pipecat-main`` (``src/pipecat/``
  pipeline: STT -> LLM -> TTS processors). Pointer verified at the
  framework level; the exact processor module list is a phase-2 detail.

Form of the take (phase-2, interface only): ONE voice plugin interface
(``VoiceSession``: start/stop, STT in, TTS out, interrupt, transcript
as a Voice card) with three provider shapes behind it (realtime WS,
LiveKit session, pipecat pipeline). DECISION OWED (§D): voice has no
plan slot in slices 2–6 and no provider is enabled — ``config.VOICE_ENABLED``
is off by default and every call fail-closes with the decision-owed
note. No voice provider key is read, no audio is recorded or sent.
The interface + the transcript-as-card shape are the take; a live voice
session is still owed and needs the owner's voice decision first.
"""
from __future__ import annotations

from . import config

DECISION_OWED = (
    "voice decision owed (§D): no voice provider is enabled and no live "
    "voice session runs until the owner decides the voice slot. "
    "Interface only — no audio recorded, no key read.")


class VoiceSession:
    """Streaming STT -> LLM -> TTS with VAD, turn detection, interruption
    (LiveKit shape) over a realtime WS (OpenBot shape) as a pipecat
    pipeline (STT -> LLM -> TTS processors). One interface, three
    provider shapes; none live until the voice decision lands."""

    def __init__(self, provider: str = "livekit") -> None:
        if provider not in ("livekit", "openbot-realtime", "pipecat"):
            raise ValueError(f"unknown voice provider shape: {provider!r}")
        self.provider = provider
        self.enabled = bool(config.VOICE_ENABLED)

    def status(self) -> dict:
        return {"provider": self.provider, "enabled": self.enabled,
                "decision": None if self.enabled else DECISION_OWED}

    def start(self, user_id: str) -> dict:
        if not self.enabled:
            return {"status": "unavailable", "error": DECISION_OWED}
        return {"status": "ok", "session": f"voice-{user_id}",
                "note": "voice session started (provider: " + self.provider + ")"}

    def interrupt(self) -> dict:
        """Barge-in: stop the TTS output immediately (both shapes)."""
        if not self.enabled:
            return {"status": "unavailable", "error": DECISION_OWED}
        return {"status": "ok", "interrupted": True}

    def transcript_card(self, text: str) -> dict:
        """Transcript saved as a Voice card (OpenBot shape)."""
        return {"kind": "voice-card", "provider": self.provider,
                "text": text, "enabled": self.enabled,
                "note": None if self.enabled else DECISION_OWED}

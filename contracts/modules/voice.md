# voice

**Status: EMPTY** — interface only, no implementation. (No merging before live testing finishes, per the owner's rule.)

## Purpose

Realtime loop only: audio in (STT/VAD/turn detection) → LLM → audio out (TTS,
interruption, transcripts).

## Source #1

**LiveKit Agents** — `livekit/agents/voice/agent_session.py` (`AgentSession`) +
`stt/stt.py` + `tts/tts.py` + ElevenLabs/Cartesia/Deepgram plugins; H21 45/50,
H57 45/50; Apache-2.0, CODE.

## Owns

Realtime loop, transcripts.

## Talks to (via kernel)

LLM core, provider keys.

## Never owns

Memory, scheduling, approvals, file output.

## Interface

- Tools: `voice.start-session` / `voice.speak`
- Topics: `voice.transcript`, `voice.interrupted`

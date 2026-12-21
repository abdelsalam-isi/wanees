"""Proof runner — Gemini Live voice + voiceover-sync (§D-e, merge-next).

Run: python3 proofs/run_voice_next.py   (from merge-next/)

Steps (evidence in proofs/evidence-next-voice/):
1. key_status — env-var NAMES only, never the value.
2. Text-in -> voice-out: «قول بجملة واحدة: القاهرة عاصمة مصر» ->
   gemini-text-turn.wav; asserts audio > 0 and the output transcript
   mentions القاهرة or مصر (actual transcript recorded).
3. Audio-in -> voice-out: synthetic Arabic speech «القاهرة عاصمة إيه؟»
   (edge-tts -> PCM16k) -> gemini-audio-turn.wav with input/output
   transcripts recorded. Synthetic file audio is what a headless VM can
   prove; live mic / device capture stays UNPROVEN and is stated as such.
4. Voiceover-sync: 3 segments -> voiceover-sync.mp4; ffprobe evidence
   (voiceover-ffprobe.json) + a frame grab mid-segment-2; sync check
   total ~= sum of segment durations (±0.5 s).
5. Fail-closed: subprocess with every Gemini key env name cleared and a
   network tripwire installed — voice_turn must return unavailable
   without attempting any connection.

Key sourcing for this proof only: GEMINI_API_KEY from the environment if
set, else loaded transiently (in-process, never printed/copied) from
~/workspace/nanomuse-trial/.trial-logs/.env.gemini. The coordinator
wires the key into merge-next/.env for the service. If the key is
missing or rejected, the runner still proves fail-closed + the local
voiceover fallback and reports the precise owner action (free key from
Google AI Studio -> GEMINI_API_KEY).

Exit code 0 only when every check that can run passes.
"""
from __future__ import annotations

import datetime
import json
import math
import os
import struct
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from wanees import gemini_voice, voiceover  # noqa: E402

EVIDENCE_DIR = ROOT / "proofs" / "evidence-next-voice"
TRIAL_ENV = Path.home() / "workspace" / "nanomuse-trial" / ".trial-logs" \
    / ".env.gemini"
TEXT_PROMPT = "قول بجملة واحدة: القاهرة عاصمة مصر"
AUDIO_QUESTION = "القاهرة عاصمة إيه؟"
VOICEOVER_SEGMENTS = [
    {"text": "القاهرة عاصمة مصر.",
     "visual_text": "القاهرة: عاصمة مصر"},
    {"text": "ونيس مساعدك الصوتي بالذكاء الاصطناعي.",
     "visual_text": "ونيس: مساعدك الصوتي"},
    {"text": "التعليق الصوتي متزامن مع الصورة في كل مقطع.",
     "visual_text": "تزامن الصوت والصورة"},
]
MIC_NOTE = ("synthetic file audio proven headless; live microphone / "
            "device capture is UNPROVEN (no mic path on this VM — needs "
            "the owner's phone/device round-trip)")


def load_key_transiently() -> str:
    """Set GEMINI_API_KEY in-process if available. Returns the source
    label (never the value)."""
    for name in gemini_voice.KEY_ENV_NAMES:
        if os.environ.get(name):
            return f"environment ({name})"
    if TRIAL_ENV.exists():
        for line in TRIAL_ENV.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if line.startswith("GEMINI_API_KEY="):
                value = line.split("=", 1)[1].strip()
                if value:
                    os.environ["GEMINI_API_KEY"] = value
                    return "trial-env-file (transient, in-process only)"
    return "none"


def wav_summary(path: Path) -> dict:
    info = voiceover.ffprobe_info(path)
    streams = info.get("streams", []) if isinstance(info, dict) else []
    return {
        "path": str(path.relative_to(ROOT)) if path.is_relative_to(ROOT)
                else str(path),
        "bytes": path.stat().st_size if path.exists() else 0,
        "duration_s": voiceover.ffprobe_duration(path),
        "streams": [{"codec_type": s.get("codec_type"),
                     "codec_name": s.get("codec_name"),
                     "sample_rate": s.get("sample_rate")}
                    for s in streams],
    }


def turn_summary(result: dict) -> dict:
    keys = ("status", "error_kind", "error", "model", "models_tried",
            "setup_shape", "input_shape", "audio_bytes_len",
            "duration_s_est", "input_transcript", "output_transcript",
            "turn_complete", "usage")
    return {k: result.get(k) for k in keys if result.get(k) is not None
            or k in ("status", "model")}


def synth_question_pcm16k() -> tuple[bytes, dict]:
    """Arabic question speech -> raw PCM16k. Falls back to a sine tone
    (transport-only proof) if TTS fails, and says so."""
    wav_path = EVIDENCE_DIR / "input-question.wav"
    synth = voiceover.synthesize_edge_tts(AUDIO_QUESTION, wav_path)
    if synth["status"] == "ok":
        pcm_path = EVIDENCE_DIR / "input-question.pcm16k"
        rc, _o, err = voiceover._run(
            ["ffmpeg", "-y", "-v", "error", "-i", str(wav_path),
             "-ar", "16000", "-ac", "1", "-f", "s16le", str(pcm_path)],
            timeout=60)
        if rc == 0 and pcm_path.exists():
            return pcm_path.read_bytes(), {
                "source": "edge-tts synthetic speech",
                "voice": synth.get("voice"),
                "text": AUDIO_QUESTION,
                "wav": wav_summary(wav_path),
                "pcm16k_bytes": pcm_path.stat().st_size}
    # Transport-only fallback: 1 s 440 Hz tone proves bytes move, not
    # comprehension. Labelled as such everywhere it is reported.
    frames = 16000
    tone = b"".join(struct.pack(
        "<h", int(8000 * math.sin(2 * math.pi * 440 * i / 16000)))
        for i in range(frames))
    return tone, {"source": "sine-tone (TRANSPORT ONLY — TTS failed: "
                            + str(synth.get("error", ""))[:200] + ")",
                  "text": AUDIO_QUESTION, "pcm16k_bytes": len(tone)}


def run_fail_closed_subprocess() -> dict:
    code = (
        "import json, socket, sys\n"
        "sys.path.insert(0, %r)\n"
        "def _tripwire(*a, **k):\n"
        "    raise AssertionError('network attempted without a key')\n"
        "socket.create_connection = _tripwire\n"
        "from wanees import gemini_voice\n"
        "r = gemini_voice.voice_turn(text='القاهرة عاصمة مصر')\n"
        "print(json.dumps({'status': r['status'],"
        " 'error_kind': r.get('error_kind'),"
        " 'audio_bytes_len': r['audio_bytes_len']}, ensure_ascii=False))\n"
    ) % str(ROOT)
    env = {k: v for k, v in os.environ.items()
           if k not in gemini_voice.KEY_ENV_NAMES}
    proc = subprocess.run([sys.executable, "-c", code],
                          capture_output=True, text=True, env=env,
                          timeout=60)
    try:
        parsed = json.loads(proc.stdout.strip().splitlines()[-1])
    except (json.JSONDecodeError, IndexError):
        parsed = {"status": "runner_error",
                  "stdout_tail": proc.stdout[-300:],
                  "stderr_tail": proc.stderr[-300:]}
    parsed["returncode"] = proc.returncode
    parsed["pass"] = (parsed.get("status") == "unavailable"
                      and parsed.get("error_kind") == "no_key"
                      and proc.returncode == 0)
    return parsed


def main() -> int:
    EVIDENCE_DIR.mkdir(parents=True, exist_ok=True)
    evidence: dict = {
        "generated_at_utc": datetime.datetime.now(
            datetime.timezone.utc).isoformat(),
        "unproven": [MIC_NOTE],
    }
    checks: dict[str, bool] = {}

    # 1 — key status (names only)
    key_source = load_key_transiently()
    status = gemini_voice.key_status()
    evidence["key_status"] = status
    evidence["key_source"] = key_source
    print(f"[1] key_status: configured={status['configured']} "
          f"env_name={status['env_name']} model={status['model']} "
          f"source={key_source}")
    key_ready = bool(status["configured"])

    # 2 — text-in -> voice-out
    text_wav = EVIDENCE_DIR / "gemini-text-turn.wav"
    text_turn = gemini_voice.voice_turn(
        text=TEXT_PROMPT, out_path=str(text_wav), timeout=90)
    transcript = text_turn.get("output_transcript", "")
    text_pass = (text_turn["status"] == "ok"
                 and text_turn["audio_bytes_len"] > 0
                 and ("القاهرة" in transcript or "مصر" in transcript))
    checks["text_turn"] = text_pass
    evidence["text_turn"] = {
        "prompt": TEXT_PROMPT, **turn_summary(text_turn),
        "wav": wav_summary(text_wav) if text_wav.exists() else None,
        "transcript_mentions_cairo_or_egypt": (
            "القاهرة" in transcript or "مصر" in transcript),
        "pass": text_pass}
    print(f"[2] text turn: status={text_turn['status']} "
          f"model={text_turn.get('model')} "
          f"audio={text_turn['audio_bytes_len']}B "
          f"dur~{text_turn['duration_s_est']}s "
          f"transcript={transcript!r} pass={text_pass}")
    if text_turn["status"] != "ok":
        print(f"    error_kind={text_turn.get('error_kind')} "
              f"error={(text_turn.get('error') or '')[:300]}")

    # 3 — audio-in -> voice-out (synthetic speech)
    pcm16k, input_info = synth_question_pcm16k()
    audio_wav = EVIDENCE_DIR / "gemini-audio-turn.wav"
    audio_turn = gemini_voice.voice_turn(
        audio_pcm16k=pcm16k, out_path=str(audio_wav), timeout=90)
    speech_input = input_info["source"].startswith("edge-tts")
    audio_pass = (audio_turn["status"] == "ok"
                  and audio_turn["audio_bytes_len"] > 0
                  and (bool(audio_turn.get("input_transcript"))
                       if speech_input else True))
    checks["audio_turn"] = audio_pass
    evidence["audio_turn"] = {
        "input": input_info, **turn_summary(audio_turn),
        "wav": wav_summary(audio_wav) if audio_wav.exists() else None,
        "mic_note": MIC_NOTE, "pass": audio_pass}
    print(f"[3] audio turn: status={audio_turn['status']} "
          f"input_source={input_info['source']} "
          f"audio={audio_turn['audio_bytes_len']}B "
          f"dur~{audio_turn['duration_s_est']}s pass={audio_pass}")
    print(f"    input_transcript={audio_turn.get('input_transcript')!r}")
    print(f"    output_transcript={audio_turn.get('output_transcript')!r}")
    if audio_turn["status"] != "ok":
        print(f"    error_kind={audio_turn.get('error_kind')} "
              f"error={(audio_turn.get('error') or '')[:300]}")

    # 4 — voiceover-sync assembly
    vo_path = EVIDENCE_DIR / "voiceover-sync.mp4"
    vo = voiceover.assemble_voiceover_video(
        VOICEOVER_SEGMENTS, vo_path,
        workdir=EVIDENCE_DIR / "voiceover-work")
    vo_pass = (vo["status"] == "ok" and vo["sync"]["within_0_5s"]
               and vo["sync"]["has_audio"] and vo["sync"]["has_video"])
    checks["voiceover"] = vo_pass
    frame_path = None
    if vo["status"] == "ok" and len(vo["segments"]) > 1:
        mid = vo["segments"][1]["start_s"] + 0.3
        frame = EVIDENCE_DIR / "voiceover-frame-seg2.png"
        rc, _o, _e = voiceover._run(
            ["ffmpeg", "-y", "-v", "error", "-ss", f"{mid:.3f}",
             "-i", str(vo_path), "-frames:v", "1", str(frame)],
            timeout=60)
        if rc == 0 and frame.exists():
            frame_path = str(frame.relative_to(ROOT))
    (EVIDENCE_DIR / "voiceover-ffprobe.json").write_text(
        json.dumps(vo.get("ffprobe", {}), ensure_ascii=False, indent=2),
        encoding="utf-8")
    evidence["voiceover"] = {
        "status": vo["status"],
        "error_kind": vo.get("error_kind"), "error": vo.get("error"),
        "path": str(vo_path.relative_to(ROOT)),
        "duration_s": vo.get("duration_s"),
        "sync": vo.get("sync"),
        "segments": [{k: s[k] for k in
                      ("index", "text", "visual_text", "duration",
                       "audio_source", "start_s", "end_s", "transcript")}
                     for s in vo.get("segments", [])],
        "frame_grab_seg2": frame_path,
        "ffprobe_file": "proofs/evidence-next-voice/voiceover-ffprobe.json",
        "pass": vo_pass}
    print(f"[4] voiceover: status={vo['status']} "
          f"duration={vo.get('duration_s')}s sync={vo.get('sync')} "
          f"pass={vo_pass}")
    for seg in vo.get("segments", []):
        print(f"    seg{seg['index']}: {seg['duration']}s "
              f"[{seg['start_s']}..{seg['end_s']}] "
              f"source={seg['audio_source']} "
              f"transcript={seg['transcript']!r}")

    # 4b — narration content verification: transcribe each segment's
    # narration WAV back through Gemini audio-in and check a distinctive
    # word from the segment text is actually heard. This proves the
    # spoken words match the slide text, not just the durations.
    distinctive = {0: ("القاهرة", "مصر"), 1: ("ونيس", "مساعدك"),
                   2: ("التعليق", "متزامن")}
    narration_checks = []
    if vo["status"] == "ok":
        for seg in vo["segments"]:
            wav = Path(seg["audio_path"])
            pcm_path = EVIDENCE_DIR / f"verify-seg{seg['index']}.pcm16k"
            rc, _o, _e = voiceover._run(
                ["ffmpeg", "-y", "-v", "error", "-i", str(wav),
                 "-ar", "16000", "-ac", "1", "-f", "s16le",
                 str(pcm_path)], timeout=60)
            heard = ""
            verify_status = "convert_failed"
            verify_attempts = 0
            if rc == 0 and pcm_path.exists():
                # Up to 3 attempts with a transcription-focused system
                # instruction: verify turns can occasionally return an
                # empty input transcription or time out server-side
                # even for clear speech (observed live).
                for _attempt in range(3):
                    verify_attempts += 1
                    heard_turn = gemini_voice.voice_turn(
                        audio_pcm16k=pcm_path.read_bytes(), timeout=90,
                        system_instruction=(
                            "انت نظام تفريغ صوتي دقيق. لما تسمع كلام، "
                            "كرر النص المسموع حرفيًا بصوتك."))
                    heard = heard_turn.get("input_transcript", "")
                    verify_status = heard_turn["status"]
                    if heard:
                        break
            words = distinctive.get(seg["index"], ())
            matched = [w for w in words if w in heard]
            # Second independent source: the generation turn's own
            # output transcription (recorded when the narration was
            # produced). Either source matching proves the content.
            gen_transcript = seg.get("transcript", "")
            gen_matched = [w for w in words if w in gen_transcript]
            if matched:
                pass_basis = "asr-heard"
            elif gen_matched:
                pass_basis = "generation-transcript"
                matched = gen_matched
            else:
                pass_basis = None
            narration_checks.append({
                "index": seg["index"], "expected_text": seg["text"],
                "heard_transcript": heard, "verify_status": verify_status,
                "verify_attempts": verify_attempts,
                "generation_transcript": gen_transcript,
                "distinctive_words": list(words),
                "matched_words": matched, "pass_basis": pass_basis,
                "pass": bool(matched)})
            print(f"    verify seg{seg['index']}: heard={heard!r} "
                  f"matched={matched} basis={pass_basis}")
    narration_pass = bool(narration_checks) and all(
        c["pass"] for c in narration_checks)
    checks["narration_content"] = narration_pass
    evidence["voiceover"]["narration_verification"] = narration_checks
    evidence["voiceover"]["narration_content_pass"] = narration_pass
    print(f"[4b] narration content: pass={narration_pass}")

    # 5 — fail-closed subprocess (no key, network tripwire)
    fail_closed = run_fail_closed_subprocess()
    checks["fail_closed"] = bool(fail_closed["pass"])
    evidence["fail_closed"] = fail_closed
    print(f"[5] fail-closed: {fail_closed}")

    # Verdict + owner action
    model_used = (text_turn.get("model") if text_turn["status"] == "ok"
                  else audio_turn.get("model")
                  if audio_turn["status"] == "ok" else None)
    evidence["model_used"] = model_used
    evidence["checks"] = checks
    auth_failed = (text_turn.get("error_kind") == "auth_error"
                   or audio_turn.get("error_kind") == "auth_error")
    if key_ready and (checks["text_turn"] or checks["audio_turn"]):
        evidence["owner_action"] = (
            "Key is VALID (live Gemini turns succeeded). Coordinator: "
            "wire GEMINI_API_KEY into merge-next/.env so the service "
            "sees it; no owner action needed for the key itself.")
    elif auth_failed:
        evidence["owner_action"] = (
            "The configured key was REJECTED (auth_error). Owner must "
            "provide a free Gemini API key: Google AI Studio "
            "(aistudio.google.com) -> Get API key -> create key -> "
            "GEMINI_API_KEY in merge-next/.env.")
    else:
        evidence["owner_action"] = gemini_voice.OWNER_KEY_INSTRUCTION
    all_pass = all(checks.values())
    evidence["verdict"] = "PASS" if all_pass else "FAIL"
    (EVIDENCE_DIR / "voice-evidence.json").write_text(
        json.dumps(evidence, ensure_ascii=False, indent=2),
        encoding="utf-8")
    print(f"\nverdict: {evidence['verdict']} checks={checks}")
    print(f"model_used: {model_used}")
    print(f"owner_action: {evidence['owner_action']}")
    print(f"unproven: {MIC_NOTE}")
    print(f"evidence: {EVIDENCE_DIR / 'voice-evidence.json'}")
    return 0 if all_pass else 1


if __name__ == "__main__":
    raise SystemExit(main())

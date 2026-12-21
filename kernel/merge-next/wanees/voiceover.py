"""Voiceover-sync video assembly (§D-e).

``assemble_voiceover_video(segments, out_path, workdir)`` turns a list
of ``{text, visual_text}`` segments into one MP4 where each segment's
slide stays on screen for exactly its narration's duration:

1. Narration audio per segment — Gemini Live voice (text-in) when a
   Gemini key is configured; otherwise the local fallback chain
   (edge-tts Arabic neural voice, then Kokoro for Latin text). Which
   source produced each segment is recorded. A segment may also carry
   a pre-made ``audio_path`` (used by tests with synthetic audio).
   If no narration source works the assembly fails closed — it never
   ships silent or fake narration.
2. Duration per segment measured with ffprobe (the sync authority).
3. One slide image per segment (PIL, Arabic text with a Noto Arabic
   font via libraqm shaping, gold-on-dark FYG identity).
4. ffmpeg renders each segment (looped slide + narration, ``-shortest``
   so the segment ends with the audio), then the segments are
   concatenated. Sync proof: final duration ~= sum of segment
   durations (±0.5 s), audio+video streams present, per-segment
   boundaries reported from the measured durations.
"""
from __future__ import annotations

import os
import shutil
import site
import subprocess
import tempfile
from pathlib import Path

from . import gemini_voice

EDGE_TTS_VOICE = "ar-EG-SalmaNeural"
_ARABIC_FONTS_BOLD = (
    "/usr/share/fonts/truetype/noto/NotoNaskhArabic-Bold.ttf",
    "/usr/share/fonts/truetype/noto/NotoKufiArabic-Bold.ttf",
    "/usr/share/fonts/truetype/noto/NotoSansArabic-Bold.ttf",
)
_ARABIC_FONTS_REGULAR = (
    "/usr/share/fonts/truetype/noto/NotoNaskhArabic-Regular.ttf",
    "/usr/share/fonts/truetype/noto/NotoKufiArabic-Regular.ttf",
    "/usr/share/fonts/truetype/noto/NotoSansArabic-Regular.ttf",
)
_FALLBACK_FONT = "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"

_NARRATION_SYSTEM = (
    "انت مذيع تعليق صوتي محترف. اقرأ النص المطلوب حرفيًا بصوت واضح "
    "وهادئ وبنفس الكلمات من غير أي إضافة أو حذف أو تغيير.")


def _run(cmd: list[str], timeout: float = 120.0,
         env: dict | None = None) -> tuple[int, str, str]:
    try:
        proc = subprocess.run(cmd, capture_output=True, text=True,
                              timeout=timeout, env=env)
        return proc.returncode, proc.stdout, proc.stderr
    except subprocess.TimeoutExpired:
        return -1, "", f"timeout after {timeout}s: {cmd[0]}"
    except OSError as exc:
        return -1, "", f"{type(exc).__name__}: {exc}"


def _tool(name: str) -> str | None:
    return shutil.which(name)


# --------------------------------------------------------------------------
# ffprobe helpers (the sync authority)
# --------------------------------------------------------------------------

def ffprobe_info(path: str | Path) -> dict:
    """Full ffprobe JSON (format + streams), or {"error": ...}."""
    ffprobe = _tool("ffprobe")
    if not ffprobe:
        return {"error": "ffprobe not found"}
    rc, out, err = _run([ffprobe, "-v", "error", "-show_format",
                         "-show_streams", "-of", "json", str(path)],
                        timeout=30)
    if rc != 0:
        return {"error": f"ffprobe failed: {err.strip()[:300]}"}
    import json
    try:
        return json.loads(out)
    except json.JSONDecodeError:
        return {"error": "ffprobe returned unparseable output"}


def ffprobe_duration(path: str | Path) -> float | None:
    info = ffprobe_info(path)
    try:
        return float(info["format"]["duration"])
    except (KeyError, TypeError, ValueError):
        return None


# --------------------------------------------------------------------------
# Narration sources
# --------------------------------------------------------------------------

def _edge_tts_env() -> dict:
    """edge-tts lives in the user site; PYTHONNOUSERSITE hides it from
    the CLI shebang interpreter, so put the user site on PYTHONPATH."""
    env = dict(os.environ)
    user_site = site.getusersitepackages()
    existing = env.get("PYTHONPATH", "")
    parts = [p for p in existing.split(os.pathsep) if p]
    if user_site and user_site not in parts:
        parts.insert(0, user_site)
    env["PYTHONPATH"] = os.pathsep.join(parts)
    return env


def synthesize_edge_tts(text: str, out_wav: str | Path,
                        voice: str = EDGE_TTS_VOICE,
                        timeout: float = 90.0) -> dict:
    """Arabic neural TTS via edge-tts -> WAV 24 kHz mono."""
    binary = _tool("edge-tts") or str(Path.home() / ".local" / "bin"
                                      / "edge-tts")
    if not Path(binary).exists():
        return {"status": "error", "error_kind": "tts_missing",
                "error": "edge-tts binary not found"}
    ffmpeg = _tool("ffmpeg")
    if not ffmpeg:
        return {"status": "error", "error_kind": "ffmpeg_missing",
                "error": "ffmpeg not found"}
    out = Path(out_wav)
    out.parent.mkdir(parents=True, exist_ok=True)
    mp3 = out.with_suffix(".edge.mp3")
    rc, _o, err = _run([binary, "--voice", voice, "--text", text,
                        "--write-media", str(mp3)],
                       timeout=timeout, env=_edge_tts_env())
    if rc != 0 or not mp3.exists() or mp3.stat().st_size == 0:
        return {"status": "error", "error_kind": "tts_failed",
                "error": f"edge-tts failed: {err.strip()[-300:]}"}
    rc, _o, err = _run([ffmpeg, "-y", "-v", "error", "-i", str(mp3),
                        "-ar", "24000", "-ac", "1", "-c:a", "pcm_s16le",
                        str(out)], timeout=60)
    if rc != 0 or not out.exists():
        return {"status": "error", "error_kind": "tts_failed",
                "error": f"ffmpeg mp3->wav failed: {err.strip()[-300:]}"}
    return {"status": "ok", "source": "edge-tts", "path": str(out),
            "voice": voice}


def synthesize_kokoro(text: str, out_wav: str | Path,
                      timeout: float = 180.0) -> dict:
    """Kokoro local TTS (Latin text; Kokoro has no Arabic voice)."""
    out = Path(out_wav)
    out.parent.mkdir(parents=True, exist_ok=True)
    script = (
        "import sys, wave\n"
        "import numpy as np\n"
        "from kokoro import KPipeline\n"
        "text, out = sys.argv[1], sys.argv[2]\n"
        "pipe = KPipeline(lang_code='a')\n"
        "chunks = [a for _, _, a in pipe(text, voice='af_heart')]\n"
        "audio = np.concatenate(chunks) if chunks else np.zeros(0)\n"
        "pcm = (np.clip(audio, -1, 1) * 32767).astype('<i2')\n"
        "w = wave.open(out, 'wb'); w.setnchannels(1); w.setsampwidth(2)\n"
        "w.setframerate(24000); w.writeframes(pcm.tobytes()); w.close()\n")
    rc, _o, err = _run(["python3", "-c", script, text, str(out)],
                       timeout=timeout, env=_edge_tts_env())
    if rc != 0 or not out.exists() or out.stat().st_size <= 44:
        return {"status": "error", "error_kind": "tts_failed",
                "error": f"kokoro failed: {err.strip()[-300:]}"}
    return {"status": "ok", "source": "kokoro", "path": str(out)}


def _is_mostly_arabic(text: str) -> bool:
    arabic = sum(1 for ch in text if "\u0600" <= ch <= "\u06FF")
    letters = sum(1 for ch in text if ch.isalpha())
    return letters > 0 and arabic / letters > 0.4


def narrate_segment(text: str, out_wav: str | Path,
                    narration_fn=None) -> dict:
    """Produce narration WAV for one segment.

    Chain: injected ``narration_fn`` (tests) -> Gemini Live (when a key
    is configured) -> edge-tts -> Kokoro (Latin only). Returns
    {status, source, path, transcript?} or an error dict. Fail closed:
    no silent/fake narration."""
    out = Path(out_wav)
    out.parent.mkdir(parents=True, exist_ok=True)
    if narration_fn is not None:
        result = narration_fn(text, str(out))
        if isinstance(result, str):
            result = {"status": "ok", "source": result, "path": str(out)}
        if result.get("status") == "ok" and out.exists():
            return result
        return {"status": "error", "error_kind": "narration_failed",
                "error": f"injected narration_fn failed: {result}"}
    attempts: list[str] = []
    if gemini_voice.key_status()["configured"]:
        turn = gemini_voice.voice_turn(
            text=f"اقرأ النص ده بالظبط من غير ما تزود ولا كلمة: «{text}»",
            system_instruction=_NARRATION_SYSTEM,
            out_path=str(out), timeout=90)
        if turn["status"] in ("ok", "partial") and out.exists() \
                and turn["audio_bytes_len"] > 0:
            return {"status": "ok", "source": "gemini-live",
                    "path": str(out), "model": turn.get("model"),
                    "transcript": turn.get("output_transcript", ""),
                    "duration_s_est": turn.get("duration_s_est")}
        attempts.append(f"gemini-live:{turn.get('error_kind', 'error')}")
    edge = synthesize_edge_tts(text, out)
    if edge["status"] == "ok":
        if attempts:
            edge["source"] = "edge-tts (fallback after " \
                             + ",".join(attempts) + ")"
        return edge
    attempts.append(f"edge-tts:{edge.get('error_kind', 'error')}")
    if not _is_mostly_arabic(text):
        kokoro = synthesize_kokoro(text, out)
        if kokoro["status"] == "ok":
            kokoro["source"] = "kokoro (fallback after " \
                               + ",".join(attempts) + ")"
            return kokoro
        attempts.append(f"kokoro:{kokoro.get('error_kind', 'error')}")
    return {"status": "error", "error_kind": "narration_failed",
            "error": "no narration source succeeded (" +
                     ", ".join(attempts) + "); " +
                     gemini_voice.OWNER_KEY_INSTRUCTION}


# --------------------------------------------------------------------------
# Slide rendering (PIL, Arabic via libraqm)
# --------------------------------------------------------------------------

def _font_path(candidates: tuple[str, ...]) -> str:
    for candidate in candidates:
        if Path(candidate).exists():
            return candidate
    return _FALLBACK_FONT


def _wrap_text(draw, text: str, font, max_width: float,
               rtl: bool) -> list[str]:
    words = text.split()
    if not words:
        return [""]
    kwargs = {"direction": "rtl", "language": "ar"} if rtl else {}
    lines: list[str] = []
    current = words[0]
    for word in words[1:]:
        trial = current + " " + word
        if draw.textlength(trial, font=font, **kwargs) <= max_width:
            current = trial
        else:
            lines.append(current)
            current = word
    lines.append(current)
    return lines


def render_slide(visual_text: str, index: int, total: int,
                 out_png: str | Path,
                 size: tuple[int, int] = (1280, 720)) -> str:
    """Render one gold-on-dark slide with centered Arabic text."""
    from PIL import Image, ImageDraw, ImageFont

    width, height = size
    bg = (13, 13, 18)
    gold = (212, 175, 55)
    ink = (245, 242, 235)
    muted = (165, 158, 145)
    img = Image.new("RGB", size, bg)
    draw = ImageDraw.Draw(img)
    draw.rectangle([0, 0, width, 10], fill=gold)

    # Noto Arabic fonts carry no Latin glyphs (F, /, dashes render as
    # tofu), so Latin furniture (FYG, page numbers) uses DejaVu Sans and
    # Arabic text has dash/slash punctuation mapped to ':' (present in
    # Naskh). Latin main text uses DejaVu Sans Bold throughout.
    latin_bold = "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"
    latin_regular = _FALLBACK_FONT
    if not Path(latin_bold).exists():
        latin_bold = latin_regular
    rtl = _is_mostly_arabic(visual_text)
    if rtl:
        visual_text = (visual_text.replace("—", ":").replace("–", ":")
                       .replace(" - ", ": ").replace("/", ":"))
    bold_path = _font_path(_ARABIC_FONTS_BOLD) if rtl else latin_bold
    regular_path = _font_path(_ARABIC_FONTS_REGULAR)
    header_font = ImageFont.truetype(regular_path, 34)
    footer_font = ImageFont.truetype(latin_regular, 28)
    text_kwargs = {"direction": "rtl", "language": "ar"} if rtl else {}

    draw.text((width - 48, 44), "ونيس", font=header_font, fill=gold,
              anchor="ra", direction="rtl", language="ar")
    draw.text((48, 44), "FYG", font=footer_font, fill=muted, anchor="la")

    max_width = width - 180
    max_height = height - 300
    font_size = 68
    lines: list[str] = []
    font = ImageFont.truetype(bold_path, font_size)
    while font_size >= 28:
        font = ImageFont.truetype(bold_path, font_size)
        lines = _wrap_text(draw, visual_text, font, max_width, rtl)
        line_height = font_size * 1.55
        if len(lines) * line_height <= max_height:
            break
        font_size -= 6
    line_height = font_size * 1.55
    block_height = len(lines) * line_height
    y = (height - block_height) / 2 + line_height / 2
    for line in lines:
        draw.text((width / 2, y), line, font=font, fill=ink,
                  anchor="mm", **text_kwargs)
        y += line_height

    rule_y = height - 84
    draw.line([width / 2 - 90, rule_y, width / 2 + 90, rule_y],
              fill=gold, width=3)
    draw.text((width / 2, rule_y + 34), f"{index + 1} / {total}",
              font=footer_font, fill=muted, anchor="mm")
    out = Path(out_png)
    out.parent.mkdir(parents=True, exist_ok=True)
    img.save(str(out), "PNG")
    return str(out)


# --------------------------------------------------------------------------
# Assembly
# --------------------------------------------------------------------------

def _convert_to_wav24k(src: str | Path, dst: Path) -> dict:
    ffmpeg = _tool("ffmpeg")
    if not ffmpeg:
        return {"status": "error", "error_kind": "ffmpeg_missing",
                "error": "ffmpeg not found"}
    rc, _o, err = _run([ffmpeg, "-y", "-v", "error", "-i", str(src),
                        "-ar", "24000", "-ac", "1", "-c:a", "pcm_s16le",
                        str(dst)], timeout=60)
    if rc != 0 or not dst.exists():
        return {"status": "error", "error_kind": "convert_failed",
                "error": f"ffmpeg convert failed: {err.strip()[-300:]}"}
    return {"status": "ok", "path": str(dst)}


def _render_segment_mp4(slide_png: Path, audio_wav: Path, out_mp4: Path,
                        fps: int) -> dict:
    ffmpeg = _tool("ffmpeg")
    rc, _o, err = _run(
        [ffmpeg, "-y", "-v", "error", "-loop", "1", "-framerate",
         str(fps), "-i", str(slide_png), "-i", str(audio_wav),
         "-c:v", "libx264", "-tune", "stillimage", "-pix_fmt", "yuv420p",
         "-r", str(fps), "-c:a", "aac", "-b:a", "160k", "-ar", "48000",
         "-shortest", str(out_mp4)], timeout=180)
    if rc != 0 or not out_mp4.exists():
        return {"status": "error", "error_kind": "render_failed",
                "error": f"segment render failed: {err.strip()[-300:]}"}
    return {"status": "ok", "path": str(out_mp4)}


def _concat_segments(segment_mp4s: list[Path], out_path: Path,
                     workdir: Path, expected_total: float) -> dict:
    """Concat-demuxer stream copy first; if the total drifts >0.5 s from
    the sum of segment durations, redo with the concat filter."""
    ffmpeg = _tool("ffmpeg")
    list_file = workdir / "concat-list.txt"
    list_file.write_text(
        "".join(f"file '{p.resolve()}'\n" for p in segment_mp4s),
        encoding="utf-8")
    rc, _o, err = _run([ffmpeg, "-y", "-v", "error", "-f", "concat",
                        "-safe", "0", "-i", str(list_file), "-c", "copy",
                        "-movflags", "+faststart", str(out_path)],
                       timeout=180)
    method = "concat-demuxer-copy"
    if rc == 0 and out_path.exists():
        total = ffprobe_duration(out_path)
        if total is not None and abs(total - expected_total) <= 0.5:
            return {"status": "ok", "method": method, "duration_s": total}
    # Fallback: concat filter with re-encode (exact stream alignment).
    inputs: list[str] = []
    for p in segment_mp4s:
        inputs += ["-i", str(p)]
    n = len(segment_mp4s)
    streams = "".join(f"[{i}:v][{i}:a]" for i in range(n))
    filtergraph = (f"{streams}concat=n={n}:v=1:a=1[v][a]")
    rc, _o, err = _run([ffmpeg, "-y", "-v", "error", *inputs,
                        "-filter_complex", filtergraph, "-map", "[v]",
                        "-map", "[a]", "-c:v", "libx264", "-pix_fmt",
                        "yuv420p", "-c:a", "aac", "-b:a", "160k",
                        "-movflags", "+faststart", str(out_path)],
                       timeout=300)
    if rc != 0 or not out_path.exists():
        return {"status": "error", "error_kind": "concat_failed",
                "error": f"concat failed: {err.strip()[-300:]}"}
    return {"status": "ok", "method": "concat-filter-reencode",
            "duration_s": ffprobe_duration(out_path)}


def assemble_voiceover_video(segments: list[dict],
                             out_path: str | Path,
                             workdir: str | Path | None = None,
                             narration_fn=None,
                             size: tuple[int, int] = (1280, 720),
                             fps: int = 30) -> dict:
    """Assemble a voiceover-synced MP4 from ``[{text, visual_text}]``.

    Each segment may instead carry ``audio_path`` (pre-made narration).
    Returns {status, path, duration_s, segments: [{index, text,
    visual_text, duration, audio_source, start_s, end_s, transcript?}],
    sync: {sum_s, diff_s, within_0_5s}, ffprobe: {...}, workdir}.
    Fail closed on any narration/render failure (no partial video)."""
    if not segments:
        return {"status": "error", "error_kind": "no_segments",
                "error": "segments must be a non-empty list"}
    if not _tool("ffmpeg") or not _tool("ffprobe"):
        return {"status": "error", "error_kind": "ffmpeg_missing",
                "error": "ffmpeg/ffprobe not found"}
    out = Path(out_path)
    out.parent.mkdir(parents=True, exist_ok=True)
    if workdir is None:
        work = Path(tempfile.mkdtemp(prefix="wanees-voiceover-"))
    else:
        work = Path(workdir)
        work.mkdir(parents=True, exist_ok=True)

    seg_results: list[dict] = []
    segment_mp4s: list[Path] = []
    cursor = 0.0
    for i, segment in enumerate(segments):
        text = str(segment.get("text", "")).strip()
        visual = str(segment.get("visual_text") or text).strip()
        audio_wav = work / f"segment-{i:02d}.wav"
        if segment.get("audio_path"):
            converted = _convert_to_wav24k(segment["audio_path"], audio_wav)
            if converted["status"] != "ok":
                return {**converted, "segment_index": i}
            source = "provided"
            transcript = segment.get("transcript", "")
        else:
            if not text:
                return {"status": "error", "error_kind": "no_text",
                        "error": f"segment {i} has no text or audio_path",
                        "segment_index": i}
            narration = narrate_segment(text, audio_wav,
                                        narration_fn=narration_fn)
            if narration["status"] != "ok":
                return {**narration, "segment_index": i}
            source = narration.get("source", "unknown")
            transcript = narration.get("transcript", "")
        duration = ffprobe_duration(audio_wav)
        if duration is None or duration <= 0:
            return {"status": "error", "error_kind": "bad_audio",
                    "error": f"segment {i} audio has no measurable duration",
                    "segment_index": i}
        slide_png = work / f"segment-{i:02d}.png"
        try:
            render_slide(visual, i, len(segments), slide_png, size=size)
        except Exception as exc:  # PIL/font failure must fail closed
            return {"status": "error", "error_kind": "slide_failed",
                    "error": f"slide render failed: {type(exc).__name__}: {exc}",
                    "segment_index": i}
        segment_mp4 = work / f"segment-{i:02d}.mp4"
        rendered = _render_segment_mp4(slide_png, audio_wav, segment_mp4, fps)
        if rendered["status"] != "ok":
            return {**rendered, "segment_index": i}
        seg_results.append({
            "index": i, "text": text, "visual_text": visual,
            "duration": round(duration, 3), "audio_source": source,
            "start_s": round(cursor, 3),
            "end_s": round(cursor + duration, 3),
            "transcript": transcript,
            "audio_path": str(audio_wav), "slide_path": str(slide_png),
            "segment_mp4": str(segment_mp4)})
        segment_mp4s.append(segment_mp4)
        cursor += duration

    concat = _concat_segments(segment_mp4s, out, work, cursor)
    if concat["status"] != "ok":
        return concat
    info = ffprobe_info(out)
    total = concat.get("duration_s")
    if total is None:
        try:
            total = float(info["format"]["duration"])
        except (KeyError, TypeError, ValueError):
            total = None
    streams = info.get("streams", []) if isinstance(info, dict) else []
    has_audio = any(s.get("codec_type") == "audio" for s in streams)
    has_video = any(s.get("codec_type") == "video" for s in streams)
    diff = abs(total - cursor) if total is not None else None
    return {
        "status": "ok" if (has_audio and has_video) else "error",
        "error_kind": None if (has_audio and has_video) else "bad_output",
        "path": str(out),
        "duration_s": round(total, 3) if total is not None else None,
        "segments": seg_results,
        "sync": {"sum_s": round(cursor, 3),
                 "diff_s": round(diff, 3) if diff is not None else None,
                 "within_0_5s": bool(diff is not None and diff <= 0.5),
                 "has_audio": has_audio, "has_video": has_video,
                 "concat_method": concat.get("method")},
        "ffprobe": info,
        "workdir": str(work),
    }

"""Unit tests for Wanees merge-next voice (Gemini Live + voiceover §D-e).

Run: python3 -m unittest tests.test_next_voice -v   (from merge-next/)

No network, no real key: every test runs with the Gemini key env names
cleared or set to an obvious fake. Covers:
- fail-closed without a key (key_status, voice_turn, session, VoiceSession)
  with a network tripwire proving no connection is attempted;
- key precedence + model env, and that the key value never appears in
  any status dict;
- WebSocket frame codec: roundtrips (incl. 126/127 length forms),
  masking, fragmentation reassembly, ping passthrough, partial feeds;
- WAV writer (24 kHz mono 16-bit) + duration math; error scrubbing;
- legacy voice shapes still fail closed; unknown provider rejected;
- voiceover sync math with fake sine audio (ffmpeg): total ~= sum of
  segment durations (±0.5 s), boundaries cumulative, audio+video
  streams present; injected narration source recorded; narration
  failure fails closed with no video.
"""
import math
import os
import shutil
import struct
import sys
import tempfile
import unittest
import wave
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from wanees import config, gemini_voice, voice, voiceover  # noqa: E402

KEY_NAMES = gemini_voice.KEY_ENV_NAMES
FAKE_KEY = "unit-test-fake-key-not-real"


def _cleared_key_env():
    return mock.patch.dict(os.environ, {name: "" for name in KEY_NAMES})


def _sine_wav(path, duration_s, freq=440, rate=24000):
    frames = int(rate * duration_s)
    data = b"".join(
        struct.pack("<h", int(8000 * math.sin(2 * math.pi * freq * i / rate)))
        for i in range(frames))
    with wave.open(path, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(data)
    return path


class TestFailClosedNoKey(unittest.TestCase):
    def test_key_status_unconfigured(self):
        with _cleared_key_env():
            status = gemini_voice.key_status()
        self.assertFalse(status["configured"])
        self.assertIsNone(status["env_name"])
        self.assertEqual(status["model"], gemini_voice.DEFAULT_MODEL)

    def test_voice_turn_unavailable_without_network(self):
        def _tripwire(*args, **kwargs):
            raise AssertionError("network attempted without a key")

        with _cleared_key_env(), \
                mock.patch("socket.create_connection", _tripwire):
            result = gemini_voice.voice_turn(text="القاهرة عاصمة مصر")
        self.assertEqual(result["status"], "unavailable")
        self.assertEqual(result["error_kind"], "no_key")
        self.assertEqual(result["audio_bytes_len"], 0)
        self.assertIn("aistudio.google.com", result["error"])
        self.assertIn("GEMINI_API_KEY", result["error"])

    def test_session_connect_unavailable(self):
        with _cleared_key_env():
            result = gemini_voice.GeminiLiveSession().connect()
        self.assertEqual(result["status"], "unavailable")
        self.assertEqual(result["error_kind"], "no_key")

    def test_voice_session_gemini_live_blocked(self):
        with _cleared_key_env(), \
                mock.patch.object(config, "VOICE_ENABLED", False):
            sess = voice.VoiceSession("gemini-live")
            status = sess.status()
            started = sess.start("user-1")
            turn = sess.voice_turn(text="hello")
        self.assertFalse(status["enabled"])
        self.assertFalse(status["key_configured"])
        self.assertIsNone(status["key_env_name"])
        self.assertEqual(started["status"], "unavailable")
        self.assertEqual(turn["status"], "unavailable")
        self.assertEqual(turn["error_kind"], "no_key")

    def test_voice_turn_no_input(self):
        with _cleared_key_env():
            result = gemini_voice.voice_turn()
        self.assertEqual(result["status"], "error")
        self.assertEqual(result["error_kind"], "no_input")


class TestKeyConfigured(unittest.TestCase):
    def test_precedence_and_no_value_leak(self):
        env = {"GEMINI_API_KEY": "", "GOOGLE_API_KEY": FAKE_KEY,
               "GOOGLE_GENAI_API_KEY": "other-fake"}
        with mock.patch.dict(os.environ, env):
            status = gemini_voice.key_status()
            sess_status = voice.VoiceSession("gemini-live").status()
        self.assertTrue(status["configured"])
        self.assertEqual(status["env_name"], "GOOGLE_API_KEY")
        self.assertNotIn(FAKE_KEY, str(status))
        self.assertNotIn(FAKE_KEY, str(sess_status))
        self.assertEqual(sess_status["key_env_name"], "GOOGLE_API_KEY")

    def test_gemini_key_wins_first(self):
        env = {"GEMINI_API_KEY": FAKE_KEY, "GOOGLE_API_KEY": "other-fake",
               "GOOGLE_GENAI_API_KEY": ""}
        with mock.patch.dict(os.environ, env):
            self.assertEqual(gemini_voice.key_status()["env_name"],
                             "GEMINI_API_KEY")

    def test_default_provider_and_start(self):
        with mock.patch.dict(os.environ, {"GEMINI_API_KEY": FAKE_KEY}):
            self.assertEqual(voice.default_provider(), "gemini-live")
            sess = voice.VoiceSession()
            started = sess.start("user-1")
        self.assertEqual(sess.provider, "gemini-live")
        self.assertTrue(sess.enabled)
        self.assertEqual(started["status"], "ok")
        self.assertEqual(started["key_env_name"], "GEMINI_API_KEY")
        self.assertNotIn(FAKE_KEY, str(started))

    def test_model_env_override(self):
        with mock.patch.dict(os.environ,
                             {"WANEES_GEMINI_LIVE_MODEL": "custom-live"}):
            self.assertEqual(gemini_voice.resolve_model(), "custom-live")
            self.assertEqual(gemini_voice.resolve_model("explicit"),
                             "explicit")

    def test_scrub_removes_key_material(self):
        text = f"GET /ws?key={FAKE_KEY} failed with {FAKE_KEY}"
        scrubbed = gemini_voice._scrub(text, FAKE_KEY)
        self.assertNotIn(FAKE_KEY, scrubbed)
        self.assertIn("key=<redacted>", scrubbed)


class TestFrameCodec(unittest.TestCase):
    def test_roundtrips(self):
        for n in (0, 5, 125, 126, 1000, 70000):
            payload = bytes(i % 251 for i in range(n))
            frame = gemini_voice.encode_frame(
                gemini_voice.OP_BIN, payload, mask_key=b"\x01\x02\x03\x04")
            out = gemini_voice.FrameParser().feed(frame)
            self.assertEqual(len(out), 1, n)
            self.assertEqual(out[0]["opcode"], gemini_voice.OP_BIN)
            self.assertEqual(out[0]["payload"], payload, n)

    def test_client_frame_is_masked_by_default(self):
        frame = gemini_voice.encode_frame(gemini_voice.OP_TEXT, b"hi")
        self.assertEqual(frame[0], 0x80 | gemini_voice.OP_TEXT)
        self.assertTrue(frame[1] & 0x80)  # mask bit set
        out = gemini_voice.FrameParser().feed(frame)
        self.assertEqual(out[0]["payload"], b"hi")

    def test_fragmentation_and_ping_passthrough(self):
        parser = gemini_voice.FrameParser()
        out = parser.feed(gemini_voice.encode_frame(
            gemini_voice.OP_TEXT, b"hel", fin=False, mask_key=b""))
        self.assertEqual(out, [])
        out = parser.feed(gemini_voice.encode_frame(
            gemini_voice.OP_PING, b"hi", mask_key=b""))
        self.assertEqual(out, [{"opcode": gemini_voice.OP_PING,
                                "payload": b"hi"}])
        out = parser.feed(gemini_voice.encode_frame(
            gemini_voice.OP_CONT, b"lo", fin=True, mask_key=b""))
        self.assertEqual(out, [{"opcode": gemini_voice.OP_TEXT,
                                "payload": b"hello"}])

    def test_partial_byte_by_byte_feed(self):
        frame = gemini_voice.encode_frame(
            gemini_voice.OP_TEXT, b"partial-feed-test", mask_key=b"")
        parser = gemini_voice.FrameParser()
        got = []
        for i in range(len(frame)):
            got.extend(parser.feed(frame[i:i + 1]))
        self.assertEqual(got[0]["payload"], b"partial-feed-test")

    def test_close_frame(self):
        payload = struct.pack("!H", 1000) + b"bye"
        frame = gemini_voice.encode_frame(
            gemini_voice.OP_CLOSE, payload, mask_key=b"")
        out = gemini_voice.FrameParser().feed(frame)
        self.assertEqual(out[0]["opcode"], gemini_voice.OP_CLOSE)
        self.assertEqual(out[0]["payload"], payload)


class TestWavWriter(unittest.TestCase):
    def test_wav_params_and_duration(self):
        with tempfile.TemporaryDirectory() as tmp:
            pcm = b"\x00\x00" * 24000  # 1.0 s at 24 kHz mono 16-bit
            path = gemini_voice.write_wav_pcm24k(
                os.path.join(tmp, "out.wav"), pcm)
            with wave.open(path) as w:
                self.assertEqual(w.getframerate(), 24000)
                self.assertEqual(w.getnchannels(), 1)
                self.assertEqual(w.getsampwidth(), 2)
                self.assertEqual(w.getnframes(), 24000)
        self.assertEqual(gemini_voice.pcm_duration_s(pcm), 1.0)
        self.assertEqual(gemini_voice.pcm_duration_s(b""), 0.0)


class TestLegacyShapes(unittest.TestCase):
    def test_legacy_providers_fail_closed(self):
        with _cleared_key_env(), \
                mock.patch.object(config, "VOICE_ENABLED", False):
            for provider in ("livekit", "openbot-realtime", "pipecat"):
                sess = voice.VoiceSession(provider)
                self.assertFalse(sess.status()["enabled"], provider)
                self.assertEqual(sess.start("u")["status"], "unavailable")
                turn = sess.voice_turn(text="hello")
                self.assertEqual(turn["status"], "unavailable")
                self.assertEqual(turn["error_kind"], "provider_not_wired")
                card = sess.transcript_card("hello")
                self.assertEqual(card["kind"], "voice-card")

    def test_unknown_provider_rejected(self):
        with self.assertRaises(ValueError):
            voice.VoiceSession("carrier-pigeon")


@unittest.skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe"),
                     "ffmpeg/ffprobe required")
class TestVoiceoverSync(unittest.TestCase):
    def test_sync_math_with_fake_audio(self):
        with tempfile.TemporaryDirectory() as tmp:
            durations = [1.0, 1.5, 2.0]
            segments = []
            for i, dur in enumerate(durations):
                audio = _sine_wav(os.path.join(tmp, f"seg{i}.wav"), dur,
                                  freq=440 + i * 110)
                segments.append({
                    "text": f"segment {i}",
                    "visual_text": f"المقطع {i + 1}",
                    "audio_path": audio})
            out = os.path.join(tmp, "out.mp4")
            result = voiceover.assemble_voiceover_video(
                segments, out, workdir=os.path.join(tmp, "work"))
            self.assertEqual(result["status"], "ok", result)
            self.assertTrue(os.path.exists(out))
            self.assertAlmostEqual(result["sync"]["sum_s"], 4.5, places=2)
            self.assertLessEqual(result["sync"]["diff_s"], 0.5)
            self.assertTrue(result["sync"]["within_0_5s"])
            self.assertTrue(result["sync"]["has_audio"])
            self.assertTrue(result["sync"]["has_video"])
            self.assertAlmostEqual(result["duration_s"], 4.5, delta=0.5)
            starts = [s["start_s"] for s in result["segments"]]
            self.assertEqual(starts, [0.0, 1.0, 2.5])
            for seg in result["segments"]:
                self.assertEqual(seg["audio_source"], "provided")
            stream_types = {s["codec_type"]
                            for s in result["ffprobe"]["streams"]}
            self.assertEqual(stream_types, {"audio", "video"})

    def test_injected_narration_source_recorded(self):
        def fake_narrate(text, out_wav):
            _sine_wav(out_wav, 0.8)
            return {"status": "ok", "source": "fake-tts", "path": out_wav}

        with tempfile.TemporaryDirectory() as tmp:
            segments = [{"text": "one", "visual_text": "واحد"},
                        {"text": "two", "visual_text": "اتنين"}]
            result = voiceover.assemble_voiceover_video(
                segments, os.path.join(tmp, "out.mp4"),
                workdir=os.path.join(tmp, "work"),
                narration_fn=fake_narrate)
            self.assertEqual(result["status"], "ok", result)
            self.assertEqual([s["audio_source"] for s in result["segments"]],
                             ["fake-tts", "fake-tts"])
            self.assertTrue(result["sync"]["within_0_5s"])

    def test_narration_failure_fails_closed(self):
        def broken_narrate(text, out_wav):
            return {"status": "error", "error_kind": "tts_failed",
                    "error": "boom"}

        with tempfile.TemporaryDirectory() as tmp:
            out = os.path.join(tmp, "out.mp4")
            result = voiceover.assemble_voiceover_video(
                [{"text": "one", "visual_text": "واحد"}], out,
                workdir=os.path.join(tmp, "work"),
                narration_fn=broken_narrate)
            self.assertEqual(result["status"], "error")
            self.assertFalse(os.path.exists(out))

    def test_no_segments_rejected(self):
        result = voiceover.assemble_voiceover_video([], "/tmp/never.mp4")
        self.assertEqual(result["status"], "error")
        self.assertEqual(result["error_kind"], "no_segments")

    def test_slide_render_arabic(self):
        try:
            from PIL import Image
        except ImportError:
            self.skipTest("PIL required")
        with tempfile.TemporaryDirectory() as tmp:
            png = os.path.join(tmp, "slide.png")
            voiceover.render_slide("القاهرة: عاصمة مصر", 0, 3, png)
            with Image.open(png) as img:
                self.assertEqual(img.size, (1280, 720))
            self.assertGreater(os.path.getsize(png), 1000)


if __name__ == "__main__":
    unittest.main()

"""Unit tests for the B3 video-generation provider plugins (merge staging).

Proves: all four providers register and report capabilities; each fails
closed without its key (naming the env-var NAME only, never a value);
the job → poll → result flow works end-to-end against a fake HTTP
transport (no live calls, no keys); Remotion fails closed without a
project and renders via a fake runner with one present; the registry
resolves the active provider the same way Hermes' does.

Run: python3 -m unittest discover -s tests -v   (from merge/)
Stdlib unittest only.
"""
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from wanees.agent import video_gen_registry as registry  # noqa: E402
from wanees.plugins.video_gen.fal_video_edit.provider import (  # noqa: E402
    FalVideoEditProvider)
from wanees.plugins.video_gen.remotion.provider import (  # noqa: E402
    RemotionProvider)
from wanees.plugins.video_gen.sora.provider import SoraProvider  # noqa: E402
from wanees.plugins.video_gen.venice_video.provider import (  # noqa: E402
    VeniceVideoProvider)

KEY_ENVS = ("OPENAI_API_KEY", "VENICE_API_KEY", "FAL_KEY",
            "WANEES_VIDEO_GEN_PROVIDER", "WANEES_REMOTION_PROJECT")


class FakeHttp:
    """Canned transport: substring -> queue of responses, in order."""

    def __init__(self):
        self.posts: list = []
        self.gets: list = []
        self.post_responses: dict[str, list] = {}
        self.get_responses: dict[str, list] = {}

    def post(self, url, payload, headers, timeout=60.0):
        self.posts.append((url, payload))
        for key, queue in self.post_responses.items():
            if key in url and queue:
                return queue.pop(0)
        raise AssertionError(f"unexpected POST {url}")

    def get(self, url, headers, timeout=180.0):
        self.gets.append(url)
        for key, queue in self.get_responses.items():
            if key in url and queue:
                return queue.pop(0)
        raise AssertionError(f"unexpected GET {url}")


def _json_body(obj):
    import json
    return json.dumps(obj).encode("utf-8")


class VideoGenTestCase(unittest.TestCase):
    def setUp(self):
        self._saved_env = {k: os.environ.get(k) for k in KEY_ENVS}
        for key in KEY_ENVS:
            os.environ.pop(key, None)
        self.tmp = tempfile.TemporaryDirectory()
        self.out = Path(self.tmp.name)
        registry.reset_for_tests()

    def tearDown(self):
        for key, value in self._saved_env.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value
        self.tmp.cleanup()
        registry.reset_for_tests()


class TestRegistry(VideoGenTestCase):
    def test_discover_registers_all_four(self):
        providers = registry.discover()
        self.assertEqual(
            sorted(p.name for p in providers),
            ["fal-video-edit", "remotion", "sora", "venice-video"])
        for provider in providers:
            self.assertTrue(provider.capabilities()["modalities"])
            self.assertTrue(provider.list_models())

    def test_capabilities_report_text_and_image(self):
        registry.discover()
        for name in ("sora", "venice-video", "fal-video-edit"):
            caps = registry.get_provider(name).capabilities()
            self.assertIn("text", caps["modalities"])
            self.assertIn("image", caps["modalities"])
        remotion = registry.get_provider("remotion")
        self.assertEqual(remotion.capabilities()["modalities"], ["text"])

    def test_no_keys_means_no_active_provider(self):
        registry.discover()
        self.assertIsNone(registry.get_active_provider())
        for provider in registry.list_providers():
            self.assertFalse(provider.is_available())

    def test_single_key_auto_selects(self):
        registry.discover()
        os.environ["OPENAI_API_KEY"] = "test-key-name-only"
        self.assertEqual(registry.get_active_provider().name, "sora")

    def test_configured_name_wins_and_unknown_fails_closed(self):
        registry.discover()
        os.environ["WANEES_VIDEO_GEN_PROVIDER"] = "venice-video"
        self.assertEqual(registry.get_active_provider().name, "venice-video")
        os.environ["WANEES_VIDEO_GEN_PROVIDER"] = "no-such-provider"
        self.assertIsNone(registry.get_active_provider())


class TestFailClosed(VideoGenTestCase):
    def test_sora_names_key_env_not_value(self):
        result = SoraProvider().generate("a cat", output_dir=self.out)
        self.assertFalse(result["success"])
        self.assertEqual(result["error_type"], "missing_key")
        self.assertIn("OPENAI_API_KEY", result["error"])

    def test_venice_names_key_env(self):
        result = VeniceVideoProvider().generate("a cat", output_dir=self.out)
        self.assertFalse(result["success"])
        self.assertEqual(result["error_type"], "missing_key")
        self.assertIn("VENICE_API_KEY", result["error"])

    def test_fal_names_key_env(self):
        result = FalVideoEditProvider().generate("a cat", output_dir=self.out)
        self.assertFalse(result["success"])
        self.assertEqual(result["error_type"], "missing_key")
        self.assertIn("FAL_KEY", result["error"])

    def test_fal_unknown_family(self):
        os.environ["FAL_KEY"] = "test-key-name-only"
        result = FalVideoEditProvider().generate(
            "a cat", model="no-such-family", output_dir=self.out)
        self.assertFalse(result["success"])
        self.assertEqual(result["error_type"], "invalid_request")

    def test_remotion_unavailable_without_project(self):
        os.environ["WANEES_REMOTION_PROJECT"] = str(self.out / "no-such-dir")
        result = RemotionProvider().generate("a cat", output_dir=self.out)
        self.assertFalse(result["success"])
        self.assertEqual(result["error_type"], "unavailable")
        self.assertIn("WANEES_REMOTION_PROJECT", result["error"])


class TestMockedFlows(VideoGenTestCase):
    def test_sora_job_poll_download(self):
        os.environ["OPENAI_API_KEY"] = "test-key-name-only"
        http = FakeHttp()
        http.post_responses["/v1/videos"] = [
            (201, {"id": "vid_1"}, "application/json", _json_body({"id": "vid_1"}))]
        http.get_responses["/v1/videos/vid_1"] = [
            (200, "application/json", _json_body({"status": "processing"})),
            (200, "application/json", _json_body({"status": "completed"}))]
        http.get_responses["/v1/videos/vid_1/content"] = [
            (200, "video/mp4", b"FAKE-MP4")]
        result = SoraProvider(http=http, poll_interval_s=0).generate(
            "a cat", duration=5, output_dir=self.out)
        self.assertTrue(result["success"], result)
        self.assertEqual(result["provider"], "sora")
        self.assertEqual(result["duration"], 4)  # 5 snaps to 4
        self.assertEqual(Path(result["video"]).read_bytes(), b"FAKE-MP4")
        # create payload carried the prompt and the snapped seconds
        _, payload = http.posts[0]
        self.assertEqual(payload["prompt"], "a cat")
        self.assertEqual(payload["seconds"], "4")

    def test_sora_image_to_video_uses_reference(self):
        os.environ["OPENAI_API_KEY"] = "test-key-name-only"
        http = FakeHttp()
        http.post_responses["/v1/videos"] = [
            (201, {"id": "vid_2"}, "application/json", _json_body({"id": "vid_2"}))]
        http.get_responses["/v1/videos/vid_2"] = [
            (200, "application/json", _json_body({"status": "completed"}))]
        http.get_responses["/v1/videos/vid_2/content"] = [
            (200, "video/mp4", b"FAKE-MP4")]
        result = SoraProvider(http=http, poll_interval_s=0).generate(
            "animate this", image_url="https://example.invalid/cat.png",
            output_dir=self.out)
        self.assertTrue(result["success"], result)
        self.assertEqual(result["modality"], "image")
        _, payload = http.posts[0]
        self.assertEqual(payload["input_reference"],
                         "https://example.invalid/cat.png")

    def test_venice_queue_poll_download(self):
        os.environ["VENICE_API_KEY"] = "test-key-name-only"
        http = FakeHttp()
        http.post_responses["/video/queue"] = [
            (200, {"queue_id": "q1"}, "application/json",
             _json_body({"queue_id": "q1"}))]
        http.post_responses["/video/retrieve"] = [
            (200, {"status": "PROCESSING"}, "application/json",
             _json_body({"status": "PROCESSING"})),
            (200, {"status": "COMPLETED",
                   "download_url": "https://cdn.example.invalid/v.mp4"},
             "application/json",
             _json_body({"status": "COMPLETED",
                         "download_url": "https://cdn.example.invalid/v.mp4"}))]
        http.get_responses["cdn.example.invalid"] = [
            (200, "video/mp4", b"FAKE-MP4")]
        http.post_responses["/video/complete"] = [
            (200, {}, "application/json", b"{}")]
        result = VeniceVideoProvider(http=http, poll_interval_s=0).generate(
            "a cat", output_dir=self.out)
        self.assertTrue(result["success"], result)
        self.assertEqual(result["provider"], "venice-video")
        self.assertEqual(Path(result["video"]).read_bytes(), b"FAKE-MP4")
        self.assertTrue(any("/video/complete" in url for url, _ in http.posts))

    def test_venice_direct_mp4_retrieve(self):
        os.environ["VENICE_API_KEY"] = "test-key-name-only"
        http = FakeHttp()
        http.post_responses["/video/queue"] = [
            (200, {"queue_id": "q2"}, "application/json",
             _json_body({"queue_id": "q2"}))]
        http.post_responses["/video/retrieve"] = [
            (200, None, "video/mp4", b"FAKE-MP4")]
        http.post_responses["/video/complete"] = [
            (200, {}, "application/json", b"{}")]
        result = VeniceVideoProvider(http=http, poll_interval_s=0).generate(
            "a cat", output_dir=self.out)
        self.assertTrue(result["success"], result)
        self.assertEqual(Path(result["video"]).read_bytes(), b"FAKE-MP4")

    def test_fal_submit_poll_result_download(self):
        os.environ["FAL_KEY"] = "test-key-name-only"
        http = FakeHttp()
        http.post_responses["queue.fal.run"] = [
            (200, {"request_id": "r1"}, "application/json",
             _json_body({"request_id": "r1"}))]
        http.get_responses["status"] = [
            (200, "application/json", _json_body({"status": "IN_PROGRESS"})),
            (200, "application/json", _json_body({"status": "COMPLETED"}))]
        http.get_responses["/requests/r1"] = [
            (200, "application/json",
             _json_body({"video": {"url": "https://cdn.example.invalid/v.mp4"}}))]
        http.get_responses["cdn.example.invalid"] = [
            (200, "video/mp4", b"FAKE-MP4")]
        result = FalVideoEditProvider(http=http, poll_interval_s=0).generate(
            "edit this clip", image_url="https://example.invalid/in.mp4",
            duration=5, output_dir=self.out)
        self.assertTrue(result["success"], result)
        self.assertEqual(result["provider"], "fal-video-edit")
        self.assertEqual(result["modality"], "image")
        self.assertEqual(result["duration"], 4)  # 5 snaps to 4
        self.assertEqual(Path(result["video"]).read_bytes(), b"FAKE-MP4")
        _, payload = http.posts[0]
        self.assertIn("fal-ai/veo3.1/image-to-video", http.posts[0][0])

    def test_remotion_renders_with_fake_runner(self):
        project = self.out / "remotion-project"
        project.mkdir()
        os.environ["WANEES_REMOTION_PROJECT"] = str(project)
        calls = []

        def fake_run(argv, cwd, capture_output, text, timeout):
            calls.append(argv)
            Path(argv[5]).write_bytes(b"FAKE-MP4")
            return subprocess.CompletedProcess(argv, 0, "", "")

        with mock.patch(
                "wanees.plugins.video_gen.remotion.provider.shutil.which",
                return_value="/usr/bin/npx"):
            provider = RemotionProvider(runner=fake_run)
            self.assertTrue(provider.is_available())
            result = provider.generate("hello title", output_dir=self.out)
        self.assertTrue(result["success"], result)
        self.assertEqual(result["provider"], "remotion")
        self.assertEqual(Path(result["video"]).read_bytes(), b"FAKE-MP4")
        self.assertIn("remotion", calls[0])
        self.assertIn("render", calls[0])


if __name__ == "__main__":
    unittest.main()

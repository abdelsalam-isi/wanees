"""File-task route tests (owner live test 2026-12-01).

A request naming files / asking for a combined PDF must take the tool
path (file_find -> make_pdf -> verify), never general chat. Before this
route existed, Wanees answered "files not found" without searching.
Stdlib unittest only. Run: python3 -m unittest tests.test_next_file_task
"""
import os
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from wanees import config, gate, isolation, tools  # noqa: E402
from wanees.isolation import SessionContext  # noqa: E402
from wanees.main_loop import WaneesLoop  # noqa: E402

CTX = SessionContext(user_id="file-task-user", session_id="s-ft")


class TestFileTaskRoute(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls._tmp = tempfile.TemporaryDirectory(prefix="wanees-filetask-")
        cls._old_data = config.DATA_DIR
        cls._old_sandbox = config.SANDBOX_ROOT
        config.DATA_DIR = Path(cls._tmp.name) / "data"
        config.SANDBOX_ROOT = config.DATA_DIR / "workspaces"
        sandbox = isolation.user_workspace(CTX)
        (sandbox / "carbs-notes.md").write_text(
            "# Carbohydrates\n\nMonosaccharides are the simplest sugars.\n\n"
            "Glucose is the main monosaccharide.\n", encoding="utf-8")
        (sandbox / "carbs-poster.html").write_text(
            "<html><body><h1>Carbohydrates</h1>"
            "<p>Disaccharides: sucrose, lactose, maltose.</p>"
            "<ul><li>Sucrose: glucose + fructose</li></ul></body></html>",
            encoding="utf-8")
        cls.loop = WaneesLoop()

    @classmethod
    def tearDownClass(cls):
        config.DATA_DIR = cls._old_data
        config.SANDBOX_ROOT = cls._old_sandbox
        cls._tmp.cleanup()

    def test_make_pdf_is_allow_class(self):
        self.assertEqual(gate.classify("make_pdf"), "ALLOW")
        self.assertIn("make_pdf", tools.REGISTRY)

    def test_named_files_build_combined_pdf(self):
        reply = self.loop._route(
            CTX,
            "بعتلك ملفين عن الكربوهيدرات: carbs-notes.md و "
            "carbs-poster.html. اعمل لي ملف PDF واحد مجمع فيه كل حاجة.")
        self.assertIn("خلصت", reply)
        self.assertIn("أدوات", reply)
        out = isolation.user_workspace(CTX) / "carbohydrates-combined.pdf"
        self.assertTrue(out.exists())
        self.assertEqual(out.read_bytes()[:4], b"%PDF")
        self.assertGreater(out.stat().st_size, 1000)

    def test_missing_files_report_honestly(self):
        reply = self.loop._route(
            CTX, "اعمل لي ملف PDF من ملف nosuchfile.pdf")
        self.assertIn("مش لاقي", reply)
        self.assertIn("carbs-notes.md", reply)

    def test_make_pdf_refuses_escape(self):
        r = tools.call(CTX, "make_pdf", sources=["../outside.md"],
                       output="x.pdf")
        self.assertNotEqual(r.get("status"), "ok")


if __name__ == "__main__":
    unittest.main()

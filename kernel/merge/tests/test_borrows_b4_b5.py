"""Unit tests for the B4/B5 office-docs builders (merge staging only).

Proves: a deck spec becomes a real .pptx that opens again (slide count,
titles, bullet text all read back); a workbook spec becomes a real
.xlsx that opens again (values typed, formulas stored as live formulas,
not text); bad specs fail closed; the CLI speaks the one-JSON-line
protocol the TS kernel module spawns.

Run from merge/ with the office venv (it owns python-pptx/openpyxl)::

    .venv-office/bin/python -m unittest discover -s tests -v

Stdlib unittest only. No provider keys, no live calls.
"""
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

# python-pptx lives in merge/.venv-office, not on system python: skip
# (don't error) when run under the wrong interpreter.
try:
    import pptx  # noqa: F401
    import openpyxl  # noqa: F401
except ImportError:
    raise unittest.SkipTest(
        "python-pptx/openpyxl not importable here; "
        "run: .venv-office/bin/python -m unittest discover -s tests -v")

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from wanees.office_docs import (  # noqa: E402
    create_pptx, create_xlsx, summarize_pptx, summarize_xlsx, verify)

MERGE_DIR = Path(__file__).resolve().parent.parent
OFFICE_PYTHON = MERGE_DIR / ".venv-office" / "bin" / "python"

DECK = {
    "title": "Test Deck",
    "slides": [
        {"layout": "title", "title": "Test Deck", "subtitle": "Proof build"},
        {"layout": "bullets", "title": "Points",
         "bullets": ["first point", "second point"]},
        {"layout": "table", "title": "Numbers",
         "headers": ["Item", "Amount"],
         "rows": [["Rent", "500"], ["Food", "300"]]},
    ],
}

WORKBOOK = {
    "sheets": [
        {"name": "Budget", "title": "November budget",
         "headers": ["Item", "Amount"],
         "rows": [["Rent", 500], ["Food", 300], ["Transport", 200]],
         "formulas": {"B6": "=SUM(B3:B5)"},
         "column_widths": [20, 12]},
        {"name": "Notes", "headers": ["Note"],
         "rows": [["=SUM(Budget!B3:B5)"]]},
    ],
}


class OfficeDocsTestCase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.out = Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()


class TestPptx(OfficeDocsTestCase):
    def test_build_and_read_back(self):
        path = self.out / "deck.pptx"
        summary = create_pptx(DECK, path)
        self.assertEqual(summary["slides"], 3)
        self.assertTrue(path.exists())
        self.assertGreater(path.stat().st_size, 1000)
        back = summarize_pptx(path)
        self.assertEqual(back["slides"], 3)
        flat = " | ".join(" | ".join(t) for t in back["slide_texts"])
        for expected in ("Test Deck", "Proof build", "Points", "first point",
                         "second point", "Numbers", "Rent", "500"):
            self.assertIn(expected, flat)

    def test_empty_deck_fails_closed(self):
        with self.assertRaises(ValueError):
            create_pptx({"slides": []}, self.out / "empty.pptx")

    def test_unknown_layout_fails_closed(self):
        with self.assertRaises(ValueError):
            create_pptx({"slides": [{"layout": "nope"}]},
                        self.out / "bad.pptx")


class TestXlsx(OfficeDocsTestCase):
    def test_build_and_read_back(self):
        path = self.out / "book.xlsx"
        summary = create_xlsx(WORKBOOK, path)
        self.assertTrue(path.exists())
        self.assertGreater(path.stat().st_size, 1000)
        back = summarize_xlsx(path)
        self.assertEqual([s["name"] for s in back["sheets"]],
                         ["Budget", "Notes"])
        self.assertEqual(back["formulas"]["Budget"], {"B6": "=SUM(B3:B5)"})
        self.assertEqual(back["formulas"]["Notes"], {"A2": "=SUM(Budget!B3:B5)"})
        # Values are typed numbers, not strings.
        from openpyxl import load_workbook
        wb = load_workbook(str(path), data_only=False)
        sheet = wb["Budget"]
        self.assertEqual(sheet["B3"].value, 500)
        self.assertIsInstance(sheet["B3"].value, (int, float))
        self.assertEqual(sheet["B3"].data_type, "n")
        self.assertEqual(sheet["B5"].value, 200)
        self.assertEqual(sheet["B6"].data_type, "f")
        # The formula text is exactly the live formula (recomputes on open).
        self.assertEqual(sheet["B6"].value, "=SUM(B3:B5)")

    def test_formula_must_start_with_equals(self):
        bad = {"sheets": [{"name": "S", "formulas": {"A1": "SUM(A2:A3)"}}]}
        with self.assertRaises(ValueError):
            create_xlsx(bad, self.out / "bad.xlsx")

    def test_empty_workbook_fails_closed(self):
        with self.assertRaises(ValueError):
            create_xlsx({"sheets": []}, self.out / "empty.xlsx")

    def test_verify_dispatches_by_suffix(self):
        pptx_path = self.out / "d.pptx"
        xlsx_path = self.out / "b.xlsx"
        create_pptx(DECK, pptx_path)
        create_xlsx(WORKBOOK, xlsx_path)
        self.assertEqual(verify(pptx_path)["format"], "pptx")
        self.assertEqual(verify(xlsx_path)["format"], "xlsx")
        with self.assertRaises(ValueError):
            verify(self.out / "x.csv")


class TestCli(OfficeDocsTestCase):
    def test_cli_pptx_via_stdin(self):
        if not OFFICE_PYTHON.exists():
            self.skipTest("office venv python missing")
        out = self.out / "cli.pptx"
        proc = subprocess.run(
            [str(OFFICE_PYTHON), "-m", "wanees.office_docs", "pptx", str(out)],
            input=json.dumps(DECK), text=True, capture_output=True,
            cwd=str(MERGE_DIR), timeout=120)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        result = json.loads(proc.stdout.strip().splitlines()[-1])
        self.assertTrue(result["ok"], result)
        self.assertEqual(result["slides"], 3)
        self.assertTrue(out.exists())

    def test_cli_xlsx_via_stdin(self):
        if not OFFICE_PYTHON.exists():
            self.skipTest("office venv python missing")
        out = self.out / "cli.xlsx"
        proc = subprocess.run(
            [str(OFFICE_PYTHON), "-m", "wanees.office_docs", "xlsx", str(out)],
            input=json.dumps(WORKBOOK), text=True, capture_output=True,
            cwd=str(MERGE_DIR), timeout=120)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        result = json.loads(proc.stdout.strip().splitlines()[-1])
        self.assertTrue(result["ok"], result)
        self.assertEqual(result["formulas"]["Budget"], {"B6": "=SUM(B3:B5)"})
        self.assertTrue(out.exists())

    def test_cli_verify(self):
        if not OFFICE_PYTHON.exists():
            self.skipTest("office venv python missing")
        out = self.out / "v.xlsx"
        create_xlsx(WORKBOOK, out)
        proc = subprocess.run(
            [str(OFFICE_PYTHON), "-m", "wanees.office_docs", "verify", str(out)],
            text=True, capture_output=True, cwd=str(MERGE_DIR), timeout=120)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        result = json.loads(proc.stdout.strip().splitlines()[-1])
        self.assertTrue(result["ok"], result)
        self.assertEqual(result["format"], "xlsx")


if __name__ == "__main__":
    unittest.main()

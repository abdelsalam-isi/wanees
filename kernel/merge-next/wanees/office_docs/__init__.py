"""office-docs — structured content -> real .pptx / .xlsx (borrows B4+B5).

B4 (open-design, Apache-2.0): pptx skills + ``deck-export.ts``
(pptxgenjs) -> this module's ``pptx.py`` (python-pptx).
B5 (goose, Apache-2.0): the xlsx tool design (cells, worksheets, live
formulas — ``xlsx_tool.rs``) ported to Python/openpyxl in ``xlsx.py``.
No open-design or goose tree exists locally (verified by ``ls``), so
both are implemented from the merge map's documented spec (merge map
§16) — the tool DESIGN, not the source code. Provenance is recorded
in each module.

One module owns both formats (merge map §16 boundary): structured
content in, a real file out, consistent design throughout. A CSV with
formula text is NOT a spreadsheet file, and an HTML deck is NOT a
.pptx — both builders below write real OOXML files and read them back
in ``verify``.

Design system (shared): dark navy + gold accent (the FYG identity),
white content slides, navy header rows. No provider keys involved.
"""
from __future__ import annotations

from pathlib import Path
from typing import Any

from .pptx import build_pptx, summarize_pptx
from .xlsx import build_xlsx, summarize_xlsx

__all__ = ["build_pptx", "build_xlsx", "summarize_pptx", "summarize_xlsx",
           "create_pptx", "create_xlsx", "verify"]


def create_pptx(deck: dict[str, Any], out_path: str | Path) -> dict[str, Any]:
    """Build a .pptx from a deck spec; returns a summary of what was written."""
    out = Path(out_path)
    build_pptx(deck, out)
    summary = summarize_pptx(out)
    summary["path"] = str(out)
    return summary


def create_xlsx(workbook: dict[str, Any], out_path: str | Path) -> dict[str, Any]:
    """Build a .xlsx from a workbook spec; returns a summary of what was written."""
    out = Path(out_path)
    build_xlsx(workbook, out)
    summary = summarize_xlsx(out)
    summary["path"] = str(out)
    return summary


def verify(path: str | Path) -> dict[str, Any]:
    """Read a built file back and summarise it (proves it opens)."""
    target = Path(path)
    if target.suffix.lower() == ".pptx":
        return summarize_pptx(target)
    if target.suffix.lower() == ".xlsx":
        return summarize_xlsx(target)
    raise ValueError(f"office-docs: cannot verify {target.suffix!r} files")

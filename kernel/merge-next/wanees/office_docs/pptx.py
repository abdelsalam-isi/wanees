"""pptx builder (borrow B4: open-design `skills/pptx/`,
`skills/pptx-generator/`, `deck-export.ts` — Apache-2.0).

Implemented from the merge-map spec with python-pptx (the map's named
library for this side of the module). No open-design files exist
locally; nothing was copied. Structured deck spec in, real .pptx out,
one consistent design system throughout (no per-slide improvisation).

Deck spec::

    {"title": "Deck title",
     "slides": [
       {"layout": "title", "title": "...", "subtitle": "..."},
       {"layout": "bullets", "title": "...",
        "bullets": ["one", "two"]},
       {"layout": "table", "title": "...",
        "headers": ["A", "B"], "rows": [["1", "2"]]},
     ]}

Layouts are drawn on the blank layout with explicit shapes, so the
design is identical on every machine (no theme dependence).
"""
from __future__ import annotations

from pathlib import Path
from typing import Any

from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.enum.text import PP_ALIGN
from pptx.util import Inches, Pt

NAVY = RGBColor(0x0F, 0x1B, 0x2D)
GOLD = RGBColor(0xC9, 0xA2, 0x27)
WHITE = RGBColor(0xFF, 0xFF, 0xFF)
INK = RGBColor(0x1F, 0x29, 0x37)
MUTED = RGBColor(0x6B, 0x72, 0x80)
LIGHT = RGBColor(0xF3, 0xF4, 0xF6)

TITLE_FONT = "Calibri"
BODY_FONT = "Calibri"


def _slide(prs: Presentation):
    return prs.slides.add_slide(prs.slide_layouts[6])  # blank


def _rect(slide, left, top, width, height, color):
    shape = slide.shapes.add_shape(
        1, Inches(left), Inches(top), Inches(width), Inches(height))
    shape.fill.solid()
    shape.fill.fore_color.rgb = color
    shape.line.fill.background()
    return shape


def _text(slide, left, top, width, height, text, size=18, bold=False,
          color=INK, alignment=PP_ALIGN.LEFT):
    box = slide.shapes.add_textbox(
        Inches(left), Inches(top), Inches(width), Inches(height))
    frame = box.text_frame
    frame.word_wrap = True
    paragraph = frame.paragraphs[0]
    paragraph.text = text
    paragraph.font.size = Pt(size)
    paragraph.font.bold = bold
    paragraph.font.color.rgb = color
    paragraph.font.name = TITLE_FONT
    paragraph.alignment = alignment
    return box


def _title_slide(prs: Presentation, spec: dict[str, Any]) -> None:
    slide = _slide(prs)
    _rect(slide, 0, 0, 13.333, 7.5, NAVY)
    _rect(slide, 0.9, 3.05, 1.6, 0.06, GOLD)
    _text(slide, 0.9, 2.2, 11.5, 0.9, str(spec.get("title", "")),
          size=40, bold=True, color=WHITE)
    if spec.get("subtitle"):
        _text(slide, 0.9, 3.35, 11.5, 0.7, str(spec["subtitle"]),
              size=20, color=GOLD)


def _content_title(slide, title: str) -> None:
    _text(slide, 0.9, 0.45, 11.5, 0.7, title, size=28, bold=True, color=NAVY)
    _rect(slide, 0.9, 1.15, 1.6, 0.06, GOLD)


def _bullets_slide(prs: Presentation, spec: dict[str, Any]) -> None:
    slide = _slide(prs)
    _content_title(slide, str(spec.get("title", "")))
    top = 1.6
    for item in spec.get("bullets", []):
        _text(slide, 0.9, top, 0.4, 0.5, "•", size=18, color=GOLD)
        _text(slide, 1.3, top, 11.1, 0.5, str(item), size=18, color=INK)
        top += 0.55


def _table_slide(prs: Presentation, spec: dict[str, Any]) -> None:
    slide = _slide(prs)
    _content_title(slide, str(spec.get("title", "")))
    headers = [str(h) for h in spec.get("headers", [])]
    rows = [[str(c) for c in row] for row in spec.get("rows", [])]
    if not headers:
        return
    table_shape = slide.shapes.add_table(
        len(rows) + 1, len(headers),
        Inches(0.9), Inches(1.6), Inches(11.53), Inches(0.45 * (len(rows) + 1)))
    table = table_shape.table
    for col, header in enumerate(headers):
        cell = table.cell(0, col)
        cell.text = header
        for paragraph in cell.text_frame.paragraphs:
            paragraph.font.size = Pt(14)
            paragraph.font.bold = True
            paragraph.font.color.rgb = WHITE
            paragraph.font.name = BODY_FONT
        cell.fill.solid()
        cell.fill.fore_color.rgb = NAVY
    for row_idx, row in enumerate(rows, start=1):
        for col, value in enumerate(row):
            cell = table.cell(row_idx, col)
            cell.text = value
            for paragraph in cell.text_frame.paragraphs:
                paragraph.font.size = Pt(14)
                paragraph.font.color.rgb = INK
                paragraph.font.name = BODY_FONT
            cell.fill.solid()
            cell.fill.fore_color.rgb = WHITE if row_idx % 2 else LIGHT


_LAYOUTS = {"title": _title_slide, "bullets": _bullets_slide,
            "table": _table_slide}


def build_pptx(deck: dict[str, Any], out_path: str | Path) -> Path:
    """Build a .pptx from a deck spec and write it to ``out_path``."""
    slides = deck.get("slides") or []
    if not isinstance(slides, list) or not slides:
        raise ValueError("office-docs pptx: deck needs a non-empty 'slides' list")
    prs = Presentation()
    prs.slide_width = Inches(13.333)
    prs.slide_height = Inches(7.5)
    for spec in slides:
        layout = str(spec.get("layout", "bullets"))
        builder = _LAYOUTS.get(layout)
        if builder is None:
            raise ValueError(
                f"office-docs pptx: unknown layout {layout!r} "
                f"(known: {sorted(_LAYOUTS)})")
        builder(prs, spec)
    out = Path(out_path)
    out.parent.mkdir(parents=True, exist_ok=True)
    prs.save(str(out))
    return out


def summarize_pptx(path: str | Path) -> dict[str, Any]:
    """Read a .pptx back: slide count, titles and all text (proves it opens)."""
    prs = Presentation(str(path))
    slides = []
    for slide in prs.slides:
        texts = []
        for shape in slide.shapes:
            if shape.has_table:
                for row in shape.table.rows:
                    for cell in row.cells:
                        if cell.text.strip():
                            texts.append(cell.text)
            elif shape.has_text_frame and shape.text_frame.text.strip():
                texts.append(shape.text_frame.text)
        slides.append({"texts": texts})
    return {"format": "pptx", "slides": len(prs.slides),
            "slide_texts": [s["texts"] for s in slides]}

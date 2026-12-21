"""Standalone study-PDF builder — run by the office venv python.

Usage: pdf_build.py <sandbox_dir> <output_rel> <title> <source_rel>...

Mechanism (v2, owner live-test fix 2026-12-01): extract WITH structure
(markdown headings/lists/tables, HTML blocks incl. tables, PDF text
reflowed with heading detection), then render a designed study document:
cover page, contents, one section per source, styled tables, page
numbers, Arabic fonts with Latin terms kept readable. Content stays
faithful to the sources — structure and design only, no invented facts.
Prints one JSON line: {"pages": n, "bytes": n, "sources": [...]}.
"""
from __future__ import annotations

import html
import json
import re
import sys
from datetime import date
from html.parser import HTMLParser
from pathlib import Path

# ---------------------------------------------------------------- extraction

def extract_pdf(path: Path) -> list[tuple[str, str]]:
    """Return [(kind, text)] blocks: h2/h3/p/li from reflowed PDF text."""
    from pypdf import PdfReader
    reader = PdfReader(str(path))
    raw = "\n".join((page.extract_text() or "") for page in reader.pages)
    for lig, rep in (("ﬁ", "fi"), ("ﬂ", "fl"), ("ﬀ", "ff"),
                     ("ﬃ", "ffi"), ("ﬄ", "ffl")):
        raw = raw.replace(lig, rep)
    # De-space letter-spaced display text ("M I D T E R M" -> "MIDTERM").
    raw = re.sub(r"\b(?:[A-Za-z] ){3,}[A-Za-z]\b",
                 lambda m: m.group(0).replace(" ", ""), raw)
    blocks: list[tuple[str, str]] = []
    para: list[str] = []

    def flush():
        if para:
            text = " ".join(para).strip()
            if text:
                blocks.append(("p", text))
            para.clear()

    for line in raw.splitlines():
        s = line.strip()
        if not s:
            flush()
            continue
        is_heading = (
            len(s) <= 70
            and not s.endswith((".", ",", ";", ":"))
            and (s.isupper() or re.match(r"^(\d{1,2})[.)]\s+\S", s)
                 or re.match(r"^(chapter|lecture|section|part)\b", s, re.I))
        )
        if is_heading:
            flush()
            blocks.append(("h3", s.title() if s.isupper() else s))
        elif re.match(r"^[-•*]\s+", s):
            flush()
            blocks.append(("li", re.sub(r"^[-•*]\s+", "", s)))
        else:
            para.append(s)
    flush()
    return blocks


class _Blocks(HTMLParser):
    """Collect heading/paragraph/list/table blocks from HTML."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.blocks: list[tuple[str, object]] = []
        self._tag = ""
        self._buf: list[str] = []
        self._table: list[list[str]] | None = None
        self._row: list[str] | None = None
        self._cell: list[str] | None = None

    def handle_starttag(self, tag, attrs):
        if tag == "table":
            self._table = []
        elif tag == "tr" and self._table is not None:
            self._row = []
        elif tag in ("td", "th") and self._row is not None:
            self._cell = []
        elif tag in ("h1", "h2", "h3", "h4", "p", "li"):
            self._tag = tag
            self._buf = []

    def handle_endtag(self, tag):
        if tag == "table" and self._table is not None:
            if self._table:
                self.blocks.append(("table", self._table))
            self._table = None
        elif tag == "tr" and self._row is not None:
            if self._row:
                self._table.append(self._row)
            self._row = None
        elif tag in ("td", "th") and self._cell is not None:
            self._row.append(" ".join("".join(self._cell).split()))
            self._cell = None
        elif tag == self._tag and self._buf:
            text = " ".join("".join(self._buf).split())
            if text:
                kind = {"h1": "h2", "h2": "h2", "h3": "h3", "h4": "h3",
                        "p": "p", "li": "li"}[tag]
                self.blocks.append((kind, text))
            self._tag = ""
            self._buf = []

    def handle_data(self, data):
        if self._cell is not None:
            self._cell.append(data)
        elif self._tag:
            self._buf.append(data)


def extract_html(path: Path) -> list[tuple[str, object]]:
    parser = _Blocks()
    parser.feed(path.read_text(encoding="utf-8", errors="replace"))
    return parser.blocks


def _md_inline(text: str) -> str:
    text = html.escape(text)
    text = re.sub(r"\*\*(.+?)\*\*", r"<strong>\1</strong>", text)
    text = re.sub(r"`([^`]+)`", r"<code>\1</code>", text)
    return text


def extract_md(path: Path) -> list[tuple[str, object]]:
    blocks: list[tuple[str, object]] = []
    lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
    i = 0
    para: list[str] = []

    def flush():
        if para:
            blocks.append(("p", " ".join(para)))
            para.clear()

    while i < len(lines):
        s = lines[i].strip()
        if s.startswith("```"):
            flush()
            i += 1
            code = []
            while i < len(lines) and not lines[i].strip().startswith("```"):
                code.append(lines[i].rstrip())
                i += 1
            i += 1
            blocks.append(("pre", "\n".join(code)))
            continue
        if s.startswith("|") and i + 1 < len(lines) and \
                re.match(r"^\|?[\s:|-]+\|?$", lines[i + 1].strip()):
            flush()
            rows = []
            header = [c.strip() for c in s.strip("|").split("|")]
            rows.append(header)
            i += 2
            while i < len(lines) and lines[i].strip().startswith("|"):
                rows.append([c.strip() for c in
                             lines[i].strip().strip("|").split("|")])
                i += 1
            blocks.append(("table", rows))
            continue
        m = re.match(r"^(#{1,4})\s+(.*)", s)
        if m:
            flush()
            blocks.append(("h2" if len(m.group(1)) <= 2 else "h3",
                           m.group(2).strip()))
        elif re.match(r"^[-*]\s+", s):
            flush()
            blocks.append(("li", re.sub(r"^[-*]\s+", "", s)))
        elif not s:
            flush()
        else:
            para.append(s)
        i += 1
    flush()
    return blocks


def extract(path: Path) -> list[tuple[str, object]]:
    suffix = path.suffix.lower()
    if suffix == ".pdf":
        return extract_pdf(path)
    if suffix in (".html", ".htm"):
        return extract_html(path)
    if suffix in (".md", ".markdown"):
        return extract_md(path)
    text = path.read_text(encoding="utf-8", errors="replace")
    return [("p", b.strip()) for b in re.split(r"\n\s*\n", text) if b.strip()]


# ------------------------------------------------------------------- render

CSS = """
@page { size: A4; margin: 1.8cm 1.6cm 2cm;
  @bottom-center { content: counter(page); color: #8a6d1f; font-size: 10pt; }
  @top-left { content: string(sectitle); color: #999; font-size: 8pt; } }
@page :first { @bottom-center { content: none; } @top-left { content: none; } }
body { font-family: "Noto Sans Arabic", "DejaVu Sans", sans-serif;
  line-height: 1.75; color: #1c1c22; font-size: 11pt; }
.cover { background: #0B0B0F; color: #f5f0e0; padding: 64px 40px;
  border-radius: 6px; margin-bottom: 10px; }
.cover h1 { font-family: "Noto Kufi Arabic", sans-serif; color: #D4AF37;
  font-size: 26pt; margin: 0 0 10px; }
.cover .sub { color: #cfc8b0; font-size: 12pt; }
.cover .meta { margin-top: 26px; font-size: 10pt; color: #9a937e; }
.toc h2, .section > h2 { font-family: "Noto Kufi Arabic", sans-serif;
  color: #8a6d1f; border-bottom: 2px solid #D4AF37; padding-bottom: 4px; }
.section { page-break-before: always; }
.section > h2 { string-set: sectitle content(); font-size: 17pt; }
.src-note { color: #777; font-size: 9.5pt; margin-bottom: 14px; }
h3 { color: #33333d; margin: 16px 0 6px; font-size: 12.5pt; }
p { margin: 7px 0; text-align: justify; }
ul { margin: 6px 0 10px; }
li { margin: 3px 0; }
table { border-collapse: collapse; width: 100%; margin: 12px 0;
  font-size: 10pt; }
th { background: #0B0B0F; color: #D4AF37; padding: 6px 8px;
  text-align: right; }
td { border: 1px solid #ddd6c2; padding: 5px 8px; vertical-align: top; }
tr:nth-child(even) td { background: #faf7ec; }
strong { color: #6d5510; }
code { font-family: "DejaVu Sans Mono", monospace; font-size: 9.5pt;
  background: #f3efe0; padding: 0 3px; }
pre { font-family: "DejaVu Sans Mono", monospace; font-size: 8pt;
  background: #faf7ec; border: 1px solid #e5ddc4; border-radius: 4px;
  padding: 8px 10px; white-space: pre-wrap; text-align: left; }
.ltr { direction: ltr; unicode-bidi: embed; text-align: left; }
.toc li { margin: 5px 0; }
"""


def _latin_wrap(raw: str) -> str:
    """Escape raw text, wrapping Latin runs so English reads LTR in RTL.

    Works on RAW text (tokenize by script first, escape after) so HTML
    entities like &amp; can never be split by the run matcher.
    """
    parts = re.split(r"([A-Za-z][A-Za-z0-9 ,.\-()/+:;']*[A-Za-z0-9)])", raw)
    out = []
    for part in parts:
        if not part:
            continue
        esc = html.escape(part)
        if re.match(r"^[A-Za-z]", part) and len(part) >= 3:
            out.append(f'<span class="ltr">{esc}</span>')
        else:
            out.append(esc)
    return "".join(out)


def _mostly_latin(text: str) -> bool:
    latin = len(re.findall(r"[A-Za-z]", text))
    arabic = len(re.findall(r"[\u0600-\u06FF]", text))
    return latin > 0 and latin >= arabic * 2


def render_block(kind: str, data: object) -> str:
    if kind == "table":
        rows = data  # list[list[str]]
        head = "".join(f"<th>{_latin_wrap(c)}</th>" for c in rows[0])
        body = "".join(
            "<tr>" + "".join(f"<td>{_latin_wrap(c)}</td>" for c in row)
            + "</tr>" for row in rows[1:])
        return f"<table><tr>{head}</tr>{body}</table>"
    raw = str(data)
    if kind == "p":
        # _md_inline escapes then adds <strong>/<code>; latin-wrap the
        # plain segments by escaping first and wrapping on raw tokens:
        text = _latin_wrap(raw)
        text = re.sub(r"\*\*(.+?)\*\*", r"<strong>\1</strong>", text)
        text = re.sub(r"`([^`]+)`", r"<code>\1</code>", text)
    else:
        text = _latin_wrap(raw)
    if kind == "pre":
        return f'<pre dir="ltr">{html.escape(raw)}</pre>'
    if kind == "li":
        return f"<ul><li>{text}</li></ul>"
    if _mostly_latin(raw):
        return f'<{kind} dir="ltr" style="text-align:left">{text}</{kind}>'
    return f"<{kind}>{text}</{kind}>"


def to_html(title: str, sections: list[tuple[str, list]]) -> str:
    toc = "".join(f"<li>{html.escape(name)}</li>" for name, _ in sections)
    cover = (
        f'<div class="cover"><h1>{html.escape(title)}</h1>'
        f'<div class="sub">ملف واحد مجمع من {len(sections)} ملفات، '
        "منظم للمذاكرة</div>"
        f'<div class="meta">اتعمل يوم {date.today().isoformat()} '
        "من ملفاتك من غير ما يتزود عليه معلومة من بره</div></div>"
        f'<div class="toc"><h2>المحتويات</h2><ul>{toc}</ul></div>'
    )
    body = [cover]
    for name, blocks in sections:
        parts = [f'<div class="section"><h2>{html.escape(name)}</h2>'
                 f'<div class="src-note">المصدر: {html.escape(name)}</div>']
        # Merge consecutive list items into one <ul>.
        buf: list[str] = []
        for kind, data in blocks:
            if kind == "li":
                buf.append(str(data))
                continue
            if buf:
                parts.append("<ul>" + "".join(
                    f"<li>{_latin_wrap(x)}</li>" for x in buf)
                    + "</ul>")
                buf = []
            parts.append(render_block(kind, data))
        if buf:
            parts.append("<ul>" + "".join(
                f"<li>{_latin_wrap(x)}</li>" for x in buf)
                + "</ul>")
        parts.append("</div>")
        body.append("".join(parts))
    return ('<!DOCTYPE html><html dir="rtl" lang="ar"><head>'
            '<meta charset="utf-8"><style>' + CSS + "</style></head><body>"
            + "\n".join(body) + "</body></html>")


def main() -> int:
    sandbox = Path(sys.argv[1]).resolve()
    output_rel = sys.argv[2]
    title = sys.argv[3]
    sources = sys.argv[4:]
    sections: list[tuple[str, list]] = []
    report = []
    for rel in sources:
        path = (sandbox / rel).resolve()
        if sandbox not in path.parents and path != sandbox:
            print(json.dumps({"error": f"source escapes sandbox: {rel}"}))
            return 1
        if not path.exists():
            print(json.dumps({"error": f"source missing: {rel}"}))
            return 1
        blocks = extract(path)
        chars = sum(len(str(b[1])) for b in blocks)
        sections.append((path.name, blocks))
        report.append({"name": path.name, "chars": chars,
                       "blocks": len(blocks)})
    out = (sandbox / output_rel).resolve()
    if sandbox not in out.parents and out != sandbox:
        print(json.dumps({"error": "output escapes sandbox"}))
        return 1
    out.parent.mkdir(parents=True, exist_ok=True)
    from weasyprint import HTML
    HTML(string=to_html(title, sections)).write_pdf(str(out))
    from pypdf import PdfReader
    pages = len(PdfReader(str(out)).pages)
    print(json.dumps({"pages": pages, "bytes": out.stat().st_size,
                      "sources": report}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

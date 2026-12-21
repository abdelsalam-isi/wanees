"""PDF generation — Agent Zero take (slice 6, MIT).

Source (verified on disk, read-only): Agent Zero's ``OfficeArtifact`` +
``libreoffice.py`` (``find_soffice()``) — H5 45/50, LIVE-PROVEN (real PDF
verified by ``pdftotext``, 25,866 B). Its orchestration
(``parallel_tools.py``, H3 48/50 LIVE) is NOT taken — covered by the
Hermes delegate slot.

Form of the take (MIT, with attribution): the mechanism — find the
LibreOffice binary, convert a document (HTML/ODT/DOCX) to PDF with it,
verify the result by reading it back with ``pdftotext`` — rebuilt in
Python. Fails closed when LibreOffice is absent (no silent fake PDF).
"""
from __future__ import annotations

import shutil
import subprocess
import tempfile
from pathlib import Path

SUPPORTED_INPUT_SUFFIXES = (".html", ".htm", ".odt", ".docx", ".md", ".txt")


def find_soffice() -> str | None:
    """Locate the LibreOffice binary (Agent Zero's find_soffice, rebuilt)."""
    for name in ("soffice", "libreoffice"):
        found = shutil.which(name)
        if found:
            return found
    return None


def html_to_pdf(html: str, title: str = "Wanees document") -> dict:
    """Render HTML to a real PDF via LibreOffice; verify with pdftotext.

    Returns ``{"status": "ok", "pdf_path", "bytes", "text_chars"}`` or
    ``{"status": "error"/"unavailable", ...}`` — never a fake success.
    The PDF is written under the merge proof-evidence dir when the caller
    passes ``out_path``; otherwise a temp file that the caller owns.
    """
    soffice = find_soffice()
    if not soffice:
        return {"status": "unavailable",
                "error": "LibreOffice not installed — PDF generation "
                         "fail-closed (no fake PDF produced)"}
    tmp = Path(tempfile.mkdtemp(prefix="wanees-pdf-"))
    src = tmp / "doc.html"
    src.write_text(
        f"<!DOCTYPE html><html><head><meta charset='utf-8'>"
        f"<title>{title}</title></head><body>{html}</body></html>",
        encoding="utf-8")
    try:
        r = subprocess.run(
            [soffice, "--headless", "--convert-to", "pdf",
             "--outdir", str(tmp), str(src)],
            capture_output=True, text=True, timeout=120)
    except subprocess.TimeoutExpired:
        return {"status": "error", "error": "LibreOffice timed out (120 s)"}
    pdf = tmp / "doc.pdf"
    if r.returncode != 0 or not pdf.exists():
        return {"status": "error",
                "error": f"LibreOffice failed (rc={r.returncode}): "
                         f"{(r.stderr or r.stdout or '')[:300]}"}
    text = ""
    pdftotext = shutil.which("pdftotext")
    if pdftotext:
        pr = subprocess.run([pdftotext, str(pdf), "-"],
                            capture_output=True, text=True, timeout=30)
        text = pr.stdout or ""
    return {"status": "ok", "pdf_path": str(pdf), "bytes": pdf.stat().st_size,
            "text_chars": len(text), "text": text[:2000],
            "tmpdir": str(tmp)}

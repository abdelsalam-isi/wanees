"""Web console — slice 6 (nanoMuse ``web/`` console, phase 4 slot).

The console returns as a STATIC asset served by the kernel shell (plan
§3b) — the phone app is the client in v1. This module renders the
static console page: status (pending cards, jobs, quota, session
budget), with no live data mutation from the page itself. It is a
read-only status surface; actions (approve / schedule) go through the
API, never through the page's JS.

§D-c: true RTL layout — logical CSS properties only (margin-inline,
padding-inline, inset-inline-start, text-align:start), first table
column at inline-start, and Latin/number values isolated with
``<bdi dir="ltr">`` so ids, paths and amounts never reorder inside
Arabic sentences.
"""
from __future__ import annotations

import html as html_lib
import re

from . import config

# §D-c RTL: logical properties only — no physical left/right anywhere.
STYLE = """<style>
*{box-sizing:border-box}
body{font-family:system-ui,sans-serif;margin:2em;margin-inline:auto;max-width:60em;background:#111;color:#eee;text-align:start}
h1,h2{color:#e8c15a}
table{border-collapse:collapse;width:100%;margin-block-end:1em}
td,th{border:1px solid #444;padding-block:6px;padding-inline:8px;text-align:start}
th{background:#222}
.card{background:#1a1a1a;border:1px solid #444;border-inline-start:3px solid #e8c15a;padding:1em;margin-block-end:1em;position:relative}
.card::before{content:"";position:absolute;inset-inline-start:0;inset-block-start:0;width:3px;height:100%}
.ltr,[dir="ltr"]{unicode-bidi:isolate}
code,.mono{direction:ltr;unicode-bidi:isolate;font-family:ui-monospace,monospace}
</style>"""

_ARABIC_RE = re.compile(r"[\u0600-\u06FF]")
_LATIN_RE = re.compile(r"[A-Za-z0-9$]")


def _ltr(value) -> str:
    """Isolate a Latin/number value inside RTL text (bidi-safe)."""
    return f'<bdi dir="ltr">{html_lib.escape(str(value))}</bdi>'


def _value_html(value) -> str:
    s = str(value)
    if _ARABIC_RE.search(s) and not _LATIN_RE.search(s):
        return html_lib.escape(s)
    if _ARABIC_RE.search(s):
        return f"<bdi>{html_lib.escape(s)}</bdi>"
    return _ltr(s)


def render_status_page(status: dict) -> str:
    """Render the static console HTML for a status snapshot."""
    rows = "".join(
        f"<tr><td>{_ltr(k)}</td><td>{_value_html(v)}</td></tr>"
        for k, v in status.items())
    return f"""<!DOCTYPE html>
<html lang="ar" dir="rtl"><head><meta charset="utf-8">
<title>ونيس — الحالة</title>{STYLE}</head><body>
<h1>ونيس — حالة النظام</h1>
<table><tr><th>البند</th><th>القيمة</th></tr>{rows}</table>
<p>صفحة قراءة فقط — الإجراءات تتم من التطبيق أو الـ API، مش من هنا.</p>
</body></html>"""


def console_path() -> str:
    return str(config.DATA_DIR / "console.html")

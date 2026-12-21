"""Web console — slice 6 (nanoMuse ``web/`` console, phase 4 slot).

The console returns as a STATIC asset served by the kernel shell (plan
§3b) — the phone app is the client in v1. This module renders the
static console page: status (pending cards, jobs, quota, session
budget), with no live data mutation from the page itself. It is a
read-only status surface; actions (approve / schedule) go through the
API, never through the page's JS.
"""
from __future__ import annotations

import html as html_lib

from . import config


def render_status_page(status: dict) -> str:
    """Render the static console HTML for a status snapshot."""
    rows = "".join(
        f"<tr><td>{html_lib.escape(str(k))}</td>"
        f"<td>{html_lib.escape(str(v))}</td></tr>"
        for k, v in status.items())
    return f"""<!DOCTYPE html>
<html lang="ar" dir="rtl"><head><meta charset="utf-8">
<title>ونيس — الحالة</title></head><body>
<h1>ونيس — حالة النظام</h1>
<table border="1"><tr><th>البند</th><th>القيمة</th></tr>{rows}</table>
<p>صفحة قراءة فقط — الإجراءات تتم من التطبيق أو الـ API، مش من هنا.</p>
</body></html>"""


def console_path() -> str:
    return str(config.DATA_DIR / "console.html")

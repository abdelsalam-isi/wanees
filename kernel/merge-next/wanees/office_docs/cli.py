"""CLI for office-docs — the entry point the TS kernel module spawns.

Usage (run from merge/ with the office venv python)::

    python -m wanees.office_docs pptx <out.pptx>   # spec JSON on stdin
    python -m wanees.office_docs xlsx <out.xlsx>   # spec JSON on stdin
    python -m wanees.office_docs verify <file>     # read-back summary

The spec travels on stdin (not a temp file) so no extra file write is
needed. Exactly one JSON object is printed to stdout: ``{"ok": true,
...summary}`` or ``{"ok": false, "error": ...}``. Nothing else goes to
stdout; tracebacks go to stderr and exit non-zero.
"""
from __future__ import annotations

import json
import sys

from . import create_pptx, create_xlsx, verify


def main(argv: list[str]) -> int:
    if len(argv) < 2:
        print("usage: office_docs {pptx|xlsx <out>|verify <file>}",
              file=sys.stderr)
        return 2
    command = argv[1]
    try:
        if command in ("pptx", "xlsx"):
            if len(argv) != 3:
                print(f"usage: office_docs {command} <out>", file=sys.stderr)
                return 2
            spec = json.load(sys.stdin)
            summary = (create_pptx(spec, argv[2]) if command == "pptx"
                       else create_xlsx(spec, argv[2]))
            print(json.dumps({"ok": True, **summary}, ensure_ascii=False))
            return 0
        if command == "verify":
            if len(argv) != 3:
                print("usage: office_docs verify <file>", file=sys.stderr)
                return 2
            summary = verify(argv[2])
            print(json.dumps({"ok": True, "path": argv[2], **summary},
                             ensure_ascii=False))
            return 0
        print(f"office_docs: unknown command {command!r}", file=sys.stderr)
        return 2
    except Exception as exc:  # noqa: BLE001 — CLI boundary: report, don't crash
        print(json.dumps({"ok": False, "error": str(exc)[:500]},
                         ensure_ascii=False))
        return 1


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))

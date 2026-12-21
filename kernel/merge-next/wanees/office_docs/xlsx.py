"""xlsx builder (borrow B5: goose `xlsx_tool.rs` tool DESIGN, Apache-2.0,
ported to Python/openpyxl — the Rust code was NOT copied verbatim).

The goose tool's design, as documented in the merge map (§16): a real
spreadsheet tool — cells, worksheets, live formulas. This module keeps
that design: one workbook, named worksheets, typed cells, and formulas
as live formulas (strings starting with ``=`` are written as formulas,
never as text), plus the presentation the tool implies (header row,
freeze panes, column widths).

Workbook spec::

    {"sheets": [
       {"name": "Budget",
        "headers": ["Item", "Amount"],
        "rows": [["Rent", 500], ["Food", 300]],
        "formulas": {"B4": "=SUM(B2:B3)"},
        "freeze": true, "column_widths": [20, 12]},
     ]}

Cells in ``rows`` that are strings starting with ``=`` are also written
as formulas. Numbers stay numbers (never strings), so a sheet that is
opened recomputes.
"""
from __future__ import annotations

from pathlib import Path
from typing import Any

from openpyxl import Workbook, load_workbook
from openpyxl.styles import Alignment, Font, PatternFill

NAVY_FILL = PatternFill("solid", fgColor="0F1B2D")
GOLD_FILL = PatternFill("solid", fgColor="C9A227")
HEADER_FONT = Font(name="Calibri", size=12, bold=True, color="FFFFFF")
TITLE_FONT = Font(name="Calibri", size=14, bold=True, color="0F1B2D")
BODY_FONT = Font(name="Calibri", size=12, color="1F2937")
FORMULA_FONT = Font(name="Calibri", size=12, bold=True, color="0F1B2D")


def _is_formula(value: Any) -> bool:
    return isinstance(value, str) and value.startswith("=") and len(value) > 1


def _write_row(sheet, row_idx: int, values: list[Any], header: bool = False) -> None:
    for col_idx, value in enumerate(values, start=1):
        cell = sheet.cell(row=row_idx, column=col_idx)
        cell.value = value
        if header:
            cell.font = HEADER_FONT
            cell.fill = NAVY_FILL
        elif _is_formula(value):
            cell.font = FORMULA_FONT
        else:
            cell.font = BODY_FONT
        if isinstance(value, (int, float)) and not isinstance(value, bool):
            cell.number_format = "#,##0.00"
            cell.alignment = Alignment(horizontal="right")


def build_xlsx(workbook: dict[str, Any], out_path: str | Path) -> Path:
    """Build a .xlsx from a workbook spec and write it to ``out_path``."""
    sheets = workbook.get("sheets") or []
    if not isinstance(sheets, list) or not sheets:
        raise ValueError("office-docs xlsx: workbook needs a non-empty 'sheets' list")
    wb = Workbook()
    wb.remove(wb.active)
    for spec in sheets:
        name = str(spec.get("name", "Sheet"))
        sheet = wb.create_sheet(title=name[:31])
        row_idx = 1
        if spec.get("title"):
            sheet.cell(row=1, column=1, value=str(spec["title"])).font = TITLE_FONT
            row_idx = 2
        headers = spec.get("headers") or []
        if headers:
            _write_row(sheet, row_idx, [str(h) for h in headers], header=True)
            row_idx += 1
        for row in spec.get("rows", []):
            _write_row(sheet, row_idx, list(row))
            row_idx += 1
        for address, formula in (spec.get("formulas") or {}).items():
            if not _is_formula(formula):
                raise ValueError(
                    f"office-docs xlsx: formula for {address!r} must start with '='")
            cell = sheet[str(address)]
            cell.value = formula
            cell.font = FORMULA_FONT
        for col_idx, width in enumerate(spec.get("column_widths") or [], start=1):
            sheet.column_dimensions[
                sheet.cell(row=1, column=col_idx).column_letter].width = width
        if spec.get("freeze", True):
            header_row = 2 if spec.get("title") else (2 if headers else 1)
            sheet.freeze_panes = sheet.cell(row=header_row + 1, column=1)
    out = Path(out_path)
    out.parent.mkdir(parents=True, exist_ok=True)
    wb.save(str(out))
    return out


def summarize_xlsx(path: str | Path) -> dict[str, Any]:
    """Read a .xlsx back with formulas intact (data_only=False): proves
    it opens AND that the formulas are stored as formulas, not text."""
    wb = load_workbook(str(path), data_only=False)
    sheets = []
    formulas: dict[str, dict[str, str]] = {}
    for sheet in wb.worksheets:
        values = []
        sheet_formulas: dict[str, str] = {}
        for row in sheet.iter_rows():
            for cell in row:
                if cell.value is None:
                    continue
                if cell.data_type == "f":
                    sheet_formulas[cell.coordinate] = str(cell.value)
                else:
                    values.append(cell.value)
        sheets.append({"name": sheet.title, "max_row": sheet.max_row,
                       "max_column": sheet.max_column,
                       "values": values[:50]})
        if sheet_formulas:
            formulas[sheet.title] = sheet_formulas
    return {"format": "xlsx", "sheets": sheets, "formulas": formulas}

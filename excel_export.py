"""The review as an Excel workbook: the findings, and the original sheets with the flagged rows marked."""
import io
import re

import pandas as pd
from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter

NAVY = "1E293B"
HEADER = PatternFill("solid", fgColor=NAVY)
FLAG = PatternFill("solid", fgColor="FFF3C4")  # soft yellow
FLAG_STRONG = PatternFill("solid", fgColor="FFE08A")
RULE = Border(bottom=Side(style="thin", color="E5E7EB"))
MONEY = '"$"#,##0'


def _header(sheet, labels):
    for col, label in enumerate(labels, start=1):
        cell = sheet.cell(row=1, column=col, value=label)
        cell.fill, cell.font = HEADER, Font(bold=True, color="FFFFFF")
        cell.alignment = Alignment(vertical="center")
    sheet.freeze_panes = "A2"
    sheet.row_dimensions[1].height = 20


def _widths(sheet, widths):
    for col, width in enumerate(widths, start=1):
        sheet.column_dimensions[get_column_letter(col)].width = width


def _rows_in(where):
    """The places a finding points at: 'cells J51 and J53' -> ['J51', 'J53']; 'rows 718 and 1501' -> ['718', '1501']."""
    return re.findall(r"[A-Z]+\d+|\d+", where)


def _flags(findings, table):
    """file row -> the problems found on it, for the budget lines or for the subtotals."""
    flags = {}
    for f in findings.itertuples():
        if table == "subtotals":
            if f.kind != "subtotal":
                continue
        elif f.kind == "subtotal" or not f.where.startswith("Budget sheet"):
            continue
        problem = f"After this row: {f.problem.lower()} ({f.key.split(' / ')[-1]})" if "after row" in f.where else f.problem
        for row in _rows_in(f.where):
            flags.setdefault(row, []).append(problem)
    return flags


def _write_table(sheet, table, flags, note_label="Plan Auditor"):
    table = table.drop(columns=[c for c in ("sheet",) if c in table.columns])
    columns = list(table.columns)
    _header(sheet, columns + [note_label])
    note_col = len(columns) + 1
    # A line is matched to its findings by its cell in the file the person sent, else by its row there,
    # else by its place in this sheet.
    row_at = columns.index("row") if "row" in columns else None
    cell_at = columns.index("cell") if "cell" in columns else None
    for i, record in enumerate(table.itertuples(index=False), start=2):
        for col, value in enumerate(record, start=1):
            if isinstance(value, float) and pd.isna(value):
                value = None
            sheet.cell(row=i, column=col, value=value)
        keys = [str(i)]
        if row_at is not None and pd.notna(record[row_at]):
            keys.insert(0, str(int(record[row_at])))
        if cell_at is not None and isinstance(record[cell_at], str) and record[cell_at]:
            keys.insert(0, record[cell_at])
        key = next((k for k in keys if k in flags), None)
        if key is not None:
            for col in range(1, note_col + 1):
                sheet.cell(row=i, column=col).fill = FLAG
            cell = sheet.cell(row=i, column=note_col, value="; ".join(dict.fromkeys(flags[key])))
            cell.fill, cell.font = FLAG_STRONG, Font(bold=True)
    sheet.auto_filter.ref = f"A1:{get_column_letter(note_col)}{max(2, len(table) + 1)}"


def review_workbook(review):
    """Build the workbook and return its bytes."""
    findings = review["findings"]
    tables = review["tables"]
    wb = Workbook()

    sheet = wb.active
    sheet.title = "Findings"
    _header(sheet, ["#", "Check", "Problem", "About", "Where", "Money in question (USD)", "Numbers behind it"])
    for i, f in enumerate(findings.itertuples(), start=2):
        values = [i - 1, f.check, f.problem, f.key, f.where, f.amount_usd, f.note]
        for col, value in enumerate(values, start=1):
            cell = sheet.cell(row=i, column=col, value=None if isinstance(value, float) and pd.isna(value) else value)
            cell.border = RULE
            cell.alignment = Alignment(vertical="top", wrap_text=(col == 7))
        sheet.cell(row=i, column=6).number_format = MONEY
    _widths(sheet, [5, 16, 42, 48, 32, 22, 90])
    sheet.auto_filter.ref = f"A1:G{max(2, len(findings) + 1)}"

    budget = tables["budget"]
    _write_table(wb.create_sheet("Budget"), budget, _flags(findings, "budget"))
    wb["Budget"].column_dimensions["G"].number_format = MONEY
    _widths(wb["Budget"], [14, 22, 20, 10, 9, 10, 14, 48])

    _write_table(wb.create_sheet("Subtotals"), tables["subtotals"], _flags(findings, "subtotals"))
    _widths(wb["Subtotals"], [14, 10, 22, 32])

    assumptions = tables["assumptions"].copy()
    by_name = {r["assumption"]: r for r in review["assumptions"]}
    assumptions["public_value"] = assumptions.assumption.map(lambda n: by_name.get(n, {}).get("public_value"))
    assumptions["source"] = assumptions.assumption.map(lambda n: review["public_sources"].get(n))
    flags = {str(i + 2): ["Plan differs from the public figure"]
             for i, name in enumerate(assumptions.assumption) if by_name.get(name, {}).get("differs")}
    _write_table(wb.create_sheet("Assumptions"), assumptions, flags)
    _widths(wb["Assumptions"], [22, 12, 14, 14, 30, 36])

    out = io.BytesIO()
    wb.save(out)
    return out.getvalue()

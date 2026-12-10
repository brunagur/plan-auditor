"""The review memo as a Word document, ready to edit and send."""
import io
from datetime import date

from docx import Document
from docx.enum.table import WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Pt, RGBColor

from report import CHECKS, describe, money, totals

NAVY = RGBColor(0x0F, 0x3F, 0x3C)
GRAY = RGBColor(0x5B, 0x64, 0x72)
INK = RGBColor(0x11, 0x18, 0x27)
BAR = {"File errors": "2563EB", "Past forecasts": "F59E0B", "Assumptions": "8B5CF6"}


def _run(paragraph, text, size=11, bold=False, color=INK, italic=False):
    run = paragraph.add_run(text)
    run.font.name = "Calibri"
    run.font.size = Pt(size)
    run.font.bold = bold
    run.font.italic = italic
    run.font.color.rgb = color
    return run


def _shade(cell, hex_color):
    shading = OxmlElement("w:shd")
    shading.set(qn("w:val"), "clear")
    shading.set(qn("w:fill"), hex_color)
    cell._tc.get_or_add_tcPr().append(shading)


def _borders(table, hex_color="E5E7EB"):
    borders = OxmlElement("w:tblBorders")
    for edge in ("top", "bottom", "insideH"):
        line = OxmlElement(f"w:{edge}")
        line.set(qn("w:val"), "single")
        line.set(qn("w:sz"), "4")
        line.set(qn("w:color"), hex_color)
        borders.append(line)
    table._tbl.tblPr.append(borders)


def memo_docx(review, paragraphs, footer):
    """Build the document and return its bytes."""
    amounts, counts = totals(review)
    doc = Document()
    for section in doc.sections:
        section.left_margin = section.right_margin = Pt(64)
        section.top_margin = section.bottom_margin = Pt(56)
    style = doc.styles["Normal"]
    style.font.name = "Calibri"
    style.font.size = Pt(11)
    style.paragraph_format.space_after = Pt(6)

    p = doc.add_paragraph()
    _run(p, "REVIEW MEMO", 9, bold=True, color=GRAY)
    p = doc.add_paragraph()
    p.paragraph_format.space_after = Pt(2)
    _run(p, review["label"], 20, bold=True, color=NAVY)
    p = doc.add_paragraph()
    _run(p, f"Prepared {date.today():%d %B %Y} · Plan Auditor", 10, color=GRAY)

    # The headline number and the split by check
    p = doc.add_paragraph()
    p.paragraph_format.space_before = Pt(10)
    p.paragraph_format.space_after = Pt(0)
    _run(p, money(sum(amounts.values())), 30, bold=True, color=NAVY)
    _run(p, "  of this plan needs a second look", 13, color=GRAY)
    table = doc.add_table(rows=1, cols=3)
    table.alignment = WD_TABLE_ALIGNMENT.LEFT
    for cell, check in zip(table.rows[0].cells, CHECKS):
        _shade(cell, "F5F6F8")
        cell.paragraphs[0].paragraph_format.space_after = Pt(0)
        _run(cell.paragraphs[0], f"■ ", 9, color=RGBColor.from_string(BAR[check]))
        _run(cell.paragraphs[0], f"{check}", 9, bold=True, color=GRAY)
        q = cell.add_paragraph()
        q.paragraph_format.space_after = Pt(0)
        _run(q, money(amounts[check]) if amounts[check] else "$0", 14, bold=True, color=NAVY)
        _run(q, f"   {counts[check]} found", 9, color=GRAY)

    doc.add_paragraph().paragraph_format.space_after = Pt(2)
    for text, sources in paragraphs:
        p = doc.add_paragraph()
        p.paragraph_format.space_after = Pt(1)
        _run(p, text)
        s = doc.add_paragraph()
        s.paragraph_format.space_after = Pt(10)
        _run(s, "Source: " + "; ".join(sources), 8.5, color=GRAY)

    # The items that matter most, as a table
    sized = review["findings"].dropna(subset=["amount_usd"]).head(5)
    if len(sized):
        h = doc.add_paragraph()
        h.paragraph_format.space_before = Pt(8)
        _run(h, "Where to look first", 13, bold=True, color=NAVY)
        table = doc.add_table(rows=1, cols=4)
        _borders(table)
        head = table.rows[0].cells
        for cell, label in zip(head, ("#", "Item", "Check", "Money")):
            cell.paragraphs[0].paragraph_format.space_after = Pt(2)
            _run(cell.paragraphs[0], label, 9, bold=True, color=GRAY)
        for n, f in enumerate(sized.itertuples(), start=1):
            title, detail = describe(f, review)
            row = table.add_row().cells
            for cell in row:
                cell.paragraphs[0].paragraph_format.space_after = Pt(2)
            _run(row[0].paragraphs[0], str(n), 10, color=GRAY)
            _run(row[1].paragraphs[0], title, 10, bold=True)
            _run(row[1].add_paragraph(), detail, 9, color=GRAY)
            _run(row[2].paragraphs[0], f.check, 10)
            row[3].paragraphs[0].alignment = WD_ALIGN_PARAGRAPH.RIGHT
            _run(row[3].paragraphs[0], money(f.amount_usd), 10, bold=True)
        widths = (Pt(20), Pt(270), Pt(90), Pt(60))
        for row in table.rows:
            for cell, width in zip(row.cells, widths):
                cell.width = width

    p = doc.add_paragraph()
    p.paragraph_format.space_before = Pt(14)
    _run(p, footer, 8.5, color=GRAY, italic=True)

    out = io.BytesIO()
    doc.save(out)
    return out.getvalue()

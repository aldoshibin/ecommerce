"""Turn a report from report_service into CSV, Excel or PDF. The numbers come from the report as-is."""
import csv
import io
from decimal import Decimal

from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4, landscape
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from app.services import invoice_pdf

MEDIA = {"csv": "text/csv; charset=utf-8", "xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", "pdf": "application/pdf"}


def filename(rep: dict, fmt: str) -> str:
    return f"{rep['key']}-report_{rep['date_from']}_to_{rep['date_to']}.{fmt}"


FORMULA_START = ("=", "+", "-", "@", "\t", "\r")


def safe_text(v):
    """Text that a spreadsheet would treat as a formula (=, +, -, @) gets a leading apostrophe, so Excel shows it as text."""
    if isinstance(v, str) and v.startswith(FORMULA_START):
        return "'" + v
    return v


def _cell(v, typ):
    if v is None or v == "":
        return ""
    if typ == "percent":
        return f"{v}%"
    return safe_text(v) if typ == "text" else v


def to_csv(rep: dict, store: str) -> bytes:
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow([f"{store} — {rep['title']} report"])
    w.writerow([f"Period: {rep['date_from']} to {rep['date_to']}", f"Generated: {rep['generated_at']} IST"])
    for sec in rep["sections"]:
        w.writerow([])
        w.writerow([sec["title"]])
        w.writerow([c["label"] for c in sec["columns"]])
        for r in sec["rows"]:
            w.writerow([_cell(r.get(c["key"]), c["type"]) for c in sec["columns"]])
        if sec.get("totals"):
            w.writerow([_cell(sec["totals"].get(c["key"]), c["type"]) for c in sec["columns"]])
    for n in rep.get("notes") or []:
        w.writerow([])
        w.writerow([n])
    return ("﻿" + buf.getvalue()).encode("utf-8")  # BOM so Excel reads ₹ and accents correctly


def _num(v, typ):
    if v in (None, ""):
        return None
    if typ == "money":
        try:
            return Decimal(str(v))
        except Exception:
            return v
    if typ == "number":
        try:
            d = Decimal(str(v))
            return int(d) if d == d.to_integral_value() else d
        except Exception:
            return v
    if typ == "percent":
        return float(v) / 100
    return safe_text(v)


def to_xlsx(rep: dict, store: str) -> bytes:
    wb = Workbook()
    wb.remove(wb.active)
    head = PatternFill("solid", fgColor="1F6B4A")
    tot = PatternFill("solid", fgColor="EEF4F0")
    thin = Side(style="thin", color="D5DBD7")
    for i, sec in enumerate(rep["sections"]):
        title = "".join(ch for ch in sec["title"] if ch not in "[]:*?/\\")[:28] or f"Sheet{i + 1}"
        ws = wb.create_sheet(title if title not in wb.sheetnames else f"{title[:25]} {i}")
        ws["A1"] = safe_text(f"{store} — {rep['title']}: {sec['title']}")
        ws["A1"].font = Font(bold=True, size=13)
        ws["A2"] = f"{rep['date_from']} to {rep['date_to']} · generated {rep['generated_at']} IST"
        ws["A2"].font = Font(color="5F6B64")
        cols = sec["columns"]
        for j, c in enumerate(cols, 1):
            cell = ws.cell(row=4, column=j, value=c["label"])
            cell.font = Font(bold=True, color="FFFFFF")
            cell.fill = head
            cell.alignment = Alignment(horizontal="right" if c["type"] != "text" else "left", wrap_text=True, vertical="center")
        rows = list(sec["rows"]) + ([sec["totals"]] if sec.get("totals") else [])
        for k, r in enumerate(rows):
            for j, c in enumerate(cols, 1):
                cell = ws.cell(row=5 + k, column=j, value=_num(r.get(c["key"]), c["type"]))
                cell.border = Border(bottom=thin)
                if c["type"] == "money":
                    cell.number_format = '#,##0.00;[Red]-#,##0.00'
                elif c["type"] == "percent":
                    cell.number_format = "0.0%"
                if sec.get("totals") and k == len(rows) - 1:
                    cell.font = Font(bold=True)
                    cell.fill = tot
        for j, c in enumerate(cols, 1):
            longest = max([len(str(c["label"]))] + [len(str(r.get(c["key"]) or "")) for r in rows[:500]])
            ws.column_dimensions[get_column_letter(j)].width = min(max(10, longest + 2), 48)
        ws.freeze_panes = "A5"
        if sec.get("note"):
            ws.cell(row=6 + len(rows), column=1, value=sec["note"]).font = Font(italic=True, color="5F6B64")
    if rep.get("notes"):
        ws = wb.create_sheet("Notes")
        for k, n in enumerate(rep["notes"], 1):
            ws.cell(row=k, column=1, value=n)
        ws.column_dimensions["A"].width = 120
    out = io.BytesIO()
    wb.save(out)
    return out.getvalue()


def _fmt(v, typ):
    if v in (None, ""):
        return ""
    if typ == "money":
        try:
            return invoice_pdf.inr(Decimal(str(v)))
        except Exception:
            return str(v)
    if typ == "percent":
        return f"{v}%"
    return str(v)


def to_pdf(rep: dict, store: str) -> bytes:
    invoice_pdf._fonts()
    widest = max((len(s["columns"]) for s in rep["sections"]), default=1)
    page = landscape(A4) if widest > 6 else A4
    buf = io.BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=page, leftMargin=12 * mm, rightMargin=12 * mm, topMargin=12 * mm, bottomMargin=14 * mm,
                            title=f"{rep['title']} report", author=store)
    small = ParagraphStyle("s", fontName="Sans", fontSize=7.5 if widest > 9 else 8.5, leading=10)
    small_r = ParagraphStyle("sr", parent=small, alignment=2)
    bold = ParagraphStyle("b", parent=small, fontName="Sans-Bold", textColor=colors.white)
    bold_r = ParagraphStyle("br", parent=bold, alignment=2)
    h1 = ParagraphStyle("h1", fontName="Sans-Bold", fontSize=15, leading=19, textColor=invoice_pdf.BRAND)
    h2 = ParagraphStyle("h2", fontName="Sans-Bold", fontSize=11, leading=14, spaceBefore=8, spaceAfter=4, textColor=invoice_pdf.INK)
    muted = ParagraphStyle("m", fontName="Sans", fontSize=8.5, leading=11, textColor=invoice_pdf.MUTED)
    story = [Paragraph(f"{_esc(store)} — {_esc(rep['title'])} report", h1),
             Paragraph(f"Period {rep['date_from']} to {rep['date_to']} · generated {rep['generated_at']} IST", muted), Spacer(1, 4 * mm)]
    if rep.get("summary"):
        cells = [[Paragraph(f"<font color='#5f6b64'>{_esc(s['label'])}</font><br/><b>{_esc(_fmt(s['value'], s['type']))}</b>", small)
                  for s in rep["summary"]]]
        t = Table(cells, colWidths=[(page[0] - 24 * mm) / len(rep["summary"])] * len(rep["summary"]))
        t.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, -1), invoice_pdf.TINT), ("BOX", (0, 0), (-1, -1), 0.5, invoice_pdf.LINE),
                               ("INNERGRID", (0, 0), (-1, -1), 0.5, invoice_pdf.LINE), ("TOPPADDING", (0, 0), (-1, -1), 5),
                               ("BOTTOMPADDING", (0, 0), (-1, -1), 5)]))
        story += [t, Spacer(1, 3 * mm)]
    for sec in rep["sections"]:
        cols = sec["columns"]
        story.append(Paragraph(_esc(sec["title"]), h2))
        if not sec["rows"]:
            story.append(Paragraph("Nothing in this period.", muted))
            continue
        data = [[Paragraph(_esc(c["label"]), bold if c["type"] == "text" else bold_r) for c in cols]]
        rows = list(sec["rows"][:2000]) + ([sec["totals"]] if sec.get("totals") else [])
        for r in rows:
            data.append([Paragraph(_esc(_fmt(r.get(c["key"]), c["type"])), small if c["type"] == "text" else small_r) for c in cols])
        avail = page[0] - 24 * mm
        weights = [2.6 if c["type"] == "text" and i == 0 else 1.6 if c["type"] == "text" else 1.0 for i, c in enumerate(cols)]
        t = Table(data, colWidths=[avail * w / sum(weights) for w in weights], repeatRows=1)
        style = [("BACKGROUND", (0, 0), (-1, 0), invoice_pdf.BRAND), ("LINEBELOW", (0, 1), (-1, -1), 0.3, invoice_pdf.LINE),
                 ("VALIGN", (0, 0), (-1, -1), "TOP"), ("TOPPADDING", (0, 0), (-1, -1), 3), ("BOTTOMPADDING", (0, 0), (-1, -1), 3)]
        if sec.get("totals"):
            style.append(("BACKGROUND", (0, -1), (-1, -1), invoice_pdf.TINT))
        t.setStyle(TableStyle(style))
        story.append(t)
        if len(sec["rows"]) > 2000:
            story.append(Paragraph(f"Showing the first 2,000 of {len(sec['rows'])} rows — export to Excel for all of them.", muted))
        if sec.get("note"):
            story.append(Paragraph(_esc(sec["note"]), muted))
    for n in rep.get("notes") or []:
        story += [Spacer(1, 2 * mm), Paragraph(_esc(n), muted)]

    def footer(canvas, d):
        canvas.saveState()
        canvas.setFont("Sans", 7.5)
        canvas.setFillColor(invoice_pdf.MUTED)
        canvas.drawRightString(page[0] - 12 * mm, 7 * mm, f"Page {d.page}")
        canvas.restoreState()

    doc.build(story, onFirstPage=footer, onLaterPages=footer)
    return buf.getvalue()


def _esc(s) -> str:
    return str(s).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def export(rep: dict, fmt: str, store: str) -> bytes:
    return {"csv": to_csv, "xlsx": to_xlsx, "pdf": to_pdf}[fmt](rep, store)

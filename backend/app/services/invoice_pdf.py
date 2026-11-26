"""Draws a tax invoice or credit note as an A4 PDF from the frozen document (never from live data)."""
import io
from datetime import timedelta
from decimal import Decimal
from pathlib import Path

from reportlab.lib import colors
from reportlab.lib.enums import TA_RIGHT
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import KeepTogether, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from app.core.states import state_name
from app.models.fulfilment import Invoice

FONT_DIR = Path(__file__).resolve().parent.parent / "assets" / "fonts"
_fonts_ready = False
D = Decimal
INK = colors.HexColor("#1f2a24")
MUTED = colors.HexColor("#5f6b64")
LINE = colors.HexColor("#d5dbd7")
BRAND = colors.HexColor("#1f6b4a")
TINT = colors.HexColor("#eef4f0")


def _fonts():
    global _fonts_ready
    if not _fonts_ready:
        pdfmetrics.registerFont(TTFont("Sans", str(FONT_DIR / "DejaVuSans.ttf")))
        pdfmetrics.registerFont(TTFont("Sans-Bold", str(FONT_DIR / "DejaVuSans-Bold.ttf")))
        pdfmetrics.registerFontFamily("Sans", normal="Sans", bold="Sans-Bold")
        _fonts_ready = True


# ------------------------------------------------------------------ amount in words (Indian system)
_ONES = ["", "One", "Two", "Three", "Four", "Five", "Six", "Seven", "Eight", "Nine", "Ten", "Eleven", "Twelve", "Thirteen",
         "Fourteen", "Fifteen", "Sixteen", "Seventeen", "Eighteen", "Nineteen"]
_TENS = ["", "", "Twenty", "Thirty", "Forty", "Fifty", "Sixty", "Seventy", "Eighty", "Ninety"]


def _below_100(n: int) -> str:
    return _ONES[n] if n < 20 else (_TENS[n // 10] + (" " + _ONES[n % 10] if n % 10 else ""))


def _below_1000(n: int) -> str:
    h, r = divmod(n, 100)
    return " ".join(x for x in ((_ONES[h] + " Hundred") if h else "", _below_100(r) if r else "") if x)


def number_in_words(n: int) -> str:
    if n == 0:
        return "Zero"
    parts = []
    crore, n = divmod(n, 10_000_000)
    lakh, n = divmod(n, 100_000)
    thousand, n = divmod(n, 1000)
    if crore:
        parts.append(number_in_words(crore) + " Crore")
    if lakh:
        parts.append(_below_100(lakh) + " Lakh")
    if thousand:
        parts.append(_below_100(thousand) + " Thousand")
    if n:
        parts.append(_below_1000(n))
    return " ".join(parts)


def amount_in_words(amount) -> str:
    a = D(amount).quantize(D("0.01"))
    rupees, paise = int(a), int((a - int(a)) * 100)
    words = f"Rupees {number_in_words(rupees)}"
    if paise:
        words += f" and {_below_100(paise)} Paise"
    return words + " Only"


def inr(v) -> str:
    """₹1,23,456.78 (Indian digit grouping)."""
    a = D(v).quantize(D("0.01"))
    neg = a < 0
    whole, frac = f"{abs(a):.2f}".split(".")
    if len(whole) > 3:
        head, tail = whole[:-3], whole[-3:]
        groups = []
        while len(head) > 2:
            groups.insert(0, head[-2:])
            head = head[:-2]
        if head:
            groups.insert(0, head)
        whole = ",".join(groups + [tail])
    return f"{'−' if neg else ''}₹{whole}.{frac}"


def _num(v) -> str:
    return inr(v)[1:] if v is not None else "—"


# ------------------------------------------------------------------ layout
def render(doc: Invoice, order_number: str, order_date, original: Invoice | None = None) -> bytes:
    _fonts()
    buf = io.BytesIO()
    pdf = SimpleDocTemplate(buf, pagesize=A4, leftMargin=14 * mm, rightMargin=14 * mm, topMargin=12 * mm, bottomMargin=14 * mm,
                            title=f"{'Credit note' if doc.doc_type == 'credit_note' else 'Tax invoice'} {doc.number}",
                            author=doc.seller.get("name") or "")
    st = {
        "body": ParagraphStyle("body", fontName="Sans", fontSize=8, leading=10.5, textColor=INK),
        "small": ParagraphStyle("small", fontName="Sans", fontSize=7, leading=9, textColor=MUTED),
        "h": ParagraphStyle("h", fontName="Sans-Bold", fontSize=13, leading=16, textColor=INK),
        "title": ParagraphStyle("title", fontName="Sans-Bold", fontSize=14, leading=17, textColor=BRAND, alignment=TA_RIGHT),
        "label": ParagraphStyle("label", fontName="Sans-Bold", fontSize=7, leading=9, textColor=MUTED),
        "right": ParagraphStyle("right", fontName="Sans", fontSize=8, leading=10.5, alignment=TA_RIGHT, textColor=INK),
    }
    P = lambda t, s="body": Paragraph(t, st[s])  # noqa: E731
    s, b = doc.seller, doc.buyer
    credit = doc.doc_type == "credit_note"
    ist = lambda dt: (dt + timedelta(hours=5, minutes=30))  # noqa: E731
    story = []

    # header: seller | document title
    seller_lines = [f"<b>{s.get('name') or ''}</b>" + (f" ({s['trade_name']})" if s.get("trade_name") and s.get("trade_name") != s.get("name") else "")]
    addr = ", ".join(x for x in (s.get("address"), s.get("city"), s.get("pincode")) if x)
    if addr:
        seller_lines.append(addr)
    seller_lines.append(f"State: {s.get('state')} ({s.get('state_code')})")
    seller_lines.append(f"GSTIN: <b>{s.get('gstin') or 'Not registered'}</b>" + (f"   PAN: {s['pan']}" if s.get("pan") else ""))
    contact = "   ".join(x for x in (s.get("phone"), s.get("email")) if x)
    if contact:
        seller_lines.append(contact)
    head = Table([[P("<br/>".join(seller_lines)), [P("CREDIT NOTE" if credit else "TAX INVOICE", "title"),
                                                    P("Original for recipient", "small") if not credit else Spacer(1, 1)]]],
                 colWidths=[118 * mm, 64 * mm])
    head.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "TOP"), ("ALIGN", (1, 0), (1, 0), "RIGHT"),
                              ("LINEBELOW", (0, 0), (-1, 0), 1.2, BRAND), ("BOTTOMPADDING", (0, 0), (-1, -1), 8)]))
    story += [head, Spacer(1, 4 * mm)]

    # meta
    meta = [[P("<b>Number</b>"), P(doc.number), P("<b>Order</b>"), P(order_number)],
            [P("<b>Date</b>"), P(ist(doc.issued_at).strftime("%d %b %Y")), P("<b>Order date</b>"), P(ist(order_date).strftime("%d %b %Y"))],
            [P("<b>Place of supply</b>"), P(f"{state_name(doc.place_of_supply)} ({doc.place_of_supply})"), P("<b>Reverse charge</b>"), P("No")]]
    if credit and original is not None:
        meta.append([P("<b>Against invoice</b>"), P(f"{original.number} dated {ist(original.issued_at).strftime('%d %b %Y')}"),
                     P("<b>Reason</b>"), P(doc.reason or "")])
    mt = Table(meta, colWidths=[28 * mm, 63 * mm, 28 * mm, 63 * mm])
    mt.setStyle(TableStyle([("BOX", (0, 0), (-1, -1), 0.5, LINE), ("INNERGRID", (0, 0), (-1, -1), 0.25, LINE),
                            ("BACKGROUND", (0, 0), (0, -1), TINT), ("BACKGROUND", (2, 0), (2, -1), TINT), ("VALIGN", (0, 0), (-1, -1), "TOP")]))
    story += [mt, Spacer(1, 4 * mm)]

    # parties
    bill = [f"<b>{b.get('name') or ''}</b>"]
    if b.get("gstin"):
        bill.append(f"GSTIN: <b>{b['gstin']}</b>")
    bill += [x for x in (b.get("phone"), b.get("email")) if x]
    a = b.get("address") or {}
    if a:
        ship = [f"<b>{a.get('full_name', '')}</b>", ", ".join(x for x in (a.get("line1"), a.get("line2"), a.get("landmark")) if x),
                f"{a.get('city', '')}, {a.get('state', '')} {a.get('pincode', '')}", a.get("phone") or ""]
    else:
        ship = ["Collected from the store"]
    parties = Table([[P("BILL TO", "label"), P("SHIP TO", "label")], [P("<br/>".join(bill)), P("<br/>".join(x for x in ship if x))]],
                    colWidths=[91 * mm, 91 * mm])
    parties.setStyle(TableStyle([("BOX", (0, 0), (-1, -1), 0.5, LINE), ("LINEAFTER", (0, 0), (0, -1), 0.25, LINE),
                                 ("VALIGN", (0, 0), (-1, -1), "TOP"), ("BOTTOMPADDING", (0, 1), (-1, 1), 6)]))
    story += [parties, Spacer(1, 4 * mm)]

    # lines
    inter = doc.is_interstate
    hdr = ["#", "Description", "HSN", "Qty", "MRP", "Rate", "Disc.", "Taxable", "GST %"] + (["IGST"] if inter else ["CGST", "SGST"]) + ["Total"]
    rows = [[P(f"<b>{h}</b>", "small") for h in hdr]]
    for n, l in enumerate(doc.lines, 1):
        qty = l["quantity"] + (f" {l['unit']}" if l.get("unit") else "")
        tax = [_num(l["igst"])] if inter else [_num(l["cgst"]), _num(l["sgst"])]
        rows.append([str(n), P(l["description"] + (f"<br/><font size=6.5 color='#5f6b64'>{l['sku']}</font>" if l.get("sku") else "")),
                     l.get("hsn") or "—", qty, _num(l["unit_mrp"]) if l.get("unit_mrp") else "—", _num(l["unit_price"]),
                     _num(l["discount"]) if D(l.get("discount") or 0) else "—", _num(l["taxable_value"]), l["gst_rate"], *tax, _num(l["total"])])
    widths = [6, 46, 13, 12, 15, 15, 13, 17, 10] + ([18] if inter else [13, 13]) + [17]
    widths = [w * mm for w in widths]
    widths[1] += (182 * mm - sum(widths))
    lt = Table(rows, colWidths=widths, repeatRows=1)
    lt.setStyle(TableStyle([("FONT", (0, 0), (-1, -1), "Sans", 7.5), ("BACKGROUND", (0, 0), (-1, 0), TINT),
                            ("LINEBELOW", (0, 0), (-1, 0), 0.6, BRAND), ("LINEBELOW", (0, 1), (-1, -1), 0.25, LINE),
                            ("ALIGN", (3, 1), (-1, -1), "RIGHT"), ("ALIGN", (3, 0), (-1, 0), "RIGHT"), ("VALIGN", (0, 0), (-1, -1), "MIDDLE")]))
    story += [lt, Spacer(1, 3 * mm)]

    # tax summary by HSN and rate + totals
    summary: dict[tuple, list] = {}
    for l in doc.lines:
        key = (l.get("hsn") or "—", l["gst_rate"])
        s_ = summary.setdefault(key, [D(0)] * 4)
        for i, k in enumerate(("taxable_value", "cgst", "sgst", "igst")):
            s_[i] += D(l[k])
    sh = ["HSN", "GST %", "Taxable"] + (["IGST"] if inter else ["CGST", "SGST"])
    srows = [[P(f"<b>{h}</b>", "small") for h in sh]]
    for (hsn, rate), v in summary.items():
        srows.append([hsn, rate, _num(v[0])] + ([_num(v[3])] if inter else [_num(v[1]), _num(v[2])]))
    stab = Table(srows, colWidths=[18 * mm, 12 * mm, 22 * mm] + ([22 * mm] if inter else [18 * mm, 18 * mm]))
    stab.setStyle(TableStyle([("FONT", (0, 0), (-1, -1), "Sans", 7), ("BACKGROUND", (0, 0), (-1, 0), TINT),
                              ("LINEBELOW", (0, 0), (-1, -1), 0.25, LINE), ("ALIGN", (1, 0), (-1, -1), "RIGHT")]))
    tot = [["Taxable value", _num(doc.taxable_value)]]
    tot += [["IGST", _num(doc.igst)]] if inter else [["CGST", _num(doc.cgst)], ["SGST", _num(doc.sgst)]]
    if D(doc.round_off):
        tot.append(["Round off", _num(doc.round_off)])
    tot.append([P("<b>Credit note total</b>" if credit else "<b>Total invoice amount</b>"), P(f"<b>{inr(doc.total_amount)}</b>", "right")])
    tt = Table(tot, colWidths=[42 * mm, 30 * mm])
    tt.setStyle(TableStyle([("FONT", (0, 0), (-1, -1), "Sans", 8), ("ALIGN", (1, 0), (1, -1), "RIGHT"),
                            ("LINEABOVE", (0, -1), (-1, -1), 0.8, BRAND), ("TOPPADDING", (0, -1), (-1, -1), 5)]))
    bottom = Table([[[P("TAX SUMMARY", "label"), Spacer(1, 1.5 * mm), stab], tt]], colWidths=[108 * mm, 74 * mm])
    bottom.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "TOP"), ("ALIGN", (1, 0), (1, 0), "RIGHT")]))
    story += [KeepTogether([bottom, Spacer(1, 3 * mm),
                            P(f"<b>Amount in words:</b> {amount_in_words(doc.total_amount)}"), Spacer(1, 2 * mm),
                            P("Prices include GST as shown. Discounts are applied before GST. MRP is the maximum retail price per unit.", "small")])]

    notes = []
    footer, terms = doc.seller.get("footer_note"), doc.seller.get("terms")
    if terms:
        notes.append(P("<b>Terms & conditions</b><br/>" + terms.replace("\n", "<br/>"), "small"))
    if footer:
        notes.append(P(footer, "body"))
    notes.append(P(f"For {s.get('name') or ''} — this is a computer-generated document and needs no signature.", "small"))
    story += [Spacer(1, 6 * mm), *notes]
    pdf.build(story)
    return buf.getvalue()

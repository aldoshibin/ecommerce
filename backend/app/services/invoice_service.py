"""GST tax invoices and credit notes.

An invoice is issued once per order, from the order's own frozen figures, either when the order is
dispatched (shipped / collected — the default, when GST says an invoice for goods is due) or as soon as it
is confirmed (Settings → Invoices). Credit notes reverse part or all of an invoice for returns and for
orders cancelled after invoicing. Each credit note's lines are an exact share of the invoice lines, so all
credit notes for an order add up to the invoice, never more.
Numbers are gap-free per financial year: INV/2026-27/00001, CN/2026-27/00001.
"""
import re
from decimal import ROUND_HALF_UP, Decimal

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.core.clock import store_today
from app.core.exceptions import AppError, NotFound
from app.core.states import state_name
from app.models.base import utcnow
from app.models.fulfilment import Invoice, Return, ReturnItem
from app.models.order import Order, OrderItem
from app.models.user import User
from app.schemas.common import PageParams, like_term
from app.services import audit_service, numbering
from app.services.settings_service import get_setting

D = Decimal
ZERO = D("0.00")
CENT = D("0.01")


def _q(v) -> Decimal:
    return D(v).quantize(CENT, rounding=ROUND_HALF_UP)


def _s(v):
    return None if v is None else format(D(v).quantize(CENT), "f")


def _prefix(db: Session, key: str, default: str) -> str:
    raw = str(get_setting(db, "invoice", key) or default)
    return re.sub(r"[^A-Za-z0-9-]", "", raw).upper()[:10] or default


# ------------------------------------------------------------------ parties
def seller(db: Session) -> dict:
    g = lambda k: get_setting(db, "company", k) or None  # noqa: E731
    code = str(g("state_code") or "").zfill(2)
    return {"name": g("name"), "trade_name": g("trade_name"), "gstin": g("gstin"), "pan": g("pan"), "address": g("address"),
            "city": g("city"), "pincode": g("pincode"), "state_code": code, "state": state_name(code), "email": g("email"), "phone": g("phone"),
            "logo_url": g("logo_url"),
            # printed text is frozen with the document too
            "footer_note": get_setting(db, "invoice", "footer_note") or None, "terms": get_setting(db, "invoice", "terms") or None}


def buyer(db: Session, o: Order) -> dict:
    u = db.get(User, o.user_id)
    a = o.shipping_address or {}
    return {"name": o.contact.get("name"), "email": o.contact.get("email"), "phone": o.contact.get("phone"),
            "gstin": u.gstin if u else None, "address": a or None, "pickup": o.shipping_method == "pickup",
            "state_code": o.place_of_supply, "state": state_name(o.place_of_supply)}


# ------------------------------------------------------------------ figures
def _item_line(it: OrderItem, interstate: bool) -> dict:
    return {"kind": "item", "order_item_id": it.id, "description": it.product_name + (f" – {it.variant_name}" if it.variant_name else ""),
            "sku": it.sku, "hsn": it.hsn_code, "quantity": format(D(it.quantity).normalize(), "f"), "unit": it.unit,
            "unit_mrp": _s(it.unit_mrp), "unit_price": _s(it.unit_sale_value),
            "discount": _s(D(it.membership_discount) + D(it.voucher_discount)), "taxable_value": _s(it.taxable_value),
            "gst_rate": format(D(it.gst_rate).normalize(), "f"), "cgst": _s(it.cgst), "sgst": _s(it.sgst), "igst": _s(it.igst),
            "total": _s(it.line_total)}


def _shipping_line(o: Order) -> dict | None:
    """The delivery charge as its own line: its GST is whatever the order totals carry beyond the items."""
    if D(o.shipping_total) <= 0:
        return None
    cg = D(o.cgst) - sum((D(i.cgst) for i in o.items), ZERO)
    sg = D(o.sgst) - sum((D(i.sgst) for i in o.items), ZERO)
    ig = D(o.igst) - sum((D(i.igst) for i in o.items), ZERO)
    gst = cg + sg + ig
    rate = (o.pricing_snapshot or {}).get("totals", {}).get("shipping_gst_rate", "0")
    return {"kind": "shipping", "description": f"Delivery charges{' – ' + o.delivery_method_name if o.delivery_method_name else ''}",
            "hsn": None, "quantity": "1", "unit": None, "unit_mrp": None, "unit_price": _s(o.shipping_charge), "discount": _s(o.shipping_discount),
            "taxable_value": _s(D(o.shipping_total) - gst), "gst_rate": format(D(str(rate)).normalize(), "f"),
            "cgst": _s(cg), "sgst": _s(sg), "igst": _s(ig), "total": _s(o.shipping_total)}


def _totals(lines: list[dict], round_off: Decimal) -> dict:
    t = {k: sum((D(l[k]) for l in lines), ZERO) for k in ("taxable_value", "cgst", "sgst", "igst", "total")}
    return {"taxable_value": t["taxable_value"], "cgst": t["cgst"], "sgst": t["sgst"], "igst": t["igst"],
            "total_gst": t["cgst"] + t["sgst"] + t["igst"], "round_off": round_off, "total_amount": t["total"] + round_off}


def _portion(value, total_qty, before, now) -> Decimal:
    """Share of `value` for `now` units after `before` were already credited. Cumulative rounding, so the
    shares for all units add up to exactly `value`."""
    v, tq = D(value), D(total_qty)
    return _q(v * (D(before) + D(now)) / tq) - _q(v * D(before) / tq)


def credited_so_far(db: Session, order_id: int, exclude_return_id: int | None = None) -> tuple[dict[int, Decimal], bool]:
    """Quantities per order line, and whether delivery charges, already given back by refunded returns."""
    q = select(ReturnItem.order_item_id, func.sum(ReturnItem.quantity)).join(Return, Return.id == ReturnItem.return_id) \
        .where(Return.order_id == order_id, Return.status == "refunded")
    sq = select(func.count()).select_from(Return).where(Return.order_id == order_id, Return.status == "refunded",
                                                        Return.includes_shipping.is_(True))
    if exclude_return_id:
        q, sq = q.where(Return.id != exclude_return_id), sq.where(Return.id != exclude_return_id)
    qty = {k: D(v) for k, v in db.execute(q.group_by(ReturnItem.order_item_id)).all()}
    return qty, db.execute(sq).scalar_one() > 0


def credit_lines(o: Order, wanted: dict[int, Decimal], before: dict[int, Decimal], *, include_shipping: bool) -> tuple[list[dict], bool]:
    """Lines (and whether this completes the order) for giving back `wanted` units of each order line."""
    items = {i.id: i for i in o.items}
    lines = []
    for oid, qty in wanted.items():
        it = items[oid]
        b = before.get(oid, ZERO)
        if b + D(qty) > D(it.quantity):
            raise AppError(f"More {it.product_name} than was ordered", "too_many", 409)
        total = _portion(it.line_total, it.quantity, b, qty)
        gst = _portion(it.gst_amount, it.quantity, b, qty)
        cg = _portion(it.cgst, it.quantity, b, qty) if not o.is_interstate else ZERO
        line = {**_item_line(it, o.is_interstate), "quantity": format(D(qty).normalize(), "f"),
                "discount": _s(_portion(D(it.membership_discount) + D(it.voucher_discount), it.quantity, b, qty)),
                "taxable_value": _s(total - gst), "cgst": _s(cg), "sgst": _s(gst - cg if not o.is_interstate else ZERO),
                "igst": _s(gst if o.is_interstate else ZERO), "total": _s(total)}
        lines.append(line)
    complete = all(before.get(i.id, ZERO) + D(wanted.get(i.id, ZERO)) >= D(i.quantity) for i in o.items)
    if include_shipping:
        sl = _shipping_line(o)
        if sl:
            lines.append(sl)
    return lines, complete


# ------------------------------------------------------------------ issuing
def invoice_for(db: Session, order_id: int) -> Invoice | None:
    return db.execute(select(Invoice).where(Invoice.order_id == order_id, Invoice.doc_type == "invoice")).scalar_one_or_none()


def due_on(db: Session, o: Order, event: str) -> bool:
    """Should the invoice be issued now? event: confirmed | shipped | delivered."""
    if invoice_for(db, o.id) is not None:
        return False
    mode = get_setting(db, "invoice", "generate_on") or "dispatch"
    if mode == "confirmation":
        return event in ("confirmed", "shipped", "delivered")
    return event in ("shipped", "delivered")   # dispatch: shipped (delivery) or collected (pickup); delivered also catches older orders


def issue_invoice(db: Session, o: Order, actor: User | None) -> Invoice:
    existing = invoice_for(db, o.id)
    if existing:
        return existing
    if o.status in ("pending", "cancelled"):
        raise AppError("Invoices are issued only for confirmed orders", "not_invoiceable", 409)
    lines = [_item_line(i, o.is_interstate) for i in o.items]
    sl = _shipping_line(o)
    if sl:
        lines.append(sl)
    t = _totals(lines, D(o.round_off))
    if t["total_amount"] != D(o.grand_total):  # the order's own figures must reproduce its total exactly
        raise AppError("Invoice figures don't add up to the order total", "invoice_mismatch", 500)
    today = store_today()
    inv = Invoice(number=numbering.next_number(db, _prefix(db, "prefix", "INV"), today), doc_type="invoice",
                  financial_year=numbering.financial_year(today), order_id=o.id, user_id=o.user_id, issued_at=utcnow(),
                  seller=seller(db), buyer=buyer(db, o), place_of_supply=o.place_of_supply, is_interstate=o.is_interstate, lines=lines,
                  created_by=actor.id if actor else None, **t)
    db.add(inv)
    db.flush()
    audit_service.record(db, "invoice.issued", user_id=actor.id if actor else None, entity_type="order", entity_id=o.id,
                         new_values={"number": inv.number, "total": _s(inv.total_amount)})
    return inv


def issue_credit_note(db: Session, o: Order, lines: list[dict], *, complete: bool, reason: str, actor: User | None,
                      return_id: int | None = None) -> Invoice:
    inv = invoice_for(db, o.id) or issue_invoice(db, o, actor)
    round_off = D(o.round_off) if complete else ZERO
    t = _totals(lines, round_off)
    already = db.execute(select(func.coalesce(func.sum(Invoice.total_amount), 0)).where(Invoice.order_id == o.id,
                                                                                         Invoice.doc_type == "credit_note")).scalar_one()
    if D(already) + t["total_amount"] > D(inv.total_amount):
        raise AppError("Credit notes can't exceed the invoice", "over_credit", 409)
    today = store_today()
    cn = Invoice(number=numbering.next_number(db, _prefix(db, "credit_note_prefix", "CN"), today), doc_type="credit_note",
                 financial_year=numbering.financial_year(today), order_id=o.id, user_id=o.user_id, original_invoice_id=inv.id,
                 return_id=return_id, issued_at=utcnow(), reason=reason[:255], seller=seller(db), buyer=inv.buyer,
                 place_of_supply=inv.place_of_supply, is_interstate=inv.is_interstate, lines=lines,
                 created_by=actor.id if actor else None, **t)
    db.add(cn)
    db.flush()
    audit_service.record(db, "credit_note.issued", user_id=actor.id if actor else None, entity_type="order", entity_id=o.id,
                         new_values={"number": cn.number, "total": _s(cn.total_amount), "reason": reason})
    return cn


def credit_remaining(db: Session, o: Order, reason: str, actor: User | None) -> Invoice | None:
    """Cancelled after invoicing: credit everything not yet credited."""
    if invoice_for(db, o.id) is None:
        return None
    before, ship_done = credited_so_far(db, o.id)
    wanted = {i.id: D(i.quantity) - before.get(i.id, ZERO) for i in o.items if D(i.quantity) - before.get(i.id, ZERO) > 0}
    if not wanted and ship_done:
        return None
    lines, complete = credit_lines(o, wanted, before, include_shipping=not ship_done)
    return issue_credit_note(db, o, lines, complete=complete, reason=reason, actor=actor)


# ------------------------------------------------------------------ reading
def doc_out(inv: Invoice, *, with_lines: bool = False, order_number: str | None = None) -> dict:
    d = {"id": inv.id, "number": inv.number, "doc_type": inv.doc_type, "issued_at": inv.issued_at.isoformat(), "order_id": inv.order_id,
         "order_number": order_number, "customer": inv.buyer.get("name"), "customer_gstin": inv.buyer.get("gstin"),
         "place_of_supply": inv.place_of_supply, "is_interstate": inv.is_interstate, "reason": inv.reason, "return_id": inv.return_id,
         **{k: _s(getattr(inv, k)) for k in ("taxable_value", "cgst", "sgst", "igst", "total_gst", "round_off", "total_amount")}}
    if with_lines:
        d.update(lines=inv.lines, seller=inv.seller, buyer=inv.buyer)
    return d


def order_documents(db: Session, order_id: int) -> list[dict]:
    rows = db.execute(select(Invoice).where(Invoice.order_id == order_id).order_by(Invoice.id)).scalars()
    return [doc_out(i) for i in rows]


def get_document(db: Session, doc_id: int, user: User | None = None) -> Invoice:
    inv = db.get(Invoice, doc_id)
    if inv is None or (user is not None and inv.user_id != user.id):
        raise NotFound("Document not found")
    return inv


def list_documents(db: Session, params: PageParams, *, user: User | None = None, q=None, doc_type=None, date_from=None, date_to=None) -> dict:
    from app.services.order_service import _ist_start  # noqa: PLC0415
    from datetime import timedelta  # noqa: PLC0415

    stmt = select(Invoice, Order.order_number).join(Order, Order.id == Invoice.order_id)
    conds = []
    if user is not None:
        conds.append(Invoice.user_id == user.id)
    if q:
        t = like_term(q)
        conds.append(or_(Invoice.number.like(t), Order.order_number.like(t),
                         func.json_unquote(func.json_extract(Invoice.buyer, "$.name")).like(t),
                         func.json_unquote(func.json_extract(Invoice.buyer, "$.gstin")).like(t)))
    if doc_type:
        conds.append(Invoice.doc_type == doc_type)
    if date_from:
        conds.append(Invoice.issued_at >= _ist_start(date_from))
    if date_to:
        conds.append(Invoice.issued_at < _ist_start(date_to) + timedelta(days=1))
    stmt = stmt.where(*conds)
    # count and totals read only the invoices (via ix_invoices_totals); the orders table is joined only to search by order number
    base = select(Invoice.id).where(*conds)
    if q:
        base = base.join(Order, Order.id == Invoice.order_id)
    total = db.execute(select(func.count()).select_from(base.subquery())).scalar_one()
    agg = select(Invoice.doc_type, func.count(), func.coalesce(func.sum(Invoice.taxable_value), 0), func.coalesce(func.sum(Invoice.total_gst), 0),
                 func.coalesce(func.sum(Invoice.total_amount), 0)).where(*conds)
    if q:
        agg = agg.join(Order, Order.id == Invoice.order_id)
    sums = {t: {"count": n, "taxable_value": _s(a), "total_gst": _s(b), "total_amount": _s(c)}
            for t, n, a, b, c in db.execute(agg.group_by(Invoice.doc_type)).all()}
    rows = db.execute(stmt.order_by(Invoice.issued_at.desc(), Invoice.id.desc()).limit(params.page_size)
                      .offset((params.page - 1) * params.page_size)).all()
    return {"items": [doc_out(i, order_number=n) for i, n in rows], "total": total, "page": params.page, "page_size": params.page_size,
            "pages": (total + params.page_size - 1) // params.page_size if total else 0, "sums": sums}

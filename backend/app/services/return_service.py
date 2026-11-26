"""Customer returns: request → approve / reject → receive (restock what can be sold again) → refund.

The refund is never typed in by anyone: it is the share of each returned line taken from the order's own
frozen figures (so discounts and GST come back exactly as they were charged), plus the delivery charge
when the whole order comes back (Settings → Returns). Refunding issues a GST credit note and pays the money
back through the gateway (online orders) or records how it was paid back (cash on delivery).
"""
from datetime import timedelta
from decimal import Decimal

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.core.clock import store_today
from app.core.exceptions import AppError, FieldErrors, NotFound
from app.models.base import utcnow
from app.models.catalog import Product, ProductVariant
from app.models.fulfilment import RETURN_REASONS, Return, ReturnItem
from app.models.order import Order, OrderItem
from app.models.user import User
from app.schemas.common import PageParams, like_term
from app.services import audit_service, invoice_service, numbering, order_service, stock_service
from app.services.settings_service import get_setting

D = Decimal
ZERO = D("0.00")
OPEN = ("requested", "approved", "received")
LABEL = {"requested": "Requested", "approved": "Approved — send it back", "rejected": "Rejected", "received": "Received",
         "refunded": "Refunded", "cancelled": "Cancelled"}
REASON_LABEL = {"damaged": "Arrived damaged", "defective": "Doesn't work / defective", "wrong_item": "Wrong item sent",
                "missing_parts": "Parts or items missing", "quality": "Quality not as expected", "expired": "Expired or near expiry",
                "not_needed": "No longer needed", "other": "Other"}


def _s(v):
    return None if v is None else format(D(v).quantize(D("0.01")), "f")


def _window_end(db: Session, o: Order):
    days = int(get_setting(db, "returns", "window_days") or 0)
    if days <= 0 or o.delivered_at is None:
        return None
    return (o.delivered_at + timedelta(hours=5, minutes=30)).date() + timedelta(days=days)


def _returned_qty(db: Session, order_id: int, statuses=("requested", "approved", "received", "refunded")) -> dict[int, Decimal]:
    rows = db.execute(select(ReturnItem.order_item_id, func.sum(ReturnItem.quantity)).join(Return, Return.id == ReturnItem.return_id)
                      .where(Return.order_id == order_id, Return.status.in_(statuses)).group_by(ReturnItem.order_item_id)).all()
    return {k: D(v) for k, v in rows}


def eligibility(db: Session, o: Order) -> dict:
    """What, if anything, the customer can still return from this order."""
    end = _window_end(db, o)
    reason = None
    if int(get_setting(db, "returns", "window_days") or 0) <= 0:
        reason = "This store doesn't accept returns"
    elif o.status not in ("delivered", "returned"):
        reason = "Returns open once the order is delivered"
    elif end is not None and store_today() > end:
        reason = f"The return window closed on {end.strftime('%d %b %Y')}"
    elif db.execute(select(Return.id).where(Return.order_id == o.id, Return.status.in_(OPEN))).first():
        reason = "A return for this order is already in progress"
    taken = _returned_qty(db, o.id)
    flags = dict(db.execute(select(Product.id, Product.is_returnable).where(Product.id.in_([i.product_id for i in o.items]))).all())
    items = []
    for it in o.items:
        left = D(it.quantity) - taken.get(it.id, ZERO)
        returnable = bool(flags.get(it.product_id, True))
        items.append({"order_item_id": it.id, "name": it.product_name + (f" – {it.variant_name}" if it.variant_name else ""),
                      "image_url": it.image_url, "ordered": format(D(it.quantity).normalize(), "f"),
                      "returnable_qty": format(max(left, ZERO).normalize(), "f") if returnable else "0",
                      "returnable": returnable and left > 0, "note": None if returnable else "This item can't be returned",
                      "unit_price": _s(D(it.line_total) / D(it.quantity))})
    if reason is None and not any(i["returnable"] for i in items):
        reason = "Nothing left to return on this order"
    return {"can_return": reason is None, "reason": reason, "window_ends": end.isoformat() if end else None, "items": items,
            "reasons": [{"code": c, "label": REASON_LABEL[c]} for c in RETURN_REASONS]}


def _amounts(db: Session, o: Order, wanted: dict[int, Decimal], exclude_return_id: int | None = None):
    """Credit-note lines and the refund for these units, based on what earlier refunded returns already gave back."""
    before, ship_done = invoice_service.credited_so_far(db, o.id, exclude_return_id)
    lines, complete = invoice_service.credit_lines(o, wanted, before, include_shipping=False)
    include_ship = complete and not ship_done and D(o.shipping_total) > 0 and bool(get_setting(db, "returns", "refund_shipping_on_full_return"))
    if include_ship:
        lines.append(invoice_service._shipping_line(o))
    everything = complete and (include_ship or ship_done or D(o.shipping_total) == 0)
    total = sum((D(l["total"]) for l in lines), ZERO) + (D(o.round_off) if everything else ZERO)
    return lines, complete, include_ship, everything, total


def request(db: Session, user: User, order_id: int, data) -> Return:
    o = order_service.get_customer_order(db, user, order_id)
    o = order_service.lock_order(db, o.id)
    el = eligibility(db, o)
    if not el["can_return"]:
        raise AppError(el["reason"], "not_returnable", 409)
    allowed = {i["order_item_id"]: i for i in el["items"]}
    wanted: dict[int, Decimal] = {}
    for line in data.items:
        info = allowed.get(line.order_item_id)
        if info is None:
            raise FieldErrors({"items": "That item isn't part of this order"})
        if not info["returnable"]:
            raise FieldErrors({"items": f"{info['name']} can't be returned"})
        if line.quantity > D(info["returnable_qty"]):
            raise FieldErrors({"items": f"You can return at most {info['returnable_qty']} of {info['name']}"})
        it = next(i for i in o.items if i.id == line.order_item_id)
        if it.unit.lower() not in ("kg", "g", "l", "ml") and line.quantity != line.quantity.to_integral_value():
            raise FieldErrors({"items": f"{info['name']} is returned in whole {it.unit}"})
        wanted[line.order_item_id] = wanted.get(line.order_item_id, ZERO) + line.quantity
    if not wanted:
        raise FieldErrors({"items": "Choose at least one item to return"})
    if data.reason == "other" and not (data.comments or "").strip():
        raise FieldErrors({"comments": "Tell us what's wrong"})
    lines, _complete, include_ship, _all, total = _amounts(db, o, wanted)
    r = Return(number=numbering.next_number(db, "RET", store_today()), order_id=o.id, user_id=user.id, status="requested",
               reason=data.reason, comments=(data.comments or "").strip() or None, refund_amount=total, includes_shipping=include_ship,
               requested_at=utcnow())
    by_item = {l["order_item_id"]: D(l["total"]) for l in lines if l["kind"] == "item"}
    for oid, qty in wanted.items():
        r.items.append(ReturnItem(order_item_id=oid, quantity=qty, refund_amount=by_item[oid]))
    db.add(r)
    order_service._history(o, o.status, "customer", user, f"Return {r.number} requested")
    audit_service.record(db, "return.requested", user_id=user.id, entity_type="order", entity_id=o.id,
                         new_values={"return": r.number, "amount": _s(total), "reason": data.reason})
    db.commit()
    return r


def _get(db: Session, return_id: int, lock: bool = False) -> Return:
    stmt = select(Return).where(Return.id == return_id)
    if lock:
        stmt = stmt.with_for_update().execution_options(populate_existing=True)
    r = db.execute(stmt).unique().scalar_one_or_none()
    if r is None:
        raise NotFound("Return not found")
    return r


def get_customer_return(db: Session, user: User, return_id: int) -> Return:
    r = db.get(Return, return_id)
    if r is None or r.user_id != user.id:
        raise NotFound("Return not found")
    return r


def customer_cancel(db: Session, user: User, return_id: int) -> Return:
    get_customer_return(db, user, return_id)
    r = _get(db, return_id, lock=True)
    if r.status != "requested":
        raise AppError("Only a return that hasn't been approved yet can be cancelled", "not_cancellable", 409)
    r.status, r.closed_at = "cancelled", utcnow()
    audit_service.record(db, "return.cancelled", user_id=user.id, entity_type="return", entity_id=r.id)
    db.commit()
    return r


def approve(db: Session, return_id: int, note: str | None, actor: User) -> Return:
    r = _get(db, return_id, lock=True)
    if r.status != "requested":
        raise AppError(f"A return that is {r.status} can't be approved", "invalid_transition", 409)
    r.status, r.approved_at, r.handled_by, r.staff_note = "approved", utcnow(), actor.id, (note or "").strip() or r.staff_note
    audit_service.record(db, "return.approved", user_id=actor.id, entity_type="return", entity_id=r.id, new_values={"note": note})
    db.commit()
    return r


def reject(db: Session, return_id: int, reason: str, actor: User) -> Return:
    r = _get(db, return_id, lock=True)
    if r.status not in ("requested", "approved"):
        raise AppError(f"A return that is {r.status} can't be rejected", "invalid_transition", 409)
    r.status, r.reject_reason, r.closed_at, r.handled_by = "rejected", reason.strip(), utcnow(), actor.id
    audit_service.record(db, "return.rejected", user_id=actor.id, entity_type="return", entity_id=r.id, new_values={"reason": reason})
    db.commit()
    return r


def receive(db: Session, return_id: int, data, actor: User) -> Return:
    """Goods are back. Resaleable items go back into stock at the cost they left at; damaged ones don't."""
    r = _get(db, return_id, lock=True)
    if r.status != "approved":
        raise AppError("Approve the return before receiving it", "invalid_transition", 409)
    cond = {c.return_item_id: c.condition for c in data.items}
    if set(cond) != {i.id for i in r.items}:
        raise FieldErrors({"items": "Say what condition every returned item is in"})
    order_items = {i.id: i for i in db.execute(select(OrderItem).where(OrderItem.id.in_([i.order_item_id for i in r.items]))).scalars()}
    restock = [i for i in r.items if cond[i.id] == "resaleable"]
    stocks = stock_service.lock_stock(db, [order_items[i.order_item_id].variant_id for i in restock]) if restock else {}
    o = db.get(Order, r.order_id)
    for ri in r.items:
        ri.condition = cond[ri.id]
        if ri.condition == "resaleable":
            oi = order_items[ri.order_item_id]
            stock_service.post(db, stocks[oi.variant_id], db.get(ProductVariant, oi.variant_id), ri.quantity, "sale_return", actor,
                               unit_cost=oi.unit_purchase_cost, reference_type="return", reference_id=r.id,
                               note=f"{r.number} ({o.order_number})", label=oi.product_name)
            ri.restocked = True
    r.status, r.received_at, r.handled_by = "received", utcnow(), actor.id
    if data.note:
        r.staff_note = data.note.strip()
    audit_service.record(db, "return.received", user_id=actor.id, entity_type="return", entity_id=r.id,
                         new_values={"restocked": [i.id for i in restock]})
    db.commit()
    return r


def refund(db: Session, return_id: int, data, actor: User) -> Return:
    """Pay the customer back and issue the credit note, in one transaction."""
    from app.services import payment_service  # noqa: PLC0415

    r = _get(db, return_id, lock=True)
    if r.status != "received":
        raise AppError("Receive the returned items before refunding", "invalid_transition", 409)
    o = order_service.lock_order(db, r.order_id)
    wanted = {i.order_item_id: D(i.quantity) for i in r.items}
    lines, complete, include_ship, everything, total = _amounts(db, o, wanted, exclude_return_id=r.id)
    if total != D(r.refund_amount):   # figures come from the frozen order, so this only fires if something else was refunded meanwhile
        r.refund_amount = total
    cn = invoice_service.issue_credit_note(db, o, lines, complete=everything, reason=f"Return {r.number}: {REASON_LABEL[r.reason]}",
                                           actor=actor, return_id=r.id)
    rf = payment_service.refund_order(db, o, total, f"Return {r.number}", actor, method=data.method, reference=data.reference,
                                      commit=False, return_id=r.id, full_status=None)
    r.refund_id, r.includes_shipping, r.status, r.refunded_at, r.closed_at, r.handled_by = rf.id, include_ship, "refunded", utcnow(), utcnow(), actor.id
    if complete and o.status == "delivered":
        order_service._history(o, "returned", "staff", actor, f"All items returned ({r.number})")
        o.status = "returned"
    else:
        order_service._history(o, o.status, "staff", actor, f"Return {r.number} refunded: ₹{total:,.2f}")
    audit_service.record(db, "return.refunded", user_id=actor.id, entity_type="return", entity_id=r.id,
                         new_values={"amount": _s(total), "credit_note": cn.number, "refund_id": rf.id})
    db.commit()
    return r


# ------------------------------------------------------------------ views
def return_out(db: Session, r: Return, staff: bool = False) -> dict:
    o = db.get(Order, r.order_id)
    items = {i.id: i for i in o.items}
    from app.models.fulfilment import Invoice  # noqa: PLC0415
    cn = db.execute(select(Invoice).where(Invoice.return_id == r.id)).scalar_one_or_none()
    d = {"id": r.id, "number": r.number, "status": r.status, "status_label": LABEL[r.status], "reason": r.reason,
         "reason_label": REASON_LABEL[r.reason], "comments": r.comments, "refund_amount": _s(r.refund_amount),
         "includes_shipping": r.includes_shipping, "staff_note": r.staff_note, "reject_reason": r.reject_reason,
         "order": {"id": o.id, "order_number": o.order_number, "payment_method": o.payment_method, "customer": o.contact.get("name"),
                   "email": o.contact.get("email"), "phone": o.contact.get("phone")},
         "requested_at": r.requested_at.isoformat(), "approved_at": r.approved_at.isoformat() if r.approved_at else None,
         "received_at": r.received_at.isoformat() if r.received_at else None,
         "refunded_at": r.refunded_at.isoformat() if r.refunded_at else None, "closed_at": r.closed_at.isoformat() if r.closed_at else None,
         "credit_note": {"id": cn.id, "number": cn.number} if cn else None,
         "items": [{"id": i.id, "order_item_id": i.order_item_id, "name": items[i.order_item_id].product_name
                    + (f" – {items[i.order_item_id].variant_name}" if items[i.order_item_id].variant_name else ""),
                    "sku": items[i.order_item_id].sku, "image_url": items[i.order_item_id].image_url,
                    "quantity": format(D(i.quantity).normalize(), "f"), "refund_amount": _s(i.refund_amount),
                    "condition": i.condition, "restocked": i.restocked} for i in r.items],
         "can_cancel": r.status == "requested"}
    if staff:
        d["next"] = {"requested": ["approve", "reject"], "approved": ["receive", "reject"], "received": ["refund"]}.get(r.status, [])
    return d


def _page(db, stmt, params, staff):
    total = db.execute(select(func.count()).select_from(stmt.with_only_columns(Return.id).order_by(None).subquery())).scalar_one()
    rows = db.execute(stmt.order_by(Return.requested_at.desc(), Return.id.desc()).limit(params.page_size)
                      .offset((params.page - 1) * params.page_size)).unique().scalars().all()
    return {"items": [return_out(db, r, staff) for r in rows], "total": total, "page": params.page, "page_size": params.page_size,
            "pages": (total + params.page_size - 1) // params.page_size if total else 0}


def customer_returns(db: Session, user: User, params: PageParams) -> dict:
    return _page(db, select(Return).where(Return.user_id == user.id), params, False)


def admin_returns(db: Session, params: PageParams, status: str | None, q: str | None) -> dict:
    stmt = select(Return).join(Order, Order.id == Return.order_id)
    if status == "open":
        stmt = stmt.where(Return.status.in_(OPEN))
    elif status:
        stmt = stmt.where(Return.status == status)
    if q:
        t = like_term(q)
        stmt = stmt.where(or_(Return.number.like(t), Order.order_number.like(t),
                              func.json_unquote(func.json_extract(Order.contact, "$.name")).like(t),
                              func.json_unquote(func.json_extract(Order.contact, "$.email")).like(t)))
    return _page(db, stmt, params, True)


def order_returns(db: Session, order_id: int, staff: bool = False) -> list[dict]:
    return [return_out(db, r, staff) for r in db.execute(select(Return).where(Return.order_id == order_id).order_by(Return.id)).scalars()]

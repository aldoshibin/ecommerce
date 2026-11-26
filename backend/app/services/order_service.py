"""Orders: placement, status changes, cancellation, expiry of unpaid online orders, and views.

Money and stock rules
- Placing an order re-prices the cart inside the same transaction that locks the stock rows. If the
  total differs from what the customer confirmed, or anything can't be sold, nothing is created.
- Cash on delivery deducts stock at once. Online orders *reserve* it; the reservation becomes a sale
  only when the gateway payment is verified on the server (payment_service), or is released when the
  order is cancelled or not paid in time.
- Every line, discount, tax and address is copied into the order, so it never changes afterwards.
"""
from datetime import timedelta
from decimal import Decimal

from fastapi.encoders import jsonable_encoder
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.core.clock import store_today
from app.core.deps import ClientInfo
from app.core.exceptions import AppError, FieldErrors, Forbidden, NotFound
from app.models.base import utcnow
from app.models.catalog import ProductVariant
from app.models.coupon import CouponUsage
from app.models.order import Order, OrderItem, OrderStatusHistory, Payment, Refund
from app.models.user import User
from app.schemas.address import AddressOut
from app.schemas.common import PageParams, like_term, paginate
from app.services import address_service, audit_service, cart_service, coupon_service, invoice_service, notification_service, numbering, pricing_service, shipping_service, stock_service
from app.services.settings_service import get_setting

ZERO = Decimal("0.00")
D = Decimal

# Status changes staff make directly. Home-delivery orders are shipped by recording the delivery partner and
# tracking number (shipping_service.ship) and move on with the delivery updates; pickup orders are "collected".
STAFF_FLOW = {
    "confirmed": ("processing",),
    "processing": ("packed",),
    "packed": ("delivered",),                    # pickup only: collected at the store
}
STAFF_CANCELLABLE = ("pending", "confirmed", "processing", "packed")
CUSTOMER_CANCELLABLE = ("pending", "confirmed")
LABEL = {"pending": "Awaiting payment", "confirmed": "Confirmed", "processing": "Processing", "packed": "Packed", "shipped": "Shipped",
         "out_for_delivery": "Out for delivery", "delivered": "Delivered", "cancelled": "Cancelled", "returned": "Returned", "refunded": "Refunded"}


def _s(v):
    return None if v is None else format(D(v).quantize(D("0.01")), "f")


def _history(order: Order, to: str, actor_type: str, actor: User | None = None, note: str | None = None, frm: str | None = "__same__"):
    order.history.append(OrderStatusHistory(from_status=order.status if frm == "__same__" else frm, to_status=to, note=note,
                                            actor_type=actor_type, changed_by=actor.id if actor else None, created_at=utcnow()))


# ------------------------------------------------------------------ checkout options
def checkout_options(db: Session, user: User) -> dict:
    from app.payments.gateway import get_gateway
    addresses = [AddressOut.model_validate(a).model_dump(mode="json") for a in address_service.list_addresses(db, user)]
    cod_max = D(str(get_setting(db, "payments", "cod_max_order_value") or "0"))
    return {
        "addresses": addresses,
        "delivery_methods": [shipping_service.method_out(m) for m in shipping_service.active_methods(db)],
        "restrict_to_pincodes": bool(get_setting(db, "shipping", "restrict_to_pincodes")),
        "shipping_methods": [m for m in (
            {"code": "delivery", "label": "Home delivery", "description": "Delivered to your address"}
            if shipping_service.active_methods(db) else None,
            {"code": "pickup", "label": "Pick up from store", "description": "Free. We'll tell you when it's ready"}
            if get_setting(db, "shipping", "pickup_enabled") else None) if m],
        "payment_methods": [m for m in (
            {"code": "online", "label": "Pay online", "description": "UPI, credit or debit card, net banking, wallets"}
            if get_setting(db, "payments", "online_enabled") else None,
            {"code": "cod", "label": "Cash on delivery", "description": "Pay when your order arrives", "max_order_value": _s(cod_max) if cod_max > 0 else None}
            if get_setting(db, "payments", "cod_enabled") else None) if m],
        "gateway": get_gateway().public_config(),
        "payment_window_minutes": int(get_setting(db, "payments", "payment_window_minutes") or 30),
    }


# ------------------------------------------------------------------ placing an order
def place_order(db: Session, user: User, data, client: ClientInfo) -> Order:
    expire_due(db)
    if data.payment_method == "online" and not get_setting(db, "payments", "online_enabled"):
        raise FieldErrors({"payment_method": "Online payment isn't available right now"})
    if data.payment_method == "cod" and not get_setting(db, "payments", "cod_enabled"):
        raise FieldErrors({"payment_method": "Cash on delivery isn't available right now"})
    if data.shipping_method == "pickup" and not get_setting(db, "shipping", "pickup_enabled"):
        raise FieldErrors({"shipping_method": "Store pickup isn't available right now"})
    address = None
    if data.shipping_method == "delivery":
        if data.address_id is None:
            raise FieldErrors({"address_id": "Choose a delivery address"})
        address = address_service.get_address(db, user, data.address_id)

    cart = cart_service.get_cart(db, user, lock=True)
    if not cart.items:
        raise AppError("Your cart is empty", "empty_cart", 409)
    items = cart_service.items_of(cart)
    stocks = stock_service.lock_stock(db, [i.variant_id for i in items])   # held until commit: no one can take this stock meanwhile
    q = pricing_service.quote(db, user, items, cart.coupon_code, address_id=data.address_id if address else None,
                              shipping_method=data.shipping_method, delivery_method_id=data.delivery_method_id)
    t = q["totals"]
    if cart.coupon_code and q["voucher"]["status"] != "applied":
        raise AppError(f"Your voucher {cart.coupon_code} can't be used any more: {q['voucher']['message']}. Remove it to continue.",
                       "voucher_rejected", 409)
    if not q["can_checkout"]:
        reasons = [i["message"] for i in q["issues"]] + [f"{l['label']}: only {l['available']} in stock" for l in q["lines"] if not l["in_stock"]]
        if q["above_mrp"]:
            reasons.append("Some prices are above MRP")
        raise AppError("Some items can't be ordered: " + "; ".join(reasons), "cart_not_orderable", 409)
    if D(t["grand_total"]) != D(data.expected_total):
        raise AppError(f"The total has changed to ₹{D(t['grand_total']):,.2f}. Please review your order and confirm again.",
                       "price_changed", 409)
    total = D(t["grand_total"])
    if data.payment_method == "cod":
        cod_max = D(str(get_setting(db, "payments", "cod_max_order_value") or "0"))
        if cod_max > 0 and total > cod_max:
            raise FieldErrors({"payment_method": f"Cash on delivery is available up to ₹{cod_max:,.2f}. Please pay online."})
        dlv = q["delivery"]
        if dlv["method"] and not dlv["method"]["cod_allowed"]:
            raise FieldErrors({"payment_method": f"Cash on delivery isn't available with {dlv['method']['name']}. Please pay online."})
        if dlv["pincode"] and not dlv["pincode"]["cod_available"]:
            raise FieldErrors({"payment_method": f"Cash on delivery isn't available for PIN code {dlv['pincode']['pincode']}. Please pay online."})

    now = utcnow()
    online = data.payment_method == "online"
    variants = {v.id: v for v in db.execute(select(ProductVariant).where(ProductVariant.id.in_(stocks))).unique().scalars()}
    m = q["membership"]
    order = Order(
        order_number=numbering.next_number(db, "ORD", store_today()), user_id=user.id,
        status="pending" if online else "confirmed", payment_status="pending" if online else "cod_pending",
        payment_method=data.payment_method, shipping_method=data.shipping_method,
        delivery_method_id=q["delivery"]["method"]["id"] if q["delivery"]["method"] else None,
        delivery_method_name=q["delivery"]["method"]["name"] if q["delivery"]["method"] else None,
        delivery_days=None if not q["delivery"]["method"] else {
            "min": (q["delivery"]["pincode"] or {}).get("days_min", q["delivery"]["method"]["days_min"]),
            "max": (q["delivery"]["pincode"] or {}).get("days_max", q["delivery"]["method"]["days_max"])},
        shipping_address=None if address is None else {k: getattr(address, k) for k in (
            "full_name", "phone", "line1", "line2", "landmark", "city", "state", "state_code", "pincode", "country")},
        contact={"name": user.full_name, "email": user.email, "phone": user.phone},
        place_of_supply=q["place_of_supply"]["state_code"], is_interstate=q["place_of_supply"]["interstate"],
        membership_snapshot=None if not m else jsonable_encoder({**m, "applied": m.get("status") == "applied"}),
        coupon_id=q["voucher"].get("coupon_id") if q["voucher"] and q["voucher"]["status"] == "applied" else None,
        coupon_code=q["voucher"]["code"] if q["voucher"] and q["voucher"]["status"] == "applied" else None,
        total_mrp=t["total_mrp"], total_sale_value=t["total_sale_value"], membership_discount=t["membership_discount"],
        voucher_discount=t["voucher_discount"], taxable_value=t["taxable_value"], cgst=t["cgst"], sgst=t["sgst"], igst=t["igst"],
        total_gst=t["total_gst"], shipping_charge=t["shipping_charge"], shipping_discount=t["shipping_discount"],
        shipping_total=t["shipping_total"], round_off=t["round_off"], grand_total=total, amount_paid=ZERO, amount_refunded=ZERO,
        pricing_snapshot=jsonable_encoder(q), engine_version=q["engine_version"], stock_state="reserved" if online else "deducted",
        customer_note=(data.note or "").strip() or None, placed_at=now,
        payment_due_by=now + timedelta(minutes=int(get_setting(db, "payments", "payment_window_minutes") or 30)) if online else None,
        confirmed_at=None if online else now,
    )
    for line in q["lines"]:
        v = variants[line["variant_id"]]
        img = next((i for i in v.product.images if i.variant_id == v.id), None) or next(iter(v.product.images), None)
        order.items.append(OrderItem(
            variant_id=v.id, product_id=v.product_id, product_name=v.product.name, variant_name=v.name, sku=v.sku,
            hsn_code=v.product.hsn_code, unit=v.product.unit, image_url=img.thumb_url if img else None,
            quantity=D(line["quantity"]), unit_mrp=line["unit_mrp"], unit_sale_value=line["unit_sale_value"],
            unit_purchase_cost=D(stocks[v.id].avg_cost).quantize(D("0.01")), gst_rate=line["gst_rate"],
            price_includes_gst=line["price_includes_gst"], membership_discount=line["membership_discount"],
            member_rule_source=line["member_rule_source"], voucher_discount=line["voucher_discount"], taxable_value=line["taxable_value"],
            cgst=line["cgst"], sgst=line["sgst"], igst=line["igst"], gst_amount=line["gst_amount"], line_total=line["line_total"]))
    _history(order, order.status, "customer", user, "Order placed" + (" — waiting for payment" if online else " — cash on delivery"), frm=None)
    db.add(order)
    db.flush()

    for it in order.items:
        st, v = stocks[it.variant_id], variants[it.variant_id]
        label = f"{it.product_name}{' – ' + it.variant_name if it.variant_name else ''}"
        if online:
            stock_service.reserve(st, it.quantity, label)
        else:
            stock_service.post(db, st, v, -it.quantity, "sale", user, reference_type="order", reference_id=order.id,
                               note=order.order_number, label=label)
    if order.coupon_id:
        coupon_service.redeem(db, order.coupon_id, user.id, D(order.voucher_discount) + D(order.shipping_discount),
                              order_id=order.id, order_number=order.order_number)
    cart_service.clear(cart)
    if not online and invoice_service.due_on(db, order, "confirmed"):
        invoice_service.issue_invoice(db, order, None)
    if not online:
        notification_service.order_event(db, "order_confirmed", order, total=notification_service.money(total),
                                         payment="Cash on delivery", items=len(order.items))
    audit_service.record(db, "order.placed", user_id=user.id, entity_type="order", entity_id=order.id,
                         new_values={"number": order.order_number, "total": _s(total), "payment": order.payment_method}, client=client)
    db.commit()
    return order


# ------------------------------------------------------------------ stock / voucher reversal
def _undo_stock(db: Session, order: Order, actor: User | None) -> None:
    if order.stock_state not in ("reserved", "deducted"):
        return
    stocks = stock_service.lock_stock(db, [i.variant_id for i in order.items])
    for it in order.items:
        st = stocks[it.variant_id]
        if order.stock_state == "reserved":
            stock_service.release(st, it.quantity)
        else:
            v = db.get(ProductVariant, it.variant_id)
            stock_service.post(db, st, v, it.quantity, "cancellation", actor, unit_cost=it.unit_purchase_cost,
                               reference_type="order", reference_id=order.id, note=f"{order.order_number} cancelled")
    order.stock_state = "released" if order.stock_state == "reserved" else "restored"


def _release_voucher(db: Session, order: Order) -> None:
    if not order.coupon_id:
        return
    use = db.execute(select(CouponUsage).where(CouponUsage.order_id == order.id, CouponUsage.reversed_at.is_(None))).scalar_one_or_none()
    if use:
        coupon_service.release(db, use.id)


def lock_order(db: Session, order_id: int) -> Order:
    o = db.execute(select(Order).where(Order.id == order_id).with_for_update().execution_options(populate_existing=True)).unique().scalar_one_or_none()
    if o is None:
        raise NotFound("Order not found")
    return o


def cancel(db: Session, order: Order, *, actor_type: str, actor: User | None, reason: str, client: ClientInfo | None = None,
           refund_online: bool = True, force: bool = False) -> Order:
    """Cancel and put everything back: stock, voucher use, the invoice (credit note) and, for paid online
    orders, the money. `force`: the delivery partner returned the parcel (allowed after shipping)."""
    allowed = CUSTOMER_CANCELLABLE if actor_type == "customer" else STAFF_CANCELLABLE
    if force:
        allowed = STAFF_CANCELLABLE + ("shipped", "out_for_delivery")
    if order.status not in allowed:
        who = "You" if actor_type == "customer" else "Staff"
        raise AppError(f"{who} can't cancel an order that is {LABEL[order.status].lower()}", "not_cancellable", 409)
    from app.services import payment_service  # noqa: PLC0415 (circular at import time)

    if refund_online and D(order.amount_paid) > D(order.amount_refunded):
        payment_service.refund_order(db, order, D(order.amount_paid) - D(order.amount_refunded), f"Order cancelled: {reason}",
                                     actor, method=None, reference=None, commit=False)
    invoice_service.credit_remaining(db, order, f"Order cancelled: {reason}", actor)
    _undo_stock(db, order, actor)
    _release_voucher(db, order)
    _history(order, "cancelled", actor_type, actor, reason)
    order.status, order.cancelled_at, order.cancel_reason, order.cancelled_by = "cancelled", utcnow(), reason[:255], actor_type
    if order.payment_status in ("pending", "cod_pending", "failed"):
        order.payment_status = "void"
    notification_service.order_event(db, "order_cancelled", order, reason=reason)
    audit_service.record(db, "order.cancelled", user_id=actor.id if actor else None, entity_type="order", entity_id=order.id,
                         new_values={"by": actor_type, "reason": reason}, client=client)
    return order


def expire_due(db: Session) -> int:
    """Cancel online orders whose payment window has passed (stock and voucher go back). Safe to call often;
    also run by `python -m app.jobs.expire_orders` on a schedule."""
    ids = list(db.execute(select(Order.id).where(Order.status == "pending", Order.payment_method == "online",
                                                 Order.payment_due_by < utcnow()).limit(200)).scalars())
    n = 0
    for oid in ids:
        o = lock_order(db, oid)
        if o.status == "pending" and o.payment_due_by and o.payment_due_by < utcnow() and o.payment_status != "paid":
            cancel(db, o, actor_type="system", actor=None, reason="Payment not received in time", refund_online=False)
            n += 1
    if n:
        db.commit()
    return n


# ------------------------------------------------------------------ status changes (staff)
def change_status(db: Session, order_id: int, to: str, note: str | None, actor: User, client: ClientInfo) -> Order:
    o = lock_order(db, order_id)
    allowed = STAFF_FLOW.get(o.status, ())
    if to == "delivered" and o.shipping_method != "pickup":
        allowed = ()
    if to not in allowed:
        if o.shipping_method == "delivery" and o.status == "packed":
            raise AppError("Ship this order with the delivery partner and tracking number", "use_shipment", 409)
        if o.status in ("shipped", "out_for_delivery"):
            raise AppError("Add a delivery update to the shipment instead", "use_shipment", 409)
        nxt = ", ".join(LABEL[x].lower() for x in allowed) or "nothing (use cancel or refund)"
        raise AppError(f"A {LABEL[o.status].lower()} order can move to: {nxt}", "invalid_transition", 409)
    old = o.status
    if to == "delivered":
        mark_delivered(db, o, actor, note or "Collected from the store")
    else:
        _history(o, to, "staff", actor, note)
        o.status = to
    audit_service.record(db, "order.status_changed", user_id=actor.id, entity_type="order", entity_id=o.id,
                         old_values={"status": old}, new_values={"status": to, "note": note}, client=client)
    db.commit()
    return o


def mark_delivered(db: Session, o: Order, actor: User, note: str | None, at=None) -> None:
    """Delivered (or collected): cash-on-delivery money is recorded as received and the invoice is issued if still due."""
    if o.payment_method == "cod" and o.payment_status == "cod_pending":
        from app.services import payment_service  # noqa: PLC0415
        payment_service.record_cod_collection(db, o, actor)
    _history(o, "delivered", "staff", actor, note)
    o.status, o.delivered_at = "delivered", at or utcnow()
    notification_service.order_event(db, "order_delivered", o)
    db.flush()
    if invoice_service.due_on(db, o, "delivered"):
        invoice_service.issue_invoice(db, o, actor)


# ------------------------------------------------------------------ views
def _line_out(it: OrderItem, show_cost: bool) -> dict:
    d = {"id": it.id, "variant_id": it.variant_id, "product_id": it.product_id, "product_name": it.product_name, "variant_name": it.variant_name,
         "sku": it.sku, "hsn_code": it.hsn_code, "unit": it.unit, "image_url": it.image_url, "quantity": format(D(it.quantity).normalize(), "f"),
         **{k: _s(getattr(it, k)) for k in ("unit_mrp", "unit_sale_value", "membership_discount", "voucher_discount", "taxable_value",
                                            "cgst", "sgst", "igst", "gst_amount", "line_total")},
         "gst_rate": format(D(it.gst_rate).normalize(), "f"), "price_includes_gst": it.price_includes_gst, "member_rule_source": it.member_rule_source}
    if show_cost:
        d["unit_purchase_cost"] = _s(it.unit_purchase_cost)
        d["line_profit"] = _s(D(it.taxable_value) - D(it.unit_purchase_cost) * D(it.quantity))
    return d


TOTALS = ("total_mrp", "total_sale_value", "membership_discount", "voucher_discount", "taxable_value", "cgst", "sgst", "igst", "total_gst",
          "shipping_charge", "shipping_discount", "shipping_total", "round_off", "grand_total", "amount_paid", "amount_refunded")


def summary_out(o: Order) -> dict:
    return {"id": o.id, "order_number": o.order_number, "status": o.status, "status_label": LABEL[o.status], "payment_status": o.payment_status,
            "payment_method": o.payment_method, "shipping_method": o.shipping_method, "grand_total": _s(o.grand_total),
            "items_count": len(o.items), "placed_at": o.placed_at.isoformat(),
            "payment_due_by": o.payment_due_by.isoformat() if o.payment_due_by and o.status == "pending" else None,
            "customer": {"id": o.user_id, "name": o.contact.get("name"), "email": o.contact.get("email"), "phone": o.contact.get("phone")},
            "needs_attention": o.needs_attention, "preview": [{"name": i.product_name, "image_url": i.image_url} for i in o.items[:4]]}


def detail_out(db: Session, o: Order, *, staff: bool = False, show_cost: bool = False) -> dict:
    payments = db.execute(select(Payment).where(Payment.order_id == o.id).order_by(Payment.id)).scalars().all()
    refunds = db.execute(select(Refund).where(Refund.order_id == o.id).order_by(Refund.id)).unique().scalars().all()
    d = {
        **summary_out(o), **{k: _s(getattr(o, k)) for k in TOTALS},
        "shipping_address": o.shipping_address, "contact": o.contact, "place_of_supply": o.place_of_supply, "is_interstate": o.is_interstate,
        "membership": o.membership_snapshot, "coupon_code": o.coupon_code, "customer_note": o.customer_note,
        "items": [_line_out(i, show_cost) for i in o.items],
        "history": [{"from": h.from_status, "to": h.to_status, "label": LABEL[h.to_status], "note": h.note, "by": h.actor_type,
                     "at": h.created_at.isoformat()} for h in o.history],
        "payments": [{"id": p.id, "gateway": p.gateway, "method": p.method, "status": p.status, "amount": _s(p.amount),
                      "gateway_payment_id": p.gateway_payment_id, "reference": p.reference, "failure_reason": p.failure_reason,
                      "at": (p.verified_at or p.created_at).isoformat()} for p in payments],
        "refunds": [{"id": r.id, "amount": _s(r.amount), "status": r.status, "method": r.method, "reference": r.reference, "reason": r.reason,
                     "gateway_refund_id": r.gateway_refund_id, "at": r.created_at.isoformat()} for r in refunds],
        "cancelled_at": o.cancelled_at.isoformat() if o.cancelled_at else None, "cancel_reason": o.cancel_reason, "cancelled_by": o.cancelled_by,
        "delivered_at": o.delivered_at.isoformat() if o.delivered_at else None,
        "can_cancel": o.status in (STAFF_CANCELLABLE if staff else CUSTOMER_CANCELLABLE),
        "can_pay": (not staff) and o.status == "pending" and o.payment_method == "online" and o.payment_status in ("pending", "failed"),
        "delivery_method": o.delivery_method_name, "delivery_days": o.delivery_days,
        "shipment": shipping_service.shipment_out(shipping_service.shipment_for(db, o.id), staff=staff),
        "documents": invoice_service.order_documents(db, o.id),
    }
    from app.services import return_service  # noqa: PLC0415
    d["returns"] = return_service.order_returns(db, o.id, staff)
    if not staff:
        el = return_service.eligibility(db, o) if o.status in ("delivered", "returned") else None
        d["can_return"] = bool(el and el["can_return"])
        d["return_window_ends"] = el["window_ends"] if el else None
    if staff:
        nxt = [x for x in STAFF_FLOW.get(o.status, ()) if not (x == "delivered" and o.shipping_method != "pickup")]
        d["next_statuses"] = [{"code": x, "label": "Collected" if x == "delivered" else LABEL[x]} for x in nxt]
        d["can_ship"] = o.shipping_method == "delivery" and o.status == "packed"
        d["can_invoice"] = o.status not in ("pending", "cancelled") and not any(x["doc_type"] == "invoice" for x in d["documents"])
        d["refundable"] = _s(D(o.amount_paid) - D(o.amount_refunded))
        if show_cost:
            cost = sum((D(i.unit_purchase_cost) * D(i.quantity) for i in o.items), D("0"))
            d["cost_of_goods"] = _s(cost)
            d["gross_profit"] = _s(sum((D(i.taxable_value) for i in o.items), D("0")) - cost)  # goods only, before shipping
    return d


def get_customer_order(db: Session, user: User, order_id: int) -> Order:
    expire_due(db)
    o = db.get(Order, order_id)
    if o is None or o.user_id != user.id:
        raise NotFound("Order not found")  # never reveal other customers' orders
    return o


def customer_orders(db: Session, user: User, params: PageParams, status: str | None) -> dict:
    expire_due(db)
    stmt = select(Order).where(Order.user_id == user.id)
    if status == "active":
        stmt = stmt.where(Order.status.in_(("pending", "confirmed", "processing", "packed", "shipped", "out_for_delivery")))
    elif status:
        stmt = stmt.where(Order.status == status)
    page = paginate(db, stmt.order_by(Order.placed_at.desc(), Order.id.desc()), params)
    page["items"] = [summary_out(o) for o in page["items"]]
    return page


def customer_stats(db: Session, user: User) -> dict:
    rows = dict(db.execute(select(Order.status, func.count()).where(Order.user_id == user.id).group_by(Order.status)).all())
    spent, saved = db.execute(select(func.coalesce(func.sum(Order.amount_paid - Order.amount_refunded), 0),
                                     func.coalesce(func.sum(Order.membership_discount + Order.voucher_discount + Order.shipping_discount), 0))
                              .where(Order.user_id == user.id, Order.status != "cancelled")).one()
    active = sum(rows.get(s, 0) for s in ("pending", "confirmed", "processing", "packed", "shipped", "out_for_delivery"))
    return {"total_orders": sum(rows.values()), "active_orders": active, "delivered_orders": rows.get("delivered", 0),
            "cancelled_orders": rows.get("cancelled", 0), "total_spent": _s(spent), "total_saved": _s(saved)}


def admin_list(db: Session, params: PageParams, *, q=None, status=None, payment_status=None, payment_method=None,
               date_from=None, date_to=None, customer_id=None, attention=False) -> dict:
    expire_due(db)
    stmt = select(Order)
    if q:
        t = like_term(q)
        stmt = stmt.where(or_(Order.order_number.like(t), func.json_unquote(func.json_extract(Order.contact, "$.name")).like(t),
                              func.json_unquote(func.json_extract(Order.contact, "$.email")).like(t),
                              func.json_unquote(func.json_extract(Order.contact, "$.phone")).like(t)))
    if status:
        stmt = stmt.where(Order.status == status)
    if payment_status:
        stmt = stmt.where(Order.payment_status == payment_status)
    if payment_method:
        stmt = stmt.where(Order.payment_method == payment_method)
    if customer_id:
        stmt = stmt.where(Order.user_id == customer_id)
    if attention:
        stmt = stmt.where(Order.needs_attention.isnot(None))
    # dates are store (IST) calendar days; placed_at is UTC
    if date_from:
        stmt = stmt.where(Order.placed_at >= _ist_start(date_from))
    if date_to:
        stmt = stmt.where(Order.placed_at < _ist_start(date_to) + timedelta(days=1))
    page = paginate(db, stmt.order_by(Order.placed_at.desc(), Order.id.desc()), params)
    page["items"] = [summary_out(o) for o in page["items"]]
    return page


def _ist_start(d):
    from datetime import datetime, time  # noqa: PLC0415
    return datetime.combine(d, time.min) - timedelta(hours=5, minutes=30)


def admin_summary(db: Session) -> dict:
    expire_due(db)
    today = _ist_start(store_today())
    by_status = dict(db.execute(select(Order.status, func.count()).group_by(Order.status)).all())
    today_count, today_sales = db.execute(select(func.count(), func.coalesce(func.sum(Order.grand_total), 0))
                                          .where(Order.placed_at >= today, Order.status != "cancelled")).one()
    attention = db.execute(select(func.count()).select_from(Order).where(Order.needs_attention.isnot(None))).scalar_one()
    return {"total": sum(by_status.values()), "by_status": by_status,
            "to_process": sum(by_status.get(s, 0) for s in ("confirmed", "processing", "packed")),
            "awaiting_payment": by_status.get("pending", 0), "in_transit": by_status.get("shipped", 0) + by_status.get("out_for_delivery", 0),
            "today": {"orders": today_count, "sales": _s(today_sales)}, "needs_attention": attention}


def ensure_owner_or_staff(order: Order, user: User) -> None:
    if order.user_id != user.id:
        raise Forbidden()

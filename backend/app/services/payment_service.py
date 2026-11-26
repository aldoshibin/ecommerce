"""Online payments (orders and memberships), webhooks, cash-on-delivery collection and refunds.

Nothing is marked paid on the browser's word. A payment counts only when:
  (a) the checkout callback carries a valid gateway signature AND the payment, fetched from the
      gateway, is captured for the right gateway order and the exact amount; or
  (b) a webhook with a valid signature says so (stored once per event id, so replays do nothing).
Both paths end in `_mark_captured`, which locks the payment row and is idempotent.
"""
import json
from decimal import Decimal

from sqlalchemy import func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.exceptions import AppError, FieldErrors, NotFound
from app.models.base import utcnow
from app.models.membership import CustomerMembership
from app.models.order import Order, Payment, PaymentWebhookEvent, Refund
from app.models.user import User
from app.payments.gateway import GatewayPayment, get_gateway, to_paise
from app.schemas.common import PageParams, like_term
from app.services import audit_service, membership_service, order_service, stock_service
from app.services.settings_service import get_setting

D = Decimal


def _s(v):
    return None if v is None else format(D(v).quantize(D("0.01")), "f")


def _lock_payment(db: Session, payment_id: int) -> Payment:
    return db.execute(select(Payment).where(Payment.id == payment_id).with_for_update().execution_options(populate_existing=True)).scalar_one()


# ------------------------------------------------------------------ starting a payment
def _session(db: Session, user: User, payment: Payment, description: str) -> dict:
    gw = get_gateway()
    store = get_setting(db, "company", "trade_name") or "New Supermarket"
    return {**gw.public_config(), "gateway_order_id": payment.gateway_order_id, "amount": to_paise(payment.amount), "currency": "INR",
            "amount_display": _s(payment.amount), "name": store, "description": description,
            "prefill": {"name": user.full_name, "email": user.email, "contact": user.phone or ""}}


def _new_attempt(db: Session, user: User, amount: D, receipt: str, notes: dict, **target) -> Payment:
    gw = get_gateway()
    gid = gw.create_order(to_paise(amount), receipt, notes)  # network call before we write anything
    p = Payment(user_id=user.id, gateway=gw.name, gateway_order_id=gid, amount=amount, status="created", **target)
    db.add(p)
    db.flush()
    return p


def start_order_payment(db: Session, user: User, order_id: int) -> dict:
    o = order_service.get_customer_order(db, user, order_id)
    o = order_service.lock_order(db, o.id)
    if o.payment_method != "online" or o.status != "pending" or o.payment_status not in ("pending", "failed"):
        raise AppError("This order doesn't need a payment", "nothing_to_pay", 409)
    if o.payment_due_by and o.payment_due_by < utcnow():
        raise AppError("The time to pay for this order has passed", "payment_window_closed", 409)
    amount = D(o.grand_total)
    p = db.execute(select(Payment).where(Payment.order_id == o.id, Payment.status == "created", Payment.amount == amount)
                   .order_by(Payment.id.desc())).scalars().first()
    if p is None:  # first attempt, or the last one failed → a fresh gateway order
        p = _new_attempt(db, user, amount, o.order_number, {"order_number": o.order_number}, order_id=o.id)
    db.commit()
    return {**_session(db, user, p, f"Order {o.order_number}"), "order_id": o.id, "payment_due_by": o.payment_due_by.isoformat()}


def start_membership_payment(db: Session, user: User, membership_id: int) -> dict:
    m = db.get(CustomerMembership, membership_id)
    if m is None or m.user_id != user.id:
        raise NotFound("Membership request not found")
    if m.status != "pending" or D(m.amount_due) <= 0:
        raise AppError("This membership doesn't need a payment", "nothing_to_pay", 409)
    if not get_setting(db, "payments", "online_enabled"):
        raise AppError("Online payment isn't available right now", "online_disabled", 409)
    p = db.execute(select(Payment).where(Payment.customer_membership_id == m.id, Payment.status == "created",
                                         Payment.amount == m.amount_due).order_by(Payment.id.desc())).scalars().first()
    if p is None:
        p = _new_attempt(db, user, D(m.amount_due), m.number, {"membership": m.number}, customer_membership_id=m.id)
    db.commit()
    return {**_session(db, user, p, f"{m.plan.name} membership"), "membership_id": m.id}


# ------------------------------------------------------------------ confirming
def _apply_to_order(db: Session, p: Payment, actor: User | None) -> None:
    o = order_service.lock_order(db, p.order_id)
    o.amount_paid = D(o.amount_paid) + D(p.amount)
    if o.status == "pending":
        stocks = stock_service.lock_stock(db, [i.variant_id for i in o.items])
        from app.models.catalog import ProductVariant  # noqa: PLC0415
        for it in o.items:
            stock_service.commit_reservation(db, stocks[it.variant_id], db.get(ProductVariant, it.variant_id), it.quantity, actor,
                                             reference_type="order", reference_id=o.id, note=o.order_number,
                                             label=f"{it.product_name}{' – ' + it.variant_name if it.variant_name else ''}")
        o.stock_state = "deducted"
        order_service._history(o, "confirmed", "gateway", None, f"Payment of ₹{D(p.amount):,.2f} received")
        o.status, o.payment_status, o.confirmed_at = "confirmed", "paid", utcnow()
        from app.services import notification_service  # noqa: PLC0415
        notification_service.order_event(db, "order_confirmed", o, total=notification_service.money(o.grand_total), payment="Paid online",
                                         items=len(o.items))
        notification_service.order_event(db, "payment_received", o, amount=notification_service.money(p.amount),
                                         method={"upi": "UPI", "card": "Card", "netbanking": "Net banking", "wallet": "Wallet"}.get(p.method, "Online"),
                                         reference=p.gateway_payment_id)
        from app.services import invoice_service  # noqa: PLC0415
        if invoice_service.due_on(db, o, "confirmed"):
            invoice_service.issue_invoice(db, o, None)
    else:
        # e.g. the payment window closed and the order was cancelled, then the money arrived anyway
        o.payment_status = "paid"
        o.needs_attention = f"Payment of ₹{D(p.amount):,.2f} received after the order was {order_service.LABEL[o.status].lower()} — refund it"


def _apply_to_membership(db: Session, p: Payment) -> None:
    m = membership_service._lock_membership(db, p.customer_membership_id)
    customer = db.get(User, p.user_id)
    try:
        if m.status != "pending" or D(m.amount_due) != D(p.amount):
            raise AppError("The membership request changed", "membership_changed", 409)
        with db.begin_nested():
            membership_service._activate(db, m, "online", p.gateway_payment_id, "Paid online", customer)
    except AppError as e:
        p.failure_reason = f"Paid but the membership couldn't be activated ({e.message}) — refund needed"
        audit_service.record(db, "payment.needs_refund", user_id=p.user_id, entity_type="payment", entity_id=p.id,
                             new_values={"reason": e.message})


def _mark_captured(db: Session, payment_id: int, gp: GatewayPayment, via: str) -> Payment:
    p = _lock_payment(db, payment_id)
    if p.status == "captured":
        return p  # already done (webhook and checkout can both arrive)
    if gp.order_id != p.gateway_order_id or gp.amount_paise != to_paise(p.amount):
        p.status, p.failure_reason = "failed", "Amount or order didn't match the gateway record"
        audit_service.record(db, "payment.mismatch", user_id=p.user_id, entity_type="payment", entity_id=p.id,
                             new_values={"gateway_order": gp.order_id, "amount_paise": gp.amount_paise})
        db.commit()
        raise AppError("We couldn't confirm this payment. If money was taken it will be refunded.", "payment_mismatch", 409)
    if gp.status == "authorized":
        gp = get_gateway().capture(gp.id, gp.amount_paise)
    if gp.status != "captured":
        raise AppError("The payment hasn't gone through", "payment_not_captured", 409)
    p.status, p.gateway_payment_id, p.method = "captured", gp.id, gp.method
    p.raw, p.verified_at, p.verified_via, p.failure_reason = gp.raw, utcnow(), via, None
    if p.order_id:
        _apply_to_order(db, p, db.get(User, p.user_id))
    else:
        _apply_to_membership(db, p)
    audit_service.record(db, "payment.captured", user_id=p.user_id, entity_type="payment", entity_id=p.id,
                         new_values={"amount": _s(p.amount), "via": via, "gateway_payment_id": gp.id})
    db.commit()
    return p


def verify(db: Session, user: User, gateway_order_id: str, payment_id: str, signature: str) -> dict:
    p = db.execute(select(Payment).where(Payment.gateway_order_id == gateway_order_id)).scalar_one_or_none()
    if p is None or p.user_id != user.id:
        raise NotFound("Payment not found")
    gw = get_gateway()
    if not gw.verify_checkout(gateway_order_id, payment_id, signature):
        audit_service.record(db, "payment.bad_signature", user_id=user.id, entity_type="payment", entity_id=p.id)
        db.commit()
        raise AppError("We couldn't verify this payment", "bad_signature", 400)
    gp = gw.fetch_payment(payment_id)  # ask the gateway; never trust the browser's account of it
    p = _mark_captured(db, p.id, gp, "checkout")
    return {"status": "paid", "order_id": p.order_id, "membership_id": p.customer_membership_id}


def report_failure(db: Session, user: User, gateway_order_id: str, reason: str | None, payment_id: str | None) -> dict:
    """The customer's checkout said the payment failed. Informational only: it can never mark anything paid."""
    p = db.execute(select(Payment).where(Payment.gateway_order_id == gateway_order_id).with_for_update()).scalar_one_or_none()
    if p is None or p.user_id != user.id:
        raise NotFound("Payment not found")
    if p.status == "created":
        p.status, p.failure_reason = "failed", (reason or "Payment failed")[:255]
        if payment_id and not db.execute(select(Payment.id).where(Payment.gateway_payment_id == payment_id)).first():
            p.gateway_payment_id = payment_id[:64]
        if p.order_id:
            o = order_service.lock_order(db, p.order_id)
            if o.status == "pending" and o.payment_status == "pending":
                o.payment_status = "failed"
    db.commit()
    return {"status": p.status}


def fake_checkout(db: Session, user: User, gateway_order_id: str, outcome: str, method: str) -> dict:
    """Development/test stand-in for Razorpay's checkout window. Unavailable with the real gateway."""
    gw = get_gateway()
    if gw.name != "fake":
        raise NotFound("Not found")
    p = db.execute(select(Payment).where(Payment.gateway_order_id == gateway_order_id)).scalar_one_or_none()
    if p is None or p.user_id != user.id:
        raise NotFound("Payment not found")
    pid, sig = gw.make_payment(gateway_order_id, to_paise(p.amount), method, outcome == "success")
    if outcome == "success":
        return {"razorpay_order_id": gateway_order_id, "razorpay_payment_id": pid, "razorpay_signature": sig}
    return {"error": {"code": "BAD_REQUEST_ERROR", "description": "Payment declined by the bank",
                      "metadata": {"order_id": gateway_order_id, "payment_id": pid}}}


# ------------------------------------------------------------------ webhooks
def handle_webhook(db: Session, body: bytes, signature: str | None, event_id: str | None) -> dict:
    gw = get_gateway()
    if not gw.verify_webhook(body, signature):
        raise AppError("Invalid signature", "bad_signature", 400)
    payload = json.loads(body)
    event = payload.get("event", "")
    import hashlib  # noqa: PLC0415
    eid = (event_id or payload.get("id") or hashlib.sha256(body).hexdigest())[:80]
    ev = PaymentWebhookEvent(event_id=eid, event_type=event[:60], payload=payload)
    db.add(ev)
    try:
        db.flush()
    except IntegrityError:
        db.rollback()
        return {"status": "duplicate"}
    result = "ignored"
    try:
        if event in ("payment.captured", "order.paid"):
            ent = payload["payload"]["payment"]["entity"]
            p = db.execute(select(Payment).where(Payment.gateway_order_id == ent.get("order_id"))).scalar_one_or_none()
            if p is not None:
                db.commit()  # keep the event row even if confirming fails
                _mark_captured(db, p.id, GatewayPayment(ent["id"], ent["order_id"], int(ent["amount"]), ent.get("status", "captured"),
                                                        ent.get("method"), ent), "webhook")
                result = "captured"
        elif event == "payment.failed":
            ent = payload["payload"]["payment"]["entity"]
            p = db.execute(select(Payment).where(Payment.gateway_order_id == ent.get("order_id")).with_for_update()).scalar_one_or_none()
            if p is not None and p.status == "created":
                p.status = "failed"
                p.failure_reason = (ent.get("error_description") or "Payment failed")[:255]
                if p.order_id:
                    o = order_service.lock_order(db, p.order_id)
                    if o.status == "pending" and o.payment_status == "pending":
                        o.payment_status = "failed"
                result = "failed"
        elif event.startswith("refund."):
            ent = payload["payload"]["refund"]["entity"]
            r = db.execute(select(Refund).where(Refund.gateway_refund_id == ent.get("id")).with_for_update()).unique().scalar_one_or_none()
            if r is not None and r.status == "pending":
                r.status = "processed" if event == "refund.processed" else ("failed" if event == "refund.failed" else r.status)
                r.processed_at = utcnow() if r.status == "processed" else None
                result = f"refund {r.status}"
    except AppError as e:
        db.rollback()
        result = f"error: {e.message}"
    ev = db.execute(select(PaymentWebhookEvent).where(PaymentWebhookEvent.event_id == eid)).scalar_one_or_none()
    if ev is None:
        ev = PaymentWebhookEvent(event_id=eid, event_type=event[:60], payload=payload)
        db.add(ev)
    ev.processed_at, ev.result = utcnow(), result[:255]
    db.commit()
    return {"status": "ok", "result": result}


# ------------------------------------------------------------------ cash on delivery, refunds
def record_cod_collection(db: Session, o: Order, actor: User) -> None:
    db.add(Payment(order_id=o.id, user_id=o.user_id, gateway="cod", method="cash", amount=o.grand_total, status="captured",
                   verified_at=utcnow(), verified_via="staff", reference=f"Collected by {actor.full_name}"))
    o.amount_paid, o.payment_status = o.grand_total, "paid"


def refund_order(db: Session, o: Order, amount: D, reason: str, actor: User | None, *, method: str | None, reference: str | None,
                 commit: bool = True, return_id: int | None = None, full_status: str | None = "refunded") -> Refund:
    """Refund money on an order: back through the gateway for online payments, or recorded as paid out
    (cash / UPI / bank transfer) for cash-on-delivery orders. Never more than was paid and not yet refunded."""
    amount = D(amount).quantize(D("0.01"))
    left = D(o.amount_paid) - D(o.amount_refunded)
    if amount <= 0 or amount > left:
        raise FieldErrors({"amount": f"Between ₹0.01 and ₹{left:,.2f}" if left > 0 else "Nothing left to refund"})
    payments = db.execute(select(Payment).where(Payment.order_id == o.id, Payment.status == "captured").order_by(Payment.id)).scalars().all()
    if not payments:
        raise AppError("No payment was received for this order", "nothing_paid", 409)
    p = payments[-1]
    if p.gateway in ("razorpay", "fake"):
        gr = get_gateway().refund(p.gateway_payment_id, to_paise(amount), {"order_number": o.order_number, "reason": reason[:100]})
        r = Refund(payment_id=p.id, order_id=o.id, return_id=return_id, amount=amount, gateway_refund_id=gr.id, method="gateway",
                   status="processed" if gr.status == "processed" else "pending", reason=reason[:255],
                   created_by=actor.id if actor else None, processed_at=utcnow() if gr.status == "processed" else None)
    else:
        if method not in ("cash", "upi", "bank_transfer"):
            raise FieldErrors({"method": "How was the money paid back? (cash, UPI or bank transfer)"})
        if method != "cash" and not (reference or "").strip():
            raise FieldErrors({"reference": "Add the UPI / bank reference"})
        r = Refund(payment_id=p.id, order_id=o.id, return_id=return_id, amount=amount, method=method, reference=(reference or "").strip() or None,
                   status="processed", reason=reason[:255], created_by=actor.id if actor else None, processed_at=utcnow())
    db.add(r)
    o.amount_refunded = D(o.amount_refunded) + amount
    full = D(o.amount_refunded) >= D(o.amount_paid)
    o.payment_status = "refunded" if full else "partially_refunded"
    if full:
        o.needs_attention = None
        if full_status and o.status in ("delivered", "returned"):
            order_service._history(o, full_status, "staff" if actor else "system", actor, reason[:255])
            o.status = full_status
    from app.services import notification_service  # noqa: PLC0415
    notification_service.order_event(db, "refund_processed", o, amount=notification_service.money(amount),
                                     method="to your original payment method" if r.method == "gateway" else
                                     {"cash": "cash", "upi": "UPI", "bank_transfer": "bank transfer"}[r.method])
    audit_service.record(db, "order.refunded", user_id=actor.id if actor else None, entity_type="order", entity_id=o.id,
                         new_values={"amount": _s(amount), "method": r.method, "reason": reason})
    db.flush()
    if commit:
        db.commit()
    return r


def staff_refund(db: Session, order_id: int, data, actor: User) -> Order:
    o = order_service.lock_order(db, order_id)
    refund_order(db, o, data.amount, data.reason, actor, method=data.method, reference=data.reference)
    return o


def admin_payments(db: Session, params: PageParams, status: str | None, gateway: str | None, q: str | None) -> dict:
    stmt = select(Payment, Order.order_number, CustomerMembership.number, User.full_name, User.email) \
        .outerjoin(Order, Order.id == Payment.order_id).outerjoin(CustomerMembership, CustomerMembership.id == Payment.customer_membership_id) \
        .join(User, User.id == Payment.user_id)
    if status:
        stmt = stmt.where(Payment.status == status)
    if gateway:
        stmt = stmt.where(Payment.gateway == gateway)
    if q:
        t = like_term(q)
        stmt = stmt.where(or_(Order.order_number.like(t), CustomerMembership.number.like(t), Payment.gateway_payment_id.like(t),
                              Payment.gateway_order_id.like(t), User.email.like(t), User.full_name.like(t)))
    if q:
        total = db.execute(select(func.count()).select_from(stmt.with_only_columns(Payment.id).order_by(None).subquery())).scalar_one()
    else:   # no search: count the payments alone, without the joins
        cnt = select(func.count()).select_from(Payment)
        if status:
            cnt = cnt.where(Payment.status == status)
        if gateway:
            cnt = cnt.where(Payment.gateway == gateway)
        total = db.execute(cnt).scalar_one()
    rows = db.execute(stmt.order_by(Payment.id.desc()).limit(params.page_size).offset((params.page - 1) * params.page_size)).all()
    return {"items": [{"id": p.id, "for": num or mnum, "kind": "order" if p.order_id else "membership", "order_id": p.order_id,
                       "customer": {"name": name, "email": email}, "gateway": p.gateway, "method": p.method, "status": p.status,
                       "amount": _s(p.amount), "gateway_payment_id": p.gateway_payment_id, "failure_reason": p.failure_reason,
                       "verified_via": p.verified_via, "at": (p.verified_at or p.created_at).isoformat()} for p, num, mnum, name, email in rows],
            "total": total, "page": params.page, "page_size": params.page_size, "pages": (total + params.page_size - 1) // params.page_size if total else 0}


def customer_payments(db: Session, user: User, params: PageParams) -> dict:
    """The customer's own payment history (orders and memberships), newest first, with refunds."""
    stmt = select(Payment, Order.order_number, CustomerMembership.number).outerjoin(Order, Order.id == Payment.order_id) \
        .outerjoin(CustomerMembership, CustomerMembership.id == Payment.customer_membership_id) \
        .where(Payment.user_id == user.id, Payment.status != "created")
    total = db.execute(select(func.count()).select_from(Payment).where(Payment.user_id == user.id, Payment.status != "created")).scalar_one()
    rows = db.execute(stmt.order_by(Payment.id.desc()).limit(params.page_size).offset((params.page - 1) * params.page_size)).all()
    refunds = {}
    if rows:
        for r in db.execute(select(Refund).where(Refund.payment_id.in_([p.id for p, *_ in rows]))).unique().scalars():
            refunds.setdefault(r.payment_id, []).append({"amount": _s(r.amount), "status": r.status, "at": r.created_at.isoformat()})
    return {"items": [{"id": p.id, "for": num or mnum, "kind": "order" if p.order_id else "membership", "order_id": p.order_id,
                       "method": p.method, "gateway": p.gateway, "status": p.status, "amount": _s(p.amount),
                       "reference": p.gateway_payment_id or p.reference, "failure_reason": p.failure_reason,
                       "at": (p.verified_at or p.created_at).isoformat(), "refunds": refunds.get(p.id, [])} for p, num, mnum in rows],
            "total": total, "page": params.page, "page_size": params.page_size,
            "pages": (total + params.page_size - 1) // params.page_size if total else 0}

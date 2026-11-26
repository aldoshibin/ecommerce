"""Delivery methods, PIN-code serviceability, delivery partners, shipments and the shipping report.

A home-delivery order is shipped by recording the delivery partner and tracking number; later delivery
updates (in transit, out for delivery, delivered, returned to origin) move the order along with them.
"""
import re
from datetime import date, datetime, time, timedelta
from decimal import Decimal

from sqlalchemy import func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.clock import store_today
from app.core.exceptions import AppError, FieldErrors, NotFound
from app.models.base import utcnow
from app.models.fulfilment import DeliveryPartner, ServiceablePincode, Shipment, ShipmentEvent, ShippingMethod
from app.models.order import Order
from app.models.user import User
from app.schemas.common import PageParams, like_term, paginate
from app.services import audit_service
from app.services.settings_service import get_setting

D = Decimal
PIN_RE = re.compile(r"^[1-9]\d{5}$")
EVENT_LABEL = {"shipped": "Shipped", "in_transit": "In transit", "out_for_delivery": "Out for delivery", "failed_attempt": "Delivery attempt failed",
               "delivered": "Delivered", "returned_to_origin": "Returned to sender"}
NEXT_EVENTS = {"shipped": ("in_transit", "out_for_delivery", "failed_attempt", "delivered", "returned_to_origin"),
               "in_transit": ("in_transit", "out_for_delivery", "failed_attempt", "delivered", "returned_to_origin"),
               "out_for_delivery": ("delivered", "failed_attempt", "returned_to_origin"),
               "failed_attempt": ("in_transit", "out_for_delivery", "delivered", "returned_to_origin")}


def _s(v):
    return None if v is None else format(D(v).quantize(D("0.01")), "f")


# ------------------------------------------------------------------ delivery methods
def method_out(m: ShippingMethod) -> dict:
    return {"id": m.id, "code": m.code, "name": m.name, "description": m.description, "charge": _s(m.charge),
            "free_above": _s(m.free_above), "days_min": m.days_min, "days_max": m.days_max, "cod_allowed": m.cod_allowed,
            "is_active": m.is_active, "is_default": m.is_default, "sort_order": m.sort_order}


def active_methods(db: Session) -> list[ShippingMethod]:
    return list(db.execute(select(ShippingMethod).where(ShippingMethod.is_active.is_(True))
                           .order_by(ShippingMethod.is_default.desc(), ShippingMethod.sort_order, ShippingMethod.id)).scalars())


def resolve_method(db: Session, method_id: int | None) -> ShippingMethod | None:
    """The chosen active method, or the default one when none is chosen. None if the choice isn't available."""
    methods = active_methods(db)
    if method_id is None:
        return methods[0] if methods else None
    return next((m for m in methods if m.id == method_id), None)


def list_methods(db: Session) -> list[dict]:
    return [method_out(m) for m in db.execute(select(ShippingMethod).order_by(ShippingMethod.sort_order, ShippingMethod.id)).scalars()]


def _code(name: str) -> str:
    return re.sub(r"[^a-z0-9]+", "_", name.lower()).strip("_")[:30] or "method"


def save_method(db: Session, method_id: int | None, data, actor: User) -> dict:
    if method_id is None:
        m = ShippingMethod(code=_code(data.name))
        n, base = 1, m.code
        while db.execute(select(ShippingMethod.id).where(ShippingMethod.code == m.code)).first():
            n += 1
            m.code = f"{base[:26]}_{n}"
        db.add(m)
    else:
        m = db.get(ShippingMethod, method_id)
        if m is None:
            raise NotFound("Delivery method not found")
    old = method_out(m) if method_id else None
    m.name, m.description, m.charge = data.name.strip(), (data.description or "").strip() or None, data.charge
    m.free_above = data.free_above if data.free_above and data.free_above > 0 else None
    m.days_min, m.days_max, m.cod_allowed, m.is_active, m.sort_order = data.days_min, data.days_max, data.cod_allowed, data.is_active, data.sort_order
    if data.is_default:
        for other in db.execute(select(ShippingMethod).where(ShippingMethod.is_default.is_(True))).scalars():
            other.is_default = False
        m.is_default = True
    elif m.is_default and not data.is_default:
        m.is_default = False
    if m.is_default and not m.is_active:
        raise FieldErrors({"is_active": "The default method must be active"})
    db.flush()
    if not db.execute(select(ShippingMethod.id).where(ShippingMethod.is_active.is_(True))).first() \
            and not get_setting(db, "shipping", "pickup_enabled"):
        raise FieldErrors({"is_active": "Keep at least one delivery method active, or turn on store pickup"})
    audit_service.record(db, "shipping.method_saved", user_id=actor.id, entity_type="shipping_method", entity_id=m.id,
                         old_values=old, new_values=method_out(m))
    db.commit()
    return method_out(m)


def delete_method(db: Session, method_id: int, actor: User) -> None:
    m = db.get(ShippingMethod, method_id)
    if m is None:
        raise NotFound("Delivery method not found")
    if db.execute(select(Order.id).where(Order.delivery_method_id == m.id)).first():
        raise AppError("This method has been used on orders. Switch it off instead.", "in_use", 409)
    db.delete(m)
    audit_service.record(db, "shipping.method_deleted", user_id=actor.id, entity_type="shipping_method", entity_id=method_id,
                         old_values={"name": m.name})
    db.commit()


# ------------------------------------------------------------------ PIN codes
def pincode_check(db: Session, pincode: str | None, method: ShippingMethod | None = None) -> dict:
    """Can we deliver there, is cash on delivery possible, and how long does it take."""
    pincode = (pincode or "").strip()
    if not PIN_RE.match(pincode):
        return {"pincode": pincode, "serviceable": False, "cod_available": False, "message": "Enter a valid 6-digit PIN code"}
    extra, cod, city = 0, True, None
    if get_setting(db, "shipping", "restrict_to_pincodes"):
        row = db.execute(select(ServiceablePincode).where(ServiceablePincode.pincode == pincode,
                                                          ServiceablePincode.is_active.is_(True))).scalar_one_or_none()
        if row is None:
            return {"pincode": pincode, "serviceable": False, "cod_available": False,
                    "message": f"Sorry, we don't deliver to {pincode} yet"}
        extra, cod, city = row.extra_days, row.cod_available, row.city
    out = {"pincode": pincode, "serviceable": True, "cod_available": cod, "city": city, "extra_days": extra}
    if method is not None:
        out["cod_available"] = cod and method.cod_allowed
        out["days_min"], out["days_max"] = method.days_min + extra, method.days_max + extra
        out["message"] = f"Delivery in {out['days_min']}–{out['days_max']} days" if out["days_min"] != out["days_max"] \
            else f"Delivery in {out['days_min']} day{'s' if out['days_min'] != 1 else ''}"
    return out


def pincode_out(p: ServiceablePincode) -> dict:
    return {"id": p.id, "pincode": p.pincode, "city": p.city, "state_code": p.state_code, "cod_available": p.cod_available,
            "extra_days": p.extra_days, "is_active": p.is_active}


def list_pincodes(db: Session, params: PageParams, q: str | None) -> dict:
    stmt = select(ServiceablePincode)
    if q:
        t = like_term(q)
        stmt = stmt.where(or_(ServiceablePincode.pincode.like(t), ServiceablePincode.city.like(t)))
    return paginate(db, stmt.order_by(ServiceablePincode.pincode), params, pincode_out)


def save_pincodes(db: Session, rows: list, actor: User) -> dict:
    """Add or update PIN codes (one at a time or pasted in bulk)."""
    added = updated = 0
    for r in rows:
        if not PIN_RE.match(r.pincode):
            raise FieldErrors({"pincode": f"{r.pincode} isn't a valid PIN code"})
        p = db.execute(select(ServiceablePincode).where(ServiceablePincode.pincode == r.pincode)).scalar_one_or_none()
        if p is None:
            p = ServiceablePincode(pincode=r.pincode)
            db.add(p)
            added += 1
        else:
            updated += 1
        p.city, p.state_code, p.cod_available, p.extra_days, p.is_active = r.city, r.state_code, r.cod_available, r.extra_days, r.is_active
    audit_service.record(db, "shipping.pincodes_saved", user_id=actor.id, entity_type="pincode", entity_id=None,
                         new_values={"added": added, "updated": updated})
    db.commit()
    return {"added": added, "updated": updated}


def delete_pincode(db: Session, pin_id: int, actor: User) -> None:
    p = db.get(ServiceablePincode, pin_id)
    if p is None:
        raise NotFound("PIN code not found")
    db.delete(p)
    audit_service.record(db, "shipping.pincode_deleted", user_id=actor.id, entity_type="pincode", entity_id=pin_id, old_values={"pincode": p.pincode})
    db.commit()


# ------------------------------------------------------------------ delivery partners
def partner_out(p: DeliveryPartner, shipments: int | None = None) -> dict:
    d = {"id": p.id, "name": p.name, "contact_phone": p.contact_phone, "contact_email": p.contact_email, "tracking_url": p.tracking_url,
         "notes": p.notes, "is_active": p.is_active}
    if shipments is not None:
        d["shipments"] = shipments
    return d


def list_partners(db: Session, active_only: bool = False) -> list[dict]:
    counts = dict(db.execute(select(Shipment.partner_id, func.count()).group_by(Shipment.partner_id)).all())
    stmt = select(DeliveryPartner).order_by(DeliveryPartner.name)
    if active_only:
        stmt = stmt.where(DeliveryPartner.is_active.is_(True))
    return [partner_out(p, counts.get(p.id, 0)) for p in db.execute(stmt).scalars()]


def save_partner(db: Session, partner_id: int | None, data, actor: User) -> dict:
    p = DeliveryPartner() if partner_id is None else db.get(DeliveryPartner, partner_id)
    if p is None:
        raise NotFound("Delivery partner not found")
    if partner_id is None:
        db.add(p)
    p.name, p.contact_phone, p.contact_email = data.name.strip(), data.contact_phone, data.contact_email
    p.tracking_url, p.notes, p.is_active = data.tracking_url, data.notes, data.is_active
    try:
        db.flush()
    except IntegrityError:
        db.rollback()
        raise FieldErrors({"name": "A delivery partner with this name already exists"}) from None
    audit_service.record(db, "shipping.partner_saved", user_id=actor.id, entity_type="delivery_partner", entity_id=p.id, new_values=partner_out(p))
    db.commit()
    return partner_out(p)


def delete_partner(db: Session, partner_id: int, actor: User) -> None:
    p = db.get(DeliveryPartner, partner_id)
    if p is None:
        raise NotFound("Delivery partner not found")
    if db.execute(select(Shipment.id).where(Shipment.partner_id == p.id)).first():
        raise AppError("This partner has shipments. Switch it off instead.", "in_use", 409)
    db.delete(p)
    audit_service.record(db, "shipping.partner_deleted", user_id=actor.id, entity_type="delivery_partner", entity_id=partner_id, old_values={"name": p.name})
    db.commit()


# ------------------------------------------------------------------ shipments
def shipment_out(sh: Shipment | None, staff: bool = False) -> dict | None:
    if sh is None:
        return None
    d = {"id": sh.id, "partner": sh.partner_name, "tracking_number": sh.tracking_number, "tracking_url": sh.tracking_url,
         "status": sh.status, "status_label": EVENT_LABEL[sh.status], "shipped_at": sh.shipped_at.isoformat(),
         "expected_by": sh.expected_by.isoformat() if sh.expected_by else None,
         "delivered_at": sh.delivered_at.isoformat() if sh.delivered_at else None,
         "events": [{"status": e.status, "label": EVENT_LABEL[e.status], "location": e.location, "note": e.note,
                     "at": e.happened_at.isoformat()} for e in sh.events]}
    if staff:
        d["partner_id"] = sh.partner_id
        d["next_events"] = [{"code": c, "label": EVENT_LABEL[c]} for c in NEXT_EVENTS.get(sh.status, ())]
    return d


def shipment_for(db: Session, order_id: int) -> Shipment | None:
    return db.execute(select(Shipment).where(Shipment.order_id == order_id)).scalar_one_or_none()


def ship(db: Session, order_id: int, data, actor: User, client) -> Order:
    """Hand a packed home-delivery order to a delivery partner."""
    from app.services import invoice_service, order_service  # noqa: PLC0415

    o = order_service.lock_order(db, order_id)
    if o.shipping_method != "delivery":
        raise AppError("Store pickup orders aren't shipped. Mark them collected instead.", "not_delivery", 409)
    if o.status != "packed":
        raise AppError(f"Only packed orders can be shipped (this one is {order_service.LABEL[o.status].lower()})", "invalid_transition", 409)
    partner = db.get(DeliveryPartner, data.partner_id)
    if partner is None or not partner.is_active:
        raise FieldErrors({"partner_id": "Choose an active delivery partner"})
    tracking = data.tracking_number.strip()
    if data.expected_by and data.expected_by < store_today():
        raise FieldErrors({"expected_by": "Can't be in the past"})
    url = partner.tracking_url.replace("{tracking}", tracking) if partner.tracking_url else None
    now = utcnow()
    sh = Shipment(order_id=o.id, partner_id=partner.id, partner_name=partner.name, tracking_number=tracking, tracking_url=url,
                  status="shipped", shipped_at=now, expected_by=data.expected_by, created_by=actor.id)
    sh.events.append(ShipmentEvent(status="shipped", note=data.note, happened_at=now, created_by=actor.id))
    db.add(sh)
    order_service._history(o, "shipped", "staff", actor, f"{partner.name} · {tracking}" + (f" — {data.note}" if data.note else ""))
    o.status = "shipped"
    db.flush()
    if invoice_service.due_on(db, o, "shipped"):
        invoice_service.issue_invoice(db, o, actor)
    from app.services import notification_service  # noqa: PLC0415
    notification_service.order_event(db, "order_shipped", o, partner=partner.name, tracking=tracking, tracking_url=url or "")
    audit_service.record(db, "order.shipped", user_id=actor.id, entity_type="order", entity_id=o.id,
                         new_values={"partner": partner.name, "tracking": tracking}, client=client)
    db.commit()
    return o


def add_event(db: Session, order_id: int, data, actor: User, client) -> Order:
    """A delivery update from the partner. Out for delivery, delivered and returned-to-sender move the order too."""
    from app.services import order_service  # noqa: PLC0415

    o = order_service.lock_order(db, order_id)
    sh = db.execute(select(Shipment).where(Shipment.order_id == o.id).with_for_update()).scalar_one_or_none()
    if sh is None:
        raise AppError("This order hasn't been shipped", "not_shipped", 409)
    if data.status not in NEXT_EVENTS.get(sh.status, ()):
        raise AppError(f"A shipment that is {EVENT_LABEL[sh.status].lower()} can't become {EVENT_LABEL[data.status].lower()}",
                       "invalid_transition", 409)
    at = data.happened_at or utcnow()
    if at > utcnow() + timedelta(minutes=5) or at < sh.shipped_at:
        raise FieldErrors({"happened_at": "Must be between shipping and now"})
    note = (data.note or "").strip() or None
    sh.events.append(ShipmentEvent(status=data.status, location=(data.location or "").strip() or None, note=note,
                                   happened_at=at, created_by=actor.id))
    sh.status = data.status
    label = EVENT_LABEL[data.status] + (f" ({data.location})" if data.location else "")
    if data.status == "out_for_delivery" and o.status == "shipped":
        order_service._history(o, "out_for_delivery", "staff", actor, note or label)
        o.status = "out_for_delivery"
    elif data.status == "delivered":
        sh.delivered_at = at
        order_service.mark_delivered(db, o, actor, note or f"Delivered by {sh.partner_name}", at=at)
    elif data.status == "returned_to_origin":
        order_service.cancel(db, o, actor_type="staff", actor=actor, reason=f"Returned to sender by {sh.partner_name}" + (f": {note}" if note else ""),
                             client=client, force=True)
    else:
        order_service._history(o, o.status, "staff", actor, f"{label}" + (f" — {note}" if note else ""))
    audit_service.record(db, "shipment.updated", user_id=actor.id, entity_type="order", entity_id=o.id,
                         new_values={"status": data.status, "location": data.location, "note": note}, client=client)
    db.commit()
    return o


def list_shipments(db: Session, params: PageParams, *, q=None, status=None, partner_id=None) -> dict:
    stmt = select(Shipment, Order.order_number, Order.contact, Order.shipping_address).join(Order, Order.id == Shipment.order_id)
    if q:
        t = like_term(q)
        stmt = stmt.where(or_(Shipment.tracking_number.like(t), Order.order_number.like(t)))
    if status:
        stmt = stmt.where(Shipment.status == status)
    if partner_id:
        stmt = stmt.where(Shipment.partner_id == partner_id)
    total = db.execute(select(func.count()).select_from(stmt.with_only_columns(Shipment.id).order_by(None).subquery())).scalar_one()
    rows = db.execute(stmt.order_by(Shipment.shipped_at.desc(), Shipment.id.desc()).limit(params.page_size)
                      .offset((params.page - 1) * params.page_size)).all()
    today = store_today()
    items = []
    for sh, number, contact, addr in rows:
        late = sh.status not in ("delivered", "returned_to_origin") and sh.expected_by is not None and sh.expected_by < today
        items.append({**shipment_out(sh), "order_id": sh.order_id, "order_number": number, "customer": contact.get("name"),
                      "city": (addr or {}).get("city"), "pincode": (addr or {}).get("pincode"), "late": late})
    return {"items": items, "total": total, "page": params.page, "page_size": params.page_size,
            "pages": (total + params.page_size - 1) // params.page_size if total else 0}


def _utc_bounds(d_from: date, d_to: date) -> tuple[datetime, datetime]:
    ist = timedelta(hours=5, minutes=30)
    return datetime.combine(d_from, time.min) - ist, datetime.combine(d_to, time.min) - ist + timedelta(days=1)


def report(db: Session, d_from: date, d_to: date) -> dict:
    """Shipping report for store calendar days d_from…d_to: shipments by partner and status, delivery times,
    late deliveries and delivery charges collected."""
    if d_to < d_from:
        raise FieldErrors({"date_to": "Must be on or after the start date"})
    if (d_to - d_from).days > 366:
        raise FieldErrors({"date_from": "At most one year at a time"})
    start, end = _utc_bounds(d_from, d_to)
    shipments = list(db.execute(select(Shipment).where(Shipment.shipped_at >= start, Shipment.shipped_at < end)).scalars())
    by_partner: dict[str, dict] = {}
    by_status: dict[str, int] = {}
    days_all = []
    late_total = 0
    for sh in shipments:
        b = by_partner.setdefault(sh.partner_name, {"partner": sh.partner_name, "shipped": 0, "delivered": 0, "returned_to_origin": 0,
                                                    "in_progress": 0, "late": 0, "_days": []})
        b["shipped"] += 1
        by_status[sh.status] = by_status.get(sh.status, 0) + 1
        if sh.status == "delivered":
            b["delivered"] += 1
            days = (sh.delivered_at - sh.shipped_at).total_seconds() / 86400
            b["_days"].append(days)
            days_all.append(days)
            late = sh.expected_by is not None and (sh.delivered_at + timedelta(hours=5, minutes=30)).date() > sh.expected_by
        elif sh.status == "returned_to_origin":
            b["returned_to_origin"] += 1
            late = False
        else:
            b["in_progress"] += 1
            late = sh.expected_by is not None and sh.expected_by < store_today()
        if late:
            b["late"] += 1
            late_total += 1
    partners = []
    for b in sorted(by_partner.values(), key=lambda x: -x["shipped"]):
        d = b.pop("_days")
        b["avg_days_to_deliver"] = round(sum(d) / len(d), 1) if d else None
        partners.append(b)
    charges = db.execute(select(func.count(), func.coalesce(func.sum(Order.shipping_charge), 0), func.coalesce(func.sum(Order.shipping_discount), 0),
                                func.coalesce(func.sum(Order.shipping_total), 0))
                         .where(Order.placed_at >= start, Order.placed_at < end, Order.status != "cancelled",
                                Order.shipping_method == "delivery", Order.status != "pending")).one()
    by_method = [{"method": name or "—", "orders": n, "collected": _s(total)} for name, n, total in db.execute(
        select(Order.delivery_method_name, func.count(), func.coalesce(func.sum(Order.shipping_total), 0))
        .where(Order.placed_at >= start, Order.placed_at < end, Order.status.notin_(("cancelled", "pending")), Order.shipping_method == "delivery")
        .group_by(Order.delivery_method_name).order_by(func.count().desc())).all()]
    pickups = db.execute(select(func.count()).select_from(Order).where(Order.placed_at >= start, Order.placed_at < end,
                                                                       Order.status.notin_(("cancelled", "pending")),
                                                                       Order.shipping_method == "pickup")).scalar_one()
    return {"date_from": d_from.isoformat(), "date_to": d_to.isoformat(),
            "shipments": len(shipments), "by_status": by_status, "late": late_total,
            "avg_days_to_deliver": round(sum(days_all) / len(days_all), 1) if days_all else None,
            "partners": partners, "delivery_orders": charges[0], "pickup_orders": pickups,
            "charges": {"charged": _s(charges[1]), "waived": _s(charges[2]), "collected": _s(charges[3])}, "by_method": by_method}

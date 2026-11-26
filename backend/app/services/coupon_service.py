"""Vouchers: admin CRUD, customer-facing validation and (for Phase 8 checkout) atomic redemption.

Validation is split in two:
- here, the *who/when* rules that need the database: exists, active, dates (IST), usage limits,
  first order, members only, plan restriction;
- in the pricing engine, the *value* rules that need the cart: eligible items, minimum purchase,
  discount maths and stacking with membership.
"""
from dataclasses import dataclass
from datetime import date
from decimal import Decimal

from sqlalchemy import func, or_, select, update
from sqlalchemy.orm import Session

from app.core.clock import store_today
from app.core.deps import ClientInfo
from app.core.exceptions import Conflict, FieldErrors, NotFound
from app.models.base import utcnow
from app.models.catalog import Category, Product
from app.models.coupon import Coupon, CouponUsage
from app.models.membership import CustomerMembership, MembershipPlan
from app.models.user import User
from app.pricing.engine import VoucherIn
from app.schemas.common import PageParams, like_term, paginate
from app.schemas.coupon import CouponIn, normalise_code, rule_errors
from app.services import audit_service, customer_stats

ZERO = Decimal("0.00")


def _s(v):
    return None if v is None else format(Decimal(v).quantize(Decimal("0.01")), "f")


def _live():
    return select(Coupon).where(Coupon.deleted_at.is_(None))


def status_of(c: Coupon, today: date | None = None) -> str:
    today = today or store_today()
    if not c.is_active:
        return "inactive"
    if c.expires_on and c.expires_on < today:
        return "expired"
    if c.starts_on and c.starts_on > today:
        return "scheduled"
    if c.usage_limit_total is not None and c.used_count >= c.usage_limit_total:
        return "used_up"
    return "active"


def _usage_totals(db: Session, ids: list[int]) -> dict[int, tuple[int, Decimal]]:
    if not ids:
        return {}
    rows = db.execute(select(CouponUsage.coupon_id, func.count(), func.coalesce(func.sum(CouponUsage.discount_amount), 0))
                      .where(CouponUsage.coupon_id.in_(ids), CouponUsage.reversed_at.is_(None))
                      .group_by(CouponUsage.coupon_id)).all()
    return {r[0]: (r[1], Decimal(r[2])) for r in rows}


def summary(c: Coupon) -> str:
    """One line a customer understands, e.g. "10% off up to ₹200 on orders over ₹999"."""
    if c.discount_type == "percentage":
        s = f"{Decimal(c.discount_value).normalize():f}% off"
        if c.max_discount:
            s += f" up to ₹{c.max_discount:,.0f}" if c.max_discount == c.max_discount.to_integral() else f" up to ₹{c.max_discount:,.2f}"
    elif c.discount_type == "fixed":
        s = f"₹{c.discount_value:,.0f} off" if c.discount_value == c.discount_value.to_integral() else f"₹{c.discount_value:,.2f} off"
    else:
        s = "Free shipping"
    if c.min_purchase:
        s += f" on orders of ₹{c.min_purchase:,.0f} or more"
    return s


def coupon_out(c: Coupon, usage: tuple[int, Decimal] | None = None) -> dict:
    uses, given = usage or (0, ZERO)
    return {
        "id": c.id, "code": c.code, "description": c.description, "summary": summary(c),
        "discount_type": c.discount_type, "discount_value": _s(c.discount_value),
        "max_discount": _s(c.max_discount), "min_purchase": _s(c.min_purchase),
        "starts_on": c.starts_on.isoformat() if c.starts_on else None, "expires_on": c.expires_on.isoformat() if c.expires_on else None,
        "usage_limit_total": c.usage_limit_total, "usage_limit_per_customer": c.usage_limit_per_customer, "used_count": c.used_count,
        "first_order_only": c.first_order_only, "members_only": c.members_only,
        "combinable_with_membership": c.combinable_with_membership, "is_active": c.is_active,
        "show_to_customers": c.show_to_customers, "status": status_of(c),
        "products": [{"id": p.id, "name": p.name} for p in c.products],
        "categories": [{"id": x.id, "name": x.name, "parent_id": x.parent_id} for x in c.categories],
        "plans": [{"id": p.id, "name": p.name} for p in c.plans],
        "stats": {"redemptions": uses, "discount_given": _s(given)},
        "created_at": c.created_at.isoformat() if c.created_at else None,
    }


def coupon_detail(db: Session, c: Coupon) -> dict:
    out = coupon_out(c, _usage_totals(db, [c.id]).get(c.id))
    rows = db.execute(select(CouponUsage, User).join(User, User.id == CouponUsage.user_id)
                      .where(CouponUsage.coupon_id == c.id).order_by(CouponUsage.used_at.desc()).limit(50)).all()
    out["recent_usage"] = [{"id": u.id, "customer": {"id": usr.id, "name": usr.full_name, "email": usr.email},
                            "order_number": u.order_number, "discount_amount": _s(u.discount_amount),
                            "used_at": u.used_at.isoformat(), "reversed": u.reversed_at is not None} for u, usr in rows]
    return out


# ------------------------------------------------------------------ admin
def list_coupons(db: Session, params: PageParams, q: str | None, status: str | None) -> dict:
    stmt = _live()
    if q:
        t = like_term(q)
        stmt = stmt.where(or_(Coupon.code.like(t), Coupon.description.like(t)))
    today = store_today()
    if status == "inactive":
        stmt = stmt.where(Coupon.is_active.is_(False))
    elif status == "expired":
        stmt = stmt.where(Coupon.is_active.is_(True), Coupon.expires_on < today)
    elif status == "scheduled":
        stmt = stmt.where(Coupon.is_active.is_(True), Coupon.starts_on > today)
    elif status in ("active", "used_up"):
        live = [Coupon.is_active.is_(True), or_(Coupon.expires_on.is_(None), Coupon.expires_on >= today),
                or_(Coupon.starts_on.is_(None), Coupon.starts_on <= today)]
        full = (Coupon.usage_limit_total.isnot(None)) & (Coupon.used_count >= Coupon.usage_limit_total)
        stmt = stmt.where(*live, full if status == "used_up" else ~full)
    page = paginate(db, stmt.order_by(Coupon.created_at.desc(), Coupon.id.desc()), params)
    usage = _usage_totals(db, [c.id for c in page["items"]])
    page["items"] = [coupon_out(c, usage.get(c.id)) for c in page["items"]]
    return page


def get_coupon(db: Session, coupon_id: int) -> Coupon:
    c = db.execute(_live().where(Coupon.id == coupon_id)).unique().scalar_one_or_none()
    if c is None:
        raise NotFound("Voucher not found")
    return c


def _targets(db: Session, data: CouponIn, errors: dict):
    def load(model, ids, field, extra=None):
        if not ids:
            return []
        q = select(model).where(model.id.in_(ids))
        if extra is not None:
            q = q.where(extra)
        found = db.execute(q).unique().scalars().all()
        if len(found) != len(ids):
            errors[field] = "Some selected items no longer exist"
        return found
    products = load(Product, data.product_ids, "product_ids", Product.deleted_at.is_(None))
    categories = load(Category, data.category_ids, "category_ids")
    plans = load(MembershipPlan, data.plan_ids, "plan_ids", MembershipPlan.deleted_at.is_(None))
    return products, categories, plans


def _apply(db: Session, c: Coupon, data: CouponIn, exclude_id: int | None = None):
    errors = rule_errors(data)
    q = select(Coupon.id).where(Coupon.code == data.code)   # soft-deleted codes stay reserved (history)
    if exclude_id:
        q = q.where(Coupon.id != exclude_id)
    if db.execute(q).first():
        errors["code"] = "This code is already in use (or was used before)"
    if exclude_id and c.code != data.code and c.used_count > 0:
        errors["code"] = "The code can't change after the voucher has been used"
    products, categories, plans = _targets(db, data, errors)
    if errors:
        raise FieldErrors(errors)
    for k in ("code", "description", "discount_type", "discount_value", "max_discount", "min_purchase", "starts_on", "expires_on",
              "usage_limit_total", "usage_limit_per_customer", "first_order_only", "members_only", "combinable_with_membership",
              "is_active", "show_to_customers"):
        setattr(c, k, getattr(data, k))
    if plans:  # restricting to plans implies members only
        c.members_only = True
    c.products, c.categories, c.plans = products, categories, plans


def _audit_values(c: Coupon) -> dict:
    d = coupon_out(c)
    for k in ("stats", "status", "summary", "created_at", "products", "categories", "plans"):
        d.pop(k, None)
    d["product_ids"] = [p.id for p in c.products]
    d["category_ids"] = [x.id for x in c.categories]
    d["plan_ids"] = [p.id for p in c.plans]
    return d


def create_coupon(db: Session, data: CouponIn, actor: User, client: ClientInfo) -> Coupon:
    c = Coupon(created_by=actor.id)
    _apply(db, c, data)
    db.add(c)
    db.flush()
    audit_service.record(db, "coupon.created", user_id=actor.id, entity_type="coupon", entity_id=c.id, new_values=_audit_values(c), client=client)
    db.commit()
    return get_coupon(db, c.id)


def update_coupon(db: Session, coupon_id: int, data: CouponIn, actor: User, client: ClientInfo) -> Coupon:
    c = get_coupon(db, coupon_id)
    old = _audit_values(c)
    _apply(db, c, data, exclude_id=c.id)
    new = _audit_values(c)
    changed = {k for k in new if new[k] != old.get(k)}
    if changed:
        audit_service.record(db, "coupon.updated", user_id=actor.id, entity_type="coupon", entity_id=c.id,
                             old_values={k: old.get(k) for k in changed}, new_values={k: new[k] for k in changed}, client=client)
    db.commit()
    return get_coupon(db, c.id)


def delete_coupon(db: Session, coupon_id: int, actor: User, client: ClientInfo) -> None:
    """Soft delete: past orders keep pointing at it and its code stays reserved."""
    c = get_coupon(db, coupon_id)
    c.deleted_at, c.is_active = utcnow(), False
    audit_service.record(db, "coupon.deleted", user_id=actor.id, entity_type="coupon", entity_id=c.id, old_values={"code": c.code}, client=client)
    db.commit()


# ------------------------------------------------------------------ customer-side checks
@dataclass
class Check:
    coupon: Coupon | None
    voucher: VoucherIn | None
    message: str | None          # why it can't be used (None = passed the who/when checks)


def _uses_by(db: Session, coupon_id: int, user_id: int) -> int:
    return db.execute(select(func.count()).select_from(CouponUsage).where(
        CouponUsage.coupon_id == coupon_id, CouponUsage.user_id == user_id, CouponUsage.reversed_at.is_(None))).scalar_one()


def to_voucher(c: Coupon) -> VoucherIn:
    return VoucherIn(code=c.code, discount_type=c.discount_type, discount_value=Decimal(c.discount_value),
                     max_discount=c.max_discount, min_purchase=c.min_purchase,
                     product_ids=frozenset(p.id for p in c.products), category_ids=frozenset(x.id for x in c.categories),
                     combinable_with_membership=c.combinable_with_membership)


def _fmt(d: date) -> str:
    return f"{d.day} {d.strftime('%b %Y')}"


def problems(db: Session, c: Coupon, user: User | None, membership: CustomerMembership | None) -> str | None:
    today = store_today()
    if not c.is_active:
        return "This voucher is no longer active"
    if c.starts_on and c.starts_on > today:
        return f"This voucher can be used from {_fmt(c.starts_on)}"
    if c.expires_on and c.expires_on < today:
        return f"This voucher expired on {_fmt(c.expires_on)}"
    if c.usage_limit_total is not None and c.used_count >= c.usage_limit_total:
        return "This voucher has been fully redeemed"
    if user is None:
        return "Sign in to use a voucher"
    if c.usage_limit_per_customer is not None and _uses_by(db, c.id, user.id) >= c.usage_limit_per_customer:
        return "You've already used this voucher" if c.usage_limit_per_customer == 1 else \
            f"You've already used this voucher {c.usage_limit_per_customer} times"
    if c.first_order_only and customer_stats.order_count(db, user.id) > 0:
        return "This voucher is only for your first order"
    if c.plans and (membership is None or membership.plan_id not in {p.id for p in c.plans}):
        return f"This voucher is for {' / '.join(p.name for p in c.plans)} members"
    if c.members_only and membership is None:
        return "This voucher is for members only"
    return None


def check(db: Session, code: str, user: User | None, membership: CustomerMembership | None) -> Check:
    try:
        norm = normalise_code(code)
    except ValueError:
        return Check(None, None, "This voucher code isn't valid")
    c = db.execute(_live().where(Coupon.code == norm)).unique().scalar_one_or_none()
    if c is None:
        return Check(None, None, "This voucher code isn't valid")
    msg = problems(db, c, user, membership)
    return Check(c, None if msg else to_voucher(c), msg)


def customer_coupons(db: Session, user: User, membership: CustomerMembership | None) -> list[dict]:
    """"My coupons": vouchers the store lists for customers, with whether this customer can use each now."""
    today = store_today()
    rows = db.execute(_live().where(Coupon.is_active.is_(True), Coupon.show_to_customers.is_(True),
                                    or_(Coupon.expires_on.is_(None), Coupon.expires_on >= today))
                      .order_by(Coupon.expires_on.is_(None), Coupon.expires_on, Coupon.id)).unique().scalars().all()
    out = []
    for c in rows:
        msg = problems(db, c, user, membership)
        used = _uses_by(db, c.id, user.id)
        out.append({
            "code": c.code, "description": c.description, "summary": summary(c), "discount_type": c.discount_type,
            "min_purchase": _s(c.min_purchase), "starts_on": c.starts_on.isoformat() if c.starts_on else None,
            "expires_on": c.expires_on.isoformat() if c.expires_on else None,
            "first_order_only": c.first_order_only, "members_only": c.members_only,
            "plans": [p.name for p in c.plans], "combinable_with_membership": c.combinable_with_membership,
            "restricted_to_items": bool(c.products or c.categories),
            "uses_left": None if c.usage_limit_per_customer is None else max(c.usage_limit_per_customer - used, 0),
            "usable": msg is None, "reason": msg,
        })
    return out


# ------------------------------------------------------------------ redemption (called by checkout, Phase 8)
def redeem(db: Session, coupon_id: int, user_id: int, amount: Decimal, order_id: int | None = None,
           order_number: str | None = None) -> CouponUsage:
    """Count one use inside the caller's transaction. The coupon row is locked so two checkouts can't
    both take the last use (total or per customer). Raises Conflict when no use is left."""
    c = db.execute(select(Coupon).where(Coupon.id == coupon_id).with_for_update()).unique().scalar_one()
    if c.usage_limit_per_customer is not None and _uses_by(db, c.id, user_id) >= c.usage_limit_per_customer:
        raise Conflict("You've already used this voucher", code="coupon_used")
    res = db.execute(update(Coupon).where(Coupon.id == coupon_id, or_(Coupon.usage_limit_total.is_(None),
                                                                     Coupon.used_count < Coupon.usage_limit_total))
                     .values(used_count=Coupon.used_count + 1).execution_options(synchronize_session=False))
    if res.rowcount != 1:
        raise Conflict("This voucher has been fully redeemed", code="coupon_exhausted")
    u = CouponUsage(coupon_id=coupon_id, user_id=user_id, order_id=order_id, order_number=order_number,
                    discount_amount=Decimal(amount), used_at=utcnow())
    db.add(u)
    db.flush()
    db.expire(c)
    return u


def release(db: Session, usage_id: int) -> None:
    """Give a use back (order cancelled before fulfilment). Idempotent."""
    u = db.execute(select(CouponUsage).where(CouponUsage.id == usage_id).with_for_update()).unique().scalar_one()
    if u.reversed_at is not None:
        return
    u.reversed_at = utcnow()
    db.execute(update(Coupon).where(Coupon.id == u.coupon_id, Coupon.used_count > 0)
               .values(used_count=Coupon.used_count - 1).execution_options(synchronize_session=False))
    db.flush()

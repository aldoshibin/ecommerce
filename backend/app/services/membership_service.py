"""Membership plans, pricing rules and the customer membership lifecycle.

Lifecycle
- purchase  → a *pending* membership with the amount due (free plans activate at once)
- activate  → only on a recorded payment (staff today; verified Razorpay payment in Phase 8)
- renewal   → new period starting when the current one ends (within the plan's renewal window)
- upgrade   → to a higher-ranked plan; unused value of the current plan is credited; starts now
- cancel    → pending requests by the customer; active ones by staff, with an optional (prorated) refund
- expiry    → memberships past ends_at are marked expired when read
"""

from datetime import date, datetime, timedelta
from decimal import Decimal

from sqlalchemy import func, or_, select, update
from sqlalchemy.orm import Session

from app.core.deps import ClientInfo
from app.core.exceptions import AppError, FieldErrors, NotFound
from app.core.permissions import RoleCode
from app.models.base import utcnow
from app.models.catalog import Category, Product, ProductVariant
from app.models.membership import (
    CustomerMembership,
    MembershipCategoryDiscount,
    MembershipPlan,
    MembershipProductPrice,
    MembershipTransaction,
)
from app.models.user import Role, User
from app.pricing.gst import money, split_inclusive
from app.pricing.membership import Rule, member_unit_price, prorated_credit, resolve_rule
from app.schemas.common import PageParams, like_term
from app.schemas.membership import ActivateIn, CancelIn, CategoryRuleIn, GrantIn, PlanIn, PlanUpdate, ProductRuleIn
from app.services import audit_service, customer_stats, numbering
from app.services.catalog_service import allowed_gst_rates
from app.services.settings_service import get_setting
from app.services.slug import slugify

ZERO = Decimal("0.00")


def _s(d):
    return None if d is None else str(d)


# ================================================================== plans
def _live_plans():
    return select(MembershipPlan).where(MembershipPlan.deleted_at.is_(None))


def get_plan(db: Session, plan_id: int) -> MembershipPlan:
    p = db.execute(_live_plans().where(MembershipPlan.id == plan_id)).unique().scalar_one_or_none()
    if p is None:
        raise NotFound("Membership plan not found")
    return p


def _plan_stats(db: Session, plan_ids: list[int]) -> dict[int, dict]:
    if not plan_ids:
        return {}
    now = utcnow()
    active = dict(db.execute(select(CustomerMembership.plan_id, func.count()).where(
        CustomerMembership.plan_id.in_(plan_ids), CustomerMembership.status == "active",
        CustomerMembership.starts_at <= now, CustomerMembership.ends_at > now).group_by(CustomerMembership.plan_id)).all())
    paid = dict(db.execute(select(CustomerMembership.plan_id, func.coalesce(func.sum(MembershipTransaction.amount), 0))
                           .join(MembershipTransaction, MembershipTransaction.customer_membership_id == CustomerMembership.id)
                           .where(CustomerMembership.plan_id.in_(plan_ids), MembershipTransaction.type == "payment")
                           .group_by(CustomerMembership.plan_id)).all())
    refunded = dict(db.execute(select(CustomerMembership.plan_id, func.coalesce(func.sum(MembershipTransaction.amount), 0))
                               .join(MembershipTransaction, MembershipTransaction.customer_membership_id == CustomerMembership.id)
                               .where(CustomerMembership.plan_id.in_(plan_ids), MembershipTransaction.type == "refund")
                               .group_by(CustomerMembership.plan_id)).all())
    pending = dict(db.execute(select(CustomerMembership.plan_id, func.count()).where(
        CustomerMembership.plan_id.in_(plan_ids), CustomerMembership.status == "pending").group_by(CustomerMembership.plan_id)).all())
    return {pid: {"active_members": active.get(pid, 0), "pending_requests": pending.get(pid, 0),
                  "revenue": str(money(Decimal(paid.get(pid, 0)) - Decimal(refunded.get(pid, 0))))} for pid in plan_ids}


def plan_out(p: MembershipPlan, stats: dict | None = None, detail: bool = False, db: Session | None = None) -> dict:
    taxable, gst = split_inclusive(p.fee, p.fee_gst_rate)
    out = {
        "id": p.id, "code": p.code, "name": p.name, "description": p.description, "fee": _s(p.fee), "fee_gst_rate": _s(p.fee_gst_rate),
        "fee_taxable": _s(taxable), "fee_gst": _s(gst), "duration_days": p.duration_days,
        "discount_type": p.discount_type, "discount_value": _s(p.discount_value), "max_discount_per_order": _s(p.max_discount_per_order),
        "status": p.status, "available_from": p.available_from, "available_to": p.available_to, "renewable": p.renewable,
        "renewal_window_days": p.renewal_window_days, "rank": p.rank, "eligibility": p.eligibility or {}, "benefits": p.benefits or [],
        "badge_color": p.badge_color, "is_recommended": p.is_recommended, "sort_order": p.sort_order,
        "category_rule_count": len(p.category_rules), "product_rule_count": len(p.product_rules), "stats": stats,
    }
    if detail and db is not None:
        out["category_rules"] = [{"id": r.id, "category_id": r.category_id, "category_name": _cat_label(db, r.category_id),
                                  "discount_type": r.discount_type, "discount_value": _s(r.discount_value)} for r in p.category_rules]
        rows = []
        for r in p.product_rules:
            v = db.get(ProductVariant, r.variant_id)
            cur = v.current_price if v else None
            rows.append({"id": r.id, "variant_id": r.variant_id, "sku": v.sku if v else None,
                         "label": f"{v.product.name}{' – ' + v.name if v and v.name else ''}" if v else None,
                         "sale_value": _s(cur.sale_value) if cur else None,
                         "discount_type": r.discount_type, "discount_value": _s(r.discount_value)})
        out["product_rules"] = rows
    return out


def _cat_label(db: Session, cid: int) -> str:
    c = db.get(Category, cid)
    if c is None:
        return "?"
    return f"{c.parent.name} › {c.name}" if c.parent_id and c.parent else c.name


def list_plans(db: Session, include_inactive: bool = True) -> list[dict]:
    q = _live_plans()
    if not include_inactive:
        q = q.where(MembershipPlan.status == "active")
    plans = list(db.execute(q.order_by(MembershipPlan.sort_order, MembershipPlan.rank, MembershipPlan.id)).unique().scalars())
    stats = _plan_stats(db, [p.id for p in plans])
    return [plan_out(p, stats.get(p.id)) for p in plans]


def _check_plan(db: Session, data: dict, plan: MembershipPlan | None = None) -> None:
    errors = {}
    rate = data.get("fee_gst_rate", plan.fee_gst_rate if plan else None)
    if rate is not None and Decimal(rate) not in set(allowed_gst_rates(db)):
        errors["fee_gst_rate"] = "Choose a GST rate from the allowed list (Settings → Tax)"
    dtype = data.get("discount_type", plan.discount_type if plan else "percentage")
    dval = data.get("discount_value", plan.discount_value if plan else ZERO)
    if dtype == "percentage" and dval is not None and Decimal(dval) > 100:
        errors["discount_value"] = "A percentage discount can't be more than 100"
    af = data.get("available_from", plan.available_from if plan else None)
    at = data.get("available_to", plan.available_to if plan else None)
    if af and at and at < af:
        errors["available_to"] = "'Available to' can't be before 'available from'"
    name = data.get("name")
    if name:
        q = _live_plans().where(func.lower(MembershipPlan.name) == name.lower())
        if plan:
            q = q.where(MembershipPlan.id != plan.id)
        if db.execute(q).first():
            errors["name"] = "A plan with this name already exists"
    if errors:
        raise FieldErrors(errors)


def create_plan(db: Session, data: PlanIn, actor: User, client: ClientInfo) -> MembershipPlan:
    payload = data.model_dump()
    payload["eligibility"] = data.eligibility.model_dump(mode="json")  # JSON column: no Decimals
    _check_plan(db, payload)
    code = payload.pop("code") or slugify(data.name, 24).upper().replace("-", "_")
    base, n = code, 2
    while db.execute(select(MembershipPlan.id).where(MembershipPlan.code == code)).first():
        code, n = f"{base}_{n}", n + 1
    p = MembershipPlan(**payload, code=code)
    db.add(p)
    db.flush()
    audit_service.record(db, "membership_plan.created", user_id=actor.id, entity_type="membership_plan", entity_id=p.id,
                         new_values={"name": p.name, "fee": _s(p.fee), "discount": f"{p.discount_type}:{p.discount_value}"}, client=client)
    return p


def update_plan(db: Session, plan_id: int, data: PlanUpdate, actor: User, client: ClientInfo) -> MembershipPlan:
    p = get_plan(db, plan_id)
    ch = data.model_dump(exclude_unset=True)
    ch = {k: v for k, v in ch.items() if not (v is None and k not in ("description", "max_discount_per_order", "available_from",
                                                                       "available_to", "badge_color"))}
    if ch.get("eligibility") is not None:
        ch["eligibility"] = data.eligibility.model_dump(mode="json")
    _check_plan(db, ch, p)
    old = {}
    for k, v in ch.items():
        cur = getattr(p, k)
        if cur != v:
            old[k] = cur
            setattr(p, k, v)
    if old:
        j = lambda v: str(v) if isinstance(v, (Decimal, date)) else v  # noqa: E731
        # Existing members keep the terms snapshotted on their membership; prices are recalculated from the plan.
        audit_service.record(db, "membership_plan.updated", user_id=actor.id, entity_type="membership_plan", entity_id=p.id,
                             old_values={k: j(v) for k, v in old.items()}, new_values={k: j(getattr(p, k)) for k in old}, client=client)
    db.flush()
    return p


def delete_plan(db: Session, plan_id: int, actor: User, client: ClientInfo) -> None:
    p = get_plan(db, plan_id)
    if db.execute(select(CustomerMembership.id).where(CustomerMembership.plan_id == p.id)).first():
        raise AppError("Customers have bought this plan. Make it inactive instead.", "has_members", 409)
    p.deleted_at = utcnow()
    p.code = f"{p.code}~{p.id}"[:30]
    audit_service.record(db, "membership_plan.deleted", user_id=actor.id, entity_type="membership_plan", entity_id=p.id,
                         old_values={"name": p.name}, client=client)


# ================================================================== pricing rules
def upsert_category_rule(db: Session, plan_id: int, data: CategoryRuleIn, actor: User, client: ClientInfo) -> None:
    p = get_plan(db, plan_id)
    cat = db.get(Category, data.category_id)
    if cat is None or cat.deleted_at is not None:
        raise FieldErrors({"category_id": "Category not found"})
    rule = next((r for r in p.category_rules if r.category_id == cat.id), None)
    if rule is None:
        rule = MembershipCategoryDiscount(category_id=cat.id, discount_type=data.discount_type, discount_value=data.discount_value)
        p.category_rules.append(rule)
    else:
        rule.discount_type, rule.discount_value = data.discount_type, data.discount_value
    audit_service.record(db, "membership_plan.category_rule_set", user_id=actor.id, entity_type="membership_plan", entity_id=p.id,
                         new_values={"category": cat.name, "type": data.discount_type, "value": _s(data.discount_value)}, client=client)
    db.flush()


def upsert_product_rule(db: Session, plan_id: int, data: ProductRuleIn, actor: User, client: ClientInfo) -> None:
    p = get_plan(db, plan_id)
    v = db.get(ProductVariant, data.variant_id)
    if v is None or v.deleted_at is not None or v.product.deleted_at is not None:
        raise FieldErrors({"variant_id": "Product not found"})
    cur = v.current_price
    if data.discount_type == "price" and cur is not None and data.discount_value >= cur.sale_value:
        raise FieldErrors({"discount_value": f"The member price must be below the sale value (₹{cur.sale_value})"})
    if data.discount_type == "fixed" and cur is not None and data.discount_value > cur.sale_value:
        raise FieldErrors({"discount_value": f"The discount can't be more than the sale value (₹{cur.sale_value})"})
    rule = next((r for r in p.product_rules if r.variant_id == v.id), None)
    if rule is None:
        p.product_rules.append(MembershipProductPrice(variant_id=v.id, discount_type=data.discount_type, discount_value=data.discount_value))
    else:
        rule.discount_type, rule.discount_value = data.discount_type, data.discount_value
    audit_service.record(db, "membership_plan.product_rule_set", user_id=actor.id, entity_type="membership_plan", entity_id=p.id,
                         new_values={"sku": v.sku, "type": data.discount_type, "value": _s(data.discount_value)}, client=client)
    db.flush()


def delete_rule(db: Session, plan_id: int, kind: str, rule_id: int, actor: User, client: ClientInfo) -> None:
    p = get_plan(db, plan_id)
    rules = p.category_rules if kind == "category" else p.product_rules
    rule = next((r for r in rules if r.id == rule_id), None)
    if rule is None:
        raise NotFound("Rule not found")
    rules.remove(rule)
    audit_service.record(db, f"membership_plan.{kind}_rule_removed", user_id=actor.id, entity_type="membership_plan", entity_id=p.id,
                         old_values={"rule_id": rule_id}, client=client)


def rule_for(plan: MembershipPlan, variant: ProductVariant) -> Rule | None:
    prod = variant.product
    pr = next((r for r in plan.product_rules if r.variant_id == variant.id), None)
    sub = next((r for r in plan.category_rules if prod.subcategory_id and r.category_id == prod.subcategory_id), None)
    cat = next((r for r in plan.category_rules if r.category_id == prod.category_id), None)
    return resolve_rule(
        plan_type=plan.discount_type, plan_value=plan.discount_value,
        product_rule=Rule(pr.discount_type, pr.discount_value, "product") if pr else None,
        subcategory_rule=Rule(sub.discount_type, sub.discount_value, "subcategory") if sub else None,
        category_rule=Rule(cat.discount_type, cat.discount_value, "category") if cat else None,
    )


def product_member_prices(db: Session, product_id: int, include_inactive_plans: bool = True) -> dict:
    prod = db.execute(select(Product).where(Product.id == product_id, Product.deleted_at.is_(None))).unique().scalar_one_or_none()
    if prod is None:
        raise NotFound("Product not found")
    q = _live_plans()
    if not include_inactive_plans:
        q = q.where(MembershipPlan.status == "active")
    plans = list(db.execute(q.order_by(MembershipPlan.rank, MembershipPlan.id)).unique().scalars())
    variants = [v for v in prod.variants if v.deleted_at is None]
    out = []
    for v in variants:
        cur = v.current_price
        if cur is None:
            continue
        row = {"variant_id": v.id, "sku": v.sku, "name": v.name, "mrp": _s(cur.mrp), "sale_value": _s(cur.sale_value), "plans": []}
        for p in plans:
            row["plans"].append({"plan_id": p.id, "plan_name": p.name, "plan_status": p.status,
                                 **member_unit_price(rule_for(p, v), cur.sale_value, cur.mrp, prod.gst_rate, prod.price_includes_gst)})
        out.append(row)
    return {"product_id": prod.id, "gst_rate": _s(prod.gst_rate), "price_includes_gst": prod.price_includes_gst, "variants": out}


# ================================================================== customer memberships
def expire_due(db: Session, user_id: int | None = None) -> None:
    q = update(CustomerMembership).where(CustomerMembership.status == "active", CustomerMembership.ends_at <= utcnow())
    if user_id is not None:
        q = q.where(CustomerMembership.user_id == user_id)
    db.execute(q.values(status="expired"))


def _q_user(user_id: int):
    return select(CustomerMembership).where(CustomerMembership.user_id == user_id)


def current_membership(db: Session, user_id: int) -> CustomerMembership | None:
    now = utcnow()
    return db.execute(_q_user(user_id).where(CustomerMembership.status == "active", CustomerMembership.starts_at <= now,
                                             CustomerMembership.ends_at > now).order_by(CustomerMembership.ends_at.desc())).unique().scalars().first()


def _scheduled(db: Session, user_id: int) -> CustomerMembership | None:
    return db.execute(_q_user(user_id).where(CustomerMembership.status == "active", CustomerMembership.starts_at > utcnow())
                      .order_by(CustomerMembership.starts_at)).unique().scalars().first()


def _pending(db: Session, user_id: int) -> CustomerMembership | None:
    return db.execute(_q_user(user_id).where(CustomerMembership.status == "pending")).unique().scalars().first()


def membership_out(m: CustomerMembership, user: User | None = None) -> dict:
    now = utcnow()
    days_left = None
    if m.status == "active" and m.ends_at:
        days_left = max(0, (m.ends_at - max(now, m.starts_at or now)).days)
    return {
        "id": m.id, "number": m.number, "kind": m.kind, "status": m.status,
        "is_current": m.status == "active" and m.starts_at is not None and m.starts_at <= now < m.ends_at,
        "plan": {"id": m.plan_id, "name": m.plan_snapshot.get("name"), "code": m.plan_snapshot.get("code"),
                 "badge_color": m.plan_snapshot.get("badge_color"), "discount_type": m.plan_snapshot.get("discount_type"),
                 "discount_value": m.plan_snapshot.get("discount_value"), "benefits": m.plan_snapshot.get("benefits", []),
                 "rank": m.plan_snapshot.get("rank")},
        "starts_at": m.starts_at, "ends_at": m.ends_at, "days_left": days_left,
        "list_fee": _s(m.list_fee), "credit_applied": _s(m.credit_applied), "amount_due": _s(m.amount_due),
        "fee_taxable": _s(m.fee_taxable), "fee_gst": _s(m.fee_gst), "amount_paid": _s(m.amount_paid),
        "payment_method": m.payment_method, "payment_reference": m.payment_reference, "activated_at": m.activated_at,
        "cancelled_at": m.cancelled_at, "cancel_reason": m.cancel_reason, "refund_amount": _s(m.refund_amount),
        "previous_id": m.previous_id, "created_at": m.created_at,
        **({"customer": {"id": user.id, "name": user.full_name, "email": user.email, "phone": user.phone}} if user else {}),
    }


def _snapshot(p: MembershipPlan) -> dict:
    return {"name": p.name, "code": p.code, "fee": _s(p.fee), "fee_gst_rate": _s(p.fee_gst_rate), "duration_days": p.duration_days,
            "discount_type": p.discount_type, "discount_value": _s(p.discount_value),
            "max_discount_per_order": _s(p.max_discount_per_order), "rank": p.rank, "benefits": p.benefits or [],
            "badge_color": p.badge_color}


def _eligibility_problems(db: Session, user: User, plan: MembershipPlan) -> list[str]:
    rules = plan.eligibility or {}
    problems = []
    if rules.get("requires_phone") and not user.phone:
        problems.append("Add a mobile number to your account to join this plan")
    orders, spend = customer_stats.completed_orders(db, user.id), customer_stats.lifetime_spend(db, user.id)
    if int(rules.get("min_orders") or 0) > orders:
        problems.append(f"Available after {rules['min_orders']} completed orders")
    if Decimal(str(rules.get("min_lifetime_spend") or 0)) > spend:
        problems.append(f"Available after spending ₹{rules['min_lifetime_spend']} with us")
    return problems


def quote(db: Session, user: User, plan: MembershipPlan) -> dict:
    """What happens if this customer takes this plan now: action, price and why not (if blocked)."""
    today = date.today()
    now = utcnow()
    cur = current_membership(db, user.id)
    blocked = None
    action, credit = "join", ZERO
    if plan.status != "active" or (plan.available_from and plan.available_from > today) or (plan.available_to and plan.available_to < today):
        blocked = "This plan isn't available right now"
    elif _pending(db, user.id):
        blocked = "You already have a membership request awaiting payment"
    elif cur is not None:
        cur_rank = cur.plan_snapshot.get("rank", 0)
        if cur.plan_id == plan.id:
            action = "renew"
            window = timedelta(days=plan.renewal_window_days)
            if not plan.renewable:
                blocked = "This plan can't be renewed"
            elif _scheduled(db, user.id):
                blocked = "Your renewal is already booked"
            elif cur.ends_at - now > window:
                blocked = f"Renewal opens {plan.renewal_window_days} days before your membership ends"
        elif plan.rank > cur_rank:
            action = "upgrade"
            credit = prorated_credit(cur.amount_paid, (cur.ends_at - cur.starts_at).total_seconds(), (cur.ends_at - now).total_seconds())
            if _scheduled(db, user.id):
                blocked = "Cancel your booked renewal before upgrading"
        else:
            action = "unavailable"
            blocked = "You can switch to this plan after your current membership ends"
    if not blocked:
        problems = _eligibility_problems(db, user, plan)
        if problems:
            blocked = problems[0]
    due = max(Decimal(plan.fee) - credit, ZERO)
    taxable, gst = split_inclusive(due, plan.fee_gst_rate)
    return {"action": action, "allowed": blocked is None, "reason": blocked, "list_fee": _s(plan.fee), "credit": _s(money(credit)),
            "amount_due": _s(money(due)), "fee_taxable": _s(taxable), "fee_gst": _s(gst),
            "starts": "after current ends" if action == "renew" else "on payment"}


def plans_for_customer(db: Session, user: User | None) -> list[dict]:
    if user:
        expire_due(db, user.id)
    today = date.today()
    plans = [p for p in db.execute(_live_plans().where(MembershipPlan.status == "active")
                                   .order_by(MembershipPlan.sort_order, MembershipPlan.rank)).unique().scalars()
             if not (p.available_from and p.available_from > today) and not (p.available_to and p.available_to < today)]
    out = []
    for p in plans:
        item = plan_out(p)
        for k in ("stats", "category_rule_count", "product_rule_count", "sort_order"):
            item.pop(k, None)
        item["quote"] = quote(db, user, p) if user else None
        out.append(item)
    return out


def purchase(db: Session, user: User, plan_id: int, client: ClientInfo) -> CustomerMembership:
    if user.role_code != RoleCode.CUSTOMER:
        raise AppError("Only customer accounts can buy memberships", "not_customer", 403)
    expire_due(db, user.id)
    # serialise purchases per customer so two clicks can't create two requests
    db.execute(select(User.id).where(User.id == user.id).with_for_update())
    plan = get_plan(db, plan_id)
    q = quote(db, user, plan)
    if not q["allowed"]:
        raise AppError(q["reason"], "not_allowed", 409)
    cur = current_membership(db, user.id)
    m = CustomerMembership(
        number=numbering.next_number(db, "MEM", date.today()), user_id=user.id, plan_id=plan.id,
        kind={"join": "new", "renew": "renewal", "upgrade": "upgrade"}[q["action"]], status="pending",
        list_fee=plan.fee, credit_applied=Decimal(q["credit"]), amount_due=Decimal(q["amount_due"]),
        fee_taxable=Decimal(q["fee_taxable"]), fee_gst=Decimal(q["fee_gst"]), plan_snapshot=_snapshot(plan),
        previous_id=cur.id if cur and q["action"] in ("renew", "upgrade") else None,
    )
    db.add(m)
    db.flush()
    audit_service.record(db, "membership.requested", user_id=user.id, entity_type="membership", entity_id=m.id,
                         new_values={"plan": plan.name, "kind": m.kind, "amount_due": _s(m.amount_due)}, client=client)
    if m.amount_due == 0:
        _activate(db, m, "free", None, None, user)
    return m


def _period(db: Session, m: CustomerMembership) -> tuple[datetime, datetime]:
    now = utcnow()
    days = timedelta(days=int(m.plan_snapshot["duration_days"]))
    if m.kind == "renewal" and m.previous_id:
        prev = db.get(CustomerMembership, m.previous_id)
        if prev and prev.status == "active" and prev.ends_at > now:
            return prev.ends_at, prev.ends_at + days
    return now, now + days


def _activate(db: Session, m: CustomerMembership, method: str, reference: str | None, note: str | None, actor: User) -> None:
    now = utcnow()
    if m.kind == "upgrade":
        prev = db.execute(select(CustomerMembership).where(CustomerMembership.id == m.previous_id).with_for_update()).unique().scalar_one_or_none()
        if prev is None or prev.status != "active" or prev.ends_at <= now:
            raise AppError("The membership being upgraded has ended. Cancel this request and buy the plan again.", "stale_upgrade", 409)
        prev.status, prev.ends_at = "upgraded", now
    elif m.kind in ("new", "complimentary") and current_membership(db, m.user_id) is not None:
        raise AppError("The customer already has an active membership", "already_member", 409)
    m.starts_at, m.ends_at = _period(db, m)
    m.status, m.activated_at, m.activated_by = "active", now, actor.id
    m.payment_method, m.payment_reference = method, reference
    m.amount_paid = m.amount_due
    if m.amount_due > 0:
        db.add(MembershipTransaction(customer_membership_id=m.id, type="payment", amount=m.amount_due, method=method,
                                     reference=reference, note=note, created_by=actor.id))
    audit_service.record(db, "membership.activated", user_id=actor.id, entity_type="membership", entity_id=m.id,
                         new_values={"method": method, "amount": _s(m.amount_due), "ends_at": m.ends_at.isoformat()})
    from app.services import notification_service  # noqa: PLC0415
    notification_service.notify(db, "membership_activated", db.get(User, m.user_id),
                                {"plan": (m.plan_snapshot or {}).get("name") or m.plan.name, "number": m.number,
                                 "ends_on": notification_service._date(m.ends_at)}, "/account/membership")
    db.flush()


def _lock_membership(db: Session, membership_id: int) -> CustomerMembership:
    m = db.execute(select(CustomerMembership).where(CustomerMembership.id == membership_id).with_for_update()).unique().scalar_one_or_none()
    if m is None:
        raise NotFound("Membership not found")
    return m


def activate(db: Session, membership_id: int, data: ActivateIn, actor: User, client: ClientInfo) -> CustomerMembership:
    m = _lock_membership(db, membership_id)
    if m.status != "pending":
        raise AppError("Only memberships awaiting payment can be activated", "invalid_status", 409)
    if data.amount != m.amount_due:
        raise FieldErrors({"amount": f"The amount due is ₹{m.amount_due}"})
    _activate(db, m, data.method, data.reference, data.note, actor)
    return m


def cancel_pending_by_customer(db: Session, user: User, membership_id: int, client: ClientInfo) -> CustomerMembership:
    m = _lock_membership(db, membership_id)
    if m.user_id != user.id:
        raise NotFound("Membership not found")
    if m.status != "pending":
        raise AppError("Only requests awaiting payment can be cancelled here. Contact us to cancel an active membership.", "invalid_status", 409)
    m.status, m.cancelled_at, m.cancel_reason = "cancelled", utcnow(), "Cancelled by customer before payment"
    audit_service.record(db, "membership.request_cancelled", user_id=user.id, entity_type="membership", entity_id=m.id, client=client)
    return m


def suggested_refund(m: CustomerMembership) -> Decimal:
    if m.status != "active" or not m.amount_paid:
        return ZERO
    now = utcnow()
    if m.starts_at > now:  # not started yet: everything back
        return money(m.amount_paid)
    return prorated_credit(m.amount_paid, (m.ends_at - m.starts_at).total_seconds(), (m.ends_at - now).total_seconds())


def cancel(db: Session, membership_id: int, data: CancelIn, actor: User, client: ClientInfo) -> CustomerMembership:
    m = _lock_membership(db, membership_id)
    if m.status not in ("pending", "active"):
        raise AppError("This membership is already closed", "invalid_status", 409)
    refund = data.refund_amount if data.refund_amount is not None else ZERO
    if refund > m.amount_paid:
        raise FieldErrors({"refund_amount": f"Refund can't exceed what was paid (₹{m.amount_paid})"})
    now = utcnow()
    if m.status == "active":
        if m.starts_at <= now:
            m.ends_at = now
        # a booked renewal that hasn't started simply never starts
        nxt = db.execute(select(CustomerMembership).where(CustomerMembership.previous_id == m.id, CustomerMembership.status.in_(("active", "pending")),
                                                          CustomerMembership.kind == "renewal")).unique().scalars().first()
        if nxt is not None and nxt.status == "pending":
            nxt.status, nxt.cancelled_at, nxt.cancel_reason = "cancelled", now, "Previous membership cancelled"
    m.status, m.cancelled_at, m.cancel_reason, m.refund_amount = "cancelled", now, data.reason, refund
    if refund > 0:
        db.add(MembershipTransaction(customer_membership_id=m.id, type="refund", amount=refund, method=data.refund_method,
                                     reference=data.refund_reference, note=data.reason, created_by=actor.id))
    audit_service.record(db, "membership.cancelled", user_id=actor.id, entity_type="membership", entity_id=m.id,
                         new_values={"reason": data.reason, "refund": _s(refund)}, client=client)
    db.flush()
    return m


def grant(db: Session, data: GrantIn, actor: User, client: ClientInfo) -> CustomerMembership:
    user = db.execute(select(User).join(Role).where(User.id == data.user_id, Role.code == RoleCode.CUSTOMER, User.deleted_at.is_(None))).scalar_one_or_none()
    if user is None:
        raise FieldErrors({"user_id": "Customer not found"})
    expire_due(db, user.id)
    plan = get_plan(db, data.plan_id)
    if current_membership(db, user.id) or _pending(db, user.id):
        raise AppError("This customer already has a membership or a pending request", "already_member", 409)
    m = CustomerMembership(number=numbering.next_number(db, "MEM", date.today()), user_id=user.id, plan_id=plan.id, kind="complimentary",
                           status="pending", list_fee=plan.fee, credit_applied=ZERO, amount_due=ZERO, fee_taxable=ZERO, fee_gst=ZERO,
                           plan_snapshot=_snapshot(plan))
    db.add(m)
    db.flush()
    _activate(db, m, "complimentary", None, data.note, actor)
    audit_service.record(db, "membership.granted", user_id=actor.id, entity_type="membership", entity_id=m.id,
                         new_values={"customer": user.email, "plan": plan.name, "note": data.note}, client=client)
    return m


# ================================================================== reads
def my_membership(db: Session, user: User) -> dict:
    expire_due(db, user.id)
    cur, sch, pend = current_membership(db, user.id), _scheduled(db, user.id), _pending(db, user.id)
    history = db.execute(_q_user(user.id).order_by(CustomerMembership.created_at.desc(), CustomerMembership.id.desc()).limit(20)).unique().scalars().all()
    reminder = int(get_setting(db, "membership_popup", "expiry_reminder_days", 7))
    return {
        "current": membership_out(cur) if cur else None,
        "scheduled": membership_out(sch) if sch else None,
        "pending": membership_out(pend) if pend else None,
        "expiring_soon": bool(cur and not sch and (cur.ends_at - utcnow()).days < reminder),
        "history": [membership_out(m) for m in history],
    }


def popup(db: Session, user: User) -> dict:
    s = lambda k, d=None: get_setting(db, "membership_popup", k, d)  # noqa: E731
    base = {"theme": s("theme", "emerald"), "frequency": s("frequency", "once_per_session"), "cta_label": s("cta_label")}
    if not s("enabled", True) or user.role_code != RoleCode.CUSTOMER:
        return {"show": False, **base}
    me = my_membership(db, user)
    if me["current"]:
        if me["expiring_soon"]:
            return {"show": True, "mode": "expiring", "title": "Your membership is ending soon", **base,
                    "message": f"Your {me['current']['plan']['name']} membership ends in {me['current']['days_left']} days. Renew to keep your member prices.",
                    "membership": me["current"]}
        if not s("show_to_members", True):
            return {"show": False, **base}
        return {"show": True, "mode": "member", "title": s("member_title"), "message": None, **base, "membership": me["current"],
                "scheduled": me["scheduled"]}
    plans = plans_for_customer(db, user)
    if not plans:
        return {"show": False, **base}
    return {"show": True, "mode": "promo", "title": s("title"), "message": s("message"), **base, "plans": plans, "pending": me["pending"]}


def list_memberships(db: Session, params: PageParams, q=None, status=None, plan_id=None) -> dict:
    expire_due(db)
    now = utcnow()
    stmt = select(CustomerMembership, User).join(User, User.id == CustomerMembership.user_id)
    if q:
        t = like_term(q)
        stmt = stmt.where(or_(User.full_name.like(t), User.email.like(t), User.phone.like(t), CustomerMembership.number.like(t)))
    if status == "current":
        stmt = stmt.where(CustomerMembership.status == "active", CustomerMembership.starts_at <= now)
    elif status == "scheduled":
        stmt = stmt.where(CustomerMembership.status == "active", CustomerMembership.starts_at > now)
    elif status:
        stmt = stmt.where(CustomerMembership.status == status)
    if plan_id:
        stmt = stmt.where(CustomerMembership.plan_id == plan_id)
    total = db.execute(select(func.count()).select_from(stmt.subquery())).scalar_one()
    rows = db.execute(stmt.order_by(CustomerMembership.created_at.desc(), CustomerMembership.id.desc())
                      .limit(params.page_size).offset((params.page - 1) * params.page_size)).unique().all()
    items = []
    for m, u in rows:
        item = membership_out(m, u)
        item["suggested_refund"] = _s(suggested_refund(m))
        items.append(item)
    return {"items": items, "total": total, "page": params.page, "page_size": params.page_size,
            "pages": (total + params.page_size - 1) // params.page_size if total else 0}


def membership_detail(db: Session, membership_id: int) -> dict:
    m = db.get(CustomerMembership, membership_id)
    if m is None:
        raise NotFound("Membership not found")
    out = membership_out(m, db.get(User, m.user_id))
    out["suggested_refund"] = _s(suggested_refund(m))
    out["transactions"] = [{"id": t.id, "type": t.type, "amount": _s(t.amount), "method": t.method, "reference": t.reference,
                            "note": t.note, "created_at": t.created_at}
                           for t in db.execute(select(MembershipTransaction).where(MembershipTransaction.customer_membership_id == m.id)
                                               .order_by(MembershipTransaction.id)).scalars()]
    return out

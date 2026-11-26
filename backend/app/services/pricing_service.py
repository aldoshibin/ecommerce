"""Builds engine input from the database and returns the priced cart.

This is the single entry point the cart, checkout, order snapshot and invoices use (Phases 7–9),
so every price a customer sees comes from the same code path."""
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.core.exceptions import FieldErrors, NotFound
from app.models.catalog import Product, ProductVariant
from app.models.user import User
from app.pricing.engine import LineIn, MembershipIn, Policy, calculate
from app.schemas.coupon import QuoteItem
from app.services import address_service, coupon_service, membership_service, shipping_service
from app.services.product_service import FRACTIONAL_UNITS
from app.services.settings_service import get_setting


def _dec(v, default="0") -> Decimal:
    return Decimal(str(v if v not in (None, "") else default))


def policy_for(db: Session, interstate: bool, method=None) -> Policy:
    """Store pricing rules; `method` is the chosen delivery method (None = store pickup, nothing charged)."""
    return Policy(
        interstate=interstate,
        allow_voucher_with_membership=bool(get_setting(db, "pricing", "allow_voucher_with_membership")),
        non_stack_strategy=get_setting(db, "pricing", "non_stack_strategy"),
        enforce_mrp=bool(get_setting(db, "tax", "enforce_mrp_ceiling")),
        round_off=bool(get_setting(db, "tax", "invoice_round_off")),
        shipping_charge=_dec("0") if method is None else _dec(method.charge),
        free_shipping_above=None if method is None or method.free_above is None or _dec(method.free_above) <= 0 else _dec(method.free_above),
        shipping_gst_mode=get_setting(db, "tax", "shipping_gst_mode"),
        shipping_gst_rate=_dec(get_setting(db, "tax", "shipping_gst_rate"), "18"),
    )


def _merge(items: list[QuoteItem]) -> dict[int, Decimal]:
    merged: dict[int, Decimal] = {}
    for it in items:
        merged[it.variant_id] = merged.get(it.variant_id, Decimal("0")) + it.quantity
    return merged


def _load_lines(db: Session, items: list[QuoteItem], plan) -> tuple[list[LineIn], list[dict]]:
    """Engine lines for items that can be sold, plus a list of problems for those that can't."""
    wanted = _merge(items)
    variants = {v.id: v for v in db.execute(select(ProductVariant).where(ProductVariant.id.in_(wanted))
                                       .options(selectinload(ProductVariant.product).selectinload(Product.images))).unique().scalars()}
    lines, issues = [], []
    for vid, qty in wanted.items():
        v = variants.get(vid)
        p: Product | None = v.product if v else None
        price = v.current_price if v else None
        if v is None or p is None or p.deleted_at is not None or v.deleted_at is not None:
            issues.append({"variant_id": vid, "code": "not_found", "message": "This item is no longer available"})
            continue
        label = f"{p.name}{' – ' + v.name if v.name else ''}"
        if p.status != "active" or not v.is_active or price is None:
            issues.append({"variant_id": vid, "label": label, "code": "unavailable", "message": f"{label} isn't available right now"})
            continue
        if p.unit.lower() not in FRACTIONAL_UNITS and qty != qty.to_integral_value():
            issues.append({"variant_id": vid, "label": label, "code": "whole_units", "message": f"{label} is sold in whole {p.unit}"})
            continue
        stock = v.stock
        available = (stock.quantity - stock.reserved_quantity) if stock else Decimal("0")
        lines.append(LineIn(
            key=vid, qty=qty, mrp=price.mrp, sale_value=price.sale_value, gst_rate=p.gst_rate, includes_gst=p.price_includes_gst,
            member_rule=membership_service.rule_for(plan, v) if plan else None, product_id=p.id,
            category_ids=frozenset(x for x in (p.category_id, p.subcategory_id) if x),
            meta={"variant_id": vid, "product_id": p.id, "label": label, "sku": v.sku, "unit": p.unit, "hsn_code": p.hsn_code,
                  "available": format(max(available, Decimal("0")).normalize(), "f"), "in_stock": available >= qty},
        ))
    return lines, issues


def _place_of_supply(db: Session, user: User | None, address_id: int | None, state_code: str | None):
    company = str(get_setting(db, "company", "state_code") or "").zfill(2)
    pincode = None
    if address_id is not None:
        if user is None:
            raise NotFound("Address not found")
        addr = address_service.get_address(db, user, address_id)  # 404 for other customers' addresses
        state_code, pincode = addr.state_code, addr.pincode
    pos = (state_code or company).zfill(2)
    return company, pos, pos != company, pincode


def quote(db: Session, user: User | None, items: list[QuoteItem], coupon_code: str | None = None,
          address_id: int | None = None, state_code: str | None = None, shipping_method: str = "delivery",
          delivery_method_id: int | None = None) -> dict:
    """Price a basket for `user` (None = signed-out shopper). Never writes anything.
    Store pickup: no delivery charge, and the sale happens in the store's own state."""
    if shipping_method == "pickup":
        address_id, state_code = None, None
    if len(items) > 100:
        raise FieldErrors({"items": "At most 100 different items per order"})
    membership = None
    if user is not None:
        membership_service.expire_due(db, user.id)
        membership = membership_service.current_membership(db, user.id)
    plan = membership.plan if membership else None

    lines, issues = _load_lines(db, items, plan)
    company, pos, interstate, pincode = _place_of_supply(db, user, address_id, state_code)
    method = None
    if shipping_method != "pickup":
        method = shipping_service.resolve_method(db, delivery_method_id)
        if method is None:
            issues.append({"code": "no_delivery_method", "message": "This delivery option isn't available. Choose another one."
                           if delivery_method_id else "Home delivery isn't available right now"})

    check = None
    if coupon_code and coupon_code.strip():
        check = coupon_service.check(db, coupon_code, user, membership)

    result = calculate(
        lines,
        membership=MembershipIn(plan.id, plan.name, plan.max_discount_per_order) if plan else None,
        voucher=check.voucher if check else None,
        policy=policy_for(db, interstate, method),
    )
    if check and check.voucher is None:  # failed the who/when checks before reaching the engine
        result["voucher"] = {"code": check.coupon.code if check.coupon else coupon_code.strip().upper(), "status": "rejected",
                             "message": check.message, "free_shipping": False, "discount": "0.00"}
    if result["voucher"] and check and check.coupon:
        result["voucher"]["coupon_id"] = check.coupon.id
        result["voucher"]["summary"] = coupon_service.summary(check.coupon)
    if result["membership"] and membership:
        result["membership"]["membership_id"] = membership.id
        result["membership"]["ends_at"] = membership.ends_at.isoformat()

    delivery = {"type": shipping_method, "method": shipping_service.method_out(method) if method else None, "pincode": None}
    if method is not None and pincode:
        delivery["pincode"] = shipping_service.pincode_check(db, pincode, method)
        if not delivery["pincode"]["serviceable"]:
            issues.append({"code": "not_serviceable", "message": delivery["pincode"]["message"]})
    result["delivery"] = delivery
    out_of_stock = [l.meta["variant_id"] for l in lines if not l.meta["in_stock"]]
    result.update({
        "issues": issues,
        "out_of_stock": out_of_stock,
        "place_of_supply": {"company_state_code": company, "state_code": pos, "interstate": interstate},
        "can_checkout": result["payable"] and not issues and not out_of_stock,
    })
    return result

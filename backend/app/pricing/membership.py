"""Membership discount rules — pure Decimal functions, no database.

Priority (most specific wins):  product/variant rule  >  subcategory rule  >  category rule  >  plan default.
Discounts are always taken from the SALE VALUE (never MRP or purchase cost) and never exceed it.
"""

from dataclasses import dataclass
from decimal import Decimal

from app.pricing.gst import HUNDRED, ZERO, money, unit_breakdown


@dataclass(frozen=True)
class Rule:
    type: str          # percentage | fixed | price
    value: Decimal
    source: str        # product | subcategory | category | plan


def resolve_rule(*, plan_type: str, plan_value: Decimal, product_rule: Rule | None, subcategory_rule: Rule | None,
                 category_rule: Rule | None) -> Rule | None:
    for r in (product_rule, subcategory_rule, category_rule):
        if r is not None:
            return r
    if plan_value and Decimal(plan_value) > 0:
        return Rule(plan_type, Decimal(plan_value), "plan")
    return None


def unit_discount(rule: Rule | None, sale_value: Decimal) -> Decimal:
    """Member discount on ONE unit, capped so the member price never goes below zero."""
    sale_value = money(sale_value)
    if rule is None:
        return ZERO
    v = Decimal(rule.value)
    if rule.type == "percentage":
        d = money(sale_value * v / HUNDRED)
    elif rule.type == "fixed":
        d = money(v)
    elif rule.type == "price":  # a fixed member sale value
        d = sale_value - money(v) if money(v) < sale_value else ZERO
    else:
        raise ValueError(f"unknown rule type {rule.type}")
    return min(max(d, ZERO), sale_value)


def member_unit_price(rule: Rule | None, sale_value, mrp, gst_rate, price_includes_gst: bool) -> dict:
    """What a member pays for one unit (before vouchers), with GST worked out on the discounted value."""
    disc = unit_discount(rule, Decimal(sale_value))
    member_sale = money(sale_value) - disc
    regular = unit_breakdown(sale_value, mrp, gst_rate, price_includes_gst)
    if member_sale > 0:
        b = unit_breakdown(member_sale, mrp, gst_rate, price_includes_gst)
        pays, taxable, gst = b.customer_pays, b.taxable_value, b.gst_amount
    else:
        pays = taxable = gst = ZERO
    return {
        "rule_source": rule.source if rule else None,
        "rule_type": rule.type if rule else None,
        "rule_value": str(rule.value) if rule else None,
        "sale_value": str(money(sale_value)),
        "member_discount": str(disc),
        "member_sale_value": str(member_sale),
        "taxable_value": str(taxable),
        "gst_amount": str(gst),
        "customer_pays": str(pays),
        "regular_customer_pays": str(regular.customer_pays),
        "member_saving": str(regular.customer_pays - pays),
    }


def prorated_credit(amount_paid: Decimal, total_seconds: float, remaining_seconds: float) -> Decimal:
    """Unused value of a membership: what was paid × remaining share of its period."""
    if total_seconds <= 0 or remaining_seconds <= 0:
        return ZERO
    share = min(Decimal(str(remaining_seconds)) / Decimal(str(total_seconds)), Decimal(1))
    return money(Decimal(amount_paid) * share)

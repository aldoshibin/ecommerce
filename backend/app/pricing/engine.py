"""The price calculation engine: a pure function from cart lines to a full, auditable breakdown.

Order of operations (requirements §7):
  1. MRP (kept as reference, never modified)      2. sale value × quantity = base
  3. active membership → resolved rule             4. membership discount (per unit, then the plan's per-order cap)
  5. voucher eligibility                           6. voucher discount (pro-rata over eligible lines)
  7. GST per line (exclusive: added; inclusive: extracted) and CGST+SGST vs IGST
  8. shipping, shipping GST, optional round-off → final payable

Rules
- Every discount is taken from the sale value; per line, membership + voucher never exceed it.
- Amounts are Decimal, rounded half-up to the paisa at each step. Splits (per-order caps, vouchers)
  use largest-remainder allocation in paisa, so the parts always add up to the whole exactly.
- Intra-state: CGST is rounded and SGST = GST − CGST (no lost paisa).
- MRP guard: the final unit price (after GST) may not exceed MRP; such lines are flagged and the
  result is marked not payable (checkout refuses it when the store enforces the MRP ceiling).
- Shipping charges are configured as what the customer pays, GST included.
"""

from dataclasses import dataclass, field
from decimal import ROUND_HALF_UP, Decimal
from fractions import Fraction

from app.pricing.gst import HUNDRED, ZERO, gst_on_exclusive, money, split_inclusive, split_intra_state
from app.pricing.membership import Rule, unit_discount

ENGINE_VERSION = "1"
ONE_RUPEE = Decimal("1")


@dataclass(frozen=True)
class LineIn:
    key: object                      # variant id (or any identifier)
    qty: Decimal
    mrp: Decimal                     # per unit
    sale_value: Decimal              # per unit
    gst_rate: Decimal
    includes_gst: bool
    member_rule: Rule | None = None  # already resolved for the customer's plan
    product_id: int | None = None
    category_ids: frozenset = frozenset()  # the product's category and subcategory
    meta: dict = field(default_factory=dict, compare=False, hash=False)


@dataclass(frozen=True)
class MembershipIn:
    plan_id: int
    plan_name: str
    max_discount_per_order: Decimal | None = None


@dataclass(frozen=True)
class VoucherIn:
    code: str
    discount_type: str               # percentage | fixed | free_shipping
    discount_value: Decimal = ZERO
    max_discount: Decimal | None = None
    min_purchase: Decimal | None = None
    product_ids: frozenset = frozenset()   # empty product AND category sets = whole cart
    category_ids: frozenset = frozenset()
    combinable_with_membership: bool = True


@dataclass(frozen=True)
class Policy:
    interstate: bool = False
    allow_voucher_with_membership: bool = True
    non_stack_strategy: str = "best_for_customer"   # best_for_customer | voucher_replaces | reject_voucher
    enforce_mrp: bool = True
    round_off: bool = False
    shipping_charge: Decimal = ZERO                 # GST-inclusive
    free_shipping_above: Decimal | None = None      # goods total (after discounts, incl. GST)
    shipping_gst_mode: str = "highest_rate"         # highest_rate | fixed_rate | none
    shipping_gst_rate: Decimal = Decimal("18")


# ----------------------------------------------------------------- helpers
def allocate(total: Decimal, weights: list[Decimal]) -> list[Decimal]:
    """Split `total` over `weights` pro-rata, in whole paisa, summing exactly to `total` and never
    giving a part more than its own weight (largest-remainder method)."""
    cents = int(money(total) * 100)
    w = [int(money(x) * 100) for x in weights]
    wsum = sum(w)
    if cents <= 0 or wsum <= 0:
        return [ZERO for _ in weights]
    cents = min(cents, wsum)
    raw = [Fraction(cents * wi, wsum) for wi in w]
    parts = [int(r) for r in raw]  # floor (all non-negative)
    left = cents - sum(parts)
    order = sorted(range(len(w)), key=lambda i: (-(raw[i] - parts[i]), -w[i], i))
    while left > 0:
        for i in order:
            if left == 0:
                break
            if parts[i] < w[i]:
                parts[i] += 1
                left -= 1
    return [Decimal(p) / 100 for p in parts]


def _s(v):
    return None if v is None else format(money(v), "f")


def _eligible(line: LineIn, v: VoucherIn) -> bool:
    if not v.product_ids and not v.category_ids:
        return True
    return (line.product_id in v.product_ids) or bool(line.category_ids & v.category_ids)


def _gross(line: LineIn, after_discounts: Decimal) -> Decimal:
    """What the customer pays for the line, GST included, given its value after discounts."""
    if line.includes_gst:
        return after_discounts
    return after_discounts + gst_on_exclusive(after_discounts, line.gst_rate)


def _member_discounts(lines: list[LineIn], membership: MembershipIn | None) -> tuple[list[Decimal], bool]:
    if membership is None:
        return [ZERO] * len(lines), False
    d = [min(money(unit_discount(l.member_rule, l.sale_value) * l.qty), money(l.sale_value * l.qty)) for l in lines]
    cap = membership.max_discount_per_order
    if cap is not None and sum(d) > money(cap):
        return allocate(money(cap), d), True
    return d, False


def _voucher_discounts(lines, base_after_member, v: VoucherIn) -> tuple[list[Decimal], bool, str | None, Decimal]:
    """(per-line discounts, free shipping?, rejection message or None, eligible subtotal)."""
    idx = [i for i, l in enumerate(lines) if _eligible(l, v)]
    if not idx:
        return [ZERO] * len(lines), False, "This voucher doesn't apply to any item in your cart", ZERO
    subtotal = sum((_gross(lines[i], base_after_member[i]) for i in idx), ZERO)
    if v.min_purchase is not None and subtotal < money(v.min_purchase):
        short = money(v.min_purchase) - subtotal
        scope = "eligible items" if (v.product_ids or v.category_ids) else "your cart"
        return [ZERO] * len(lines), False, f"Add ₹{short:,.2f} more to {scope} to use this voucher", subtotal
    if v.discount_type == "free_shipping":
        return [ZERO] * len(lines), True, None, subtotal
    base = sum((base_after_member[i] for i in idx), ZERO)
    if v.discount_type == "percentage":
        amount = money(base * Decimal(v.discount_value) / HUNDRED)
    elif v.discount_type == "fixed":
        amount = money(v.discount_value)
    else:
        raise ValueError(f"unknown voucher type {v.discount_type}")
    amount = min(amount, base)
    if v.max_discount is not None:
        amount = min(amount, money(v.max_discount))
    parts = allocate(amount, [base_after_member[i] for i in idx])
    out = [ZERO] * len(lines)
    for i, p in zip(idx, parts):
        out[i] = p
    return out, False, None, subtotal


def _build(lines, md, vd, free_ship: bool, policy: Policy) -> dict:
    rows, items_total = [], ZERO
    t = dict.fromkeys(("mrp", "sale", "md", "vd", "taxable", "cgst", "sgst", "igst", "gst"), ZERO)
    above = []
    for line, m, v in zip(lines, md, vd):
        base = money(line.sale_value * line.qty)
        net = base - m - v
        if line.includes_gst:
            taxable, gst = split_inclusive(net, line.gst_rate)
        else:
            taxable, gst = net, gst_on_exclusive(net, line.gst_rate)
        total = taxable + gst
        cgst, sgst, igst = (ZERO, ZERO, gst) if policy.interstate else (*split_intra_state(gst), ZERO)
        mrp_total = money(line.mrp * line.qty)
        unit_payable = money(total / line.qty) if line.qty else ZERO
        is_above = total > mrp_total
        if is_above:
            above.append(line.key)
        rows.append({
            "key": line.key, "quantity": format(line.qty.normalize(), "f"), **line.meta,
            "unit_mrp": _s(line.mrp), "unit_sale_value": _s(line.sale_value), "gst_rate": format(Decimal(line.gst_rate).normalize(), "f"),
            "price_includes_gst": line.includes_gst,
            "mrp_total": _s(mrp_total), "sale_value_total": _s(base),
            "membership_discount": _s(m), "member_rule_source": line.member_rule.source if (line.member_rule and m > 0) else None,
            "voucher_discount": _s(v), "taxable_value": _s(taxable),
            "cgst": _s(cgst), "sgst": _s(sgst), "igst": _s(igst), "gst_amount": _s(gst),
            "line_total": _s(total), "unit_payable": _s(unit_payable), "above_mrp": is_above,
        })
        items_total += total
        for k, val in (("mrp", mrp_total), ("sale", base), ("md", m), ("vd", v), ("taxable", taxable),
                       ("cgst", cgst), ("sgst", sgst), ("igst", igst), ("gst", gst)):
            t[k] += val

    # shipping (GST-inclusive charge)
    charge = ZERO
    if lines and money(policy.shipping_charge) > 0:
        free_above = policy.free_shipping_above
        charge = ZERO if (free_above is not None and items_total >= money(free_above)) else money(policy.shipping_charge)
    ship_disc = charge if free_ship else ZERO
    ship_net = charge - ship_disc
    if policy.shipping_gst_mode == "none" or ship_net == 0:
        ship_rate = ZERO
    elif policy.shipping_gst_mode == "fixed_rate":
        ship_rate = Decimal(policy.shipping_gst_rate)
    else:
        ship_rate = max((Decimal(l.gst_rate) for l in lines), default=ZERO)
    ship_taxable, ship_gst = split_inclusive(ship_net, ship_rate)
    s_cgst, s_sgst, s_igst = (ZERO, ZERO, ship_gst) if policy.interstate else (*split_intra_state(ship_gst), ZERO)

    raw = items_total + ship_net
    grand = raw.quantize(ONE_RUPEE, rounding=ROUND_HALF_UP) if policy.round_off else raw
    blocked = bool(above) and policy.enforce_mrp
    return {
        "lines": rows,
        "totals": {
            "items": len(rows),
            "total_mrp": _s(t["mrp"]), "total_sale_value": _s(t["sale"]),
            "membership_discount": _s(t["md"]), "voucher_discount": _s(t["vd"]),
            "taxable_value": _s(t["taxable"] + ship_taxable),
            "items_taxable_value": _s(t["taxable"]),
            "cgst": _s(t["cgst"] + s_cgst), "sgst": _s(t["sgst"] + s_sgst), "igst": _s(t["igst"] + s_igst),
            "total_gst": _s(t["gst"] + ship_gst),
            "items_total": _s(items_total),
            "shipping_charge": _s(charge), "shipping_discount": _s(ship_disc), "shipping_total": _s(ship_net),
            "shipping_taxable": _s(ship_taxable), "shipping_gst": _s(ship_gst), "shipping_gst_rate": format(ship_rate.normalize(), "f"),
            "round_off": _s(grand - raw), "grand_total": _s(grand),
            "total_discount": _s(t["md"] + t["vd"] + ship_disc),
            "savings_vs_mrp": _s(max(t["mrp"] + charge - grand, ZERO)),
        },
        "above_mrp": above,
        "payable": bool(rows) and not blocked,
        "_grand": grand,
    }


# ----------------------------------------------------------------- entry point
def calculate(lines: list[LineIn], *, membership: MembershipIn | None = None, voucher: VoucherIn | None = None,
              policy: Policy = Policy()) -> dict:
    for line in lines:
        if line.qty <= 0:
            raise ValueError("quantity must be positive")
        if money(line.sale_value) < 0 or money(line.mrp) < 0:
            raise ValueError("prices can't be negative")

    md, capped = _member_discounts(lines, membership)
    no = [ZERO] * len(lines)
    bases = [money(l.sale_value * l.qty) for l in lines]
    v_status = {"code": voucher.code, "status": "not_applied", "message": None, "free_shipping": False} if voucher else None
    stacking = None

    def with_voucher(member):
        after = [b - m for b, m in zip(bases, member)]
        vd, free, msg, _sub = _voucher_discounts(lines, after, voucher)
        return vd, free, msg

    vd, free_ship, member_used = no, False, md
    if voucher is not None:
        member_total = sum(md)
        combinable = policy.allow_voucher_with_membership and voucher.combinable_with_membership
        if member_total == 0 or combinable:
            vd, free_ship, msg = with_voucher(md)
            if msg:
                v_status.update(status="rejected", message=msg)
                vd, free_ship = no, False
            else:
                v_status.update(status="applied")
        else:
            strategy = policy.non_stack_strategy
            stacking = {"combinable": False, "strategy": strategy}
            if strategy == "reject_voucher":
                v_status.update(status="rejected", message="This voucher can't be combined with your membership discount")
            else:
                vd2, free2, msg = with_voucher(no)
                if msg:
                    v_status.update(status="rejected", message=msg)
                elif strategy == "voucher_replaces":
                    vd, free_ship, member_used = vd2, free2, no
                    v_status.update(status="applied", message="Applied instead of your membership discount")
                    stacking["decision"] = "voucher"
                else:  # best_for_customer
                    a = _build(lines, md, no, False, policy)
                    b = _build(lines, no, vd2, free2, policy)
                    if b["_grand"] < a["_grand"]:
                        vd, free_ship, member_used = vd2, free2, no
                        v_status.update(status="applied", message="Saves you more than your membership discount, so it's used instead")
                        stacking["decision"] = "voucher"
                    else:
                        v_status.update(status="rejected",
                                        message="Your membership discount saves you more; vouchers can't be combined with it")
                        stacking["decision"] = "membership"

    result = _build(lines, member_used, vd, free_ship, policy)
    del result["_grand"]
    if v_status is not None:
        v_status["free_shipping"] = free_ship
        v_status["discount"] = result["totals"]["voucher_discount"] if v_status["status"] == "applied" else "0.00"
        if free_ship:
            v_status["shipping_discount"] = result["totals"]["shipping_discount"]
    result["voucher"] = v_status
    result["membership"] = None if membership is None else {
        "plan_id": membership.plan_id, "plan_name": membership.plan_name,
        "status": "replaced_by_voucher" if (sum(md) > 0 and member_used is no) else "applied",
        "discount": result["totals"]["membership_discount"], "capped": capped and member_used is md,
        "max_discount_per_order": _s(membership.max_discount_per_order),
    }
    result["stacking"] = stacking
    result["interstate"] = policy.interstate
    result["engine_version"] = ENGINE_VERSION
    return result

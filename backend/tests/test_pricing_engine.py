"""Pure unit tests for app/pricing/engine.py — the spec's 15 price scenarios plus stacking, caps,
shipping and rounding. No database. Expected values are worked out by hand in the comments."""
import random
from decimal import Decimal as D

import pytest

from app.pricing.engine import LineIn, MembershipIn, Policy, VoucherIn, allocate, calculate
from app.pricing.membership import Rule


def line(sale="1000", mrp="1500", rate="18", incl=False, qty="1", key=1, rule=None, product_id=None, cats=()):
    return LineIn(key=key, qty=D(qty), mrp=D(mrp), sale_value=D(sale), gst_rate=D(rate), includes_gst=incl,
                  member_rule=rule, product_id=product_id, category_ids=frozenset(cats))


def pct(v, source="plan"):
    return Rule("percentage", D(v), source)


GOLD = MembershipIn(plan_id=2, plan_name="Gold")
T = lambda r: r["totals"]  # noqa: E731


# ------------------------------------------------------------- spec price scenarios 1–8
@pytest.mark.parametrize("rate,sale,mrp,gst,total", [
    ("5", "100", "120", "5.00", "105.00"),      # 1. 5 %
    ("12", "250", "300", "30.00", "280.00"),    # 2. 12 %
    ("18", "1000", "1500", "180.00", "1180.00"),  # 3. 18 %
    ("28", "100", "150", "28.00", "128.00"),    # 4. 28 %
])
def test_gst_rates_exclusive(rate, sale, mrp, gst, total):
    r = calculate([line(sale, mrp, rate)])
    assert (T(r)["total_gst"], T(r)["grand_total"], T(r)["taxable_value"]) == (gst, total, f"{D(sale):.2f}")
    assert r["payable"] is True and r["engine_version"] == "1"


def test_gst_inclusive_extracts_tax_never_adds_it():          # 5.
    r = calculate([line("1180", "1180", "18", incl=True)])
    l0 = r["lines"][0]
    assert (l0["taxable_value"], l0["gst_amount"], l0["line_total"]) == ("1000.00", "180.00", "1180.00")
    assert T(r)["grand_total"] == "1180.00"                     # not 1180 + GST


def test_gst_exclusive_quantity():                            # 6.
    r = calculate([line("100", "120", "5", qty="2")])
    assert (T(r)["total_sale_value"], T(r)["total_gst"], T(r)["grand_total"], T(r)["total_mrp"]) == ("200.00", "10.00", "210.00", "240.00")


def test_intra_state_cgst_sgst_never_lose_a_paisa():          # 7.
    r = calculate([line("1", "2", "5")])                          # GST 0.05 → CGST 0.03 + SGST 0.02
    assert (T(r)["cgst"], T(r)["sgst"], T(r)["igst"], T(r)["total_gst"]) == ("0.03", "0.02", "0.00", "0.05")
    r = calculate([line()])
    assert (T(r)["cgst"], T(r)["sgst"]) == ("90.00", "90.00")


def test_inter_state_igst():                                  # 8.
    r = calculate([line()], policy=Policy(interstate=True))
    assert (T(r)["cgst"], T(r)["sgst"], T(r)["igst"]) == ("0.00", "0.00", "180.00") and r["interstate"] is True


# ------------------------------------------------------------- 9–13 discounts & vouchers
def test_percentage_voucher():                                # 9.  1000 − 10 % = 900 + 162 GST
    r = calculate([line()], voucher=VoucherIn("SAVE10", "percentage", D("10")))
    assert (T(r)["voucher_discount"], T(r)["taxable_value"], T(r)["total_gst"], T(r)["grand_total"]) == ("100.00", "900.00", "162.00", "1062.00")
    assert r["voucher"]["status"] == "applied"


def test_fixed_voucher():                                     # 10. 1000 − 150 = 850 + 153 GST
    r = calculate([line()], voucher=VoucherIn("FLAT150", "fixed", D("150")))
    assert (T(r)["voucher_discount"], T(r)["grand_total"]) == ("150.00", "1003.00")


def test_voucher_on_gst_inclusive_price():
    r = calculate([line("1180", "1180", "18", incl=True)], voucher=VoucherIn("SAVE10", "percentage", D("10")))
    l0 = r["lines"][0]                                            # 1062 incl. → 900 + 162
    assert (l0["voucher_discount"], l0["taxable_value"], l0["gst_amount"], l0["line_total"]) == ("118.00", "900.00", "162.00", "1062.00")


@pytest.mark.parametrize("voucher,disc", [
    (VoucherIn("BIG", "fixed", D("5000")), "1000.00"),                             # never more than the sale value
    (VoucherIn("HALF", "percentage", D("50"), max_discount=D("200")), "200.00"),   # capped by max discount
    (VoucherIn("ALL", "percentage", D("100")), "1000.00"),
])
def test_discount_greater_than_permitted_is_capped(voucher, disc):  # 13.
    r = calculate([line()], voucher=voucher)
    assert T(r)["voucher_discount"] == disc
    assert D(T(r)["grand_total"]) >= 0


def test_membership_plus_voucher_never_exceed_sale_value():
    r = calculate([line(rule=pct("90"))], membership=GOLD, voucher=VoucherIn("BIG", "fixed", D("500")))
    l0 = r["lines"][0]
    assert (l0["membership_discount"], l0["voucher_discount"], l0["taxable_value"], l0["line_total"]) == ("900.00", "100.00", "0.00", "0.00")


# ------------------------------------------------------------- 14 MRP protection
def test_mrp_protection():
    r = calculate([line("1000", "1100", "18")])                  # 1180 > MRP 1100
    assert r["lines"][0]["above_mrp"] is True and r["above_mrp"] == [1] and r["payable"] is False
    assert calculate([line("1000", "1100", "18")], policy=Policy(enforce_mrp=False))["payable"] is True
    ok = calculate([line("1000", "1100", "18", rule=pct("10"))], membership=GOLD)   # member price 1062 ≤ 1100
    assert ok["payable"] is True and ok["lines"][0]["above_mrp"] is False


def test_mrp_is_never_modified():
    r = calculate([line(rule=pct("50"))], membership=GOLD, voucher=VoucherIn("V", "fixed", D("100")))
    assert (r["lines"][0]["unit_mrp"], T(r)["total_mrp"]) == ("1500.00", "1500.00")
    assert T(r)["savings_vs_mrp"] == str(D("1500.00") - D(T(r)["grand_total"]))


# ------------------------------------------------------------- 15 rounding
def test_decimal_rounding():
    r = calculate([line("33.33", "50", "18", qty="3")])          # 99.99 × 18 % = 17.9982 → 18.00
    assert (T(r)["total_gst"], T(r)["grand_total"]) == ("18.00", "117.99")
    r = calculate([line("99.99", "99.99", "18", incl=True)])     # 99.99 / 1.18 = 84.737… → 84.74 + 15.25
    assert (r["lines"][0]["taxable_value"], r["lines"][0]["gst_amount"]) == ("84.74", "15.25")
    r = calculate([line("10", "20", "18", key=k) for k in (1, 2, 3)], voucher=VoucherIn("TEN", "fixed", D("10")))
    assert [l["voucher_discount"] for l in r["lines"]] == ["3.34", "3.33", "3.33"]   # adds up to exactly ₹10
    assert calculate([line("33.33", "50", "18", qty="3")], policy=Policy(round_off=True))["totals"]["round_off"] == "0.01"
    r = calculate([line("80", "100", "5", incl=True, qty="1.5")])  # 1.5 kg: 120 incl. → 114.29 + 5.71
    assert (r["lines"][0]["quantity"], r["lines"][0]["taxable_value"], r["lines"][0]["gst_amount"]) == ("1.5", "114.29", "5.71")


def test_allocate_always_sums_exactly_and_never_exceeds_a_weight():
    rnd = random.Random(7)
    for _ in range(300):
        weights = [D(rnd.randint(1, 500_000)) / 100 for _ in range(rnd.randint(1, 8))]
        total = D(rnd.randint(0, int(sum(weights) * 100))) / 100
        parts = allocate(total, weights)
        assert sum(parts) == total and all(D(0) <= p <= w for p, w in zip(parts, weights))
    assert allocate(D("100"), [D("50")]) == [D("50")]


# ------------------------------------------------------------- membership
def test_membership_rules_and_per_order_cap():
    lines = [line("400", "600", key=1, rule=pct("10")), line("600", "900", key=2, rule=pct("10"))]
    r = calculate(lines, membership=GOLD)
    assert T(r)["membership_discount"] == "100.00" and r["membership"]["capped"] is False
    capped = calculate(lines, membership=MembershipIn(2, "Gold", max_discount_per_order=D("50")))
    assert [l["membership_discount"] for l in capped["lines"]] == ["20.00", "30.00"] and capped["membership"]["capped"] is True
    # a rule only counts with a membership
    assert T(calculate(lines))["membership_discount"] == "0.00"
    r = calculate([line(rule=Rule("price", D("700"), "product"))], membership=GOLD)
    assert (r["lines"][0]["membership_discount"], r["lines"][0]["member_rule_source"], T(r)["grand_total"]) == ("300.00", "product", "826.00")


# ------------------------------------------------------------- stacking policy (scenario 9 logic)
def test_combinable_voucher_applies_after_membership():
    r = calculate([line(rule=pct("10"))], membership=GOLD, voucher=VoucherIn("SAVE10", "percentage", D("10")))
    # 1000 − 100 member = 900; − 10 % voucher on 900 = 90 → 810 + 145.80
    assert (T(r)["membership_discount"], T(r)["voucher_discount"], T(r)["grand_total"]) == ("100.00", "90.00", "955.80")
    assert r["stacking"] is None and r["membership"]["status"] == "applied"


@pytest.mark.parametrize("value,winner,total", [("150", "voucher", "1003.00"), ("50", "membership", "1062.00")])
def test_not_combinable_best_for_customer(value, winner, total):
    r = calculate([line(rule=pct("10"))], membership=GOLD, voucher=VoucherIn("V", "fixed", D(value), combinable_with_membership=False))
    assert r["stacking"]["decision"] == winner and T(r)["grand_total"] == total
    assert r["voucher"]["status"] == ("applied" if winner == "voucher" else "rejected")
    assert r["membership"]["status"] == ("replaced_by_voucher" if winner == "voucher" else "applied")


def test_store_setting_forbids_stacking_and_other_strategies():
    lines, v = [line(rule=pct("10"))], VoucherIn("V", "fixed", D("50"))
    r = calculate(lines, membership=GOLD, voucher=v, policy=Policy(allow_voucher_with_membership=False, non_stack_strategy="voucher_replaces"))
    assert (T(r)["membership_discount"], T(r)["voucher_discount"], T(r)["grand_total"]) == ("0.00", "50.00", "1121.00")
    r = calculate(lines, membership=GOLD, voucher=v, policy=Policy(allow_voucher_with_membership=False, non_stack_strategy="reject_voucher"))
    assert r["voucher"]["status"] == "rejected" and "can't be combined" in r["voucher"]["message"] and T(r)["grand_total"] == "1062.00"
    # without any membership discount there is nothing to conflict with
    r = calculate([line()], voucher=v, policy=Policy(allow_voucher_with_membership=False, non_stack_strategy="reject_voucher"))
    assert r["voucher"]["status"] == "applied"


# ------------------------------------------------------------- voucher eligibility (value rules)
def test_voucher_product_and_category_restrictions():
    lines = [line("1000", key=1, product_id=10, cats={1, 5}), line("500", "800", key=2, product_id=20, cats={2})]
    r = calculate(lines, voucher=VoucherIn("GHEE", "percentage", D("10"), product_ids=frozenset({10})))
    assert [l["voucher_discount"] for l in r["lines"]] == ["100.00", "0.00"]
    r = calculate(lines, voucher=VoucherIn("SUB", "percentage", D("10"), category_ids=frozenset({5})))   # subcategory id
    assert [l["voucher_discount"] for l in r["lines"]] == ["100.00", "0.00"]
    r = calculate(lines, voucher=VoucherIn("NONE", "percentage", D("10"), category_ids=frozenset({99})))
    assert r["voucher"]["status"] == "rejected" and "doesn't apply" in r["voucher"]["message"] and T(r)["voucher_discount"] == "0.00"


def test_minimum_purchase_counts_payable_value_after_membership():
    v = VoucherIn("MIN", "fixed", D("100"), min_purchase=D("1200"))
    r = calculate([line()], voucher=v)                           # 1180 < 1200
    assert r["voucher"]["status"] == "rejected" and r["voucher"]["message"] == "Add ₹20.00 more to your cart to use this voucher"
    assert calculate([line(qty="2")], voucher=v)["voucher"]["status"] == "applied"


# ------------------------------------------------------------- shipping
SHIP = dict(shipping_charge=D("40"), free_shipping_above=D("499"))


def test_shipping_charge_free_above_and_gst():
    r = calculate([line("100", "120", "5")], policy=Policy(**SHIP))       # goods 105 < 499
    t = T(r)                                                            # ₹40 incl. 5 % (highest rate in cart) → 38.10 + 1.90
    assert (t["shipping_charge"], t["shipping_taxable"], t["shipping_gst"], t["shipping_gst_rate"], t["grand_total"]) == ("40.00", "38.10", "1.90", "5", "145.00")
    assert (t["cgst"], t["sgst"]) == ("3.45", "3.45")                   # 2.50 + 0.95 each
    assert T(calculate([line()], policy=Policy(**SHIP)))["shipping_charge"] == "0.00"    # 1180 ≥ 499
    assert T(calculate([line("100", "120", "5")], policy=Policy(**SHIP, shipping_gst_mode="none")))["shipping_gst"] == "0.00"
    f = T(calculate([line("100", "120", "5")], policy=Policy(**SHIP, shipping_gst_mode="fixed_rate", shipping_gst_rate=D("18"))))
    assert (f["shipping_taxable"], f["shipping_gst"]) == ("33.90", "6.10")
    i = T(calculate([line("100", "120", "5")], policy=Policy(**SHIP, interstate=True)))
    assert (i["igst"], i["cgst"]) == ("6.90", "0.00")
    assert T(calculate([], policy=Policy(**SHIP)))["shipping_charge"] == "0.00"


def test_free_shipping_voucher():
    r = calculate([line("100", "120", "5")], voucher=VoucherIn("SHIPFREE", "free_shipping"), policy=Policy(**SHIP))
    t = T(r)
    assert (t["shipping_charge"], t["shipping_discount"], t["shipping_total"], t["grand_total"]) == ("40.00", "40.00", "0.00", "105.00")
    assert r["voucher"]["free_shipping"] is True and r["voucher"]["shipping_discount"] == "40.00"
    assert T(r)["total_discount"] == "40.00"


def test_empty_and_invalid_input():
    r = calculate([])
    assert r["payable"] is False and T(r)["grand_total"] == "0.00"
    with pytest.raises(ValueError):
        calculate([line(qty="0")])
    with pytest.raises(ValueError):
        calculate([line(sale="-1")])

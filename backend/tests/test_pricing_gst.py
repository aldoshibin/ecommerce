"""Pure unit tests for the GST arithmetic (no database). Expected values worked out by hand."""

from decimal import Decimal as D

import pytest

from app.pricing.gst import gst_on_exclusive, margin, money, split_inclusive, split_intra_state, unit_breakdown


@pytest.mark.parametrize("rate,gst,total", [
    ("5", "50.00", "1050.00"),
    ("12", "120.00", "1120.00"),
    ("18", "180.00", "1180.00"),
    ("28", "280.00", "1280.00"),
    ("40", "400.00", "1400.00"),
    ("0", "0.00", "1000.00"),
])
def test_exclusive_pricing_adds_gst_once(rate, gst, total):
    b = unit_breakdown("1000", "1500", rate, price_includes_gst=False)
    assert b.taxable_value == D("1000.00")
    assert b.gst_amount == D(gst)
    assert b.customer_pays == D(total)
    assert b.cgst + b.sgst == b.gst_amount


@pytest.mark.parametrize("rate,taxable,gst", [
    ("5", "952.38", "47.62"),     # 1000 × 100/105
    ("12", "892.86", "107.14"),   # 1000 × 100/112
    ("18", "847.46", "152.54"),   # 1000 × 100/118
    ("28", "781.25", "218.75"),   # 1000 × 100/128
    ("40", "714.29", "285.71"),
])
def test_inclusive_pricing_extracts_gst_without_adding_it(rate, taxable, gst):
    b = unit_breakdown("1000", "1500", rate, price_includes_gst=True)
    assert b.taxable_value == D(taxable) and b.gst_amount == D(gst)
    assert b.customer_pays == D("1000.00")  # GST is inside the price, not added on top
    assert b.taxable_value + b.gst_amount == D("1000.00")


def test_intra_state_split_never_loses_a_paisa():
    cgst, sgst = split_intra_state(D("47.63"))
    assert (cgst, sgst) == (D("23.82"), D("23.81")) and cgst + sgst == D("47.63")
    assert split_intra_state(D("0.01")) == (D("0.01"), D("0.00"))


def test_rounding_is_half_up():
    assert money("2.345") == D("2.35")
    assert money("2.344") == D("2.34")
    assert gst_on_exclusive(D("99.99"), D("18")) == D("18.00")   # 17.9982 → 18.00
    assert gst_on_exclusive(D("0.25"), D("18")) == D("0.05")     # 0.045 → 0.05 (not banker's 0.04)


def test_split_inclusive_sums_exactly_for_awkward_values():
    for gross in ("0.01", "1.00", "33.33", "99.99", "12345.67"):
        for rate in ("0.25", "3", "5", "12", "18", "28", "40"):
            t, g = split_inclusive(D(gross), D(rate))
            assert t + g == D(gross)
            assert g >= 0 and t >= 0


def test_mrp_protection_flag():
    # exclusive 1000 + 18% = 1180 > MRP 1150 → above MRP
    assert unit_breakdown("1000", "1150", "18", False).above_mrp is True
    assert unit_breakdown("1000", "1180", "18", False).above_mrp is False      # equal is allowed
    assert unit_breakdown("1150", "1150", "18", True).above_mrp is False       # inclusive never exceeds when sale ≤ MRP


def test_saving_vs_mrp():
    b = unit_breakdown("250", "275", "5", True)
    assert b.saving_vs_mrp == D("25.00") and b.saving_vs_mrp_pct == D("9.09")


def test_margin_uses_taxable_value():
    m, pct = margin(D("200"), D("250"), D("5"), True)   # taxable 238.10
    assert m == D("38.10") and pct == D("16.00")
    m, pct = margin(D("200"), D("250"), D("5"), False)  # taxable 250
    assert m == D("50.00") and pct == D("20.00")
    m, _ = margin(D("300"), D("250"), D("5"), False)
    assert m == D("-50.00")


def test_breakdown_serialises_money_as_strings():
    d = unit_breakdown("10", "12", "5", True).as_dict()
    assert d["customer_pays"] == "10.00" and isinstance(d["above_mrp"], bool)

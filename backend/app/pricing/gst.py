"""Pure GST / price arithmetic. Decimal only, no I/O — unit-testable and reused by every phase.

Conventions
- Money is rounded to 2 dp with ROUND_HALF_UP, only at the end of each calculation step.
- For intra-state supplies CGST is rounded and SGST = GST − CGST, so the halves always add up.
"""

from dataclasses import asdict, dataclass
from decimal import ROUND_HALF_UP, Decimal

TWO = Decimal("0.01")
HUNDRED = Decimal("100")
ZERO = Decimal("0")


def money(value) -> Decimal:
    return Decimal(value).quantize(TWO, rounding=ROUND_HALF_UP)


def gst_on_exclusive(taxable: Decimal, rate: Decimal) -> Decimal:
    """GST to add on top of a tax-exclusive amount."""
    return money(Decimal(taxable) * Decimal(rate) / HUNDRED)


def split_inclusive(gross: Decimal, rate: Decimal) -> tuple[Decimal, Decimal]:
    """Split a GST-inclusive amount into (taxable value, GST). taxable + gst == gross exactly."""
    gross = money(gross)
    taxable = money(gross * HUNDRED / (HUNDRED + Decimal(rate)))
    return taxable, gross - taxable


def split_intra_state(gst: Decimal) -> tuple[Decimal, Decimal]:
    """(CGST, SGST) for an intra-state supply."""
    cgst = money(Decimal(gst) / 2)
    return cgst, money(gst) - cgst


@dataclass(frozen=True)
class UnitPriceBreakdown:
    mrp: Decimal
    sale_value: Decimal
    gst_rate: Decimal
    price_includes_gst: bool
    taxable_value: Decimal
    gst_amount: Decimal
    cgst: Decimal
    sgst: Decimal
    customer_pays: Decimal
    saving_vs_mrp: Decimal
    saving_vs_mrp_pct: Decimal
    above_mrp: bool

    def as_dict(self) -> dict:
        return {k: (str(v) if isinstance(v, Decimal) else v) for k, v in asdict(self).items()}


def unit_breakdown(sale_value, mrp, gst_rate, price_includes_gst: bool) -> UnitPriceBreakdown:
    """What one unit costs a customer before any membership/voucher discount."""
    sale_value, mrp, gst_rate = money(sale_value), money(mrp), Decimal(gst_rate)
    if price_includes_gst:
        taxable, gst = split_inclusive(sale_value, gst_rate)
        pays = sale_value
    else:
        taxable = sale_value
        gst = gst_on_exclusive(sale_value, gst_rate)
        pays = taxable + gst
    cgst, sgst = split_intra_state(gst)
    saving = max(mrp - pays, ZERO)
    pct = money(saving * HUNDRED / mrp) if mrp > 0 else ZERO
    return UnitPriceBreakdown(mrp, sale_value, gst_rate, price_includes_gst, taxable, gst, cgst, sgst, pays,
                              saving, pct, pays > mrp)


def margin(purchase_cost, sale_value, gst_rate, price_includes_gst: bool) -> tuple[Decimal, Decimal | None]:
    """(gross margin per unit, margin % of net revenue). Purchase cost is taken as GST-exclusive
    (input tax credit is claimed), so it is compared with the taxable value, not the GST-inclusive price."""
    sale_value = money(sale_value)
    net = split_inclusive(sale_value, gst_rate)[0] if price_includes_gst else sale_value
    m = net - money(purchase_cost)
    pct = money(m * HUNDRED / net) if net > 0 else None
    return m, pct

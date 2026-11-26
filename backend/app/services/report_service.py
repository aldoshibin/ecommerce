"""Business reports. Every figure is computed here on the server from the stored orders, invoices,
purchases and stock ledger — never in the browser.

Conventions
- Periods are store calendar days (IST) from `date_from` to `date_to`, both inclusive.
- "Sales" are orders that were confirmed (not awaiting payment, not cancelled), dated by when they were
  placed. Refunds are counted when they were issued, so a refund in May for an April order lowers May.
- Amounts are rupees with paise, as strings in JSON; percentages are numbers.
- Purchase values, cost and profit appear only for staff with `reports.profit`.

Each report returns {key, title, period, sections: [{title, columns, rows, totals}], summary, notes}.
"""
from collections import defaultdict
from datetime import date, datetime, time, timedelta
from decimal import ROUND_HALF_UP, Decimal

from sqlalchemy import and_, case, func, select, text
from sqlalchemy.orm import Session

from app.core.clock import store_today
from app.core.exceptions import FieldErrors, Forbidden, NotFound
from app.core.states import state_name
from app.models.catalog import Category, Product, ProductStock, ProductVariant, StockTransaction
from app.models.coupon import Coupon, CouponUsage
from app.models.fulfilment import Invoice, Return, ReturnItem
from app.models.membership import CustomerMembership, MembershipPlan, MembershipTransaction
from app.models.order import Order, OrderItem, Refund
from app.models.purchasing import PurchaseReceipt, PurchaseReturn, Supplier, SupplierPayment
from app.models.user import User

D = Decimal
ZERO = D("0.00")
CENT = D("0.01")
IST = timedelta(hours=5, minutes=30)
COUNTED = ("pending", "cancelled")            # statuses that are NOT sales


def q2(v) -> Decimal:
    return D(v or 0).quantize(CENT, rounding=ROUND_HALF_UP)


def s2(v) -> str:
    return format(q2(v), "f")


def pct(part, whole) -> float | None:
    whole = D(whole or 0)
    return None if whole == 0 else float((D(part or 0) * 100 / whole).quantize(D("0.1"), rounding=ROUND_HALF_UP))


def bounds(d_from: date, d_to: date) -> tuple[datetime, datetime]:
    return datetime.combine(d_from, time.min) - IST, datetime.combine(d_to, time.min) - IST + timedelta(days=1)


def ist(col):
    return func.addtime(col, "05:30:00")


def col(key, label, typ="text"):
    return {"key": key, "label": label, "type": typ}


def section(title, columns, rows, totals=None, note=None):
    return {"title": title, "columns": columns, "rows": rows, "totals": totals, "note": note}


def _totals(rows, keys):
    return {k: s2(sum((D(r[k] or 0) for r in rows), ZERO)) for k in keys}


# ------------------------------------------------------------------ catalogue of reports
REPORTS = {
    "sales": {"title": "Sales", "description": "Daily, monthly or yearly sales with discounts, GST, delivery charges and refunds", "profit": False},
    "products": {"title": "Product-wise sales", "description": "Units and value sold per product, net of returns", "profit": False},
    "categories": {"title": "Category-wise sales", "description": "Sales by category, net of returns", "profit": False},
    "customers": {"title": "Customer-wise sales", "description": "What each customer bought, with refunds", "profit": False},
    "memberships": {"title": "Membership sales", "description": "Memberships sold, renewed and upgraded, revenue and active members", "profit": False},
    "vouchers": {"title": "Voucher usage", "description": "Uses and discounts given per voucher", "profit": False},
    "gst": {"title": "GST", "description": "Output GST from invoices and credit notes (rate-wise, HSN, B2B, states), membership fees and input GST on purchases", "profit": False},
    "inventory": {"title": "Inventory", "description": "Stock on hand, movements in the period and stock value", "profit": False},
    "purchases": {"title": "Purchases", "description": "Goods received, returns and payments per supplier", "profit": True},
    "pnl": {"title": "Profit & loss", "description": "Estimated gross profit: net revenue less cost of goods sold", "profit": True},
}


def catalogue(user: User) -> list[dict]:
    return [{"key": k, **v} for k, v in REPORTS.items() if not v["profit"] or can_profit(user)]


def can_profit(user: User) -> bool:
    return user.role_code == "super_admin" or "reports.profit" in user.permission_codes


def run(db: Session, key: str, user: User, d_from: date | None, d_to: date | None, group: str = "day") -> dict:
    if key not in REPORTS:
        raise NotFound("Unknown report")
    profit = can_profit(user)
    if REPORTS[key]["profit"] and not profit:
        raise Forbidden("This report needs the “View purchase value, profit and P&L” permission")
    today = store_today()
    d_to = d_to or today
    d_from = d_from or (d_to.replace(day=1) if key != "sales" or group == "day" else d_to.replace(month=1, day=1))
    if d_to < d_from:
        raise FieldErrors({"date_to": "Must be on or after the start date"})
    if (d_to - d_from).days > 366 * 5:
        raise FieldErrors({"date_from": "At most five years at a time"})
    fn = globals()[f"_r_{key}"]
    out = fn(db, d_from, d_to, profit=profit, group=group)
    out.update(key=key, title=REPORTS[key]["title"], date_from=d_from.isoformat(), date_to=d_to.isoformat(),
               generated_at=(datetime.utcnow() + IST).strftime("%d %b %Y, %H:%M"), with_profit=profit)
    return out


# ------------------------------------------------------------------ sales over time
def _period_keys(d_from: date, d_to: date, group: str) -> list[str]:
    keys, d = [], d_from
    if group == "day":
        if (d_to - d_from).days > 400:
            raise FieldErrors({"group": "Use monthly or yearly for ranges over a year"})
        while d <= d_to:
            keys.append(d.isoformat())
            d += timedelta(days=1)
    elif group == "month":
        y, m = d_from.year, d_from.month
        while (y, m) <= (d_to.year, d_to.month):
            keys.append(f"{y:04d}-{m:02d}")
            y, m = (y + 1, 1) if m == 12 else (y, m + 1)
    else:
        keys = [str(y) for y in range(d_from.year, d_to.year + 1)]
    return keys


def _period_expr(column, group):
    t = ist(column)
    return {"day": func.date(t), "month": func.date_format(t, "%Y-%m"), "year": func.year(t)}[group]


def _label(key: str, group: str) -> str:
    if group == "day":
        return datetime.strptime(key, "%Y-%m-%d").strftime("%d %b %Y")
    if group == "month":
        return datetime.strptime(key, "%Y-%m").strftime("%b %Y")
    return key


def _r_sales(db, d_from, d_to, *, profit, group):
    if group not in ("day", "month", "year"):
        raise FieldErrors({"group": "day, month or year"})
    start, end = bounds(d_from, d_to)
    per = _period_expr(Order.placed_at, group)
    rows = db.execute(select(per.label("p"), func.count(), func.sum(Order.total_sale_value), func.sum(Order.membership_discount),
                             func.sum(Order.voucher_discount), func.sum(Order.shipping_total), func.sum(Order.taxable_value),
                             func.sum(Order.total_gst), func.sum(Order.grand_total))
                      .where(Order.placed_at >= start, Order.placed_at < end, Order.status.notin_(COUNTED)).group_by("p")).all()
    data = {str(r[0]): r for r in rows}
    items = dict((str(p), q) for p, q in db.execute(
        select(_period_expr(Order.placed_at, group).label("p"), func.sum(OrderItem.quantity)).join(Order, Order.id == OrderItem.order_id)
        .where(Order.placed_at >= start, Order.placed_at < end, Order.status.notin_(COUNTED)).group_by("p")).all())
    rper = _period_expr(Refund.created_at, group)
    refunds = dict((str(p), a) for p, a in db.execute(select(rper.label("p"), func.sum(Refund.amount))
                                                      .where(Refund.created_at >= start, Refund.created_at < end, Refund.status != "failed")
                                                      .group_by("p")).all())
    out = []
    for k in _period_keys(d_from, d_to, group):
        r = data.get(k)
        net, ref = q2(r[8] if r else 0), q2(refunds.get(k))
        out.append({"period": _label(k, group), "orders": r[1] if r else 0, "units": format(D(items.get(k) or 0).normalize(), "f"),
                    "gross_sales": s2(r[2] if r else 0), "member_discount": s2(r[3] if r else 0), "voucher_discount": s2(r[4] if r else 0),
                    "delivery": s2(r[5] if r else 0), "taxable": s2(r[6] if r else 0), "gst": s2(r[7] if r else 0), "net_sales": s2(net),
                    "refunds": s2(ref), "net_after_refunds": s2(net - ref)})
    money_keys = ["gross_sales", "member_discount", "voucher_discount", "delivery", "taxable", "gst", "net_sales", "refunds", "net_after_refunds"]
    totals = {"period": "Total", "orders": sum(r["orders"] for r in out),
              "units": format(sum((D(r["units"]) for r in out), D(0)).normalize(), "f"), **_totals(out, money_keys)}
    cols = [col("period", {"day": "Date", "month": "Month", "year": "Year"}[group]), col("orders", "Orders", "number"), col("units", "Units", "number"),
            col("gross_sales", "Sale value", "money"), col("member_discount", "Member discount", "money"),
            col("voucher_discount", "Voucher discount", "money"), col("delivery", "Delivery charges", "money"), col("taxable", "Taxable value", "money"),
            col("gst", "GST", "money"), col("net_sales", "Net sales (incl. GST)", "money"), col("refunds", "Refunds", "money"),
            col("net_after_refunds", "Net after refunds", "money")]
    orders = totals["orders"]
    summary = [{"label": "Net sales", "value": totals["net_sales"], "type": "money"}, {"label": "Orders", "value": orders, "type": "number"},
               {"label": "Average order", "value": s2(D(totals["net_sales"]) / orders) if orders else "0.00", "type": "money"},
               {"label": "GST collected", "value": totals["gst"], "type": "money"},
               {"label": "Discounts given", "value": s2(D(totals["member_discount"]) + D(totals["voucher_discount"])), "type": "money"},
               {"label": "Refunds", "value": totals["refunds"], "type": "money"}]
    chart = [{"label": r["period"], "value": r["net_sales"], "orders": r["orders"]} for r in out]
    return {"group": group, "sections": [section("Sales", cols, out, totals)], "summary": summary, "chart": chart,
            "notes": ["Sales are confirmed orders by order date; refunds are counted on the day they were issued."]}


# ------------------------------------------------------------------ product / category / customer sales
def _sold_agg(db, start, end, keys):
    """Sales in the period (counted orders) grouped by `keys`, net of items that came back through refunded returns —
    aggregated by MySQL in one query (a year can be ~100k order lines)."""
    ret = (select(ReturnItem.order_item_id.label("oi"), func.sum(ReturnItem.quantity).label("rq"), func.sum(ReturnItem.refund_amount).label("ra"))
           .join(Return, Return.id == ReturnItem.return_id).where(Return.status == "refunded").group_by(ReturnItem.order_item_id).subquery())
    rq = func.coalesce(ret.c.rq, 0)
    kept = OrderItem.quantity - rq
    stmt = (select(*keys, func.count(func.distinct(OrderItem.order_id)), func.sum(kept), func.sum(rq),
                   func.sum(OrderItem.unit_sale_value * OrderItem.quantity),
                   func.sum(OrderItem.membership_discount + OrderItem.voucher_discount),
                   func.sum(OrderItem.taxable_value * kept / OrderItem.quantity), func.sum(OrderItem.gst_amount * kept / OrderItem.quantity),
                   func.sum(OrderItem.line_total - func.coalesce(ret.c.ra, 0)), func.sum(OrderItem.unit_purchase_cost * kept))
            .select_from(OrderItem).join(Order, Order.id == OrderItem.order_id).outerjoin(ret, ret.c.oi == OrderItem.id)
            .where(Order.placed_at >= start, Order.placed_at < end, Order.status.notin_(COUNTED)).group_by(*keys))
    if any(getattr(k, "table", None) is Category.__table__ for k in keys):
        stmt = stmt.outerjoin(Product, Product.id == OrderItem.product_id).outerjoin(Category, Category.id == Product.category_id)
    n = len(keys)
    out = []
    for r in db.execute(stmt).all():
        out.append((tuple(r[:n]), {"orders": r[n], "units": D(r[n + 1] or 0), "returned": D(r[n + 2] or 0), "gross": D(r[n + 3] or 0),
                                   "discount": D(r[n + 4] or 0), "taxable": D(r[n + 5] or 0), "gst": D(r[n + 6] or 0), "net": D(r[n + 7] or 0),
                                   "cost": D(r[n + 8] or 0)}))
    orders = db.execute(select(func.count()).select_from(Order).where(Order.placed_at >= start, Order.placed_at < end,
                                                                      Order.status.notin_(COUNTED))).scalar_one()
    return out, orders


def _measure_cols(profit):
    cols = [col("units", "Units sold", "number"), col("returned", "Returned", "number"), col("gross", "Sale value", "money"),
            col("discount", "Discounts", "money"), col("taxable", "Taxable value", "money"), col("gst", "GST", "money"),
            col("net", "Net sales", "money")]
    if profit:
        cols += [col("cost", "Cost of goods", "money"), col("profit", "Gross profit", "money"), col("margin", "Margin", "percent")]
    return cols


def _measure_row(a, profit):
    r = {"units": format(q2(a["units"]).normalize(), "f"), "returned": format(q2(a["returned"]).normalize(), "f"), "gross": s2(a["gross"]),
         "discount": s2(a["discount"]), "taxable": s2(a["taxable"]), "gst": s2(a["gst"]), "net": s2(a["net"])}
    if profit:
        r.update(cost=s2(a["cost"]), profit=s2(q2(a["taxable"]) - q2(a["cost"])), margin=pct(q2(a["taxable"]) - q2(a["cost"]), q2(a["taxable"])))
    return r


def _finish(rows, profit, first_cols, label_key):
    rows.sort(key=lambda r: D(r["net"]), reverse=True)
    keys = ["gross", "discount", "taxable", "gst", "net"] + (["cost", "profit"] if profit else [])
    totals = {label_key: "Total", **_totals(rows, keys),
              "units": format(sum((D(r["units"]) for r in rows), D(0)).normalize(), "f"),
              "returned": format(sum((D(r["returned"]) for r in rows), D(0)).normalize(), "f")}
    if profit:
        totals["margin"] = pct(D(totals["profit"]), D(totals["taxable"]))
    return totals


def _r_products(db, d_from, d_to, *, profit, group):
    start, end = bounds(d_from, d_to)
    acc, n_orders = _sold_agg(db, start, end, (OrderItem.variant_id, OrderItem.product_name, OrderItem.variant_name, OrderItem.sku))
    rows = [{"product": n + (f" – {vn}" if vn else "") + (" ⚠ no cost" if profit and a["units"] > 0 and a["cost"] == 0 else ""),
             "sku": sku, "orders": a["orders"], **_measure_row(a, profit)}
            for (vid, n, vn, sku), a in acc]
    totals = _finish(rows, profit, None, "product")
    totals["orders"] = n_orders
    cols = [col("product", "Product"), col("sku", "SKU"), col("orders", "Orders", "number")] + _measure_cols(profit)
    return {"sections": [section("Products", cols, rows, totals)], "summary": _summary_from(totals, profit),
            "chart": [{"label": r["product"], "value": r["net"]} for r in rows[:10]],
            "notes": ["Net of items returned and refunded. Product names are as they were sold."]
            + (["“⚠ no cost”: sold with no purchase cost recorded, so its profit is overstated."] if any("⚠" in r["product"] for r in rows) else [])}


def _r_categories(db, d_from, d_to, *, profit, group):
    start, end = bounds(d_from, d_to)
    acc, n_orders = _sold_agg(db, start, end, (Category.name,))
    rows = [{"category": c or "—", "orders": a["orders"], **_measure_row(a, profit)} for (c,), a in acc]
    totals = _finish(rows, profit, None, "category")
    totals["orders"] = n_orders
    for r in rows:
        r["share"] = pct(D(r["net"]), D(totals["net"]))
    cols = [col("category", "Category"), col("orders", "Orders", "number")] + _measure_cols(profit) + [col("share", "Share of sales", "percent")]
    return {"sections": [section("Categories", cols, rows, totals)], "summary": _summary_from(totals, profit),
            "chart": [{"label": r["category"], "value": r["net"]} for r in rows[:8]],
            "notes": ["Grouped by each product's current main category."]}


def _summary_from(t, profit):
    s = [{"label": "Net sales", "value": t["net"], "type": "money"}, {"label": "Units sold", "value": t["units"], "type": "number"},
         {"label": "Discounts", "value": t["discount"], "type": "money"}, {"label": "GST", "value": t["gst"], "type": "money"}]
    if profit:
        s += [{"label": "Gross profit", "value": t["profit"], "type": "money"}, {"label": "Margin", "value": t["margin"], "type": "percent"}]
    return s


def _r_customers(db, d_from, d_to, *, profit, group):
    start, end = bounds(d_from, d_to)
    rows = db.execute(select(Order.user_id, func.count(), func.sum(Order.grand_total), func.sum(Order.amount_refunded),
                             func.sum(Order.membership_discount + Order.voucher_discount), func.max(Order.placed_at))
                      .where(Order.placed_at >= start, Order.placed_at < end, Order.status.notin_(COUNTED)).group_by(Order.user_id)).all()
    users = {u.id: u for u in db.execute(select(User).where(User.id.in_([r[0] for r in rows] or [0]))).scalars()}
    now = datetime.utcnow()
    plans = dict(db.execute(select(CustomerMembership.user_id, MembershipPlan.name).join(MembershipPlan, MembershipPlan.id == CustomerMembership.plan_id)
                            .where(CustomerMembership.status == "active", CustomerMembership.starts_at <= now, CustomerMembership.ends_at > now,
                                   CustomerMembership.user_id.in_([r[0] for r in rows] or [0]))).all())
    out = []
    for uid, n, total, refunded, disc, last in rows:
        u = users.get(uid)
        out.append({"customer": u.full_name if u else f"#{uid}", "email": u.email if u else "", "phone": (u.phone or "") if u else "",
                    "membership": plans.get(uid, ""), "orders": n, "spent": s2(total), "saved": s2(disc), "refunds": s2(refunded),
                    "net": s2(q2(total) - q2(refunded)), "average": s2(D(total or 0) / n), "last_order": (last + IST).strftime("%d %b %Y")})
    out.sort(key=lambda r: D(r["net"]), reverse=True)
    totals = {"customer": "Total", "orders": sum(r["orders"] for r in out), **_totals(out, ["spent", "saved", "refunds", "net"])}
    cols = [col("customer", "Customer"), col("email", "Email"), col("phone", "Phone"), col("membership", "Member"), col("orders", "Orders", "number"),
            col("spent", "Spent (incl. GST)", "money"), col("saved", "Saved", "money"), col("refunds", "Refunds", "money"), col("net", "Net", "money"),
            col("average", "Average order", "money"), col("last_order", "Last order")]
    summary = [{"label": "Buying customers", "value": len(out), "type": "number"}, {"label": "Orders", "value": totals["orders"], "type": "number"},
               {"label": "Net sales", "value": totals["net"], "type": "money"},
               {"label": "Repeat customers", "value": sum(1 for r in out if r["orders"] > 1), "type": "number"}]
    return {"sections": [section("Customers", cols, out, totals)], "summary": summary,
            "chart": [{"label": r["customer"], "value": r["net"]} for r in out[:10]], "notes": []}


# ------------------------------------------------------------------ memberships and vouchers
def _r_memberships(db, d_from, d_to, *, profit, group):
    start, end = bounds(d_from, d_to)
    plans = {p.id: p for p in db.execute(select(MembershipPlan)).scalars()}
    acc: dict = defaultdict(lambda: defaultdict(D))
    for m in db.execute(select(CustomerMembership).where(CustomerMembership.activated_at >= start, CustomerMembership.activated_at < end)).scalars():
        a = acc[m.plan_id]
        a[m.kind] += 1
        a["sold"] += 1
        a["taxable"] += D(m.fee_taxable) if D(m.amount_paid) > 0 else 0
        a["gst"] += D(m.fee_gst) if D(m.amount_paid) > 0 else 0
    for t, amount, plan_id in db.execute(select(MembershipTransaction.type, MembershipTransaction.amount, CustomerMembership.plan_id)
                                         .join(CustomerMembership, CustomerMembership.id == MembershipTransaction.customer_membership_id)
                                         .where(MembershipTransaction.created_at >= start, MembershipTransaction.created_at < end)).all():
        acc[plan_id]["received" if t == "payment" else "refunded"] += D(amount)
    now = datetime.utcnow()
    active = dict(db.execute(select(CustomerMembership.plan_id, func.count()).where(CustomerMembership.status == "active",
                                                                                     CustomerMembership.starts_at <= now, CustomerMembership.ends_at > now)
                             .group_by(CustomerMembership.plan_id)).all())
    rows = []
    for pid in sorted(set(acc) | set(active), key=lambda i: plans[i].rank if i in plans else 0):
        a = acc[pid]
        rows.append({"plan": plans[pid].name if pid in plans else f"#{pid}", "new": int(a["new"]), "renewal": int(a["renewal"]),
                     "upgrade": int(a["upgrade"]), "complimentary": int(a["complimentary"]), "received": s2(a["received"]),
                     "refunded": s2(a["refunded"]), "net": s2(a["received"] - a["refunded"]), "taxable": s2(a["taxable"]), "gst": s2(a["gst"]),
                     "active_now": active.get(pid, 0)})
    totals = {"plan": "Total", **{k: sum(r[k] for r in rows) for k in ("new", "renewal", "upgrade", "complimentary", "active_now")},
              **_totals(rows, ["received", "refunded", "net", "taxable", "gst"])}
    cols = [col("plan", "Plan"), col("new", "New", "number"), col("renewal", "Renewals", "number"), col("upgrade", "Upgrades", "number"),
            col("complimentary", "Complimentary", "number"), col("received", "Fees received", "money"), col("refunded", "Refunded", "money"),
            col("net", "Net revenue", "money"), col("taxable", "Taxable value", "money"), col("gst", "GST", "money"),
            col("active_now", "Active members now", "number")]
    summary = [{"label": "Memberships sold", "value": totals["new"] + totals["renewal"] + totals["upgrade"], "type": "number"},
               {"label": "Membership revenue", "value": totals["net"], "type": "money"},
               {"label": "Active members", "value": totals["active_now"], "type": "number"}]
    return {"sections": [section("Plans", cols, rows, totals)], "summary": summary, "chart": [{"label": r["plan"], "value": r["net"]} for r in rows],
            "notes": ["Fees and refunds are counted when received or paid back; counts by activation date."]}


def _r_vouchers(db, d_from, d_to, *, profit, group):
    start, end = bounds(d_from, d_to)
    rows = db.execute(select(Coupon.code, Coupon.description, Coupon.discount_type, func.count(CouponUsage.id),
                             func.sum(case((CouponUsage.reversed_at.isnot(None), 1), else_=0)),
                             func.sum(case((CouponUsage.reversed_at.is_(None), CouponUsage.discount_amount), else_=0)),
                             func.count(func.distinct(CouponUsage.user_id)),
                             func.sum(case((CouponUsage.reversed_at.is_(None), Order.grand_total), else_=0)))
                      .join(CouponUsage, CouponUsage.coupon_id == Coupon.id).outerjoin(Order, Order.id == CouponUsage.order_id)
                      .where(CouponUsage.used_at >= start, CouponUsage.used_at < end).group_by(Coupon.id)).all()
    out = [{"code": c, "description": d or "", "type": {"percentage": "% off", "fixed": "₹ off", "free_shipping": "Free delivery"}[t],
            "uses": int(n) - int(rev or 0), "reversed": int(rev or 0), "customers": int(cust), "discount": s2(disc), "order_value": s2(ov),
            "avg_discount": s2(D(disc or 0) / (int(n) - int(rev or 0))) if int(n) - int(rev or 0) else "0.00"}
           for c, d, t, n, rev, disc, cust, ov in rows]
    out.sort(key=lambda r: D(r["discount"]), reverse=True)
    totals = {"code": "Total", "uses": sum(r["uses"] for r in out), "reversed": sum(r["reversed"] for r in out),
              "customers": "", **_totals(out, ["discount", "order_value"])}
    cols = [col("code", "Voucher"), col("description", "Description"), col("type", "Type"), col("uses", "Uses", "number"),
            col("reversed", "Given back", "number"), col("customers", "Customers", "number"), col("discount", "Discount given", "money"),
            col("order_value", "Order value", "money"), col("avg_discount", "Avg. discount", "money")]
    summary = [{"label": "Voucher uses", "value": totals["uses"], "type": "number"},
               {"label": "Discount given", "value": totals["discount"], "type": "money"},
               {"label": "Orders with vouchers", "value": totals["order_value"], "type": "money"}]
    return {"sections": [section("Vouchers", cols, out, totals)], "summary": summary, "chart": [{"label": r["code"], "value": r["discount"]} for r in out[:10]],
            "notes": ["“Given back” = uses released when an order was cancelled."]}


# ------------------------------------------------------------------ GST
def _r_gst(db, d_from, d_to, *, profit, group):
    start, end = bounds(d_from, d_to)
    # Invoice lines are summed by MySQL (JSON_TABLE over the frozen invoice lines; credit notes count negative).
    # Plain SQL literals with bound :s/:e — nothing is interpolated into these statements.
    p = {"s": start, "e": end}
    rate_acc: dict = defaultdict(lambda: defaultdict(D))
    hsn_acc: dict = defaultdict(lambda: defaultdict(D))
    for rate, hsn, tx, cg, sg, ig, qty in db.execute(text("""
            SELECT jt.rate, COALESCE(jt.hsn, '—'), SUM(IF(i.doc_type = 'credit_note', -1, 1) * jt.taxable), SUM(IF(i.doc_type = 'credit_note', -1, 1) * jt.cgst), SUM(IF(i.doc_type = 'credit_note', -1, 1) * jt.sgst),
                   SUM(IF(i.doc_type = 'credit_note', -1, 1) * jt.igst), SUM(IF(jt.kind = 'item', IF(i.doc_type = 'credit_note', -1, 1) * jt.qty, 0))
            FROM invoices i, JSON_TABLE(i.`lines`, '$[*]' COLUMNS (
                rate VARCHAR(10) PATH '$.gst_rate', hsn VARCHAR(20) PATH '$.hsn', kind VARCHAR(16) PATH '$.kind',
                qty DECIMAL(14,3) PATH '$.quantity', taxable DECIMAL(14,2) PATH '$.taxable_value', cgst DECIMAL(14,2) PATH '$.cgst',
                sgst DECIMAL(14,2) PATH '$.sgst', igst DECIMAL(14,2) PATH '$.igst')) jt
            WHERE i.issued_at >= :s AND i.issued_at < :e
            GROUP BY jt.rate, COALESCE(jt.hsn, '—')"""), p).all():
        for acc in (rate_acc[rate], hsn_acc[(hsn, rate)]):
            acc["taxable"] += D(tx)
            acc["cgst"] += D(cg)
            acc["sgst"] += D(sg)
            acc["igst"] += D(ig)
        hsn_acc[(hsn, rate)]["qty"] += D(qty)
    b2b = [{"number": n, "type": "Credit note" if t == "credit_note" else "Invoice", "date": (at + IST).strftime("%d %b %Y"), "gstin": g,
            "customer": cust or "", "pos": f"{pos} {state_name(pos)}", "taxable": s2(D(sg_) * D(tx)), "cgst": s2(D(sg_) * D(cg)),
            "sgst": s2(D(sg_) * D(sgst)), "igst": s2(D(sg_) * D(ig)), "total": s2(D(sg_) * D(tot))}
           for n, t, at, g, cust, pos, sg_, tx, cg, sgst, ig, tot in db.execute(text("""
            SELECT i.number, i.doc_type, i.issued_at, NULLIF(JSON_UNQUOTE(JSON_EXTRACT(i.buyer, '$.gstin')), 'null'), JSON_UNQUOTE(JSON_EXTRACT(i.buyer, '$.name')), i.place_of_supply, IF(i.doc_type = 'credit_note', -1, 1),
                   i.taxable_value, i.cgst, i.sgst, i.igst, i.total_amount
            FROM invoices i WHERE i.issued_at >= :s AND i.issued_at < :e AND COALESCE(NULLIF(JSON_UNQUOTE(JSON_EXTRACT(i.buyer, '$.gstin')), 'null'), '') <> '' ORDER BY i.issued_at, i.id"""), p).all()]
    state_acc: dict = defaultdict(lambda: defaultdict(D))
    for pos, tx, cg, sg, ig in db.execute(text("""
            SELECT i.place_of_supply, SUM(IF(i.doc_type = 'credit_note', -1, 1) * i.taxable_value), SUM(IF(i.doc_type = 'credit_note', -1, 1) * i.cgst), SUM(IF(i.doc_type = 'credit_note', -1, 1) * i.sgst), SUM(IF(i.doc_type = 'credit_note', -1, 1) * i.igst)
            FROM invoices i WHERE i.issued_at >= :s AND i.issued_at < :e AND COALESCE(NULLIF(JSON_UNQUOTE(JSON_EXTRACT(i.buyer, '$.gstin')), 'null'), '') = '' GROUP BY i.place_of_supply"""), p).all():
        state_acc[pos].update(taxable=D(tx), cgst=D(cg), sgst=D(sg), igst=D(ig))
    doc_counts = dict(db.execute(select(Invoice.doc_type, func.count()).where(Invoice.issued_at >= start, Invoice.issued_at < end)
                                 .group_by(Invoice.doc_type)).all())

    def taxrow(a):
        return {"taxable": s2(a["taxable"]), "cgst": s2(a["cgst"]), "sgst": s2(a["sgst"]), "igst": s2(a["igst"]),
                "tax": s2(a["cgst"] + a["sgst"] + a["igst"])}
    tax_cols = [col("taxable", "Taxable value", "money"), col("cgst", "CGST", "money"), col("sgst", "SGST", "money"), col("igst", "IGST", "money"),
                col("tax", "Total tax", "money")]
    rate_rows = [{"rate": f"{r}%", **taxrow(a)} for r, a in sorted(rate_acc.items(), key=lambda x: D(x[0]))]
    rate_tot = {"rate": "Total", **_totals(rate_rows, ["taxable", "cgst", "sgst", "igst", "tax"])}
    hsn_rows = [{"hsn": h, "rate": f"{r}%", "qty": format(q2(a["qty"]).normalize(), "f") if h != "—" else "", **taxrow(a)}
                for (h, r), a in sorted(hsn_acc.items(), key=lambda x: (x[0][0], D(x[0][1])))]
    state_rows = [{"state": f"{s} {state_name(s)}", **taxrow(a)} for s, a in sorted(state_acc.items())]
    # membership fees (a service; GST included in the fee)
    mrow = db.execute(select(func.coalesce(func.sum(CustomerMembership.fee_taxable), 0), func.coalesce(func.sum(CustomerMembership.fee_gst), 0))
                      .where(CustomerMembership.activated_at >= start, CustomerMembership.activated_at < end, CustomerMembership.amount_paid > 0)).one()
    # input GST on purchases
    rec = db.execute(select(func.coalesce(func.sum(PurchaseReceipt.taxable_value), 0), func.coalesce(func.sum(PurchaseReceipt.cgst), 0),
                            func.coalesce(func.sum(PurchaseReceipt.sgst), 0), func.coalesce(func.sum(PurchaseReceipt.igst), 0))
                     .where(PurchaseReceipt.status == "confirmed", PurchaseReceipt.received_date >= d_from, PurchaseReceipt.received_date <= d_to)).one()
    prt = db.execute(select(func.coalesce(func.sum(PurchaseReturn.taxable_value), 0), func.coalesce(func.sum(PurchaseReturn.cgst), 0),
                            func.coalesce(func.sum(PurchaseReturn.sgst), 0), func.coalesce(func.sum(PurchaseReturn.igst), 0))
                     .where(PurchaseReturn.return_date >= d_from, PurchaseReturn.return_date <= d_to)).one()
    inp = {k: D(rec[i]) - D(prt[i]) for i, k in enumerate(("taxable", "cgst", "sgst", "igst"))}
    out_tax = D(rate_tot["tax"]) + D(mrow[1])
    in_tax = inp["cgst"] + inp["sgst"] + inp["igst"]
    overview = [
        {"line": "Outward supplies — goods & delivery (invoices less credit notes)", "taxable": rate_tot["taxable"], "tax": rate_tot["tax"]},
        {"line": "Outward supplies — membership fees", "taxable": s2(mrow[0]), "tax": s2(mrow[1])},
        {"line": "Input GST — purchases received less purchase returns", "taxable": s2(inp["taxable"]), "tax": s2(in_tax)},
        {"line": "Estimated net GST payable (output − input)", "taxable": "", "tax": s2(out_tax - in_tax)},
    ]
    inv_n, cn_n = doc_counts.get("invoice", 0), doc_counts.get("credit_note", 0)
    sections = [
        section("Summary", [col("line", "Item"), col("taxable", "Taxable value", "money"), col("tax", "GST", "money")], overview),
        section("Rate-wise (outward, net of credit notes)", [col("rate", "GST rate")] + tax_cols, rate_rows, rate_tot),
        section("HSN summary", [col("hsn", "HSN"), col("rate", "Rate"), col("qty", "Quantity", "number")] + tax_cols, hsn_rows,
                {"hsn": "Total", "rate": "", "qty": "", **_totals(hsn_rows, ["taxable", "cgst", "sgst", "igst", "tax"])},
                note="Delivery charges appear under “—” (no HSN printed)."),
        section("B2B (customers with a GSTIN)", [col("number", "Document"), col("type", "Type"), col("date", "Date"), col("gstin", "GSTIN"),
                                                  col("customer", "Customer"), col("pos", "Place of supply")] + tax_cols[:4] + [col("total", "Total", "money")],
                b2b, {"number": "Total", **_totals(b2b, ["taxable", "cgst", "sgst", "igst", "total"])} if b2b else None),
        section("B2C by place of supply", [col("state", "State")] + tax_cols, state_rows,
                {"state": "Total", **_totals(state_rows, ["taxable", "cgst", "sgst", "igst", "tax"])} if state_rows else None),
        section("Input GST on purchases", [col("line", "Item"), col("taxable", "Taxable value", "money"), col("cgst", "CGST", "money"),
                                            col("sgst", "SGST", "money"), col("igst", "IGST", "money")],
                [{"line": "Goods received", "taxable": s2(rec[0]), "cgst": s2(rec[1]), "sgst": s2(rec[2]), "igst": s2(rec[3])},
                 {"line": "Less: purchase returns", "taxable": s2(-D(prt[0])), "cgst": s2(-D(prt[1])), "sgst": s2(-D(prt[2])), "igst": s2(-D(prt[3]))}],
                {"line": "Net input", "taxable": s2(inp["taxable"]), "cgst": s2(inp["cgst"]), "sgst": s2(inp["sgst"]), "igst": s2(inp["igst"])}),
    ]
    summary = [{"label": "Output GST", "value": s2(out_tax), "type": "money"}, {"label": "Input GST", "value": s2(in_tax), "type": "money"},
               {"label": "Net payable (est.)", "value": s2(out_tax - in_tax), "type": "money"},
               {"label": "Invoices / credit notes", "value": f"{inv_n} / {cn_n}", "type": "text"}]
    return {"sections": sections, "summary": summary, "chart": [{"label": r["rate"], "value": r["tax"]} for r in rate_rows],
            "notes": ["Based on invoices and credit notes issued in the period (not on order dates). For filing, reconcile with your CA; "
                      "input credit depends on suppliers' filings."]}


# ------------------------------------------------------------------ purchases
def _r_purchases(db, d_from, d_to, *, profit, group):
    sup = {s.id: s for s in db.execute(select(Supplier)).scalars()}
    acc: dict = defaultdict(lambda: defaultdict(D))
    for sid, n, tx, tax, tot in db.execute(select(PurchaseReceipt.supplier_id, func.count(), func.sum(PurchaseReceipt.taxable_value),
                                                  func.sum(PurchaseReceipt.cgst + PurchaseReceipt.sgst + PurchaseReceipt.igst), func.sum(PurchaseReceipt.total))
                                           .where(PurchaseReceipt.status == "confirmed", PurchaseReceipt.received_date >= d_from,
                                                  PurchaseReceipt.received_date <= d_to).group_by(PurchaseReceipt.supplier_id)).all():
        a = acc[sid]
        a["receipts"], a["taxable"], a["gst"], a["received"] = D(n), D(tx), D(tax), D(tot)
    for sid, tot in db.execute(select(PurchaseReturn.supplier_id, func.sum(PurchaseReturn.total)).where(
            PurchaseReturn.return_date >= d_from, PurchaseReturn.return_date <= d_to).group_by(PurchaseReturn.supplier_id)).all():
        acc[sid]["returned"] = D(tot)
    for sid, tot in db.execute(select(SupplierPayment.supplier_id, func.sum(SupplierPayment.amount)).where(
            SupplierPayment.paid_on >= d_from, SupplierPayment.paid_on <= d_to).group_by(SupplierPayment.supplier_id)).all():
        acc[sid]["paid"] = D(tot)
    from app.services.purchase_service import supplier_balances  # noqa: PLC0415
    bals = supplier_balances(db, list(acc))
    rows = []
    for sid, a in acc.items():
        s = sup.get(sid)
        bal = (bals.get(sid) or {}).get("outstanding")
        rows.append({"supplier": s.name if s else f"#{sid}", "gstin": (s.gstin or "") if s else "", "receipts": int(a["receipts"]),
                     "taxable": s2(a["taxable"]), "gst": s2(a["gst"]), "received": s2(a["received"]), "returned": s2(a["returned"]),
                     "net": s2(a["received"] - a["returned"]), "paid": s2(a["paid"]), "balance": s2(bal) if bal is not None else ""})
    rows.sort(key=lambda r: D(r["net"]), reverse=True)
    totals = {"supplier": "Total", "gstin": "", "receipts": sum(r["receipts"] for r in rows),
              **_totals(rows, ["taxable", "gst", "received", "returned", "net", "paid"] + (["balance"] if rows and rows[0]["balance"] != "" else []))}
    cols = [col("supplier", "Supplier"), col("gstin", "GSTIN"), col("receipts", "Receipts", "number"), col("taxable", "Taxable value", "money"),
            col("gst", "GST", "money"), col("received", "Goods received", "money"), col("returned", "Returned", "money"),
            col("net", "Net purchases", "money"), col("paid", "Paid in period", "money"), col("balance", "Owed now", "money")]
    summary = [{"label": "Net purchases", "value": totals["net"], "type": "money"}, {"label": "Input GST", "value": totals["gst"], "type": "money"},
               {"label": "Paid to suppliers", "value": totals["paid"], "type": "money"}]
    return {"sections": [section("Suppliers", cols, rows, totals)], "summary": summary,
            "chart": [{"label": r["supplier"], "value": r["net"]} for r in rows[:10]],
            "notes": ["Goods received are confirmed goods receipts dated in the period."]}


# ------------------------------------------------------------------ inventory
def _r_inventory(db, d_from, d_to, *, profit, group):
    from app.services.inventory_service import _base, _status  # noqa: PLC0415
    start, end = bounds(d_from, d_to)
    stmt, _avail = _base()
    stock = db.execute(stmt.order_by(Product.name, ProductVariant.id)).all()
    mv = defaultdict(lambda: defaultdict(D))
    for vid, typ, qty in db.execute(select(StockTransaction.variant_id, StockTransaction.type, func.sum(StockTransaction.quantity))
                                    .where(StockTransaction.created_at >= start, StockTransaction.created_at < end)
                                    .group_by(StockTransaction.variant_id, StockTransaction.type)).all():
        mv[vid][typ] = D(qty)
    cats = dict(db.execute(select(Category.id, Category.name)).all())
    rows, counts = [], {"ok": 0, "low": 0, "out": 0}
    for v, p, s, av in stock:
        qty = D(s.quantity) if s else D(0)
        m = mv[v.id]
        status = _status(D(av), D(p.min_stock))
        counts[status] += 1
        r = {"product": p.name + (f" – {v.name}" if v.name else ""), "sku": v.sku, "category": cats.get(p.category_id, ""),
             "on_hand": _n(qty), "reserved": _n(s.reserved_quantity if s else 0), "available": _n(av), "min_stock": _n(p.min_stock),
             "status": {"ok": "In stock", "low": "Low", "out": "Out of stock"}[status],
             "received": _n(m["purchase_receipt"] + m["opening"]), "sold": _n(-(m["sale"])), "customer_returns": _n(m["sale_return"] + m["cancellation"]),
             "supplier_returns": _n(-(m["purchase_return"])), "adjusted": _n(m["adjustment_in"] + m["adjustment_out"])}
        if profit:
            avg = D(s.avg_cost) if s else D(0)
            r.update(avg_cost=s2(avg), value=s2(qty * avg))
        rows.append(r)
    totals = {"product": "Total", **{k: _n(sum((D(r[k]) for r in rows), D(0))) for k in ("on_hand", "reserved", "available", "received", "sold",
                                                                                         "customer_returns", "supplier_returns", "adjusted")}}
    if profit:
        totals["value"] = s2(sum((D(r["value"]) for r in rows), D(0)))
    cols = [col("product", "Product"), col("sku", "SKU"), col("category", "Category"), col("on_hand", "On hand", "number"),
            col("reserved", "Reserved", "number"), col("available", "Available", "number"), col("min_stock", "Min.", "number"), col("status", "Status"),
            col("received", "Received", "number"), col("sold", "Sold", "number"), col("customer_returns", "Back from customers", "number"),
            col("supplier_returns", "Returned to suppliers", "number"), col("adjusted", "Adjusted", "number")]
    if profit:
        cols += [col("avg_cost", "Avg. cost", "money"), col("value", "Stock value", "money")]
    summary = [{"label": "SKUs", "value": len(rows), "type": "number"}, {"label": "Low stock", "value": counts["low"], "type": "number"},
               {"label": "Out of stock", "value": counts["out"], "type": "number"}, {"label": "Units on hand", "value": totals["on_hand"], "type": "number"}]
    if profit:
        summary.append({"label": "Stock value (at cost)", "value": totals["value"], "type": "money"})
    return {"sections": [section("Stock", cols, rows, totals)], "summary": summary, "chart": [],
            "notes": ["Stock levels are as of now; movement columns cover the selected period."]}


def _n(v) -> str:
    return format(D(v or 0).quantize(D("0.001")).normalize(), "f")


# ------------------------------------------------------------------ profit & loss
def _r_pnl(db, d_from, d_to, *, profit, group):
    start, end = bounds(d_from, d_to)
    o = db.execute(select(func.coalesce(func.sum(Order.taxable_value), 0), func.coalesce(func.sum(Order.shipping_total), 0),
                          func.coalesce(func.sum(Order.membership_discount + Order.voucher_discount), 0), func.count())
                   .where(Order.placed_at >= start, Order.placed_at < end, Order.status.notin_(COUNTED))).one()
    items = db.execute(select(func.coalesce(func.sum(OrderItem.taxable_value), 0), func.coalesce(func.sum(OrderItem.unit_purchase_cost * OrderItem.quantity), 0))
                       .join(Order, Order.id == OrderItem.order_id)
                       .where(Order.placed_at >= start, Order.placed_at < end, Order.status.notin_(COUNTED))).one()
    goods, cogs = D(items[0]), D(items[1])
    no_cost = db.execute(select(func.count(), func.coalesce(func.sum(OrderItem.taxable_value), 0)).join(Order, Order.id == OrderItem.order_id)
                         .where(Order.placed_at >= start, Order.placed_at < end, Order.status.notin_(COUNTED), OrderItem.unit_purchase_cost <= 0)).one()
    delivery = D(o[0]) - goods                                     # order taxable value = items + delivery (ex-GST)
    # returns refunded in the period: taxable value given back (from credit notes) and cost of items restocked
    cn = db.execute(select(func.coalesce(func.sum(Invoice.taxable_value), 0)).where(Invoice.doc_type == "credit_note", Invoice.return_id.isnot(None),
                                                                                      Invoice.issued_at >= start, Invoice.issued_at < end)).scalar_one()
    restocked_cost = db.execute(select(func.coalesce(func.sum(StockTransaction.quantity * StockTransaction.unit_cost), 0))
                                .where(StockTransaction.type == "sale_return", StockTransaction.created_at >= start, StockTransaction.created_at < end)).scalar_one()
    returned_cost_all = db.execute(select(func.coalesce(func.sum(ReturnItem.quantity * OrderItem.unit_purchase_cost), 0))
                                   .join(OrderItem, OrderItem.id == ReturnItem.order_item_id).join(Return, Return.id == ReturnItem.return_id)
                                   .where(Return.status == "refunded", Return.refunded_at >= start, Return.refunded_at < end)).scalar_one()
    memb = db.execute(select(func.coalesce(func.sum(CustomerMembership.fee_taxable), 0))
                      .where(CustomerMembership.activated_at >= start, CustomerMembership.activated_at < end, CustomerMembership.amount_paid > 0)).scalar_one()
    memb_ref = db.execute(select(func.coalesce(func.sum(MembershipTransaction.amount), 0)).where(MembershipTransaction.type == "refund",
                                                                                                MembershipTransaction.created_at >= start,
                                                                                                MembershipTransaction.created_at < end)).scalar_one()
    rate = D("18")
    memb_ref_taxable = D(memb_ref) * 100 / (100 + rate)
    writeoff = db.execute(select(func.coalesce(func.sum(StockTransaction.quantity * func.coalesce(StockTransaction.unit_cost, ProductStock.avg_cost)), 0))
                          .join(ProductStock, ProductStock.variant_id == StockTransaction.variant_id)
                          .where(StockTransaction.type.in_(("adjustment_out", "adjustment_in")), StockTransaction.created_at >= start,
                                 StockTransaction.created_at < end)).scalar_one()
    net_revenue = goods + delivery - D(cn) + D(memb) - memb_ref_taxable
    net_cogs = cogs - D(returned_cost_all)
    gross = net_revenue - net_cogs
    after = gross + D(writeoff)                                    # write-offs are negative quantities
    lines = [
        {"line": "Sales of goods (ex-GST, after discounts)", "amount": s2(goods), "kind": "income"},
        {"line": "Delivery charges (ex-GST)", "amount": s2(delivery), "kind": "income"},
        {"line": "Less: returns refunded (ex-GST)", "amount": s2(-D(cn)), "kind": "income"},
        {"line": "Membership fees (ex-GST)", "amount": s2(D(memb) - memb_ref_taxable), "kind": "income"},
        {"line": "Net revenue", "amount": s2(net_revenue), "kind": "subtotal"},
        {"line": "Cost of goods sold", "amount": s2(-cogs), "kind": "cost"},
        {"line": "Add back: cost of goods returned", "amount": s2(D(returned_cost_all)), "kind": "cost"},
        {"line": "Gross profit", "amount": s2(gross), "kind": "subtotal"},
        {"line": "Stock written off / found (at cost)", "amount": s2(D(writeoff)), "kind": "cost"},
        {"line": "Gross profit after stock adjustments", "amount": s2(after), "kind": "total"},
    ]
    memo = [{"line": "Discounts given (member + voucher, incl. GST)", "amount": s2(o[2])}, {"line": "Orders", "amount": str(o[3])},
            {"line": "Returned items put back in stock (at cost)", "amount": s2(restocked_cost)},
            {"line": "Gross margin", "amount": f"{pct(gross, net_revenue) or 0}%"},
            {"line": "Sales with no purchase cost recorded (ex-GST)", "amount": s2(no_cost[1])}]
    summary = [{"label": "Net revenue", "value": s2(net_revenue), "type": "money"}, {"label": "Cost of goods", "value": s2(net_cogs), "type": "money"},
               {"label": "Gross profit", "value": s2(gross), "type": "money"}, {"label": "Margin", "value": pct(gross, net_revenue), "type": "percent"}]
    return {"sections": [section("Profit & loss", [col("line", "Item"), col("amount", "Amount (₹)", "money")], lines),
                         section("Memo", [col("line", "Item"), col("amount", "Value")], memo)],
            "summary": summary, "chart": [], "notes": [
                "Estimated: cost of goods uses the average purchase cost when each item was sold. Operating expenses (rent, salaries, "
                "marketing…) aren't recorded in this system, so this is gross profit, not net profit.",
                "Membership refunds are assumed to carry 18 % GST."]
            + ([f"Warning: {no_cost[0]} order line(s) worth ₹{s2(no_cost[1])} were sold with no purchase cost recorded (stock added "
                "without a cost), so their cost counts as zero and profit is overstated. Record costs through purchase receipts."]
               if no_cost[0] else [])}


# ------------------------------------------------------------------ admin dashboard
def dashboard(db: Session, user: User) -> dict:
    perms = {"reports.view", "reports.profit", "orders.manage", "customers.manage", "memberships.manage", "products.manage", "inventory.manage"} \
        if user.role_code == "super_admin" else user.permission_codes
    sales_ok = bool(perms & {"reports.view", "orders.manage"})
    profit = can_profit(user)
    today = store_today()
    t0, t1 = bounds(today, today)
    m0, _ = bounds(today.replace(day=1), today)
    counted = Order.status.notin_(COUNTED)
    tiles = []

    def tile(key, label, value, typ="money", href=None, hint=None):
        tiles.append({"key": key, "label": label, "value": value, "type": typ, "href": href, "hint": hint})

    if sales_ok:
        refunds = db.execute(select(func.coalesce(func.sum(Refund.amount), 0)).where(Refund.status != "failed")).scalar_one()
        tot = db.execute(select(func.coalesce(func.sum(Order.grand_total), 0), func.count(),
                                func.coalesce(func.sum(Order.membership_discount + Order.voucher_discount + Order.shipping_discount), 0)).where(counted)).one()
        today_s = db.execute(select(func.coalesce(func.sum(Order.grand_total), 0), func.count()).where(counted, Order.placed_at >= t0, Order.placed_at < t1)).one()
        month_s = db.execute(select(func.coalesce(func.sum(Order.grand_total), 0)).where(counted, Order.placed_at >= m0)).scalar_one()
        pending = db.execute(select(func.count()).select_from(Order).where(Order.status.in_(("pending", "confirmed", "processing", "packed")))).scalar_one()
        gst = db.execute(select(func.coalesce(func.sum(case((Invoice.doc_type == "credit_note", -Invoice.total_gst), else_=Invoice.total_gst)), 0))).scalar_one()
        tile("total_sales", "Total sales", s2(D(tot[0]) - D(refunds)), href="/admin/reports?r=sales&group=month", hint="Net of refunds")
        tile("today_sales", "Today's sales", s2(today_s[0]), href="/admin/reports?r=sales", hint=f"{today_s[1]} order{'' if today_s[1] == 1 else 's'}")
        tile("month_sales", "This month", s2(month_s), href="/admin/reports?r=sales")
        tile("total_orders", "Total orders", tot[1], "number", "/admin/orders")
        tile("pending_orders", "Pending orders", pending, "number", "/admin/orders?status=confirmed", "Awaiting payment or fulfilment")
        tile("gst_collected", "GST collected", s2(gst), href="/admin/reports?r=gst", hint="Invoices less credit notes")
        tile("discounts", "Total discounts", s2(tot[2]), href="/admin/reports?r=vouchers", hint="Member, voucher and free delivery")
    if perms & {"customers.manage", "reports.view"}:
        cust = db.execute(select(func.count()).select_from(User).where(User.role.has(code="customer"), User.deleted_at.is_(None))).scalar_one()
        tile("customers", "Customers", cust, "number", "/admin/customers")
    if perms & {"memberships.manage", "reports.view"}:
        now = datetime.utcnow()
        active = db.execute(select(func.count()).select_from(CustomerMembership).where(CustomerMembership.status == "active",
                                                                                        CustomerMembership.starts_at <= now, CustomerMembership.ends_at > now)).scalar_one()
        rev = db.execute(select(func.coalesce(func.sum(case((MembershipTransaction.type == "refund", -MembershipTransaction.amount),
                                                            else_=MembershipTransaction.amount)), 0))).scalar_one()
        tile("active_members", "Active members", active, "number", "/admin/memberships/members")
        tile("membership_revenue", "Membership revenue", s2(rev), href="/admin/reports?r=memberships")
    if perms & {"products.manage", "inventory.manage", "reports.view"}:
        from app.services.inventory_service import summary as inv_summary  # noqa: PLC0415
        n = db.execute(select(func.count()).select_from(Product).where(Product.status == "active", Product.deleted_at.is_(None))).scalar_one()
        inv = inv_summary(db, user)
        tile("products", "Products", n, "number", "/admin/products")
        tile("low_stock", "Low / out of stock", inv["low_stock"] + inv["out_of_stock"], "number", "/admin/inventory?stock=low",
             f"{inv['out_of_stock']} out of stock")
    if profit:
        pv = db.execute(select(func.coalesce(func.sum(PurchaseReceipt.total), 0)).where(PurchaseReceipt.status == "confirmed")).scalar_one()
        g = db.execute(select(func.coalesce(func.sum(OrderItem.taxable_value - OrderItem.unit_purchase_cost * OrderItem.quantity), 0))
                       .join(Order, Order.id == OrderItem.order_id).where(counted)).scalar_one()
        tile("purchase_value", "Total purchases", s2(pv), href="/admin/reports?r=purchases", hint="Goods received, incl. GST")
        tile("gross_profit", "Estimated gross profit", s2(g), href="/admin/reports?r=pnl", hint="Goods only, before returns")
    charts = {}
    if sales_ok:
        d30 = today - timedelta(days=29)
        s, e = bounds(d30, today)
        per = _period_expr(Order.placed_at, "day")
        data = {str(p): (v, n) for p, v, n in db.execute(select(per.label("p"), func.sum(Order.grand_total), func.count())
                                                          .where(counted, Order.placed_at >= s, Order.placed_at < e).group_by("p")).all()}
        charts["sales_30_days"] = [{"date": k, "label": datetime.strptime(k, "%Y-%m-%d").strftime("%d %b"), "value": s2((data.get(k) or (0, 0))[0]),
                                    "orders": (data.get(k) or (0, 0))[1]} for k in _period_keys(d30, today, "day")]
        charts["order_status"] = [{"status": st, "count": n} for st, n in db.execute(select(Order.status, func.count()).group_by(Order.status)).all()]
        top = db.execute(select(OrderItem.product_name, func.sum(OrderItem.quantity), func.sum(OrderItem.line_total))
                         .join(Order, Order.id == OrderItem.order_id).where(counted, Order.placed_at >= s, Order.placed_at < e)
                         .group_by(OrderItem.product_name).order_by(func.sum(OrderItem.line_total).desc(), OrderItem.product_name).limit(5)).all()
        charts["top_products"] = [{"label": n, "units": _n(q), "value": s2(v)} for n, q, v in top]
        cat = db.execute(select(Category.name, func.sum(OrderItem.line_total)).join(Product, Product.id == OrderItem.product_id)
                         .join(Category, Category.id == Product.category_id).join(Order, Order.id == OrderItem.order_id)
                         .where(counted, Order.placed_at >= s, Order.placed_at < e).group_by(Category.name)
                         .order_by(func.sum(OrderItem.line_total).desc(), Category.name).limit(6)).all()
        charts["categories"] = [{"label": n, "value": s2(v)} for n, v in cat]
    return {"tiles": tiles, "charts": charts, "generated_at": (datetime.utcnow() + IST).strftime("%d %b %Y, %H:%M")}


__all__ = ["REPORTS", "catalogue", "run", "dashboard", "and_"]

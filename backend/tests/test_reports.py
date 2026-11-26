"""Phase 10: admin dashboard figures, business reports and their CSV / Excel / PDF exports."""
import csv
import io
from decimal import Decimal as D

import openpyxl
import pytest

from app.core.clock import store_today
from tests.conftest import auth, login, make_staff, make_supplier, receive, make_po
from tests.test_fulfilment import ask_return, deliver, docs, partner, process_return
from tests.test_memberships import buy, make_plan, pay
from tests.test_orders import API, add, cust, fake_gateway, my_order, pay_online, place, shop, staff  # noqa: F401

REP = f"{API}/admin/reports"


def report(client, tok, key, expect=200, **params):
    r = client.get(f"{REP}/{key}", headers=auth(tok), params=params)
    assert r.status_code == expect, r.text
    return r.json()


def rows(rep, i=0):
    return rep["sections"][i]["rows"]


def tot(rep, i=0):
    return rep["sections"][i]["totals"]


@pytest.fixture
def sold(client, shop, cust, superadmin_token, db):
    """3 ghee (₹750, paid online, delivered, 1 returned and refunded) + an oil order that was cancelled."""
    p = partner(client, superadmin_token)
    add(client, cust["token"], shop["ghee"], "3")
    o = place(client, cust, "online")
    pay_online(client, cust, o)
    deliver(client, superadmin_token, o["id"], p["id"])
    r = ask_return(client, cust["token"], o["id"], [{"order_item_id": o["items"][0]["id"], "quantity": "1"}])
    process_return(client, superadmin_token, r)
    add(client, cust["token"], shop["oil"], "1")
    o2 = place(client, cust)
    staff(client, superadmin_token, f"/{o2['id']}/cancel", {"reason": "Customer called"})
    assert my_order(client, cust["token"], o2["id"])["status"] == "cancelled"
    return {"order": my_order(client, cust["token"], o["id"]), "invoice": docs(db, o["id"], "invoice")[0],
            "credit": docs(db, o["id"], "credit_note")[0]}


def test_sales_report_by_day_month_year(client, sold, superadmin_token):
    o = sold["order"]
    for group in ("day", "month", "year"):
        rep = report(client, superadmin_token, "sales", group=group)
        t = tot(rep)
        assert t["orders"] == 1, group                                     # cancelled order not counted
        assert (t["net_sales"], t["gst"], t["taxable"]) == (o["grand_total"], o["total_gst"], o["taxable_value"])
        assert t["net_sales"] == "750.00" and t["refunds"] == "250.00" and t["net_after_refunds"] == "500.00"
        assert t["units"] == "3"
    day = report(client, superadmin_token, "sales", group="day")
    today = store_today()
    assert len(rows(day)) == today.day                                     # default: 1st of the month to today, every day listed
    assert sum(1 for r in rows(day) if r["orders"]) == 1
    assert {s["label"]: s["value"] for s in day["summary"]}["Average order"] == "750.00"
    assert day["chart"][-1]["value"] == "750.00"
    # periods with no sales come back as zero rows, not missing
    month = report(client, superadmin_token, "sales", group="month", date_from=f"{today.year - 1}-01-01", date_to=today.isoformat())
    assert len(rows(month)) == 12 + today.month and rows(month)[0]["net_sales"] == "0.00"


def test_product_category_customer_reports_are_net_of_returns(client, sold, superadmin_token):
    rep = report(client, superadmin_token, "products")
    ghee = next(r for r in rows(rep) if r["sku"] == "GHEE-500")
    assert (ghee["units"], ghee["returned"], ghee["net"]) == ("2", "1", "500.00")
    taxable = (D(sold["invoice"].taxable_value) - D(sold["credit"].taxable_value))
    assert D(ghee["taxable"]) == taxable == D("476.19")
    assert ghee["cost"] == "360.00" and ghee["profit"] == "116.19" and ghee["margin"] == 24.4
    assert not any(r["sku"] == "OIL-1L" for r in rows(rep))               # cancelled
    cats = report(client, superadmin_token, "categories")
    assert rows(cats)[0]["category"] == "Pantry" and rows(cats)[0]["net"] == "500.00" and rows(cats)[0]["share"] == 100.0
    custs = report(client, superadmin_token, "customers")
    c = rows(custs)[0]
    assert (c["customer"], c["orders"], c["spent"], c["refunds"], c["net"]) == ("Asha Rao", 1, "750.00", "250.00", "500.00")


def test_gst_report_nets_credit_notes_and_adds_purchases_and_memberships(client, sold, superadmin_token, shop, db):
    inv, cn = sold["invoice"], sold["credit"]
    s = make_supplier(client, superadmin_token)
    po = make_po(client, superadmin_token, s["id"], [{"variant_id": shop["ghee"]["variants"][0]["id"], "quantity": "10", "unit_cost": "200"}])
    po = receive(client, superadmin_token, po, {po["items"][0]["id"]: 10})
    plan = make_plan(client, superadmin_token, fee="1180", rank=3)
    member = register_member(client)
    m = buy(client, member, plan["id"])
    pay(client, superadmin_token, m["id"], "1180.00")
    rep = report(client, superadmin_token, "gst")
    by_title = {sec["title"]: sec for sec in rep["sections"]}
    rate5 = next(r for r in by_title["Rate-wise (outward, net of credit notes)"]["rows"] if r["rate"] == "5%")
    assert D(rate5["taxable"]) == D(inv.taxable_value) - D(cn.taxable_value)
    assert D(rate5["cgst"]) == D(inv.cgst) - D(cn.cgst) and D(rate5["sgst"]) == D(inv.sgst) - D(cn.sgst)
    hsn = by_title["HSN summary"]["rows"]
    assert any(r["qty"] == "2" for r in hsn)                               # 3 invoiced − 1 credited
    overview = by_title["Summary"]["rows"]
    assert overview[1]["taxable"] == "1000.00" and overview[1]["tax"] == "180.00"   # membership: 1180 incl. 18 %
    assert overview[2]["taxable"] == "2000.00" and overview[2]["tax"] == "100.00"   # input on goods received
    out_tax = D(rate5["tax"]) + D("180.00")
    assert D(overview[3]["tax"]) == out_tax - D("100.00")
    assert by_title["B2B (customers with a GSTIN)"]["rows"] == []
    assert by_title["B2C by place of supply"]["rows"][0]["state"].startswith("29")
    # purchases and memberships reports
    pur = report(client, superadmin_token, "purchases")
    assert rows(pur)[0]["supplier"] == "Fresh Farms" and rows(pur)[0]["net"] == "2100.00" and rows(pur)[0]["balance"] == "2100.00"
    mem = report(client, superadmin_token, "memberships")
    gold = next(r for r in rows(mem) if r["plan"] == "Gold")
    assert (gold["new"], gold["received"], gold["net"], gold["gst"], gold["active_now"]) == (1, "1180.00", "1180.00", "180.00", 1)


def register_member(client):
    from tests.conftest import register  # noqa: PLC0415
    return register(client, "meera@example.com", "9876511111", name="Meera Iyer")["access_token"]


def test_profit_and_loss_and_inventory(client, sold, superadmin_token, shop):
    pnl = report(client, superadmin_token, "pnl")
    lines = {r["line"]: r["amount"] for r in rows(pnl)}
    assert lines["Sales of goods (ex-GST, after discounts)"] == "714.29"
    assert lines["Less: returns refunded (ex-GST)"] == "-238.10"
    assert lines["Cost of goods sold"] == "-540.00" and lines["Add back: cost of goods returned"] == "180.00"
    assert lines["Gross profit"] == "116.19"                               # same as the product report
    inv = report(client, superadmin_token, "inventory")
    g = next(r for r in rows(inv) if r["sku"] == "GHEE-500")
    assert (g["on_hand"], g["sold"], g["customer_returns"], g["status"]) == ("18", "3", "1", "In stock")
    assert g["avg_cost"] == "180.00" and g["value"] == "3240.00"
    oil = next(r for r in rows(inv) if r["sku"] == "OIL-1L")
    assert oil["on_hand"] == "1" and oil["status"] == "Low"               # cancelled order gave it back; min stock is above 1


def test_voucher_usage_report(client, shop, cust, superadmin_token):
    client.post(f"{API}/admin/coupons", headers=auth(superadmin_token), json={"code": "ONCE", "discount_type": "fixed", "discount_value": "25"})
    add(client, cust["token"], shop["ghee"], "1")
    client.put(f"{API}/cart/coupon", headers=auth(cust["token"]), json={"code": "ONCE"})
    o = place(client, cust)
    v = rows(report(client, superadmin_token, "vouchers"))[0]
    assert (v["code"], v["uses"], v["reversed"], v["discount"], v["order_value"]) == ("ONCE", 1, 0, "25.00", o["grand_total"])
    staff(client, superadmin_token, f"/{o['id']}/cancel", {"reason": "Out of area"})
    v = rows(report(client, superadmin_token, "vouchers"))[0]
    assert (v["uses"], v["reversed"], v["discount"]) == (0, 1, "0.00")


def test_exports_csv_excel_pdf(client, sold, superadmin_token):
    r = client.get(f"{REP}/sales/export", headers=auth(superadmin_token), params={"format": "csv", "group": "month"})
    assert r.status_code == 200 and r.headers["content-type"].startswith("text/csv")
    assert 'filename="sales-report_' in r.headers["content-disposition"]
    data = list(csv.reader(io.StringIO(r.content.decode("utf-8-sig"))))
    assert "Sales report" in data[0][0]
    header = next(row for row in data if row and row[0] == "Month")
    total = next(row for row in data if row and row[0] == "Total")
    assert total[header.index("Net sales (incl. GST)")] == "750.00"
    r = client.get(f"{REP}/products/export", headers=auth(superadmin_token), params={"format": "xlsx"})
    assert r.status_code == 200
    ws = openpyxl.load_workbook(io.BytesIO(r.content)).active
    head = [c.value for c in ws[4]]
    net = ws.cell(row=5, column=head.index("Net sales") + 1)
    assert D(str(net.value)) == D("500.00") and net.number_format.startswith("#,##0.00")
    for key in ("gst", "pnl", "inventory"):
        r = client.get(f"{REP}/{key}/export", headers=auth(superadmin_token), params={"format": "pdf"})
        assert r.status_code == 200 and r.content.startswith(b"%PDF") and len(r.content) > 2000, key
    assert client.get(f"{REP}/sales/export", headers=auth(superadmin_token), params={"format": "doc"}).status_code == 422


def test_dashboard_tiles_and_charts(client, sold, superadmin_token):
    d = client.get(f"{API}/admin/dashboard", headers=auth(superadmin_token)).json()
    t = {x["key"]: x["value"] for x in d["tiles"]}
    assert t["total_sales"] == "500.00" and t["today_sales"] == "750.00" and t["month_sales"] == "750.00"
    assert t["total_orders"] == 1 and t["pending_orders"] == 0 and t["customers"] == 1
    gst = D(sold["invoice"].total_gst) - D(sold["credit"].total_gst)
    assert D(t["gst_collected"]) == gst
    assert t["products"] == 2 and t["low_stock"] == 1 and t["gross_profit"] == "174.29"   # 714.29 − 540 before returns
    assert t["active_members"] == 0 and t["membership_revenue"] == "0.00" and t["purchase_value"] == "0.00"
    assert len(d["charts"]["sales_30_days"]) == 30 and d["charts"]["sales_30_days"][-1]["value"] == "750.00"
    assert d["charts"]["top_products"][0]["units"] == "3"
    assert {s["status"] for s in d["charts"]["order_status"]} == {"delivered", "cancelled"}


def test_permissions_hide_purchase_value_and_profit(client, sold, db, cust):
    customer_token = cust["token"]
    make_staff(db)
    tok = login(client, "admin@example.com")["access_token"]               # default Admin: reports.view, not reports.profit
    keys = {r["key"] for r in client.get(REP, headers=auth(tok)).json()["reports"]}
    assert "sales" in keys and "pnl" not in keys and "purchases" not in keys
    for key in ("pnl", "purchases"):
        assert report(client, tok, key, expect=403)
        assert client.get(f"{REP}/{key}/export", headers=auth(tok), params={"format": "csv"}).status_code == 403
    prod = report(client, tok, "products")
    assert "cost" not in rows(prod)[0] and "profit" not in rows(prod)[0]
    assert not any(c["key"] in ("cost", "profit", "margin") for c in prod["sections"][0]["columns"])
    inv = report(client, tok, "inventory")
    assert "value" not in rows(inv)[0] and "avg_cost" not in rows(inv)[0]
    csv_text = client.get(f"{REP}/inventory/export", headers=auth(tok), params={"format": "csv"}).content.decode("utf-8-sig")
    assert "Stock value" not in csv_text and "Avg. cost" not in csv_text
    tiles = {x["key"] for x in client.get(f"{API}/admin/dashboard", headers=auth(tok)).json()["tiles"]}
    assert "total_sales" in tiles and "purchase_value" not in tiles and "gross_profit" not in tiles
    # customers never reach any of it
    for path in ("/admin/dashboard", "/admin/reports", "/admin/reports/sales", "/admin/reports/sales/export"):
        assert client.get(f"{API}{path}", headers=auth(customer_token)).status_code == 403, path
    assert client.get(f"{API}/admin/reports/sales").status_code == 401


def test_report_input_validation(client, superadmin_token):
    assert report(client, superadmin_token, "nope", expect=404)
    r = report(client, superadmin_token, "sales", expect=422, date_from="2026-05-10", date_to="2026-05-01")
    assert r["errors"][0]["field"] == "date_to"
    r = report(client, superadmin_token, "sales", expect=422, date_from="2024-01-01", date_to="2026-01-31", group="day")
    assert r["errors"][0]["field"] == "group"
    assert report(client, superadmin_token, "sales", expect=422, group="week")
    empty = report(client, superadmin_token, "gst")                        # nothing sold yet: zeros, not errors
    assert empty["sections"][0]["rows"][3]["tax"] == "0.00"


def test_sales_without_a_recorded_cost_are_flagged(client, shop, cust, superadmin_token):
    from tests.conftest import make_product  # noqa: PLC0415
    free = make_product(client, superadmin_token, shop["cat"]["id"], name="Loose Jaggery 1 kg", sku="JAG-1",
                        variant={"sale_value": "105.00", "mrp": "120.00", "opening_stock": "5", "purchase_cost": None})
    add(client, cust["token"], free, "2")
    place(client, cust)
    pnl = report(client, superadmin_token, "pnl")
    memo = {r["line"]: r["amount"] for r in rows(pnl, 1)}
    assert memo["Sales with no purchase cost recorded (ex-GST)"] == "200.00"
    assert any("no purchase cost recorded" in n for n in pnl["notes"])
    prod = rows(report(client, superadmin_token, "products"))
    assert any(r["sku"] == "JAG-1" and r["product"].endswith("⚠ no cost") for r in prod)
    assert not any(r["sku"] == "GHEE-500" and "⚠" in r["product"] for r in prod)


def test_category_report_with_several_categories(client, shop, cust, superadmin_token):
    from tests.conftest import make_category, make_product  # noqa: PLC0415
    snacks = make_category(client, superadmin_token, "Snacks")
    chips = make_product(client, superadmin_token, snacks["id"], name="Masala Chips", sku="CHIP-1",
                         variant={"sale_value": "50.00", "mrp": "60.00", "opening_stock": "20", "purchase_cost": "30.00"})
    add(client, cust["token"], shop["ghee"], "2")                                       # Pantry ₹500
    add(client, cust["token"], chips, "3")                                              # Snacks ₹150
    place(client, cust)
    add(client, cust["token"], chips, "1")
    place(client, cust)                                                                  # Snacks +₹50
    rep = report(client, superadmin_token, "categories")
    by = {r["category"]: r for r in rows(rep)}
    assert (by["Pantry"]["net"], by["Pantry"]["units"], by["Pantry"]["orders"]) == ("500.00", "2", 1)
    assert (by["Snacks"]["net"], by["Snacks"]["units"], by["Snacks"]["orders"]) == ("200.00", "4", 2)
    assert tot(rep)["net"] == "700.00" and tot(rep)["orders"] == 2 and len(rows(rep)) == 2
    prod = {r["sku"]: r for r in rows(report(client, superadmin_token, "products"))}
    assert (prod["CHIP-1"]["units"], prod["CHIP-1"]["orders"], prod["CHIP-1"]["cost"]) == ("4", 2, "120.00")


def test_gst_report_splits_b2b_and_b2c(client, shop, cust, superadmin_token, db):
    from app.models.user import User  # noqa: PLC0415
    from tests.conftest import register  # noqa: PLC0415
    from tests.test_orders import ADDR  # noqa: PLC0415
    biz = db.query(User).filter(User.email == "asha@example.com").one()
    biz.gstin = "29AABCU9603R1ZM"
    db.commit()
    p = partner(client, superadmin_token)
    add(client, cust["token"], shop["ghee"], "3")                                    # B2B: ₹750, then 1 returned
    o = place(client, cust, "online")
    pay_online(client, cust, o)
    deliver(client, superadmin_token, o["id"], p["id"])
    r = ask_return(client, cust["token"], o["id"], [{"order_item_id": o["items"][0]["id"], "quantity": "1"}])
    process_return(client, superadmin_token, r)
    tok = register(client, "ravi@example.com", "9876500000", name="Ravi Kumar")["access_token"]   # B2C, other state
    a = client.post(f"{API}/account/addresses", headers={"Authorization": f"Bearer {tok}"},
                    json={**ADDR, "phone": "9876500000", "state": "Maharashtra", "state_code": "27", "pincode": "400001", "city": "Mumbai"}).json()
    c2 = {"token": tok, "address_id": a["id"]}
    add(client, tok, shop["ghee"], "2")
    o2 = place(client, c2, "online")
    pay_online(client, c2, o2)
    deliver(client, superadmin_token, o2["id"], p["id"])
    rep = report(client, superadmin_token, "gst")
    by = {sec["title"]: sec for sec in rep["sections"]}
    b2b = by["B2B (customers with a GSTIN)"]["rows"]
    assert [(x["type"], x["gstin"], x["total"]) for x in b2b] == [("Invoice", "29AABCU9603R1ZM", "750.00"), ("Credit note", "29AABCU9603R1ZM", "-250.00")]
    assert by["B2B (customers with a GSTIN)"]["totals"]["total"] == "500.00"
    states = {x["state"][:2]: x for x in by["B2C by place of supply"]["rows"]}
    assert list(states) == ["27"] and D(states["27"]["igst"]) > 0 and states["27"]["cgst"] == "0.00"     # inter-state: IGST only
    rate5 = next(x for x in by["Rate-wise (outward, net of credit notes)"]["rows"] if x["rate"] == "5%")
    b2b_tax = sum(D(x["taxable"]) for x in b2b)
    assert D(rate5["taxable"]) == b2b_tax + D(states["27"]["taxable"])                              # every rupee counted once
    assert {s["label"]: s["value"] for s in rep["summary"]}["Invoices / credit notes"] == "2 / 1"

"""Phase 11: spec scenarios that were covered only in the pure pricing engine, or not as a whole, now run through the
real API and database:
- price scenarios 2 and 4 (12 % and 28 % GST) once the store allows those rates;
- membership scenario 8 (plan discount changes after an existing order);
- stock invariant: after sales, cancellations, returns, purchases and adjustments, the ledger adds up to stock on hand.
"""
from decimal import Decimal as D

from sqlalchemy import func, select

from app.models.catalog import ProductStock, StockTransaction
from app.models.fulfilment import Invoice
from tests.conftest import auth, make_category, make_po, make_product, make_supplier, receive, set_setting
from tests.test_fulfilment import ask_return, deliver, docs, partner, process_return
from tests.test_memberships import buy, make_plan, pay
from tests.test_orders import API, add, cart, cust, fake_gateway, fresh, my_order, pay_online, place, shop, staff  # noqa: F401


def test_12_and_28_percent_gst_once_allowed(client, superadmin_token, cust, db):
    cat = make_category(client, superadmin_token, "Electronics")
    body = {"name": "Old-slab item", "category_id": cat["id"], "hsn_code": "8516", "gst_rate": "28", "price_includes_gst": False, "unit": "pcs",
            "status": "active", "variants": [{"sku": "OLD-28", "sale_value": "100.00", "mrp": "150.00", "opening_stock": "5"}]}
    r = client.post(f"{API}/admin/products", headers=auth(superadmin_token), json=body)
    assert r.status_code == 422 and r.json()["errors"][0]["field"] == "gst_rate"               # GST 2.0 slabs by default
    set_setting(db, "tax", "allowed_gst_rates", '["0", "0.25", "3", "5", "12", "18", "28", "40"]')
    p28 = client.post(f"{API}/admin/products", headers=auth(superadmin_token), json=body).json()
    p12 = make_product(client, superadmin_token, cat["id"], name="Twelve", sku="OLD-12", gst_rate="12", price_includes_gst=False,
                       variant={"sale_value": "250.00", "mrp": "300.00", "opening_stock": "5"})
    add(client, cust["token"], p28, "1")
    add(client, cust["token"], p12, "2")
    q = cart(client, cust["token"], address_id=cust["address_id"], shipping_method="pickup")["quote"]
    by_sku = {l["sku"]: l for l in q["lines"]}
    l28, l12 = by_sku["OLD-28"], by_sku["OLD-12"]
    assert (l28["gst_rate"], l28["taxable_value"], l28["gst_amount"], l28["line_total"]) == ("28", "100.00", "28.00", "128.00")
    assert (l12["gst_rate"], l12["taxable_value"], l12["gst_amount"], l12["line_total"]) == ("12", "500.00", "60.00", "560.00")
    assert (l28["cgst"], l28["sgst"], l12["cgst"], l12["sgst"]) == ("14.00", "14.00", "30.00", "30.00")   # same state: halves
    o = place(client, cust, shipping="pickup")
    assert o["grand_total"] == "688.00" and o["total_gst"] == "88.00"


def test_membership_discount_change_after_an_order_never_touches_it(client, shop, cust, superadmin_token, db):
    gold = make_plan(client, superadmin_token, name="Gold", fee="0", value="10")             # free plan: active at once
    m = buy(client, cust["token"], gold["id"])
    assert m["status"] == "active"
    add(client, cust["token"], shop["ghee"], "2")                                            # ₹250 × 2, 10 % off → ₹450
    o = place(client, cust, "online")
    pay_online(client, cust, o)
    assert o["membership_discount"] == "50.00" and o["grand_total"] == "490.00"             # ₹450 + ₹40 delivery (free from ₹499)
    p = partner(client, superadmin_token)
    deliver(client, superadmin_token, o["id"], p["id"])
    inv_before = docs(db, o["id"], "invoice")[0]
    # the store raises Gold's discount to 25 % and adds a 30 % rule for the order's category
    r = client.patch(f"{API}/admin/memberships/plans/{gold['id']}", headers=auth(superadmin_token), json={"discount_value": "25"})
    assert r.status_code == 200, r.text
    r = client.put(f"{API}/admin/memberships/plans/{gold['id']}/category-rules", headers=auth(superadmin_token),
                   json={"category_id": shop["cat"]["id"], "discount_type": "percentage", "discount_value": "30"})
    assert r.status_code == 200, r.text
    # the existing order, its snapshot and its invoice are unchanged …
    d = my_order(client, cust["token"], o["id"])
    assert (d["membership_discount"], d["grand_total"], d["items"][0]["membership_discount"]) == ("50.00", "490.00", "50.00")
    fresh(db)
    inv_after = db.get(Invoice, inv_before.id)
    assert (inv_after.total_amount, inv_after.lines) == (inv_before.total_amount, inv_before.lines)
    # … a return refunds what was actually paid, not today's member price …
    r1 = ask_return(client, cust["token"], o["id"], [{"order_item_id": o["items"][0]["id"], "quantity": "1"}])
    assert r1["refund_amount"] == "225.00"
    # … and only new carts get the new discount
    add(client, cust["token"], shop["ghee"], "2")
    q = cart(client, cust["token"], address_id=cust["address_id"])["quote"]
    assert q["totals"]["membership_discount"] == "150.00"                                    # 30 % category rule now wins


def test_stock_ledger_always_adds_up(client, shop, cust, superadmin_token, db):
    """Every way stock moves, then: for every variant, Σ ledger quantities = quantity on hand, and nothing is negative."""
    h = auth(superadmin_token)
    p = partner(client, superadmin_token)
    s = make_supplier(client, superadmin_token)
    po = make_po(client, superadmin_token, s["id"], [{"variant_id": shop["ghee"]["variants"][0]["id"], "quantity": "10", "unit_cost": "190"}])
    po = receive(client, superadmin_token, po, {po["items"][0]["id"]: 10})
    r = client.post(f"{API}/admin/purchase-orders/{po['id']}/returns", headers=h,
                    json={"items": [{"po_item_id": po["items"][0]["id"], "quantity": "2"}], "reason": "Damaged in transit"})
    assert r.status_code == 201, r.text
    r = client.post(f"{API}/admin/inventory/adjustments", headers=h,
                    json={"variant_id": shop["ghee"]["variants"][0]["id"], "direction": "out", "quantity": "1", "reason": "expired"})
    assert r.status_code == 201, r.text
    add(client, cust["token"], shop["ghee"], "3")
    o1 = place(client, cust, "online")
    pay_online(client, cust, o1)
    deliver(client, superadmin_token, o1["id"], p["id"])
    r = ask_return(client, cust["token"], o1["id"], [{"order_item_id": o1["items"][0]["id"], "quantity": "2"}])
    process_return(client, superadmin_token, r)                                              # resaleable: back in stock
    add(client, cust["token"], shop["ghee"], "1")
    o2 = place(client, cust)
    staff(client, superadmin_token, f"/{o2['id']}/cancel", {"reason": "Customer called"})
    add(client, cust["token"], shop["oil"], "1")
    place(client, cust, "online")                                                            # reserved, not yet paid
    fresh(db)
    ledger = dict(db.execute(select(StockTransaction.variant_id, func.sum(StockTransaction.quantity)).group_by(StockTransaction.variant_id)).all())
    for st in db.execute(select(ProductStock)).scalars():
        assert D(ledger.get(st.variant_id, 0)) == D(st.quantity), st.variant_id
        assert D(st.quantity) >= 0 and D(st.reserved_quantity) >= 0 and D(st.reserved_quantity) <= D(st.quantity)
    ghee = db.get(ProductStock, shop["ghee"]["variants"][0]["id"])
    assert D(ghee.quantity) == 20 + 10 - 2 - 1 - 3 + 2 - 1 + 1                              # opening, receipt, return, adjust, sale, return, sale, cancel
    oil = db.get(ProductStock, shop["oil"]["variants"][0]["id"])
    assert (D(oil.quantity), D(oil.reserved_quantity)) == (1, 1)
    # every ledger row's running balance matches the sum up to it
    for vid in ledger:
        running = D(0)
        for t in db.execute(select(StockTransaction).where(StockTransaction.variant_id == vid).order_by(StockTransaction.id)).scalars():
            running += D(t.quantity)
            assert D(t.balance_after) == running, (vid, t.id)

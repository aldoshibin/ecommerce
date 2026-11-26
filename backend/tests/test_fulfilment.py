"""Phase 9: delivery methods, PIN codes, delivery partners, shipments, GST invoices and credit notes, returns."""
from datetime import timedelta
from decimal import Decimal as D

from sqlalchemy import select, text

from app.models.base import utcnow
from app.models.catalog import StockTransaction
from app.models.fulfilment import Invoice
from app.services.invoice_pdf import amount_in_words, inr, number_in_words
from tests.conftest import auth, register, set_setting
from tests.test_orders import (ADDR, API, add, cart, cust, err, fake_gateway, fresh, my_order, pay_online, place, shop, staff,  # noqa: F401
                               stock, vid)

ADM = f"{API}/admin"


def partner(client, tok, name="Blue Dart", **extra):
    r = client.post(f"{ADM}/shipping/partners", headers=auth(tok),
                    json={"name": name, "tracking_url": "https://track.example.com/awb/{tracking}", **extra})
    assert r.status_code == 201, r.text
    return r.json()


def to_packed(client, tok, oid):
    for s in ("processing", "packed"):
        staff(client, tok, f"/{oid}/status", {"status": s})


def ship(client, tok, oid, pid, tracking="BD10001", expect=200, **extra):
    return staff(client, tok, f"/{oid}/ship", {"partner_id": pid, "tracking_number": tracking, **extra}, expect=expect)


def event(client, tok, oid, status, expect=200, **extra):
    return staff(client, tok, f"/{oid}/shipment-events", {"status": status, **extra}, expect=expect)


def deliver(client, tok, oid, pid):
    to_packed(client, tok, oid)
    ship(client, tok, oid, pid)
    return event(client, tok, oid, "delivered")


def docs(db, order_id, kind=None):
    fresh(db)
    stmt = select(Invoice).where(Invoice.order_id == order_id).order_by(Invoice.id)
    if kind:
        stmt = stmt.where(Invoice.doc_type == kind)
    return list(db.execute(stmt).scalars())


def returnable(client, tok, oid, expect=200):
    r = client.get(f"{API}/orders/{oid}/returnable", headers=auth(tok))
    assert r.status_code == expect, r.text
    return r.json()


def ask_return(client, tok, oid, items, reason="damaged", expect=201, **extra):
    r = client.post(f"{API}/orders/{oid}/returns", headers=auth(tok), json={"items": items, "reason": reason, **extra})
    assert r.status_code == expect, r.text
    return r.json()


def ret(client, tok, rid, action, body=None, expect=200):
    r = client.post(f"{ADM}/returns/{rid}/{action}", headers=auth(tok), json=body if body is not None else {})
    assert r.status_code == expect, r.text
    return r.json()


def process_return(client, tok, r, condition="resaleable", **refund):
    ret(client, tok, r["id"], "approve", {"note": "Courier pickup booked"})
    got = ret(client, tok, r["id"], "receive", {"items": [{"return_item_id": i["id"], "condition": condition} for i in r["items"]]})
    assert got["status"] == "received"
    return ret(client, tok, r["id"], "refund", refund)


def line_of(o, product):
    return next(i["id"] for i in o["items"] if i["variant_id"] == vid(product))


# ================================================================== helpers (pure)
def test_amount_in_words_and_indian_grouping():
    assert number_in_words(0) == "Zero"
    assert amount_in_words("1003.00") == "Rupees One Thousand Three Only"
    assert amount_in_words("250.50") == "Rupees Two Hundred Fifty and Fifty Paise Only"
    assert amount_in_words("12345678.05").startswith("Rupees One Crore Twenty Three Lakh Forty Five Thousand Six Hundred Seventy Eight and Five")
    assert (inr("1234567.5"), inr("999"), inr("100000"), inr("-40")) == ("₹12,34,567.50", "₹999.00", "₹1,00,000.00", "−₹40.00")


# ================================================================== delivery methods
def test_default_method_seeded_and_methods_change_the_price(client, shop, cust, superadmin_token):
    ms = client.get(f"{ADM}/shipping/methods", headers=auth(superadmin_token)).json()
    assert [(m["code"], m["charge"], m["free_above"], m["is_default"]) for m in ms] == [("standard", "40.00", "499.00", True)]
    r = client.post(f"{ADM}/shipping/methods", headers=auth(superadmin_token),
                    json={"name": "Express delivery", "charge": "99", "days_min": 1, "days_max": 1, "cod_allowed": False, "sort_order": 1})
    assert r.status_code == 201, r.text
    express = r.json()
    assert express["code"] == "express_delivery" and express["free_above"] is None
    add(client, cust["token"], shop["ghee"], "2")                         # ₹500: free with standard, not with express
    std = cart(client, cust["token"], address_id=cust["address_id"])["quote"]
    assert std["totals"]["shipping_total"] == "0.00" and std["delivery"]["method"]["code"] == "standard"
    assert std["delivery"]["pincode"]["message"] == "Delivery in 2–5 days"
    ex = cart(client, cust["token"], address_id=cust["address_id"], delivery_method_id=express["id"])["quote"]
    assert ex["totals"]["shipping_total"] == "99.00" and ex["totals"]["grand_total"] == "599.00"
    assert ex["delivery"]["pincode"]["message"] == "Delivery in 1 day" and ex["delivery"]["pincode"]["cod_available"] is False
    # express has no cash on delivery
    r = place(client, cust, "cod", expect=422, delivery_method_id=express["id"], total="599.00")
    assert "isn't available with Express delivery" in err(r, "payment_method")
    o = place(client, cust, "online", delivery_method_id=express["id"], total="599.00")
    assert o["delivery_method"] == "Express delivery" and o["delivery_days"] == {"min": 1, "max": 1}
    # a switched-off method can't be chosen; a used one can't be deleted
    body = {k: express[k] for k in ("name", "charge", "days_min", "days_max", "cod_allowed", "sort_order")} | {"is_active": False}
    client.put(f"{ADM}/shipping/methods/{express['id']}", headers=auth(superadmin_token), json=body)
    add(client, cust["token"], shop["ghee"], "1")
    q = cart(client, cust["token"], delivery_method_id=express["id"])["quote"]
    assert not q["can_checkout"] and q["issues"][0]["code"] == "no_delivery_method"
    assert client.delete(f"{ADM}/shipping/methods/{express['id']}", headers=auth(superadmin_token)).status_code == 409


def test_method_validation_and_safeguards(client, superadmin_token, db):
    h = auth(superadmin_token)
    r = client.post(f"{ADM}/shipping/methods", headers=h, json={"name": "Slow", "charge": "-1", "days_min": 5, "days_max": 2})
    assert r.status_code == 422
    std = client.get(f"{ADM}/shipping/methods", headers=h).json()[0]
    body = {k: std[k] for k in ("name", "charge", "free_above", "days_min", "days_max", "cod_allowed", "sort_order")}
    assert err(client.put(f"{ADM}/shipping/methods/{std['id']}", headers=h, json={**body, "is_active": False, "is_default": True}).json(),
               "is_active") == "The default method must be active"
    set_setting(db, "shipping", "pickup_enabled", "false")
    r = client.put(f"{ADM}/shipping/methods/{std['id']}", headers=h, json={**body, "is_active": False, "is_default": False})
    assert r.status_code == 422 and "at least one" in err(r.json(), "is_active")
    other = client.post(f"{ADM}/shipping/methods", headers=h, json={"name": "Same day", "charge": "149", "days_min": 0, "days_max": 0,
                                                                     "is_default": True}).json()
    ms = {m["id"]: m for m in client.get(f"{ADM}/shipping/methods", headers=h).json()}
    assert ms[other["id"]]["is_default"] and not ms[std["id"]]["is_default"]          # only one default
    pub = client.get(f"{API}/store/delivery").json()
    assert pub["methods"][0]["name"] == "Same day" and pub["pickup_enabled"] is False and pub["return_window_days"] == 7
    assert client.delete(f"{ADM}/shipping/methods/{std['id']}", headers=h).status_code == 204


# ================================================================== PIN codes
def test_pincode_serviceability(client, shop, cust, superadmin_token, db):
    h = auth(superadmin_token)
    assert client.get(f"{API}/store/delivery/check", params={"pincode": "012345"}).json()["serviceable"] is False
    ok = client.get(f"{API}/store/delivery/check", params={"pincode": "560001"}).json()
    assert ok["serviceable"] and ok["cod_available"] and ok["message"] == "Delivery in 2–5 days"
    set_setting(db, "shipping", "restrict_to_pincodes", "true")
    assert client.get(f"{API}/store/delivery/check", params={"pincode": "560001"}).json()["message"] == "Sorry, we don't deliver to 560001 yet"
    add(client, cust["token"], shop["ghee"], "1")
    q = cart(client, cust["token"], address_id=cust["address_id"])["quote"]
    assert not q["can_checkout"] and q["issues"][0]["code"] == "not_serviceable"
    assert place(client, cust, "cod", expect=409)["code"] == "cart_not_orderable"
    assert cart(client, cust["token"], shipping_method="pickup")["quote"]["can_checkout"]          # pickup is never restricted
    r = client.post(f"{ADM}/shipping/pincodes", headers=h, json={"pincodes": [{"pincode": "56000"}]})
    assert r.status_code == 422
    r = client.post(f"{ADM}/shipping/pincodes", headers=h, json={"pincodes": [
        {"pincode": "560001", "city": "Bengaluru", "state_code": "29", "cod_available": False, "extra_days": 1},
        {"pincode": "560034", "city": "Bengaluru", "state_code": "29"}]})
    assert r.json() == {"added": 2, "updated": 0}
    assert client.post(f"{ADM}/shipping/pincodes", headers=h, json={"pincodes": [{"pincode": "560034", "is_active": False}]}).json()["updated"] == 1
    q = cart(client, cust["token"], address_id=cust["address_id"])["quote"]
    assert q["can_checkout"] and q["delivery"]["pincode"]["message"] == "Delivery in 3–6 days"
    assert "PIN code 560001" in err(place(client, cust, "cod", expect=422), "payment_method")       # no COD there
    o = place(client, cust, "online")
    assert o["delivery_days"] == {"min": 3, "max": 6}
    lst = client.get(f"{ADM}/shipping/pincodes", headers=h, params={"q": "5600"}).json()
    assert lst["total"] == 2 and client.get(f"{API}/store/delivery/check", params={"pincode": "560034"}).json()["serviceable"] is False
    assert client.delete(f"{ADM}/shipping/pincodes/{lst['items'][0]['id']}", headers=h).status_code == 204


# ================================================================== partners, shipments, invoice at dispatch
def test_partners_validation(client, superadmin_token):
    h = auth(superadmin_token)
    r = client.post(f"{ADM}/shipping/partners", headers=h, json={"name": "DTDC", "tracking_url": "http://x.com/{tracking}"})
    assert r.status_code == 422
    r = client.post(f"{ADM}/shipping/partners", headers=h, json={"name": "DTDC", "tracking_url": "https://x.com/track"})
    assert "{tracking}" in err(r.json(), "tracking_url")
    partner(client, superadmin_token, "DTDC")
    assert err(client.post(f"{ADM}/shipping/partners", headers=h, json={"name": "DTDC"}).json(), "name").startswith("A delivery partner")


def test_ship_track_deliver_and_invoice_at_dispatch(client, shop, cust, superadmin_token, db):
    h = auth(superadmin_token)
    p = partner(client, superadmin_token)
    add(client, cust["token"], shop["ghee"], "1")
    o = place(client, cust, "cod")                                          # ₹250 + ₹40 delivery
    assert docs(db, o["id"]) == []                                          # dispatch mode: no invoice yet
    assert ship(client, superadmin_token, o["id"], p["id"], expect=409)["detail"].startswith("Only packed orders")
    to_packed(client, superadmin_token, o["id"])
    assert ship(client, superadmin_token, o["id"], p["id"], tracking="!!", expect=422)
    d = ship(client, superadmin_token, o["id"], p["id"], expected_by=(utcnow() + timedelta(days=3)).date().isoformat(), note="2 boxes")
    sh = d["shipment"]
    assert d["status"] == "shipped" and sh["tracking_url"] == "https://track.example.com/awb/BD10001" and sh["partner"] == "Blue Dart"
    assert [x["code"] for x in sh["next_events"]][:2] == ["in_transit", "out_for_delivery"]
    inv = docs(db, o["id"], "invoice")
    assert len(inv) == 1 and inv[0].number.startswith("INV/") and inv[0].number.endswith("/00001")
    assert ship(client, superadmin_token, o["id"], p["id"], expect=409)
    event(client, superadmin_token, o["id"], "in_transit", location="Hub")
    d = event(client, superadmin_token, o["id"], "out_for_delivery")
    assert d["status"] == "out_for_delivery"
    d = event(client, superadmin_token, o["id"], "delivered", note="Handed to customer")
    assert d["status"] == "delivered" and d["payment_status"] == "paid" and d["shipment"]["delivered_at"]
    assert event(client, superadmin_token, o["id"], "in_transit", expect=409)["code"] == "invalid_transition"
    assert [e["status"] for e in d["shipment"]["events"]] == ["shipped", "in_transit", "out_for_delivery", "delivered"]
    c = my_order(client, cust["token"], o["id"])
    assert c["shipment"]["tracking_number"] == "BD10001" and "next_events" not in c["shipment"] and len(c["documents"]) == 1
    lst = client.get(f"{ADM}/shipping/shipments", headers=h, params={"q": "BD100"}).json()
    assert lst["total"] == 1 and lst["items"][0]["order_number"] == o["order_number"]
    assert client.delete(f"{ADM}/shipping/partners/{p['id']}", headers=h).status_code == 409
    # pickup orders: "collected" issues the invoice
    add(client, cust["token"], shop["ghee"], "1")
    pk = place(client, cust, "cod", shipping="pickup")
    to_packed(client, superadmin_token, pk["id"])
    assert ship(client, superadmin_token, pk["id"], p["id"], expect=409)["code"] == "not_delivery"
    staff(client, superadmin_token, f"/{pk['id']}/status", {"status": "delivered"})
    assert docs(db, pk["id"], "invoice")[0].number.endswith("/00002")


def test_returned_to_sender_cancels_restocks_refunds_and_credits(client, shop, cust, superadmin_token, db):
    p = partner(client, superadmin_token)
    add(client, cust["token"], shop["ghee"], "2")
    o = place(client, cust, "online")
    pay_online(client, cust, o)
    to_packed(client, superadmin_token, o["id"])
    ship(client, superadmin_token, o["id"], p["id"])
    assert stock(db, shop["ghee"]) == (D(18), D(0))
    d = event(client, superadmin_token, o["id"], "returned_to_origin", note="Customer not reachable")
    assert d["status"] == "cancelled" and d["payment_status"] == "refunded" and d["amount_refunded"] == "500.00"
    assert stock(db, shop["ghee"]) == (D(20), D(0))
    inv, cn = docs(db, o["id"], "invoice")[0], docs(db, o["id"], "credit_note")
    assert len(cn) == 1 and cn[0].total_amount == inv.total_amount == D("500.00") and cn[0].original_invoice_id == inv.id
    assert cn[0].number.startswith("CN/")


# ================================================================== invoices
def test_invoice_contents_frozen_and_pdf(client, shop, cust, superadmin_token, db):
    h = auth(superadmin_token)
    db.execute(text("UPDATE users SET gstin='29ABCDE1234F1Z5' WHERE email='asha@example.com'"))
    db.commit()
    for k, v in (("name", '"Fresh Mart Pvt Ltd"'), ("gstin", '"29AAACF1234A1Z5"'), ("address", '"1 Market Road"')):
        set_setting(db, "company", k, v)
    set_setting(db, "invoice", "generate_on", '"confirmation"')
    add(client, cust["token"], shop["ghee"], "1")
    o = place(client, cust, "cod")                                           # confirmation mode: invoiced on placing
    d = staff(client, superadmin_token, f"/{o['id']}", method="get")
    assert [x["doc_type"] for x in d["documents"]] == ["invoice"] and not d["can_invoice"]
    inv = docs(db, o["id"], "invoice")[0]
    assert inv.total_amount == D("290.00") and inv.seller["gstin"] == "29AAACF1234A1Z5" and inv.buyer["gstin"] == "29ABCDE1234F1Z5"
    assert inv.place_of_supply == "29" and not inv.is_interstate
    item, ship_line = inv.lines
    assert (item["hsn"], item["quantity"], item["unit_mrp"], item["unit_price"], item["taxable_value"], item["total"]) == \
        ("0405", "1", "275.00", "250.00", "238.10", "250.00")
    assert D(item["cgst"]) + D(item["sgst"]) == D("11.90")
    assert ship_line["kind"] == "shipping" and ship_line["total"] == "40.00" and D(ship_line["taxable_value"]) + D(ship_line["cgst"]) * 2 >= D("39.99")
    assert inv.taxable_value + inv.total_gst == inv.total_amount
    # later changes never touch an issued invoice
    set_setting(db, "company", "name", '"Renamed Ltd"')
    fresh(db)
    assert db.get(Invoice, inv.id).seller["name"] == "Fresh Mart Pvt Ltd"
    # PDF for the customer (own only) and staff
    r = client.get(f"{API}/account/invoices/{inv.id}/pdf", headers=auth(cust["token"]))
    assert r.status_code == 200 and r.headers["content-type"] == "application/pdf" and r.content[:5] == b"%PDF-"
    assert inv.number.replace("/", "-") in r.headers["content-disposition"]
    other = register(client, "ravi@example.com", "9876500000")["access_token"]
    assert client.get(f"{API}/account/invoices/{inv.id}/pdf", headers=auth(other)).status_code == 404
    assert client.get(f"{API}/account/invoices", headers=auth(other)).json()["total"] == 0
    assert client.get(f"{ADM}/invoices/{inv.id}/pdf", headers=h).status_code == 200
    mine = client.get(f"{API}/account/invoices", headers=auth(cust["token"])).json()
    assert mine["items"][0]["number"] == inv.number and mine["items"][0]["order_number"] == o["order_number"]
    full = client.get(f"{ADM}/invoices/{inv.id}", headers=h).json()
    assert len(full["lines"]) == 2 and full["seller"]["state"] == "Karnataka"
    lst = client.get(f"{ADM}/invoices", headers=h, params={"q": o["order_number"]}).json()
    assert lst["total"] == 1 and lst["sums"]["invoice"]["total_amount"] == "290.00"
    assert client.get(f"{ADM}/invoices", headers=auth(cust["token"])).status_code == 403


def test_interstate_online_invoice_on_payment_and_manual_generation(client, shop, cust, superadmin_token, db):
    set_setting(db, "invoice", "generate_on", '"confirmation"')
    aid = client.post(f"{API}/account/addresses", headers=auth(cust["token"]),
                      json={**ADDR, "state": "Tamil Nadu", "state_code": "33", "pincode": "600028", "city": "Chennai"}).json()["id"]
    add(client, cust["token"], shop["ghee"], "2")
    q = cart(client, cust["token"], address_id=aid)["quote"]
    r = client.post(f"{API}/orders", headers=auth(cust["token"]),
                    json={"payment_method": "online", "address_id": aid, "expected_total": q["totals"]["grand_total"]})
    o = r.json()
    assert docs(db, o["id"]) == []                                           # not before payment
    assert staff(client, superadmin_token, f"/{o['id']}/invoice", expect=409)["code"] == "not_invoiceable"
    pay_online(client, cust, o)
    inv = docs(db, o["id"], "invoice")[0]
    assert inv.is_interstate and inv.igst == D("23.81") and inv.cgst == inv.sgst == 0 and inv.place_of_supply == "33"
    # dispatch mode + manual "generate now"
    set_setting(db, "invoice", "generate_on", '"dispatch"')
    add(client, cust["token"], shop["ghee"], "1")
    o2 = place(client, cust, "cod")
    assert docs(db, o2["id"]) == []
    d = staff(client, superadmin_token, f"/{o2['id']}/invoice")
    assert [x["doc_type"] for x in d["documents"]] == ["invoice"]
    staff(client, superadmin_token, f"/{o2['id']}/invoice")                 # idempotent
    assert len(docs(db, o2["id"])) == 1
    nums = [i.number for i in db.execute(select(Invoice).order_by(Invoice.id)).scalars()]
    assert [n[-5:] for n in nums] == ["00001", "00002"]                     # gap-free


def test_cancel_after_invoice_issues_credit_note(client, shop, cust, superadmin_token, db):
    set_setting(db, "invoice", "generate_on", '"confirmation"')
    add(client, cust["token"], shop["ghee"], "1")
    o = place(client, cust, "cod")
    r = client.post(f"{API}/orders/{o['id']}/cancel", headers=auth(cust["token"]), json={"reason": "Changed my mind"})
    assert r.status_code == 200
    cn = docs(db, o["id"], "credit_note")
    assert len(cn) == 1 and cn[0].total_amount == D("290.00") and "Changed my mind" in cn[0].reason
    assert len(cn[0].lines) == 2                                             # item + delivery charge


# ================================================================== returns
def test_return_rules_and_window(client, shop, cust, superadmin_token, db):
    p = partner(client, superadmin_token)
    add(client, cust["token"], shop["ghee"], "1")
    o = place(client, cust, "cod")
    el = returnable(client, cust["token"], o["id"])
    assert not el["can_return"] and el["reason"] == "Returns open once the order is delivered"
    ask_return(client, cust["token"], o["id"], [{"order_item_id": o["items"][0]["id"], "quantity": "1"}], expect=409)
    deliver(client, superadmin_token, o["id"], p["id"])
    c = my_order(client, cust["token"], o["id"])
    assert c["can_return"] and c["return_window_ends"]
    item = o["items"][0]["id"]
    assert "at most 1" in err(ask_return(client, cust["token"], o["id"], [{"order_item_id": item, "quantity": "2"}], expect=422), "items")
    assert err(ask_return(client, cust["token"], o["id"], [{"order_item_id": item, "quantity": "1"}], reason="other", expect=422), "comments")
    other = register(client, "ravi@example.com", "9876500000")["access_token"]
    returnable(client, other, o["id"], expect=404)
    # window closes
    db.execute(text("UPDATE orders SET delivered_at = :d WHERE id = :i"), {"d": utcnow() - timedelta(days=8), "i": o["id"]})
    db.commit()
    assert "closed" in returnable(client, cust["token"], o["id"])["reason"]
    set_setting(db, "returns", "window_days", "30")
    assert returnable(client, cust["token"], o["id"])["can_return"]
    set_setting(db, "returns", "window_days", "0")
    assert returnable(client, cust["token"], o["id"])["reason"] == "This store doesn't accept returns"
    set_setting(db, "returns", "window_days", "7")
    # non-returnable products
    client.patch(f"{API}/admin/products/{shop['ghee']['id']}", headers=auth(superadmin_token), json={"is_returnable": False})
    db.execute(text("UPDATE orders SET delivered_at = :d WHERE id = :i"), {"d": utcnow(), "i": o["id"]})
    db.commit()
    el = returnable(client, cust["token"], o["id"])
    assert not el["can_return"] and el["items"][0]["note"] == "This item can't be returned"


def test_partial_then_full_return_amounts_credit_notes_stock(client, shop, cust, superadmin_token, db):
    p = partner(client, superadmin_token)
    add(client, cust["token"], shop["ghee"], "3")                          # ₹750, free delivery
    o = place(client, cust, "online")
    pay_online(client, cust, o)
    deliver(client, superadmin_token, o["id"], p["id"])
    inv = docs(db, o["id"], "invoice")[0]
    item = o["items"][0]["id"]
    r1 = ask_return(client, cust["token"], o["id"], [{"order_item_id": item, "quantity": "1"}], comments="Lid broken")
    assert r1["status"] == "requested" and r1["refund_amount"] == "250.00" and r1["number"].startswith("RET/")
    assert "already in progress" in returnable(client, cust["token"], o["id"])["reason"]
    # staff can't skip steps
    assert ret(client, superadmin_token, r1["id"], "receive", {"items": [{"return_item_id": r1["items"][0]["id"], "condition": "damaged"}]},
               expect=409)["code"] == "invalid_transition"
    assert ret(client, superadmin_token, r1["id"], "refund", expect=409)
    done = process_return(client, superadmin_token, r1, condition="damaged")
    assert done["status"] == "refunded" and done["credit_note"]["number"].startswith("CN/")
    assert stock(db, shop["ghee"]) == (D(17), D(0))                         # damaged: not restocked
    d = my_order(client, cust["token"], o["id"])
    assert d["status"] == "delivered" and d["payment_status"] == "partially_refunded" and d["amount_refunded"] == "250.00"
    cn1 = docs(db, o["id"], "credit_note")[0]
    l1 = cn1.lines[0]
    assert (l1["quantity"], l1["total"], l1["taxable_value"], l1["cgst"], l1["sgst"]) == ("1", "250.00", "238.10", "5.95", "5.95")
    # the rest: exactly what's left, to the paisa
    r2 = ask_return(client, cust["token"], o["id"], [{"order_item_id": item, "quantity": "2"}], reason="quality")
    assert r2["refund_amount"] == "500.00"
    process_return(client, superadmin_token, r2)
    assert stock(db, shop["ghee"]) == (D(19), D(0))                         # resaleable: back in stock
    tx = db.execute(select(StockTransaction).where(StockTransaction.type == "sale_return")).scalar_one()
    assert tx.quantity == D(2) and tx.unit_cost == D("180.00") and tx.reference_type == "return"
    d = my_order(client, cust["token"], o["id"])
    assert d["status"] == "returned" and d["payment_status"] == "refunded" and d["amount_refunded"] == "750.00"
    cns = docs(db, o["id"], "credit_note")
    assert sum(c.total_amount for c in cns) == inv.total_amount
    assert sum(c.cgst for c in cns) == inv.cgst and sum(c.sgst for c in cns) == inv.sgst and sum(c.taxable_value for c in cns) == inv.taxable_value
    assert [x["status"] for x in d["returns"]] == ["refunded", "refunded"] and not d["can_return"]


def test_full_return_refunds_delivery_charge_cod_needs_method(client, shop, cust, superadmin_token, db):
    p = partner(client, superadmin_token)
    add(client, cust["token"], shop["ghee"], "1")
    o = place(client, cust, "cod")                                          # ₹250 + ₹40
    deliver(client, superadmin_token, o["id"], p["id"])
    r = ask_return(client, cust["token"], o["id"], [{"order_item_id": o["items"][0]["id"], "quantity": "1"}])
    assert r["refund_amount"] == "290.00" and r["includes_shipping"]
    ret(client, superadmin_token, r["id"], "approve", {})
    ret(client, superadmin_token, r["id"], "receive", {"items": [{"return_item_id": r["items"][0]["id"], "condition": "resaleable"}]})
    assert "method" in str(ret(client, superadmin_token, r["id"], "refund", {}, expect=422))
    done = ret(client, superadmin_token, r["id"], "refund", {"method": "upi", "reference": "UPI555"})
    assert done["status"] == "refunded"
    d = my_order(client, cust["token"], o["id"])
    assert d["status"] == "returned" and d["refunds"][0]["reference"] == "UPI555" and d["amount_refunded"] == "290.00"
    cn = docs(db, o["id"], "credit_note")[0]
    assert cn.total_amount == D("290.00") and [l["kind"] for l in cn.lines] == ["item", "shipping"]
    # same order with the setting off: delivery charge stays
    set_setting(db, "returns", "refund_shipping_on_full_return", "false")
    add(client, cust["token"], shop["ghee"], "1")
    o2 = place(client, cust, "cod")
    deliver(client, superadmin_token, o2["id"], p["id"])
    assert ask_return(client, cust["token"], o2["id"], [{"order_item_id": o2["items"][0]["id"], "quantity": "1"}])["refund_amount"] == "250.00"


def test_return_reject_cancel_and_permissions(client, shop, cust, superadmin_token, admin_token, db):
    p = partner(client, superadmin_token)
    add(client, cust["token"], shop["ghee"], "2")
    o = place(client, cust, "cod")
    deliver(client, superadmin_token, o["id"], p["id"])
    item = o["items"][0]["id"]
    r = ask_return(client, cust["token"], o["id"], [{"order_item_id": item, "quantity": "1"}])
    c = client.post(f"{API}/account/returns/{r['id']}/cancel", headers=auth(cust["token"]))
    assert c.status_code == 200 and c.json()["status"] == "cancelled"
    r = ask_return(client, cust["token"], o["id"], [{"order_item_id": item, "quantity": "2"}])
    assert client.post(f"{ADM}/returns/{r['id']}/reject", headers=auth(superadmin_token), json={"reason": "x"}).status_code == 422
    rj = ret(client, superadmin_token, r["id"], "reject", {"reason": "Opened and used"})
    assert rj["status"] == "rejected" and rj["reject_reason"] == "Opened and used"
    assert client.post(f"{API}/account/returns/{r['id']}/cancel", headers=auth(cust["token"])).status_code == 409
    mine = client.get(f"{API}/account/returns", headers=auth(cust["token"])).json()
    assert [x["status"] for x in mine["items"]] == ["rejected", "cancelled"]
    other = register(client, "ravi@example.com", "9876500000")["access_token"]
    assert client.get(f"{API}/account/returns/{r['id']}", headers=auth(other)).status_code == 404
    assert client.get(f"{ADM}/returns", headers=auth(cust["token"])).status_code == 403
    lst = client.get(f"{ADM}/returns", headers=auth(admin_token), params={"status": "rejected", "q": o["order_number"]}).json()
    assert lst["total"] == 1 and lst["items"][0]["next"] == []
    assert client.get(f"{ADM}/returns", headers=auth(admin_token), params={"status": "open"}).json()["total"] == 0


def test_verified_purchase_and_shipping_report(client, shop, cust, superadmin_token, db):
    p = partner(client, superadmin_token)
    add(client, cust["token"], shop["ghee"], "1")
    o = place(client, cust, "cod")
    deliver(client, superadmin_token, o["id"], p["id"])
    r = client.put(f"{API}/store/products/{shop['ghee']['slug']}/reviews", headers=auth(cust["token"]), json={"rating": 5, "title": "Great"})
    assert r.status_code in (200, 201) and r.json()["verified_purchase"] is True
    add(client, cust["token"], shop["ghee"], "1")
    o2 = place(client, cust, "cod")
    to_packed(client, superadmin_token, o2["id"])
    ship(client, superadmin_token, o2["id"], p["id"], tracking="BD2", expected_by=utcnow().date().isoformat())
    add(client, cust["token"], shop["ghee"], "1")
    place(client, cust, "cod", shipping="pickup")
    rep = client.get(f"{ADM}/shipping/report", headers=auth(superadmin_token)).json()
    assert rep["shipments"] == 2 and rep["by_status"] == {"delivered": 1, "shipped": 1}
    bd = rep["partners"][0]
    assert (bd["partner"], bd["shipped"], bd["delivered"], bd["in_progress"]) == ("Blue Dart", 2, 1, 1)
    assert rep["delivery_orders"] == 2 and rep["pickup_orders"] == 1 and rep["charges"]["collected"] == "80.00"
    assert rep["by_method"] == [{"method": "Standard delivery", "orders": 2, "collected": "80.00"}]
    assert client.get(f"{ADM}/shipping/report", headers=auth(superadmin_token),
                      params={"date_from": "2026-12-01", "date_to": "2026-11-01"}).status_code == 422
    assert client.get(f"{ADM}/shipping/report", headers=auth(cust["token"])).status_code == 403

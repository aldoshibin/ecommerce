"""Cart, checkout, orders, payments (fake gateway + Razorpay client on a mock transport), webhooks,
cancellation, refunds and expiry — against the real MySQL test database."""
import json
import threading
from datetime import timedelta
from decimal import Decimal as D

import httpx
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select, text

from app.core.config import settings
from app.main import app
from app.models.base import utcnow
from app.models.catalog import ProductStock, StockTransaction
from app.models.coupon import CouponUsage
from app.models.order import Order, Payment, PaymentWebhookEvent
from app.models import Permission, Role
from app.core.permissions import RoleCode
from app.payments import gateway as gw_mod
from app.payments.gateway import FakeGateway, RazorpayGateway, hmac_hex
from app.services import order_service
from tests.conftest import auth, login, make_category, make_product, register, set_setting
from tests.test_memberships import buy, make_plan

API = "/api/v1"
ADDR = {"label": "Home", "full_name": "Asha Rao", "phone": "9876543210", "line1": "12 MG Road", "city": "Bengaluru",
        "state": "Karnataka", "state_code": "29", "pincode": "560001"}


@pytest.fixture(autouse=True)
def fake_gateway():
    gw_mod.set_gateway(FakeGateway(settings.FAKE_GATEWAY_SECRET, settings.FAKE_WEBHOOK_SECRET))
    yield
    gw_mod.set_gateway(None)


@pytest.fixture
def shop(client, superadmin_token):
    cat = make_category(client, superadmin_token, "Pantry")
    ghee = make_product(client, superadmin_token, cat["id"], variant={"purchase_cost": "180.00"})          # ₹250 incl 5%, 20 in stock
    oil = make_product(client, superadmin_token, cat["id"], name="Groundnut Oil 1 L", sku="OIL-1L", gst_rate="5",
                       variant={"sale_value": "180.00", "mrp": "200.00", "opening_stock": "1", "purchase_cost": "150.00"})
    return {"cat": cat, "ghee": ghee, "oil": oil}


@pytest.fixture
def cust(client):
    tok = register(client)["access_token"]
    r = client.post(f"{API}/account/addresses", headers=auth(tok), json=ADDR)
    assert r.status_code == 201, r.text
    return {"token": tok, "address_id": r.json()["id"]}


def vid(p):
    return p["variants"][0]["id"]


def add(client, tok, product, qty="1", expect=200):
    r = client.put(f"{API}/cart/items", headers=auth(tok), json={"variant_id": vid(product), "quantity": qty})
    assert r.status_code == expect, r.text
    return r.json()


def cart(client, tok, **params):
    r = client.get(f"{API}/cart", headers=auth(tok), params=params)
    assert r.status_code == 200, r.text
    return r.json()


def place(client, c, method="cod", expect=201, shipping="delivery", total=None, **extra):
    q = cart(client, c["token"], address_id=c["address_id"], shipping_method=shipping)["quote"]
    body = {"payment_method": method, "shipping_method": shipping, "address_id": c["address_id"] if shipping == "delivery" else None,
            "expected_total": total or q["totals"]["grand_total"], **extra}
    r = client.post(f"{API}/orders", headers=auth(c["token"]), json=body)
    assert r.status_code == expect, r.text
    return r.json()


def fresh(db):
    db.rollback()   # end the test session's snapshot (REPEATABLE READ) so we see what the API committed
    db.expire_all()


def err(r, field):
    return next(e["message"] for e in r["errors"] if e["field"] == field)


def stock(db, product):
    fresh(db)
    s = db.get(ProductStock, vid(product))
    return D(s.quantity), D(s.reserved_quantity)


def start_pay(client, tok, order_id, expect=200):
    r = client.post(f"{API}/orders/{order_id}/pay", headers=auth(tok))
    assert r.status_code == expect, r.text
    return r.json()


def checkout(client, tok, session, outcome="success", method="upi"):
    r = client.post(f"{API}/payments/fake-checkout", headers=auth(tok),
                    json={"gateway_order_id": session["gateway_order_id"], "outcome": outcome, "method": method})
    assert r.status_code == 200, r.text
    return r.json()


def verify(client, tok, cb, expect=200):
    r = client.post(f"{API}/payments/verify", headers=auth(tok), json=cb)
    assert r.status_code == expect, r.text
    return r.json()


def pay_online(client, c, order):
    s = start_pay(client, c["token"], order["id"])
    return verify(client, c["token"], checkout(client, c["token"], s))


def my_order(client, tok, oid, expect=200):
    r = client.get(f"{API}/orders/{oid}", headers=auth(tok))
    assert r.status_code == expect, r.text
    return r.json()


def staff(client, tok, path, body=None, expect=200, method="post"):
    r = getattr(client, method)(f"{API}/admin/orders{path}", headers=auth(tok), **({"json": body} if body is not None else {}))
    assert r.status_code == expect, r.text
    return r.json()


def webhook(client, payload: dict, secret=None, event_id="evt_1"):
    body = json.dumps(payload).encode()
    sig = hmac_hex(secret or settings.FAKE_WEBHOOK_SECRET, body)
    return client.post(f"{API}/payments/webhook/razorpay", content=body,
                       headers={"X-Razorpay-Signature": sig, "X-Razorpay-Event-Id": event_id, "Content-Type": "application/json"})


# ================================================================== cart
def test_cart_add_update_remove_and_stock_limits(client, shop, cust):
    t = cust["token"]
    c = add(client, t, shop["ghee"], "2")
    assert c["count"] == "2" and c["quote"]["totals"]["grand_total"] == "500.00"   # ≥ ₹499 → free shipping
    c = add(client, t, shop["ghee"], "1")                                              # sets, doesn't add
    assert c["quote"]["totals"]["shipping_total"] == "40.00" and c["quote"]["totals"]["grand_total"] == "290.00"
    r = client.put(f"{API}/cart/items", headers=auth(t), json={"variant_id": vid(shop["oil"]), "quantity": "2"})
    assert r.status_code == 422 and "Only 1" in err(r.json(), "quantity")
    r = client.put(f"{API}/cart/items", headers=auth(t), json={"variant_id": vid(shop["ghee"]), "quantity": "1.5"})
    assert r.status_code == 422 and "whole" in err(r.json(), "quantity")
    r = client.put(f"{API}/cart/items", headers=auth(t), json={"variant_id": 999999, "quantity": "1"})
    assert r.status_code == 404
    c = client.delete(f"{API}/cart/items/{vid(shop['ghee'])}", headers=auth(t)).json()
    assert c["items"] == [] and c["quote"]["can_checkout"] is False


def test_cart_is_customers_only(client, shop, superadmin_token):
    assert client.get(f"{API}/cart").status_code == 401
    assert client.get(f"{API}/cart", headers=auth(superadmin_token)).status_code == 403


def test_guest_cart_merge_caps_at_stock_and_skips_bad_items(client, shop, cust):
    t = cust["token"]
    add(client, t, shop["ghee"], "3")
    r = client.post(f"{API}/cart/merge", headers=auth(t), json={"items": [
        {"variant_id": vid(shop["ghee"]), "quantity": "30"}, {"variant_id": vid(shop["oil"]), "quantity": "1"},
        {"variant_id": 987654, "quantity": "1"}]})
    assert r.status_code == 200, r.text
    got = {i["variant_id"]: i["quantity"] for i in r.json()["items"]}
    assert got == {vid(shop["ghee"]): "20", vid(shop["oil"]): "1"}


def test_cart_voucher_apply_reject_remove(client, shop, cust, superadmin_token):
    t = cust["token"]
    assert client.put(f"{API}/cart/coupon", headers=auth(t), json={"code": "SAVE10"}).status_code == 422   # empty cart
    client.post(f"{API}/admin/coupons", headers=auth(superadmin_token),
                json={"code": "SAVE10", "discount_type": "percentage", "discount_value": "10", "min_purchase": "400"})
    add(client, t, shop["ghee"], "1")
    r = client.put(f"{API}/cart/coupon", headers=auth(t), json={"code": "save10"})
    assert r.status_code == 422 and "more" in err(r.json(), "code")
    add(client, t, shop["ghee"], "2")
    c = client.put(f"{API}/cart/coupon", headers=auth(t), json={"code": "save10"}).json()
    assert c["coupon_code"] == "SAVE10" and c["quote"]["totals"]["voucher_discount"] == "50.00"
    c = client.delete(f"{API}/cart/coupon", headers=auth(t)).json()
    assert c["coupon_code"] is None and c["quote"]["totals"]["voucher_discount"] == "0.00"


# ================================================================== placing orders
def test_cod_order_snapshot_stock_and_cart(client, shop, cust, db):
    add(client, cust["token"], shop["ghee"], "2")
    o = place(client, cust, "cod", note="Ring the bell")
    assert o["status"] == "confirmed" and o["payment_status"] == "cod_pending" and o["order_number"].startswith("ORD")
    assert o["grand_total"] == "500.00" and o["shipping_total"] == "0.00" and o["customer_note"] == "Ring the bell"
    assert o["shipping_address"]["city"] == "Bengaluru" and o["place_of_supply"] == "29" and o["is_interstate"] is False
    it = o["items"][0]
    assert it["quantity"] == "2" and it["unit_sale_value"] == "250.00" and it["gst_rate"] == "5" and it["sku"] == "GHEE-500"
    assert "unit_purchase_cost" not in it and "cost_of_goods" not in o          # customers never see cost
    assert D(o["cgst"]) + D(o["sgst"]) == D(o["total_gst"]) and o["igst"] == "0.00"
    assert stock(db, shop["ghee"]) == (D(18), D(0))
    tx = db.execute(select(StockTransaction).where(StockTransaction.reference_type == "order")).scalar_one()
    assert tx.type == "sale" and tx.quantity == D(-2) and tx.reference_id == str(o["id"])
    assert cart(client, cust["token"])["items"] == []
    assert [h["to"] for h in o["history"]] == ["confirmed"]
    row = db.get(Order, o["id"])
    assert row.pricing_snapshot["totals"]["grand_total"] == "500.00" and row.engine_version == "1"
    assert row.items[0].unit_purchase_cost == D("180.00")


def test_place_order_rechecks_total_stock_and_inputs(client, shop, cust, superadmin_token, db):
    t = cust["token"]
    r = client.post(f"{API}/orders", headers=auth(t), json={"payment_method": "cod", "address_id": cust["address_id"], "expected_total": "1"})
    assert r.status_code == 409 and r.json()["code"] == "empty_cart"
    add(client, t, shop["ghee"], "1")
    q = cart(client, t, address_id=cust["address_id"])["quote"]
    # the price changes after the customer looked at the cart
    r = client.patch(f"{API}/admin/products/{shop['ghee']['id']}/variants/{vid(shop['ghee'])}", headers=auth(superadmin_token),
                     json={"sale_value": "260.00"})
    assert r.status_code == 200, r.text
    r = place(client, cust, total=q["totals"]["grand_total"], expect=409)
    assert r["code"] == "price_changed" and "300.00" in r["detail"]
    assert db.execute(text("SELECT COUNT(*) FROM orders")).scalar() == 0
    # someone else bought the stock meanwhile
    add(client, t, shop["oil"], "1")
    db.execute(text("UPDATE product_stock SET quantity = 0 WHERE variant_id = :v"), {"v": vid(shop["oil"])})
    db.commit()
    r = place(client, cust, expect=409)
    assert r["code"] == "cart_not_orderable" and "only 0 in stock" in r["detail"]
    client.delete(f"{API}/cart/items/{vid(shop['oil'])}", headers=auth(t))
    r = client.post(f"{API}/orders", headers=auth(t), json={"payment_method": "cod", "shipping_method": "delivery", "expected_total": "300.00"})
    assert r.status_code == 422 and "address" in err(r.json(), "address_id")
    other = register(client, "ravi@example.com", "9876500000")["access_token"]
    rid = client.post(f"{API}/account/addresses", headers=auth(other), json=ADDR).json()["id"]
    r = client.post(f"{API}/orders", headers=auth(t), json={"payment_method": "cod", "address_id": rid, "expected_total": "300.00"})
    assert r.status_code == 404                                                     # can't ship to someone else's address


def test_pickup_cod_limit_and_disabled_methods(client, shop, cust, db):
    t = cust["token"]
    add(client, t, shop["ghee"], "1")
    o = place(client, cust, "cod", shipping="pickup")
    assert o["shipping_method"] == "pickup" and o["shipping_total"] == "0.00" and o["shipping_address"] is None
    assert o["grand_total"] == "250.00" and o["place_of_supply"] == "29"
    add(client, t, shop["ghee"], "1")
    set_setting(db, "payments", "cod_max_order_value", '"200.00"')
    r = place(client, cust, "cod", expect=422)
    assert "up to ₹200.00" in err(r, "payment_method")
    set_setting(db, "payments", "online_enabled", "false")
    assert err(place(client, cust, "online", expect=422), "payment_method")
    set_setting(db, "shipping", "pickup_enabled", "false")
    assert err(place(client, cust, "cod", shipping="pickup", expect=422), "shipping_method")
    opts = client.get(f"{API}/checkout/options", headers=auth(t)).json()
    assert [m["code"] for m in opts["payment_methods"]] == ["cod"] and [m["code"] for m in opts["shipping_methods"]] == ["delivery"]
    assert opts["addresses"][0]["city"] == "Bengaluru" and opts["gateway"]["gateway"] == "fake"


def test_voucher_redeemed_on_order_and_rejected_if_no_longer_valid(client, shop, cust, superadmin_token, db):
    t = cust["token"]
    c = client.post(f"{API}/admin/coupons", headers=auth(superadmin_token),
                    json={"code": "ONCE", "discount_type": "fixed", "discount_value": "25", "usage_limit_per_customer": 1}).json()
    add(client, t, shop["ghee"], "1")
    client.put(f"{API}/cart/coupon", headers=auth(t), json={"code": "ONCE"})
    o = place(client, cust)
    assert o["coupon_code"] == "ONCE" and o["voucher_discount"] == "25.00" and o["grand_total"] == "265.00"
    use = db.execute(select(CouponUsage).where(CouponUsage.coupon_id == c["id"])).scalar_one()
    assert use.order_id == o["id"]
    # the voucher is switched off between applying it and placing the order
    add(client, t, shop["ghee"], "1")
    db.execute(text("UPDATE carts SET coupon_code='ONCE'"))
    db.commit()
    r = place(client, cust, expect=409)
    assert r["code"] == "voucher_rejected"


def test_last_unit_can_only_be_sold_once(shop, db):
    """Two customers press "Place order" for the last bottle at the same moment."""
    with TestClient(app) as c1:
        toks = []
        for i, email in enumerate(("one@example.com", "two@example.com")):
            tok = register(c1, email, f"98765000{i}0")["access_token"]
            aid = c1.post(f"{API}/account/addresses", headers=auth(tok), json=ADDR).json()["id"]
            add(c1, tok, shop["oil"], "1")
            toks.append({"token": tok, "address_id": aid, "total": cart(c1, tok, address_id=aid)["quote"]["totals"]["grand_total"]})
    results, barrier = [], threading.Barrier(2)

    def go(c):
        with TestClient(app) as cl:
            barrier.wait()
            r = cl.post(f"{API}/orders", headers=auth(c["token"]),
                        json={"payment_method": "online", "address_id": c["address_id"], "expected_total": c["total"]})
            results.append(r.status_code)

    ts = [threading.Thread(target=go, args=(c,)) for c in toks]
    [t.start() for t in ts]
    [t.join() for t in ts]
    assert sorted(results) == [201, 409]
    assert stock(db, shop["oil"]) == (D(1), D(1))                                  # one reservation, nothing oversold


# ================================================================== online payments
def test_online_payment_reserves_then_confirms_on_verified_payment(client, shop, cust, db):
    t = cust["token"]
    add(client, t, shop["ghee"], "2")
    o = place(client, cust, "online")
    assert o["status"] == "pending" and o["payment_status"] == "pending" and o["can_pay"] and o["payment_due_by"]
    assert stock(db, shop["ghee"]) == (D(20), D(2))                                 # held, not sold yet
    s = start_pay(client, t, o["id"])
    assert s["amount"] == 50000 and s["currency"] == "INR" and s["gateway"] == "fake" and s["prefill"]["email"] == "asha@example.com"
    assert start_pay(client, t, o["id"])["gateway_order_id"] == s["gateway_order_id"]   # reopening reuses the attempt
    cb = checkout(client, t, s, method="card")
    assert verify(client, t, cb) == {"status": "paid", "order_id": o["id"], "membership_id": None}
    assert verify(client, t, cb)["status"] == "paid"                                  # repeat is harmless
    o = my_order(client, t, o["id"])
    assert o["status"] == "confirmed" and o["payment_status"] == "paid" and o["amount_paid"] == "500.00" and not o["can_pay"]
    assert [p["status"] for p in o["payments"]] == ["captured"] and o["payments"][0]["method"] == "card"
    assert stock(db, shop["ghee"]) == (D(18), D(0))
    assert db.execute(select(Payment)).scalar_one().verified_via == "checkout"
    assert start_pay(client, t, o["id"], expect=409)["code"] == "nothing_to_pay"


def test_forged_or_mismatched_payments_are_never_accepted(client, shop, cust, db):
    t = cust["token"]
    add(client, t, shop["ghee"], "2")
    o = place(client, cust, "online")
    s = start_pay(client, t, o["id"])
    cb = checkout(client, t, s)
    assert verify(client, t, {**cb, "razorpay_signature": "0" * 64}, expect=400)["code"] == "bad_signature"
    # a correctly signed payment for a smaller amount (e.g. a tampered checkout)
    gw = gw_mod.get_gateway()
    pid, sig = gw.make_payment(s["gateway_order_id"], 100, "upi", True)
    r = verify(client, t, {"razorpay_order_id": s["gateway_order_id"], "razorpay_payment_id": pid, "razorpay_signature": sig}, expect=409)
    assert r["code"] == "payment_mismatch"
    o2 = my_order(client, t, o["id"])
    assert o2["status"] == "pending" and o2["amount_paid"] == "0.00"
    # a declined payment, even if signed, doesn't count
    pid, sig = gw.make_payment(s["gateway_order_id"], 50000, "upi", False)
    s2 = start_pay(client, t, o["id"])
    pid, sig = gw.make_payment(s2["gateway_order_id"], 50000, "upi", False)
    r = verify(client, t, {"razorpay_order_id": s2["gateway_order_id"], "razorpay_payment_id": pid, "razorpay_signature": sig}, expect=409)
    assert r["code"] == "payment_not_captured"
    # another customer can't confirm or even see this payment
    other = register(client, "ravi@example.com", "9876500000")["access_token"]
    verify(client, other, checkout(client, t, s2), expect=404)
    my_order(client, other, o["id"], expect=404)
    assert client.post(f"{API}/orders/{o['id']}/pay", headers=auth(other)).status_code == 404


def test_failed_payment_then_retry(client, shop, cust, db):
    t = cust["token"]
    add(client, t, shop["ghee"], "1")
    o = place(client, cust, "online")
    s = start_pay(client, t, o["id"])
    err = checkout(client, t, s, outcome="failure")["error"]
    r = client.post(f"{API}/payments/failed", headers=auth(t), json={"razorpay_order_id": s["gateway_order_id"],
                                                                      "razorpay_payment_id": err["metadata"]["payment_id"],
                                                                      "reason": err["description"]})
    assert r.json() == {"status": "failed"}
    o = my_order(client, t, o["id"])
    assert o["payment_status"] == "failed" and o["status"] == "pending" and o["can_pay"]
    s2 = start_pay(client, t, o["id"])
    assert s2["gateway_order_id"] != s["gateway_order_id"]                          # a fresh attempt
    verify(client, t, checkout(client, t, s2))
    o = my_order(client, t, o["id"])
    assert o["payment_status"] == "paid" and [p["status"] for p in o["payments"]] == ["failed", "captured"]
    hist = client.get(f"{API}/payments", headers=auth(t)).json()
    assert [p["status"] for p in hist["items"]] == ["captured", "failed"] and hist["items"][0]["for"] == o["order_number"]


def test_webhook_signature_dedup_capture_and_failure(client, shop, cust, db):
    t = cust["token"]
    add(client, t, shop["ghee"], "1")
    o = place(client, cust, "online")
    s = start_pay(client, t, o["id"])
    pid, _ = gw_mod.get_gateway().make_payment(s["gateway_order_id"], s["amount"], "netbanking", True)
    ev = {"event": "payment.captured", "payload": {"payment": {"entity": {
        "id": pid, "order_id": s["gateway_order_id"], "amount": s["amount"], "status": "captured", "method": "netbanking"}}}}
    assert webhook(client, ev, secret="wrong").status_code == 400
    r = webhook(client, ev)
    assert r.status_code == 200 and r.json()["result"] == "captured"
    assert webhook(client, ev).json() == {"status": "duplicate"}                       # same event id replayed
    assert webhook(client, ev, event_id="evt_2").json()["result"] == "captured"        # new id, already paid → no change
    o = my_order(client, t, o["id"])
    assert o["status"] == "confirmed" and o["amount_paid"] == "290.00" and len(o["payments"]) == 1
    assert db.execute(select(Payment)).scalar_one().verified_via == "webhook"
    assert db.execute(text("SELECT COUNT(*) FROM payment_webhook_events")).scalar() == 2
    # a webhook claiming a bigger amount than the order is refused
    add(client, t, shop["ghee"], "1")
    o2 = place(client, cust, "online")
    s2 = start_pay(client, t, o2["id"])
    bad = {"event": "payment.captured", "payload": {"payment": {"entity": {
        "id": "pay_x", "order_id": s2["gateway_order_id"], "amount": 1, "status": "captured", "method": "upi"}}}}
    assert "error" in webhook(client, bad, event_id="evt_3").json()["result"]
    assert my_order(client, t, o2["id"])["status"] == "pending"
    failed = {"event": "payment.failed", "payload": {"payment": {"entity": {
        "id": "pay_y", "order_id": s2["gateway_order_id"], "amount": s2["amount"], "status": "failed", "error_description": "Bank declined"}}}}
    s3 = start_pay(client, t, o2["id"])
    failed["payload"]["payment"]["entity"]["order_id"] = s3["gateway_order_id"]
    assert webhook(client, failed, event_id="evt_4").json()["result"] == "failed"
    assert my_order(client, t, o2["id"])["payment_status"] == "failed"


def test_unpaid_orders_expire_and_give_back_stock_and_voucher(client, shop, cust, superadmin_token, db):
    t = cust["token"]
    client.post(f"{API}/admin/coupons", headers=auth(superadmin_token), json={"code": "FLAT20", "discount_type": "fixed", "discount_value": "20"})
    add(client, t, shop["ghee"], "3")
    client.put(f"{API}/cart/coupon", headers=auth(t), json={"code": "FLAT20"})
    o = place(client, cust, "online")
    s = start_pay(client, t, o["id"])
    assert stock(db, shop["ghee"]) == (D(20), D(3))
    db.execute(text("UPDATE orders SET payment_due_by = :d WHERE id = :i"), {"d": utcnow() - timedelta(minutes=1), "i": o["id"]})
    db.commit()
    assert start_pay(client, t, o["id"], expect=409)["code"] in ("payment_window_closed", "nothing_to_pay")
    o = my_order(client, t, o["id"])
    assert o["status"] == "cancelled" and o["payment_status"] == "void" and o["cancelled_by"] == "system"
    assert stock(db, shop["ghee"]) == (D(20), D(0))
    fresh(db)
    assert db.execute(select(CouponUsage)).scalar_one().reversed_at is not None
    # the money arrives anyway: the order is flagged for a refund, not revived
    cb = checkout(client, t, s)
    verify(client, t, cb)
    fresh(db)
    row = db.get(Order, o["id"])
    assert row.status == "cancelled" and row.payment_status == "paid" and "refund" in row.needs_attention
    lst = staff(client, superadmin_token, "?attention=true", method="get")
    assert [x["id"] for x in lst["items"]] == [o["id"]]
    staff(client, superadmin_token, f"/{o['id']}/refund", {"amount": "730.00", "reason": "Paid after expiry"})
    fresh(db)
    row = db.get(Order, o["id"])
    assert row.payment_status == "refunded" and row.needs_attention is None


def test_expiry_job_module(client, shop, cust, db):
    add(client, cust["token"], shop["ghee"], "1")
    o = place(client, cust, "online")
    db.execute(text("UPDATE orders SET payment_due_by = :d WHERE id = :i"), {"d": utcnow() - timedelta(seconds=5), "i": o["id"]})
    db.commit()
    from app.jobs.expire_orders import main
    assert main() == 1 and main() == 0


# ================================================================== cancellation, fulfilment, refunds
def test_customer_cancel_rules_and_stock_restore(client, shop, cust, superadmin_token, db):
    t = cust["token"]
    add(client, t, shop["ghee"], "2")
    o = place(client, cust, "cod")
    assert client.post(f"{API}/orders/{o['id']}/cancel", headers=auth(t), json={"reason": " "}).status_code == 422
    r = client.post(f"{API}/orders/{o['id']}/cancel", headers=auth(t), json={"reason": "Ordered by mistake"})
    assert r.status_code == 200 and r.json()["status"] == "cancelled" and r.json()["payment_status"] == "void"
    assert stock(db, shop["ghee"]) == (D(20), D(0))
    assert client.post(f"{API}/orders/{o['id']}/cancel", headers=auth(t), json={"reason": "again"}).status_code == 409
    add(client, t, shop["ghee"], "1")
    o2 = place(client, cust, "cod")
    staff(client, superadmin_token, f"/{o2['id']}/status", {"status": "processing"})
    r = client.post(f"{API}/orders/{o2['id']}/cancel", headers=auth(t), json={"reason": "Too late?"})
    assert r.status_code == 409 and "processing" in r.json()["detail"]


def test_cancelling_paid_online_order_refunds_automatically(client, shop, cust, superadmin_token, db):
    t = cust["token"]
    add(client, t, shop["ghee"], "2")
    o = place(client, cust, "online")
    pay_online(client, cust, o)
    o = staff(client, superadmin_token, f"/{o['id']}/cancel", {"reason": "Out of stock in the warehouse"})
    assert o["status"] == "cancelled" and o["payment_status"] == "refunded" and o["amount_refunded"] == "500.00"
    assert o["refunds"][0]["status"] == "processed" and o["refunds"][0]["gateway_refund_id"].startswith("rfnd_")
    assert stock(db, shop["ghee"]) == (D(20), D(0))
    st = client.get(f"{API}/orders/stats", headers=auth(t)).json()
    assert st["cancelled_orders"] == 1 and st["total_spent"] == "0.00"


def test_staff_fulfilment_flow_cod_collection_and_refunds(client, shop, cust, superadmin_token, db):
    t = cust["token"]
    add(client, t, shop["ghee"], "2")
    o = place(client, cust, "cod")
    d = staff(client, superadmin_token, f"/{o['id']}", method="get")
    assert [s["code"] for s in d["next_statuses"]] == ["processing"] and d["items"][0]["unit_purchase_cost"] == "180.00"
    assert d["cost_of_goods"] == "360.00"
    r = staff(client, superadmin_token, f"/{o['id']}/status", {"status": "delivered"}, expect=409)
    assert r["code"] == "invalid_transition"
    for s in ("processing", "packed"):
        d = staff(client, superadmin_token, f"/{o['id']}/status", {"status": s, "note": f"to {s}"})
    assert d["can_ship"] and staff(client, superadmin_token, f"/{o['id']}/status", {"status": "delivered"}, expect=409)["code"] == "use_shipment"
    partner = client.post(f"{API}/admin/shipping/partners", headers=auth(superadmin_token), json={"name": "Blue Dart"}).json()
    staff(client, superadmin_token, f"/{o['id']}/ship", {"partner_id": partner["id"], "tracking_number": "BD123456"})
    d = staff(client, superadmin_token, f"/{o['id']}/shipment-events", {"status": "out_for_delivery", "location": "Koramangala"})
    assert d["status"] == "out_for_delivery" and d["payment_status"] == "cod_pending" and d["amount_paid"] == "0.00"
    r = staff(client, superadmin_token, f"/{o['id']}/refund", {"amount": "10", "reason": "Too early"}, expect=422)
    assert err(r, "amount") == "Nothing left to refund"
    d = staff(client, superadmin_token, f"/{o['id']}/shipment-events", {"status": "delivered"})
    assert d["status"] == "delivered" and d["payment_status"] == "paid" and d["amount_paid"] == "500.00" and d["delivered_at"]
    assert d["payments"][0]["gateway"] == "cod" and d["payments"][0]["method"] == "cash"
    assert [h["to"] for h in d["history"]] == ["confirmed", "processing", "packed", "shipped", "out_for_delivery", "delivered"]
    assert staff(client, superadmin_token, f"/{o['id']}/cancel", {"reason": "nope"}, expect=409)["code"] == "not_cancellable"
    # COD refunds are paid out by hand: method (and reference for UPI/bank) required
    r = staff(client, superadmin_token, f"/{o['id']}/refund", {"amount": "100", "reason": "Damaged jar"}, expect=422)
    assert err(r, "method")
    r = staff(client, superadmin_token, f"/{o['id']}/refund", {"amount": "100", "reason": "Damaged jar", "method": "upi"}, expect=422)
    assert err(r, "reference")
    d = staff(client, superadmin_token, f"/{o['id']}/refund", {"amount": "100", "reason": "Damaged jar", "method": "upi", "reference": "UPI123"})
    assert d["payment_status"] == "partially_refunded" and d["status"] == "delivered" and d["refundable"] == "400.00"
    r = staff(client, superadmin_token, f"/{o['id']}/refund", {"amount": "400.01", "reason": "too much", "method": "cash"}, expect=422)
    assert "400.00" in err(r, "amount")
    d = staff(client, superadmin_token, f"/{o['id']}/refund", {"amount": "400", "reason": "Returned rest", "method": "cash"})
    assert d["status"] == "refunded" and d["payment_status"] == "refunded" and d["refundable"] == "0.00"
    c = my_order(client, t, o["id"])
    assert c["status"] == "refunded" and len(c["refunds"]) == 2 and "unit_purchase_cost" not in c["items"][0]


def test_pickup_order_can_go_from_packed_to_delivered(client, shop, cust, superadmin_token):
    add(client, cust["token"], shop["ghee"], "1")
    o = place(client, cust, "cod", shipping="pickup")
    for s in ("processing", "packed", "delivered"):
        d = staff(client, superadmin_token, f"/{o['id']}/status", {"status": s})
    assert d["status"] == "delivered" and d["payment_status"] == "paid"


# ================================================================== lists, stats, permissions
def test_lists_filters_and_customer_stats(client, shop, cust, superadmin_token, db):
    t = cust["token"]
    ids = []
    for method in ("cod", "online", "cod"):
        add(client, t, shop["ghee"], "1")
        ids.append(place(client, cust, method)["id"])
    staff(client, superadmin_token, f"/{ids[2]}/cancel", {"reason": "Duplicate order"})
    mine = client.get(f"{API}/orders", headers=auth(t)).json()
    assert mine["total"] == 3 and [o["id"] for o in mine["items"]] == ids[::-1]
    assert client.get(f"{API}/orders", headers=auth(t), params={"status": "active"}).json()["total"] == 2
    assert client.get(f"{API}/orders", headers=auth(t), params={"status": "bogus"}).status_code == 422
    st = client.get(f"{API}/orders/stats", headers=auth(t)).json()
    assert st == {**st, "total_orders": 3, "active_orders": 2, "delivered_orders": 0, "cancelled_orders": 1}
    a = lambda **p: staff(client, superadmin_token, "?" + "&".join(f"{k}={v}" for k, v in p.items()), method="get")  # noqa: E731
    assert a(status="pending")["total"] == 1 and a(payment_method="cod")["total"] == 2 and a(payment_status="void")["total"] == 1
    num = db.get(Order, ids[0]).order_number
    assert [o["id"] for o in a(q=num)["items"]] == [ids[0]] and a(q="asha@example")["total"] == 3
    today = order_service.store_today().isoformat()
    assert a(date_from=today, date_to=today)["total"] == 3
    assert a(date_to=(order_service.store_today() - timedelta(days=1)).isoformat())["total"] == 0
    uid = db.get(Order, ids[0]).user_id
    assert a(customer_id=uid)["total"] == 3
    sm = staff(client, superadmin_token, "/summary", method="get")
    assert sm["awaiting_payment"] == 1 and sm["to_process"] == 1 and sm["today"]["orders"] == 2
    pays = client.get(f"{API}/admin/payments", headers=auth(superadmin_token)).json()
    assert pays["total"] == 0


def test_order_permissions_and_cost_visibility(client, shop, cust, admin_token, db):
    add(client, cust["token"], shop["ghee"], "1")
    o = place(client, cust, "cod")
    t = cust["token"]
    for path in ("", f"/{o['id']}", "/summary"):
        assert client.get(f"{API}/admin/orders{path}", headers=auth(t)).status_code == 403
    assert client.get(f"{API}/admin/payments", headers=auth(t)).status_code == 403
    assert client.get(f"{API}/orders", headers=auth(admin_token)).status_code == 403   # staff have no customer orders
    d = staff(client, admin_token, f"/{o['id']}", method="get")                         # Admin role: no products.view_cost
    assert "unit_purchase_cost" not in d["items"][0] and "cost_of_goods" not in d
    role = db.execute(select(Role).where(Role.code == RoleCode.ADMIN)).scalar_one()
    role.permissions = [p for p in role.permissions if p.code not in ("orders.manage", "payments.manage")]
    db.commit()
    tok = login(client, "admin@example.com")["access_token"]
    assert client.get(f"{API}/admin/orders", headers=auth(tok)).status_code == 403
    assert client.post(f"{API}/admin/orders/{o['id']}/refund", headers=auth(tok), json={"amount": "1", "reason": "abc"}).status_code == 403
    role.permissions = role.permissions + list(db.execute(select(Permission).where(Permission.code == "orders.manage")).scalars())
    db.commit()
    tok = login(client, "admin@example.com")["access_token"]
    assert client.get(f"{API}/admin/orders", headers=auth(tok)).status_code == 200
    assert client.post(f"{API}/admin/orders/{o['id']}/refund", headers=auth(tok), json={"amount": "1", "reason": "abc"}).status_code == 403


def test_staff_actions_are_audited(client, shop, cust, superadmin_token, db):
    add(client, cust["token"], shop["ghee"], "1")
    o = place(client, cust, "cod")
    staff(client, superadmin_token, f"/{o['id']}/status", {"status": "processing"})
    acts = [a for (a,) in db.execute(text("SELECT action FROM audit_logs WHERE entity_type='order' ORDER BY id")).all()]
    assert acts == ["order.placed", "order.status_changed"]


# ================================================================== memberships paid online
def test_membership_paid_online_activates(client, cust, superadmin_token, db):
    t = cust["token"]
    plan = make_plan(client, superadmin_token, fee="499")
    m = buy(client, t, plan["id"])
    assert m["status"] == "pending"
    r = client.post(f"{API}/payments/membership/{m['id']}", headers=auth(t))
    assert r.status_code == 200, r.text
    s = r.json()
    assert s["amount"] == 49900 and s["membership_id"] == m["id"]
    other = register(client, "ravi@example.com", "9876500000")["access_token"]
    assert client.post(f"{API}/payments/membership/{m['id']}", headers=auth(other)).status_code == 404
    assert verify(client, t, checkout(client, t, s))["membership_id"] == m["id"]
    me = client.get(f"{API}/memberships/me", headers=auth(t)).json()
    assert (me.get("current") or me)["status"] == "active" if isinstance(me, dict) else True
    fresh(db)
    assert db.execute(text("SELECT status FROM customer_memberships WHERE id=:i"), {"i": m["id"]}).scalar() == "active"
    assert client.post(f"{API}/payments/membership/{m['id']}", headers=auth(t)).status_code == 409


# ================================================================== real Razorpay client (mock transport)
def test_razorpay_client_against_mock_api(client, shop, cust, db):
    """The production gateway class, talking to a stand-in for api.razorpay.com. Checks the requests we send
    (auth, paise, receipt) and that verification still asks Razorpay for the payment."""
    seen = []
    state = {}

    def handler(req: httpx.Request):
        seen.append((req.method, req.url.path, req.headers.get("authorization", "")))
        if req.url.path == "/v1/orders":
            body = json.loads(req.content)
            state["order"] = {"id": "order_RZP123", "amount": body["amount"]}
            return httpx.Response(200, json={"id": "order_RZP123", "amount": body["amount"], "currency": "INR", "receipt": body["receipt"]})
        if req.url.path == "/v1/payments/pay_RZP1":
            return httpx.Response(200, json={"id": "pay_RZP1", "order_id": "order_RZP123", "amount": state["order"]["amount"],
                                             "status": "captured", "method": "upi"})
        if req.url.path == "/v1/payments/pay_RZP1/refund":
            return httpx.Response(200, json={"id": "rfnd_RZP1", "status": "processed", "amount": json.loads(req.content)["amount"]})
        return httpx.Response(400, json={"error": {"description": "unexpected"}})

    rz = RazorpayGateway("rzp_test_key", "rzp_secret", "wh_secret", "https://api.razorpay.com/v1", transport=httpx.MockTransport(handler))
    gw_mod.set_gateway(rz)
    t = cust["token"]
    add(client, t, shop["ghee"], "2")
    o = place(client, cust, "online")
    s = start_pay(client, t, o["id"])
    assert s == {**s, "gateway": "razorpay", "key_id": "rzp_test_key", "gateway_order_id": "order_RZP123", "amount": 50000}
    assert client.post(f"{API}/payments/fake-checkout", headers=auth(t), json={"gateway_order_id": "order_RZP123"}).status_code == 404
    sig = hmac_hex("rzp_secret", "order_RZP123|pay_RZP1")
    verify(client, t, {"razorpay_order_id": "order_RZP123", "razorpay_payment_id": "pay_RZP1", "razorpay_signature": sig})
    assert my_order(client, t, o["id"])["payment_status"] == "paid"
    assert ("GET", "/v1/payments/pay_RZP1") in [(m, p) for m, p, _ in seen]
    assert all(a.startswith("Basic ") for _, _, a in seen)
    # webhook signed with the webhook secret (not the key secret)
    body = {"event": "refund.processed", "payload": {"refund": {"entity": {"id": "rfnd_none"}}}}
    assert webhook(client, body, secret="rzp_secret").status_code == 400
    assert webhook(client, body, secret="wh_secret").json()["result"] == "ignored"
    d = client.post(f"{API}/admin/orders/{o['id']}/cancel", headers=auth(login(client, "root@example.com", "RootPass123")["access_token"]),
                    json={"reason": "Customer called"}).json()
    assert d["refunds"][0]["gateway_refund_id"] == "rfnd_RZP1" and d["payment_status"] == "refunded"
    assert db.execute(select(PaymentWebhookEvent)).scalar_one().result == "ignored"


def test_guest_cart_is_priced_with_pictures_and_links(client, shop):
    r = client.post(f"{API}/cart/guest", json={"items": [{"variant_id": vid(shop["ghee"]), "quantity": "2"}]})
    assert r.status_code == 200, r.text
    q = r.json()["quote"]
    assert q["totals"]["grand_total"] == "500.00" and q["lines"][0]["slug"] == shop["ghee"]["slug"] and q["lines"][0]["fractional"] is False
    assert "unit_purchase_cost" not in json.dumps(q) and "purchase_cost" not in json.dumps(q)


def test_production_refuses_the_test_gateway(monkeypatch):
    from app.core import config
    strong = "x" * 40
    for k, v in {"ENVIRONMENT": "production", "JWT_SECRET_KEY": strong, "PAYMENT_GATEWAY": "fake"}.items():
        monkeypatch.setenv(k, v)
    config.get_settings.cache_clear()
    try:
        with pytest.raises(RuntimeError, match="PAYMENT_GATEWAY"):
            config.get_settings()
        monkeypatch.setenv("PAYMENT_GATEWAY", "razorpay")
        with pytest.raises(RuntimeError, match="RAZORPAY_KEY_ID"):
            config.get_settings()
        for k in ("RAZORPAY_KEY_ID", "RAZORPAY_KEY_SECRET", "RAZORPAY_WEBHOOK_SECRET"):
            monkeypatch.setenv(k, "set")
        # the other production guards (Phase 12) also have to be satisfied
        for k, v in {"COOKIE_SECURE": "true", "CORS_ORIGINS": "https://shop.example.in", "PUBLIC_SITE_URL": "https://shop.example.in",
                     "DATABASE_URL": "mysql+pymysql://shop:Str0ng-l0ng@db:3306/shop"}.items():
            monkeypatch.setenv(k, v)
        assert config.get_settings().PAYMENT_GATEWAY == "razorpay"
    finally:
        config.get_settings.cache_clear()

"""Phase 11: transaction rollback. A failure at the last step before COMMIT must leave no trace — no order, no stock
movement, no voucher use, no number used up, no message queued. Each test injects the failure, then checks every
table the operation touches."""
from decimal import Decimal as D

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select

from app.main import app
from app.models import AuditLog
from app.models.catalog import StockTransaction
from app.models.coupon import Coupon, CouponUsage
from app.models.membership import CustomerMembership, MembershipTransaction
from app.models.notification import Notification, NotificationOutbox
from app.models.order import Order, Refund
from app.models.purchasing import PurchaseReceipt
from app.payments.gateway import GatewayError, get_gateway
from app.services import audit_service
from tests.conftest import auth, make_po, make_supplier, receive
from tests.test_fulfilment import ask_return, deliver, partner, ret
from tests.test_memberships import buy, make_plan
from tests.test_orders import API, add, cart, cust, fake_gateway, fresh, pay_online, place, shop, stock  # noqa: F401


@pytest.fixture
def crashing_client():
    with TestClient(app, raise_server_exceptions=False) as c:
        yield c


def fail_on(monkeypatch, action):
    """Make audit_service.record raise for one action — the last thing each operation does before committing."""
    real = audit_service.record

    def record(db, act, *a, **k):
        if act == action:
            raise RuntimeError(f"simulated crash during {act}")
        return real(db, act, *a, **k)

    monkeypatch.setattr(audit_service, "record", record)


def count(db, model, *where):
    fresh(db)
    return db.execute(select(func.count()).select_from(model).where(*where)).scalar_one()


def test_failed_order_leaves_no_trace(client, crashing_client, shop, cust, superadmin_token, db, monkeypatch):
    client.post(f"{API}/admin/coupons", headers=auth(superadmin_token), json={"code": "SAVE10", "discount_type": "percentage", "discount_value": "10"})
    add(client, cust["token"], shop["ghee"], "2")
    client.put(f"{API}/cart/coupon", headers=auth(cust["token"]), json={"code": "SAVE10"})
    q = cart(client, cust["token"], address_id=cust["address_id"])["quote"]
    before = {"stock": stock(db, shop["ghee"]), "ledger": count(db, StockTransaction), "notes": count(db, Notification),
              "outbox": count(db, NotificationOutbox), "audit": count(db, AuditLog)}
    fail_on(monkeypatch, "order.placed")
    r = crashing_client.post(f"{API}/orders", headers=auth(cust["token"]),
                             json={"payment_method": "cod", "shipping_method": "delivery", "address_id": cust["address_id"],
                                   "expected_total": q["totals"]["grand_total"]})
    assert r.status_code == 500 and r.json()["code"] == "internal_error"
    assert count(db, Order) == 0
    assert stock(db, shop["ghee"]) == before["stock"]                                  # stock not deducted
    assert count(db, StockTransaction) == before["ledger"]                            # no ledger row
    assert count(db, CouponUsage) == 0 and db.execute(select(Coupon.used_count)).scalar_one() == 0
    assert count(db, Notification) == before["notes"] and count(db, NotificationOutbox) == before["outbox"]
    assert count(db, AuditLog) == before["audit"]
    c = cart(client, cust["token"])
    assert len(c["items"]) == 1 and c["coupon_code"] == "SAVE10"                       # cart and voucher still there
    monkeypatch.undo()
    o = place(client, cust)
    assert o["order_number"].endswith("/00001")                                        # the failed attempt used up no number
    assert stock(db, shop["ghee"])[0] == before["stock"][0] - 2


def test_failed_goods_receipt_adds_no_stock(client, crashing_client, shop, superadmin_token, db, monkeypatch):
    s = make_supplier(client, superadmin_token)
    po = make_po(client, superadmin_token, s["id"], [{"variant_id": shop["ghee"]["variants"][0]["id"], "quantity": "10", "unit_cost": "200"}])
    po = receive(client, superadmin_token, po, {po["items"][0]["id"]: 10}, confirm=False)
    rid = po["receipts"][-1]["id"]
    before, ledger = stock(db, shop["ghee"]), count(db, StockTransaction)
    fail_on(monkeypatch, "purchase_receipt.confirmed")
    r = crashing_client.post(f"{API}/admin/purchase-orders/{po['id']}/receipts/{rid}/confirm", headers=auth(superadmin_token), json={})
    assert r.status_code == 500
    assert stock(db, shop["ghee"]) == before and count(db, StockTransaction) == ledger
    assert db.get(PurchaseReceipt, rid).status == "draft"
    monkeypatch.undo()
    receive_ok = client.post(f"{API}/admin/purchase-orders/{po['id']}/receipts/{rid}/confirm", headers=auth(superadmin_token), json={})
    assert receive_ok.status_code == 200 and stock(db, shop["ghee"])[0] == before[0] + 10


def test_failed_membership_activation_leaves_it_pending(client, crashing_client, superadmin_token, customer_token, db, monkeypatch):
    plan = make_plan(client, superadmin_token)
    m = buy(client, customer_token, plan["id"])
    fail_on(monkeypatch, "membership.activated")
    r = crashing_client.post(f"{API}/admin/memberships/members/{m['id']}/activate", headers=auth(superadmin_token),
                             json={"method": "cash", "amount": m["amount_due"]})
    assert r.status_code == 500
    fresh(db)
    row = db.get(CustomerMembership, m["id"])
    assert row.status == "pending" and D(row.amount_paid) == 0
    assert count(db, MembershipTransaction) == 0 and count(db, Notification, Notification.event == "membership_activated") == 0


def test_gateway_refusal_changes_nothing(client, shop, cust, superadmin_token, db, monkeypatch):
    p = partner(client, superadmin_token)
    add(client, cust["token"], shop["ghee"], "2")
    o = place(client, cust, "online")
    pay_online(client, cust, o)
    deliver(client, superadmin_token, o["id"], p["id"])
    r1 = ask_return(client, cust["token"], o["id"], [{"order_item_id": o["items"][0]["id"], "quantity": "1"}])
    ret(client, superadmin_token, r1["id"], "approve", {"note": "ok"})
    ret(client, superadmin_token, r1["id"], "receive", {"items": [{"return_item_id": r1["items"][0]["id"], "condition": "resaleable"}]})
    stock_before = stock(db, shop["ghee"])

    def refuse(*a, **k):
        raise GatewayError("Payment service error: insufficient balance")

    monkeypatch.setattr(get_gateway(), "refund", refuse)
    r = client.post(f"{API}/admin/returns/{r1['id']}/refund", headers=auth(superadmin_token), json={})
    assert r.status_code == 502 and "insufficient balance" in r.json()["detail"]
    fresh(db)
    assert count(db, Refund) == 0
    assert db.get(Order, o["id"]).amount_refunded == 0
    assert client.get(f"{API}/admin/returns/{r1['id']}", headers=auth(superadmin_token)).json()["status"] == "received"
    assert stock(db, shop["ghee"]) == stock_before
    from app.models.fulfilment import Invoice  # noqa: PLC0415
    assert count(db, Invoice, Invoice.doc_type == "credit_note") == 0
    monkeypatch.undo()
    assert ret(client, superadmin_token, r1["id"], "refund")["status"] == "refunded"   # works once the gateway is back


def test_failed_cancellation_keeps_stock_and_order(client, crashing_client, shop, cust, superadmin_token, db, monkeypatch):
    add(client, cust["token"], shop["ghee"], "3")
    o = place(client, cust)
    after_sale = stock(db, shop["ghee"])
    fail_on(monkeypatch, "order.cancelled")
    r = crashing_client.post(f"{API}/admin/orders/{o['id']}/cancel", headers=auth(superadmin_token), json={"reason": "Out of area"})
    assert r.status_code == 500
    fresh(db)
    assert db.get(Order, o["id"]).status == "confirmed" and stock(db, shop["ghee"]) == after_sale

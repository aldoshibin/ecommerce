"""Phase 11: the API routes the earlier suites never called (found by recording every route the suite hits)."""
from sqlalchemy import select

from app.models.order import Order
from tests.conftest import auth, make_category, make_product, register
from tests.test_fulfilment import ask_return, deliver, partner
from tests.test_memberships import make_plan
from tests.test_orders import API, add, cust, fresh, pay_online, place, shop  # noqa: F401
from tests.test_product_images import png

ADM = f"{API}/admin"


def test_banner_update_and_validation(client, superadmin_token, customer_token):
    h = auth(superadmin_token)
    b = client.post(f"{ADM}/banners", headers=h, json={"title": "Diwali sale", "link_url": "/shop"}).json()
    r = client.put(f"{ADM}/banners/{b['id']}", headers=h, json={"title": "Diwali mega sale", "subtitle": "Up to 40% off", "link_url": "/shop?sort=discount",
                                                                 "placement": "strip", "is_active": False})
    assert r.status_code == 200, r.text
    assert (r.json()["title"], r.json()["placement"], r.json()["live"]) == ("Diwali mega sale", "strip", False)
    assert client.get(f"{API}/store/home").json()["banners"]["strip"] == []                  # switched off
    assert client.put(f"{ADM}/banners/{b['id']}", headers=h, json={"title": "x", "link_url": "javascript:alert(1)"}).status_code == 422
    assert client.put(f"{ADM}/banners/999999", headers=h, json={"title": "Nope"}).status_code == 404
    assert client.put(f"{ADM}/banners/{b['id']}", headers=auth(customer_token), json={"title": "Hacked"}).status_code == 403


def test_category_image_and_public_category_tree(client, superadmin_token, customer_token):
    h = auth(superadmin_token)
    dairy = make_category(client, superadmin_token, "Dairy")
    ghee = make_category(client, superadmin_token, "Ghee", dairy["id"])
    make_category(client, superadmin_token, "Hidden", is_active=False)
    make_product(client, superadmin_token, dairy["id"], subcategory_id=ghee["id"])
    r = client.post(f"{ADM}/categories/{dairy['id']}/image", headers=h, files={"file": ("dairy.png", png(900, 600), "image/png")})
    assert r.status_code == 200, r.text
    assert r.json()["image_url"].endswith(".webp")
    assert client.post(f"{ADM}/categories/{dairy['id']}/image", headers=h,
                       files={"file": ("x.png", b"<?php echo 1; ?>", "image/png")}).status_code in (415, 422)
    assert client.post(f"{ADM}/categories/{dairy['id']}/image", headers=auth(customer_token),
                       files={"file": ("d.png", png(), "image/png")}).status_code == 403
    tree = client.get(f"{API}/store/categories").json()                                       # public, no sign-in
    assert [c["name"] for c in tree] == ["Dairy"]                                            # inactive category hidden
    assert tree[0]["count"] == 1 and tree[0]["image_url"].endswith(".webp")
    assert tree[0]["children"] == [{"slug": ghee["slug"], "name": "Ghee", "count": 1}]


def test_plan_detail(client, superadmin_token, admin_token, customer_token):
    plan = make_plan(client, superadmin_token, name="Gold", fee="999", value="10")
    r = client.get(f"{ADM}/memberships/plans/{plan['id']}", headers=auth(admin_token))
    assert r.status_code == 200 and r.json()["name"] == "Gold" and r.json()["fee"] == "999.00"
    assert client.get(f"{ADM}/memberships/plans/999999", headers=auth(superadmin_token)).status_code == 404
    assert client.get(f"{ADM}/memberships/plans/{plan['id']}", headers=auth(customer_token)).status_code == 403


def test_clear_attention(client, shop, cust, superadmin_token, db):
    add(client, cust["token"], shop["ghee"], "1")
    o = place(client, cust)
    row = db.get(Order, o["id"])
    row.needs_attention = "Payment received after the order was cancelled"
    db.commit()
    lst = client.get(f"{ADM}/orders", headers=auth(superadmin_token), params={"attention": True}).json()
    assert [x["id"] for x in lst["items"]] == [o["id"]]
    r = client.post(f"{ADM}/orders/{o['id']}/clear-attention", headers=auth(superadmin_token))
    assert r.status_code == 200 and r.json()["needs_attention"] is None
    assert client.get(f"{ADM}/orders", headers=auth(superadmin_token), params={"attention": True}).json()["items"] == []
    assert client.post(f"{ADM}/orders/{o['id']}/clear-attention", headers=auth(cust["token"])).status_code == 403


def test_admin_return_detail_and_partners_list_update(client, shop, cust, superadmin_token):
    h = auth(superadmin_token)
    p = partner(client, superadmin_token)
    assert [x["name"] for x in client.get(f"{ADM}/shipping/partners", headers=h).json()] == ["Blue Dart"]
    r = client.put(f"{ADM}/shipping/partners/{p['id']}", headers=h, json={"name": "Blue Dart Express", "tracking_url": "https://bd.example/{tracking}",
                                                                          "is_active": False})
    assert r.status_code == 200 and r.json()["name"] == "Blue Dart Express"
    assert client.get(f"{ADM}/shipping/partners", headers=h, params={"active": True}).json() == []
    assert client.put(f"{ADM}/shipping/partners/{p['id']}", headers=h, json={"name": "BD", "tracking_url": "http://no-placeholder"}).status_code == 422
    client.put(f"{ADM}/shipping/partners/{p['id']}", headers=h, json={"name": "Blue Dart", "tracking_url": "https://bd.example/{tracking}"})
    add(client, cust["token"], shop["ghee"], "2")
    o = place(client, cust, "online")
    pay_online(client, cust, o)
    deliver(client, superadmin_token, o["id"], p["id"])
    ret = ask_return(client, cust["token"], o["id"], [{"order_item_id": o["items"][0]["id"], "quantity": "1"}], comments="Seal broken")
    d = client.get(f"{ADM}/returns/{ret['id']}", headers=h)
    assert d.status_code == 200, d.text
    assert (d.json()["number"], d.json()["status"], d.json()["refund_amount"]) == (ret["number"], "requested", "250.00")
    assert d.json()["comments"] == "Seal broken" and len(d.json()["items"]) == 1 and d.json()["credit_note"] is None
    assert client.get(f"{ADM}/returns/999999", headers=h).status_code == 404
    assert client.get(f"{ADM}/returns/{ret['id']}", headers=auth(cust["token"])).status_code == 403


def test_dispatch_now(client, superadmin_token, customer_token, db):
    from app.notifications.providers import MemoryProvider, set_provider  # noqa: PLC0415
    mail = MemoryProvider()
    set_provider("email", mail)
    try:
        register(client, "ravi@example.com", "9876500001")
        r = client.post(f"{ADM}/notifications/dispatch", headers=auth(superadmin_token))
        assert r.status_code == 200 and r.json()["sent"] >= 1
        assert any(m.to == "ravi@example.com" for m in mail.sent)
        assert client.post(f"{ADM}/notifications/dispatch", headers=auth(superadmin_token)).json()["sent"] == 0   # nothing left
        assert client.post(f"{ADM}/notifications/dispatch", headers=auth(customer_token)).status_code == 403
    finally:
        set_provider("email", None)
    fresh(db)
    assert db.execute(select(Order)).first() is None

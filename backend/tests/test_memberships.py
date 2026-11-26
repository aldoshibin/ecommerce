from datetime import date, timedelta
from decimal import Decimal as D

import pytest
from sqlalchemy import text

from app.models.base import utcnow
from app.pricing.membership import Rule, member_unit_price, prorated_credit, resolve_rule, unit_discount
from tests.conftest import auth, login, make_category, make_product, make_staff, register, set_setting

ADM = "/api/v1/admin/memberships"
PUB = "/api/v1/memberships"


def make_plan(client, token, name="Gold", fee="999", days=365, dtype="percentage", value="10", rank=2, **extra):
    r = client.post(f"{ADM}/plans", headers=auth(token), json={"name": name, "fee": fee, "duration_days": days,
                                                               "discount_type": dtype, "discount_value": value, "rank": rank, **extra})
    assert r.status_code == 201, r.text
    return r.json()


def buy(client, token, plan_id, expect=201):
    r = client.post(f"{PUB}/purchase", headers=auth(token), json={"plan_id": plan_id})
    assert r.status_code == expect, r.text
    return r.json()


def pay(client, token, membership_id, amount, method="cash", reference=None, expect=200):
    body = {"method": method, "amount": amount}
    if reference:
        body["reference"] = reference
    r = client.post(f"{ADM}/members/{membership_id}/activate", headers=auth(token), json=body)
    assert r.status_code == expect, r.text
    return r.json()


def shift(db, membership_id, start_days_ago, end_days_from_now):
    """Move a membership period in time (to test expiry, renewal windows, proration)."""
    now = utcnow()
    db.execute(text("UPDATE customer_memberships SET starts_at=:s, ends_at=:e WHERE id=:i"),
               {"s": now - timedelta(days=start_days_ago), "e": now + timedelta(days=end_days_from_now), "i": membership_id})
    db.commit()


# ================================================================== pure pricing
def test_rule_priority_most_specific_wins():
    p, s, c = Rule("price", D("800"), "product"), Rule("percentage", D("12"), "subcategory"), Rule("percentage", D("10"), "category")
    assert resolve_rule(plan_type="percentage", plan_value=D("5"), product_rule=p, subcategory_rule=s, category_rule=c) is p
    assert resolve_rule(plan_type="percentage", plan_value=D("5"), product_rule=None, subcategory_rule=s, category_rule=c) is s
    assert resolve_rule(plan_type="percentage", plan_value=D("5"), product_rule=None, subcategory_rule=None, category_rule=c) is c
    assert resolve_rule(plan_type="percentage", plan_value=D("5"), product_rule=None, subcategory_rule=None, category_rule=None).source == "plan"
    assert resolve_rule(plan_type="percentage", plan_value=D("0"), product_rule=None, subcategory_rule=None, category_rule=None) is None


@pytest.mark.parametrize("rule,sale,disc", [
    (Rule("percentage", D("10"), "plan"), "1000", "100.00"),
    (Rule("percentage", D("12.5"), "plan"), "99.99", "12.50"),     # 12.49875 → 12.50
    (Rule("fixed", D("75"), "plan"), "1000", "75.00"),
    (Rule("fixed", D("2000"), "plan"), "1000", "1000.00"),         # capped at the sale value
    (Rule("price", D("800"), "product"), "1000", "200.00"),
    (Rule("price", D("1200"), "product"), "1000", "0.00"),        # a "member price" above sale value gives nothing
    (Rule("percentage", D("100"), "plan"), "1000", "1000.00"),
])
def test_unit_discount(rule, sale, disc):
    assert unit_discount(rule, D(sale)) == D(disc)


@pytest.mark.parametrize("pct,pays", [(None, "1180.00"), ("5", "1121.00"), ("10", "1062.00"), ("15", "1003.00")])
def test_spec_example_member_prices(pct, pays):
    """Spec: MRP ₹1,500, sale ₹1,000, GST 18 %. Normal = sale + GST; member = (sale − member discount) + GST."""
    rule = Rule("percentage", D(pct), "plan") if pct else None
    r = member_unit_price(rule, "1000", "1500", "18", price_includes_gst=False)
    assert r["customer_pays"] == pays
    assert r["regular_customer_pays"] == "1180.00"
    assert D(r["member_saving"]) == D("1180.00") - D(pays)


def test_member_price_gst_inclusive():
    r = member_unit_price(Rule("percentage", D("10"), "plan"), "1000", "1500", "18", price_includes_gst=True)
    # 900 inclusive → taxable 762.71, GST 137.29 (GST is extracted, never added on top)
    assert (r["customer_pays"], r["taxable_value"], r["gst_amount"]) == ("900.00", "762.71", "137.29")


def test_prorated_credit():
    assert prorated_credit(D("999"), 365 * 86400, 182.5 * 86400) == D("499.50")
    assert prorated_credit(D("999"), 365 * 86400, 0) == D("0")
    assert prorated_credit(D("999"), 365 * 86400, 400 * 86400) == D("999.00")   # never more than paid


# ================================================================== plans
def test_plan_crud_and_validation(client, superadmin_token, admin_token):
    p = make_plan(client, admin_token, name="Gold Plus", badge_color="#c9a227", benefits=["  Free delivery ", "", "Early sale access"])
    assert p["code"] == "GOLD_PLUS" and p["badge_color"] == "#C9A227" and p["benefits"] == ["Free delivery", "Early sale access"]
    # 999 incl. 18 % GST → 846.61 + 152.39
    assert (p["fee_taxable"], p["fee_gst"]) == ("846.61", "152.39")
    assert make_plan(client, admin_token, name="Gold-Plus!")["code"] == "GOLD_PLUS_2"
    for body in ({"discount_value": "120"}, {"fee_gst_rate": "12"}, {"available_from": "2026-12-01", "available_to": "2026-11-01"},
                 {"badge_color": "gold"}, {"duration_days": 0}, {"fee": "-1"}, {"name": "gold plus"}):
        r = client.post(f"{ADM}/plans", headers=auth(admin_token), json={"name": "X Plan", "fee": "1", "duration_days": 30, **body})
        assert r.status_code in (409, 422), body
    r = client.patch(f"{ADM}/plans/{p['id']}", headers=auth(admin_token), json={"discount_value": "12", "status": "inactive"})
    assert r.json()["discount_value"] == "12.00" and r.json()["status"] == "inactive"
    assert client.patch(f"{ADM}/plans/{p['id']}", headers=auth(admin_token), json={"discount_value": "101"}).status_code == 422
    assert client.delete(f"{ADM}/plans/{p['id']}", headers=auth(admin_token)).status_code == 204


def test_membership_admin_permissions(client, customer_token, superadmin_token, db):
    assert client.get(f"{ADM}/plans", headers=auth(customer_token)).status_code == 403
    assert client.post(f"{ADM}/members/grant", headers=auth(customer_token), json={"user_id": 1, "plan_id": 1, "note": "hack"}).status_code == 403
    roles = {r["code"]: r for r in client.get("/api/v1/admin/roles", headers=auth(superadmin_token)).json()}
    client.put(f"/api/v1/admin/roles/{roles['admin']['id']}/permissions", headers=auth(superadmin_token), json={"permission_codes": ["products.manage"]})
    make_staff(db, email="nomem@example.com")
    t = login(client, "nomem@example.com")["access_token"]
    assert client.get(f"{ADM}/plans", headers=auth(t)).status_code == 403


# ================================================================== pricing rules on real products
@pytest.fixture
def priced(client, superadmin_token):
    dairy = make_category(client, superadmin_token, "Dairy")
    ghee_sub = make_category(client, superadmin_token, "Ghee", dairy["id"])
    snacks = make_category(client, superadmin_token, "Snacks")
    ghee = make_product(client, superadmin_token, dairy["id"], subcategory_id=ghee_sub["id"], price_includes_gst=False, gst_rate="18",
                        variant={"sale_value": "1000", "mrp": "1500"})
    milk = make_product(client, superadmin_token, dairy["id"], name="Milk", sku="MILK", price_includes_gst=False, gst_rate="18",
                        variant={"sale_value": "1000", "mrp": "1500"})
    chips = make_product(client, superadmin_token, snacks["id"], name="Chips", sku="CHIPS", price_includes_gst=False, gst_rate="18",
                         variant={"sale_value": "1000", "mrp": "1500"})
    return {"dairy": dairy, "ghee_sub": ghee_sub, "ghee": ghee, "milk": milk, "chips": chips}


def _price(client, token, product, plan_name):
    data = client.get(f"{ADM}/product-prices/{product['id']}", headers=auth(token)).json()
    return next(x for x in data["variants"][0]["plans"] if x["plan_name"] == plan_name)


def test_different_plans_and_rule_priority(client, superadmin_token, priced):
    silver = make_plan(client, superadmin_token, name="Silver", fee="499", value="5", rank=1)
    gold = make_plan(client, superadmin_token, name="Gold", fee="999", value="10", rank=2)
    plat = make_plan(client, superadmin_token, name="Platinum", fee="1999", value="15", rank=3)
    # plan defaults (spec example): 1121 / 1062 / 1003
    for plan, pays in ((silver, "1121.00"), (gold, "1062.00"), (plat, "1003.00")):
        assert _price(client, superadmin_token, priced["chips"], plan["name"])["customer_pays"] == pays

    # Gold: Dairy 20 %, Ghee subcategory 25 %, one product at a fixed member price of ₹700
    client.put(f"{ADM}/plans/{gold['id']}/category-rules", headers=auth(superadmin_token),
               json={"category_id": priced["dairy"]["id"], "discount_type": "percentage", "discount_value": "20"})
    client.put(f"{ADM}/plans/{gold['id']}/category-rules", headers=auth(superadmin_token),
               json={"category_id": priced["ghee_sub"]["id"], "discount_type": "percentage", "discount_value": "25"})
    assert _price(client, superadmin_token, priced["milk"], "Gold")["rule_source"] == "category"
    assert _price(client, superadmin_token, priced["milk"], "Gold")["member_sale_value"] == "800.00"
    assert _price(client, superadmin_token, priced["ghee"], "Gold")["rule_source"] == "subcategory"
    assert _price(client, superadmin_token, priced["ghee"], "Gold")["member_sale_value"] == "750.00"
    assert _price(client, superadmin_token, priced["chips"], "Gold")["rule_source"] == "plan"

    vid = priced["ghee"]["variants"][0]["id"]
    r = client.put(f"{ADM}/plans/{gold['id']}/product-rules", headers=auth(superadmin_token),
                   json={"variant_id": vid, "discount_type": "price", "discount_value": "1000"})
    assert r.status_code == 422  # member price must be below the sale value
    plan = client.put(f"{ADM}/plans/{gold['id']}/product-rules", headers=auth(superadmin_token),
                      json={"variant_id": vid, "discount_type": "price", "discount_value": "700"}).json()
    assert plan["product_rules"][0]["sku"] == "GHEE-500"
    g = _price(client, superadmin_token, priced["ghee"], "Gold")
    assert (g["rule_source"], g["member_sale_value"], g["customer_pays"]) == ("product", "700.00", "826.00")
    # other plans are unaffected; MRP is untouched
    assert _price(client, superadmin_token, priced["ghee"], "Silver")["member_sale_value"] == "950.00"
    data = client.get(f"{ADM}/product-prices/{priced['ghee']['id']}", headers=auth(superadmin_token)).json()
    assert data["variants"][0]["mrp"] == "1500.00"

    # removing the product rule falls back to the subcategory rule
    # inactive plans are left out unless asked for
    client.patch(f"{ADM}/plans/{silver['id']}", headers=auth(superadmin_token), json={"status": "inactive"})
    names = lambda **kw: [p["plan_name"] for p in client.get(f"{ADM}/product-prices/{priced['ghee']['id']}", headers=auth(superadmin_token), params=kw).json()["variants"][0]["plans"]]  # noqa: E731
    assert names() == ["Gold", "Platinum"] and names(include_inactive=True) == ["Silver", "Gold", "Platinum"]

    rid = plan["product_rules"][0]["id"]
    client.delete(f"{ADM}/plans/{gold['id']}/product-rules/{rid}", headers=auth(superadmin_token))
    assert _price(client, superadmin_token, priced["ghee"], "Gold")["rule_source"] == "subcategory"


def test_rule_validation(client, superadmin_token, priced):
    gold = make_plan(client, superadmin_token)
    bad = [
        ("category-rules", {"category_id": 999999, "discount_type": "percentage", "discount_value": "5"}),
        ("category-rules", {"category_id": priced["dairy"]["id"], "discount_type": "percentage", "discount_value": "150"}),
        ("category-rules", {"category_id": priced["dairy"]["id"], "discount_type": "price", "discount_value": "5"}),
        ("product-rules", {"variant_id": priced["milk"]["variants"][0]["id"], "discount_type": "fixed", "discount_value": "1001"}),
        ("product-rules", {"variant_id": 999999, "discount_type": "fixed", "discount_value": "1"}),
    ]
    for path, body in bad:
        assert client.put(f"{ADM}/plans/{gold['id']}/{path}", headers=auth(superadmin_token), json=body).status_code == 422, body


# ================================================================== customer scenarios (spec list)
def test_1_customer_without_membership(client, customer_token, superadmin_token):
    gold = make_plan(client, superadmin_token)
    me = client.get(f"{PUB}/me", headers=auth(customer_token)).json()
    assert me["current"] is None and me["pending"] is None and me["history"] == []
    plans = client.get(f"{PUB}/plans", headers=auth(customer_token)).json()
    assert plans[0]["id"] == gold["id"] and plans[0]["quote"]["action"] == "join" and plans[0]["quote"]["allowed"] is True
    anon = client.get(f"{PUB}/plans").json()
    assert anon[0]["quote"] is None and "stats" not in anon[0]


def test_2_purchase_then_staff_records_payment(client, customer_token, superadmin_token):
    gold = make_plan(client, superadmin_token)
    m = buy(client, customer_token, gold["id"])
    assert m["status"] == "pending" and m["kind"] == "new" and m["amount_due"] == "999.00" and m["number"].startswith("MEM/")
    assert (m["fee_taxable"], m["fee_gst"]) == ("846.61", "152.39")
    # can't pay from the browser: the customer has no activation endpoint
    assert client.post(f"{ADM}/members/{m['id']}/activate", headers=auth(customer_token), json={"method": "cash", "amount": "999"}).status_code == 403
    pay(client, superadmin_token, m["id"], "500", expect=422)                      # wrong amount
    pay(client, superadmin_token, m["id"], "999", method="upi", expect=422)        # UPI needs a reference
    d = pay(client, superadmin_token, m["id"], "999", method="upi", reference="UTR998877")
    assert d["status"] == "active" and d["amount_paid"] == "999.00" and d["transactions"][0]["type"] == "payment"
    cur = client.get(f"{PUB}/me", headers=auth(customer_token)).json()["current"]
    assert cur["plan"]["name"] == "Gold" and cur["is_current"] and cur["days_left"] in (364, 365)
    pay(client, superadmin_token, m["id"], "999", expect=409)                      # can't activate twice
    stats = client.get(f"{ADM}/plans", headers=auth(superadmin_token)).json()[0]["stats"]
    assert stats == {"active_members": 1, "pending_requests": 0, "revenue": "999.00"}


def test_3_active_member_rules(client, customer_token, superadmin_token):
    silver = make_plan(client, superadmin_token, name="Silver", fee="499", value="5", rank=1)
    gold = make_plan(client, superadmin_token, name="Gold", rank=2)
    m = buy(client, customer_token, gold["id"])
    pay(client, superadmin_token, m["id"], "999")
    quotes = {p["name"]: p["quote"] for p in client.get(f"{PUB}/plans", headers=auth(customer_token)).json()}
    assert quotes["Gold"]["action"] == "renew" and not quotes["Gold"]["allowed"] and "Renewal opens 30 days" in quotes["Gold"]["reason"]
    assert quotes["Silver"]["action"] == "unavailable" and not quotes["Silver"]["allowed"]
    buy(client, customer_token, silver["id"], expect=409)
    buy(client, customer_token, gold["id"], expect=409)


def test_4_expired_membership(client, customer_token, superadmin_token, db):
    gold = make_plan(client, superadmin_token)
    m = buy(client, customer_token, gold["id"])
    pay(client, superadmin_token, m["id"], "999")
    shift(db, m["id"], start_days_ago=366, end_days_from_now=-1)
    me = client.get(f"{PUB}/me", headers=auth(customer_token)).json()
    assert me["current"] is None and me["history"][0]["status"] == "expired"
    assert client.get(f"{PUB}/popup", headers=auth(customer_token)).json()["mode"] == "promo"
    again = buy(client, customer_token, gold["id"])
    assert again["kind"] == "new" and again["amount_due"] == "999.00"
    assert client.get(f"{ADM}/members", headers=auth(superadmin_token), params={"status": "expired"}).json()["total"] == 1


def test_5_upgrade_with_prorated_credit(client, customer_token, superadmin_token, db):
    silver = make_plan(client, superadmin_token, name="Silver", fee="500", days=200, value="5", rank=1)
    gold = make_plan(client, superadmin_token, name="Gold", fee="999", rank=2)
    s = buy(client, customer_token, silver["id"])
    pay(client, superadmin_token, s["id"], "500")
    shift(db, s["id"], start_days_ago=100, end_days_from_now=100)  # exactly half used
    q = next(p["quote"] for p in client.get(f"{PUB}/plans", headers=auth(customer_token)).json() if p["name"] == "Gold")
    assert q["action"] == "upgrade" and q["allowed"]
    assert D("249.90") <= D(q["credit"]) <= D("250.00")          # ≈ half of ₹500 unused
    up = buy(client, customer_token, gold["id"])
    assert up["kind"] == "upgrade" and D(up["amount_due"]) == D("999") - D(up["credit_applied"])
    pay(client, superadmin_token, up["id"], up["amount_due"])
    me = client.get(f"{PUB}/me", headers=auth(customer_token)).json()
    assert me["current"]["plan"]["name"] == "Gold" and me["current"]["days_left"] in (364, 365)
    assert next(h for h in me["history"] if h["id"] == s["id"])["status"] == "upgraded"


def test_6_renewal_within_window_starts_after_current(client, customer_token, superadmin_token, db):
    gold = make_plan(client, superadmin_token, renewal_window_days=15)
    m = buy(client, customer_token, gold["id"])
    pay(client, superadmin_token, m["id"], "999")
    shift(db, m["id"], start_days_ago=355, end_days_from_now=10)
    r = buy(client, customer_token, gold["id"])
    assert r["kind"] == "renewal" and r["previous_id"] == m["id"]
    pay(client, superadmin_token, r["id"], "999", method="card", reference="SLIP-1")
    me = client.get(f"{PUB}/me", headers=auth(customer_token)).json()
    assert me["current"]["id"] == m["id"] and me["scheduled"]["id"] == r["id"]
    assert me["scheduled"]["starts_at"] == me["current"]["ends_at"]                # no gap, no overlap
    assert me["expiring_soon"] is False                                           # renewal already booked
    buy(client, customer_token, gold["id"], expect=409)                            # can't book twice
    # when the first period ends the renewal takes over
    shift(db, m["id"], start_days_ago=366, end_days_from_now=-1)
    db.execute(text("UPDATE customer_memberships SET starts_at = :s WHERE id = :i"), {"s": utcnow() - timedelta(days=1), "i": r["id"]})
    db.commit()
    assert client.get(f"{PUB}/me", headers=auth(customer_token)).json()["current"]["id"] == r["id"]


def test_8_plan_changes_do_not_rewrite_existing_memberships(client, customer_token, superadmin_token):
    gold = make_plan(client, superadmin_token)
    m = buy(client, customer_token, gold["id"])
    pay(client, superadmin_token, m["id"], "999")
    client.patch(f"{ADM}/plans/{gold['id']}", headers=auth(superadmin_token), json={"fee": "1499", "discount_value": "20"})
    cur = client.get(f"{PUB}/me", headers=auth(customer_token)).json()["current"]
    assert cur["list_fee"] == "999.00" and cur["amount_paid"] == "999.00" and cur["plan"]["discount_value"] == "10.00"


def test_10_cancellation_and_refund(client, customer_token, superadmin_token, db):
    gold = make_plan(client, superadmin_token)
    m = buy(client, customer_token, gold["id"])
    pay(client, superadmin_token, m["id"], "999")
    shift(db, m["id"], start_days_ago=73, end_days_from_now=292)   # 80 % unused
    detail = client.get(f"{ADM}/members/{m['id']}", headers=auth(superadmin_token)).json()
    assert D("799") <= D(detail["suggested_refund"]) <= D("799.20")
    r = client.post(f"{ADM}/members/{m['id']}/cancel", headers=auth(superadmin_token), json={"reason": "Moving city", "refund_amount": "1000", "refund_method": "upi"})
    assert r.status_code == 422                                     # more than was paid
    r = client.post(f"{ADM}/members/{m['id']}/cancel", headers=auth(superadmin_token), json={"reason": "Moving city", "refund_amount": "799"})
    assert r.status_code == 422                                     # refund method missing
    d = client.post(f"{ADM}/members/{m['id']}/cancel", headers=auth(superadmin_token),
                    json={"reason": "Moving city", "refund_amount": "799", "refund_method": "upi", "refund_reference": "RF1"}).json()
    assert d["status"] == "cancelled" and d["refund_amount"] == "799.00" and [t["type"] for t in d["transactions"]] == ["payment", "refund"]
    assert client.get(f"{PUB}/me", headers=auth(customer_token)).json()["current"] is None
    assert client.get(f"{ADM}/plans", headers=auth(superadmin_token)).json()[0]["stats"]["revenue"] == "200.00"
    assert client.post(f"{ADM}/members/{m['id']}/cancel", headers=auth(superadmin_token), json={"reason": "again"}).status_code == 409


# ================================================================== more rules
def test_free_plan_activates_immediately(client, customer_token, superadmin_token):
    trial = make_plan(client, superadmin_token, name="Trial", fee="0", days=30, value="3", rank=1)
    m = buy(client, customer_token, trial["id"])
    assert m["status"] == "active" and m["payment_method"] == "free"


def test_customer_cancels_own_pending_only(client, customer_token, superadmin_token):
    gold = make_plan(client, superadmin_token)
    m = buy(client, customer_token, gold["id"])
    buy(client, customer_token, gold["id"], expect=409)            # one request at a time
    other = register(client, email="ravi@example.com", phone="9123456780", name="Ravi")["access_token"]
    assert client.post(f"{PUB}/me/{m['id']}/cancel", headers=auth(other)).status_code == 404
    me = client.post(f"{PUB}/me/{m['id']}/cancel", headers=auth(customer_token)).json()
    assert me["pending"] is None and me["history"][0]["status"] == "cancelled"
    buy(client, customer_token, gold["id"])                        # can request again


def test_eligibility_and_availability(client, superadmin_token, customer_token):
    vip = make_plan(client, superadmin_token, name="VIP", eligibility={"min_orders": 5})
    phone = make_plan(client, superadmin_token, name="Phone Club", eligibility={"requires_phone": True})
    old = make_plan(client, superadmin_token, name="Old Offer", available_to=(date.today() - timedelta(days=1)).isoformat())
    make_plan(client, superadmin_token, name="Hidden", status="inactive")
    no_phone = register(client, email="np@example.com", phone=None, name="No Phone")["access_token"]
    quotes = {p["name"]: p["quote"] for p in client.get(f"{PUB}/plans", headers=auth(no_phone)).json()}
    assert set(quotes) == {"VIP", "Phone Club"}                    # expired and inactive plans aren't offered
    assert "5 completed orders" in quotes["VIP"]["reason"]
    assert "mobile number" in quotes["Phone Club"]["reason"]
    buy(client, no_phone, phone["id"], expect=409)
    assert buy(client, customer_token, phone["id"])["status"] == "pending"  # has a phone
    buy(client, customer_token, old["id"], expect=409)
    assert vip["eligibility"]["min_orders"] == 5


def test_staff_cannot_buy_and_grant_complimentary(client, admin_token, superadmin_token, customer_token):
    gold = make_plan(client, superadmin_token)
    assert client.post(f"{PUB}/purchase", headers=auth(admin_token), json={"plan_id": gold["id"]}).status_code == 403
    cid = client.get("/api/v1/auth/me", headers=auth(customer_token)).json()["id"]
    r = client.post(f"{ADM}/members/grant", headers=auth(superadmin_token), json={"user_id": cid, "plan_id": gold["id"], "note": "Loyal since 2010"})
    assert r.status_code == 201 and r.json()["status"] == "active" and r.json()["kind"] == "complimentary" and r.json()["amount_paid"] == "0.00"
    again = client.post(f"{ADM}/members/grant", headers=auth(superadmin_token), json={"user_id": cid, "plan_id": gold["id"], "note": "dup"})
    assert again.status_code == 409
    me_id = client.get("/api/v1/auth/me", headers=auth(admin_token)).json()["id"]
    r = client.post(f"{ADM}/members/grant", headers=auth(superadmin_token), json={"user_id": me_id, "plan_id": gold["id"], "note": "staff"})
    assert r.status_code == 422


def test_plan_with_members_cannot_be_deleted(client, customer_token, superadmin_token):
    gold = make_plan(client, superadmin_token)
    buy(client, customer_token, gold["id"])
    r = client.delete(f"{ADM}/plans/{gold['id']}", headers=auth(superadmin_token))
    assert r.status_code == 409 and r.json()["code"] == "has_members"


def test_members_list_filters(client, superadmin_token, customer_token):
    gold = make_plan(client, superadmin_token)
    a = buy(client, customer_token, gold["id"])
    other = register(client, email="ravi@example.com", phone="9123456780", name="Ravi Kumar")["access_token"]
    buy(client, other, gold["id"])
    pay(client, superadmin_token, a["id"], "999")
    lst = lambda **kw: client.get(f"{ADM}/members", headers=auth(superadmin_token), params=kw).json()  # noqa: E731
    assert lst()["total"] == 2
    assert [x["customer"]["name"] for x in lst(status="pending")["items"]] == ["Ravi Kumar"]
    assert lst(status="current")["items"][0]["customer"]["email"] == "asha@example.com"
    assert lst(q="ravi")["total"] == 1


# ================================================================== popup
def test_popup_modes(client, customer_token, superadmin_token, admin_token, db):
    assert client.get(f"{PUB}/popup", headers=auth(customer_token)).json()["show"] is False   # no plans yet
    gold = make_plan(client, superadmin_token)
    p = client.get(f"{PUB}/popup", headers=auth(customer_token)).json()
    assert p["show"] and p["mode"] == "promo" and p["title"] == "Become a member and save more" and p["plans"][0]["name"] == "Gold"
    m = buy(client, customer_token, gold["id"])
    assert client.get(f"{PUB}/popup", headers=auth(customer_token)).json()["pending"]["id"] == m["id"]
    pay(client, superadmin_token, m["id"], "999")
    p = client.get(f"{PUB}/popup", headers=auth(customer_token)).json()
    assert p["mode"] == "member" and p["membership"]["plan"]["name"] == "Gold"
    shift(db, m["id"], start_days_ago=360, end_days_from_now=5)
    p = client.get(f"{PUB}/popup", headers=auth(customer_token)).json()
    assert p["mode"] == "expiring" and ("5 days" in p["message"] or "4 days" in p["message"])
    set_setting(db, "membership_popup", "enabled", "false")
    assert client.get(f"{PUB}/popup", headers=auth(customer_token)).json()["show"] is False
    set_setting(db, "membership_popup", "enabled", "true")
    set_setting(db, "membership_popup", "show_to_members", "false")
    shift(db, m["id"], start_days_ago=10, end_days_from_now=300)
    assert client.get(f"{PUB}/popup", headers=auth(customer_token)).json()["show"] is False
    assert client.get(f"{PUB}/popup", headers=auth(admin_token)).json()["show"] is False   # staff never see it


def test_demo_plans_seed_is_idempotent(client, db, superadmin_token):
    from app.seeds.seed import seed_demo_plans
    assert seed_demo_plans(db) == 3
    assert seed_demo_plans(db) == 0
    plans = client.get(f"{ADM}/plans", headers=auth(superadmin_token)).json()
    assert [(p["name"], p["fee"], p["discount_value"], p["rank"]) for p in plans] == [
        ("Silver", "499.00", "5.00", 1), ("Gold", "999.00", "10.00", 2), ("Platinum", "1999.00", "15.00", 3)]

"""Vouchers (admin + customer) and the /pricing/quote endpoints against the real database."""
from datetime import timedelta
from decimal import Decimal as D

import pytest
from sqlalchemy import select, text

from app.core.clock import store_today
from app.core.exceptions import Conflict
from app.models.system import AuditLog
from app.services import coupon_service, customer_stats
from tests.conftest import auth, login, make_category, make_product, make_staff, register, set_setting
from tests.test_memberships import buy, make_plan, pay

ADM = "/api/v1/admin/coupons"
QUOTE = "/api/v1/pricing/quote"
ADDR = {"label": "Home", "full_name": "Asha Rao", "phone": "9876543210", "line1": "12 MG Road", "city": "Bengaluru",
        "state": "Karnataka", "state_code": "29", "pincode": "560001"}
TODAY = store_today()


def coupon(client, token, code="SAVE10", dtype="percentage", value="10", expect=201, **extra):
    r = client.post(ADM, headers=auth(token), json={"code": code, "discount_type": dtype, "discount_value": value, **extra})
    assert r.status_code == expect, r.text
    return r.json()


def q(client, token, items, code=None, **extra):
    r = client.post(QUOTE, headers=auth(token) if token else {}, json={"items": items, "coupon_code": code, **extra})
    assert r.status_code == 200, r.text
    return r.json()


def item(product, qty="1"):
    return {"variant_id": product["variants"][0]["id"], "quantity": qty}


@pytest.fixture
def shop(client, superadmin_token):
    dairy = make_category(client, superadmin_token, "Dairy")
    ghee_sub = make_category(client, superadmin_token, "Ghee", dairy["id"])
    snacks = make_category(client, superadmin_token, "Snacks")
    t = superadmin_token
    ghee = make_product(client, t, dairy["id"], subcategory_id=ghee_sub["id"], gst_rate="18", price_includes_gst=False,
                        variant={"sale_value": "1000", "mrp": "1500", "opening_stock": "20"})
    chips = make_product(client, t, snacks["id"], name="Masala Chips", sku="CHIPS", gst_rate="18", price_includes_gst=False,
                         variant={"sale_value": "33.33", "mrp": "50", "opening_stock": "100"})
    rice = make_product(client, t, snacks["id"], name="Sona Rice", sku="RICE", unit="kg", gst_rate="5", price_includes_gst=True,
                        variant={"sale_value": "80", "mrp": "100", "opening_stock": "50"})
    return {"dairy": dairy, "ghee_sub": ghee_sub, "snacks": snacks, "ghee": ghee, "chips": chips, "rice": rice}


def member(client, superadmin_token, customer_token, **plan):
    gold = make_plan(client, superadmin_token, **plan)
    m = buy(client, customer_token, gold["id"])
    pay(client, superadmin_token, m["id"], m["amount_due"]) if m["status"] == "pending" else None
    return gold


# ================================================================== admin CRUD
def test_coupon_create_normalises_and_validates(client, superadmin_token, shop):
    c = coupon(client, superadmin_token, code=" welcome50 ", dtype="fixed", value="50", min_purchase="499", description="  First order treat ",
               product_ids=[shop["ghee"]["id"]], category_ids=[shop["snacks"]["id"]])
    assert (c["code"], c["description"], c["status"], c["summary"]) == ("WELCOME50", "First order treat", "active", "₹50 off on orders of ₹499 or more")
    assert [p["name"] for p in c["products"]] == ["Pure Cow Ghee 500 ml"] and [x["name"] for x in c["categories"]] == ["Snacks"]
    coupon(client, superadmin_token, code="WELCOME50", expect=422)           # duplicate
    bad = [
        ({"code": "a!"}, "code"),
        ({"discount_value": "0"}, "discount_value"),
        ({"discount_value": "120"}, "discount_value"),
        ({"discount_type": "fixed", "discount_value": "50", "max_discount": "10"}, "max_discount"),
        ({"discount_type": "free_shipping", "discount_value": "5"}, "discount_value"),
        ({"starts_on": TODAY.isoformat(), "expires_on": (TODAY - timedelta(days=1)).isoformat()}, "expires_on"),
        ({"usage_limit_total": 5, "usage_limit_per_customer": 6}, "usage_limit_per_customer"),
        ({"product_ids": [999999]}, "product_ids"),
        ({"plan_ids": [999999]}, "plan_ids"),
    ]
    for body, field in bad:
        r = client.post(ADM, headers=auth(superadmin_token), json={"code": "BADONE", "discount_type": "percentage", "discount_value": "10", **body})
        assert r.status_code == 422, body
        assert field in {e["field"].split(".")[-1] for e in r.json()["errors"]}, (body, r.json())


def test_plan_restriction_implies_members_only(client, superadmin_token):
    gold = make_plan(client, superadmin_token)
    c = coupon(client, superadmin_token, code="GOLDONLY", plan_ids=[gold["id"]])
    assert c["members_only"] is True and c["plans"] == [{"id": gold["id"], "name": "Gold"}]


def test_update_delete_and_audit(client, superadmin_token, db):
    c = coupon(client, superadmin_token)
    body = {**{k: c[k] for k in ("code", "discount_type", "discount_value", "description")}, "discount_value": "15", "show_to_customers": True}
    r = client.put(f"{ADM}/{c['id']}", headers=auth(superadmin_token), json=body)
    assert r.status_code == 200 and r.json()["discount_value"] == "15.00" and r.json()["show_to_customers"] is True
    log = db.execute(select(AuditLog).where(AuditLog.action == "coupon.updated")).scalars().one()
    assert log.old_values["discount_value"] == "10.00" and log.new_values["discount_value"] == "15.00"
    # once used, the code is fixed
    cust = register(client)["access_token"]
    uid = client.get("/api/v1/auth/me", headers=auth(cust)).json()["id"]
    coupon_service.redeem(db, c["id"], uid, D("10"), order_number="TEST-1")
    db.commit()
    r = client.put(f"{ADM}/{c['id']}", headers=auth(superadmin_token), json={**body, "code": "NEWCODE"})
    assert r.status_code == 422 and r.json()["errors"][0]["field"] == "code"
    detail = client.get(f"{ADM}/{c['id']}", headers=auth(superadmin_token)).json()
    assert detail["stats"] == {"redemptions": 1, "discount_given": "10.00"} and detail["recent_usage"][0]["order_number"] == "TEST-1"
    assert client.delete(f"{ADM}/{c['id']}", headers=auth(superadmin_token)).status_code == 204
    assert client.get(f"{ADM}/{c['id']}", headers=auth(superadmin_token)).status_code == 404
    coupon(client, superadmin_token, code="SAVE10", expect=422)              # deleted codes stay reserved


def test_list_status_filters(client, superadmin_token, db):
    coupon(client, superadmin_token, code="LIVE")
    coupon(client, superadmin_token, code="SOON", starts_on=(TODAY + timedelta(days=3)).isoformat())
    coupon(client, superadmin_token, code="OLD", expires_on=(TODAY - timedelta(days=1)).isoformat())
    coupon(client, superadmin_token, code="OFF", is_active=False)
    full = coupon(client, superadmin_token, code="FULL", usage_limit_total=1)
    db.execute(text("UPDATE coupons SET used_count = 1 WHERE id = :i"), {"i": full["id"]})
    db.commit()
    codes = lambda **kw: sorted(c["code"] for c in client.get(ADM, headers=auth(superadmin_token), params=kw).json()["items"])  # noqa: E731
    assert codes() == ["FULL", "LIVE", "OFF", "OLD", "SOON"]
    assert (codes(status="active"), codes(status="scheduled"), codes(status="expired"), codes(status="inactive"), codes(status="used_up")) == \
        (["LIVE"], ["SOON"], ["OLD"], ["OFF"], ["FULL"])
    assert codes(q="liv") == ["LIVE"]


def test_coupon_admin_permissions(client, customer_token, superadmin_token, db):
    assert client.get(ADM, headers=auth(customer_token)).status_code == 403
    assert client.post("/api/v1/admin/pricing/quote", headers=auth(customer_token), json={"items": []}).status_code == 403
    roles = {r["code"]: r for r in client.get("/api/v1/admin/roles", headers=auth(superadmin_token)).json()}
    client.put(f"/api/v1/admin/roles/{roles['admin']['id']}/permissions", headers=auth(superadmin_token),
               json={"permission_codes": ["inventory.manage"]})
    make_staff(db, email="stock@example.com")
    t = login(client, "stock@example.com")["access_token"]
    assert client.get(ADM, headers=auth(t)).status_code == 403
    assert client.post("/api/v1/admin/pricing/quote", headers=auth(t), json={"items": []}).status_code == 403
    client.put(f"/api/v1/admin/roles/{roles['admin']['id']}/permissions", headers=auth(superadmin_token),
               json={"permission_codes": ["products.manage"]})
    assert client.post("/api/v1/admin/pricing/quote", headers=auth(t), json={"items": []}).status_code == 200


# ================================================================== quote basics
def test_quote_signed_out_and_spec_example(client, shop):
    r = q(client, None, [item(shop["ghee"])])
    t = r["totals"]
    assert (t["total_mrp"], t["total_sale_value"], t["total_gst"], t["cgst"], t["sgst"], t["grand_total"]) == \
        ("1500.00", "1000.00", "180.00", "90.00", "90.00", "1180.00")
    assert r["membership"] is None and r["can_checkout"] is True and r["place_of_supply"]["interstate"] is False
    line = r["lines"][0]
    assert (line["sku"], line["hsn_code"], line["in_stock"], line["available"]) == ("GHEE-500", "0405", True, "20")
    assert "purchase_cost" not in str(r)                                       # never exposed
    r = q(client, None, [item(shop["ghee"])], code="SAVE10")
    assert r["voucher"]["status"] == "rejected" and r["voucher"]["message"] == "This voucher code isn't valid"


def test_quote_rounding_inclusive_and_shipping(client, shop, customer_token, db):
    r = q(client, customer_token, [item(shop["chips"], "3")])                # 99.99 + 18.00 = 117.99 < ₹499 → ₹40 shipping
    t = r["totals"]
    assert (t["items_total"], t["shipping_charge"], t["shipping_gst"], t["grand_total"]) == ("117.99", "40.00", "6.10", "157.99")
    r = q(client, customer_token, [item(shop["rice"], "1.5")])              # 1.5 kg at ₹80 incl. 5 %
    assert (r["lines"][0]["taxable_value"], r["lines"][0]["gst_amount"]) == ("114.29", "5.71")
    set_setting(db, "tax", "invoice_round_off", "true")
    assert q(client, customer_token, [item(shop["chips"], "3")])["totals"]["round_off"] == "0.01"
    db.execute(text("UPDATE shipping_methods SET charge = 0"))   # delivery charges now live on the delivery method
    db.commit()
    assert q(client, customer_token, [item(shop["chips"], "3")])["totals"]["shipping_charge"] == "0.00"


def test_quote_problem_items(client, shop, superadmin_token, customer_token):
    client.patch(f"/api/v1/admin/products/{shop['rice']['id']}", headers=auth(superadmin_token), json={"status": "inactive"})
    r = q(client, customer_token, [item(shop["ghee"], "25"), item(shop["chips"], "1.5"), item(shop["rice"]),
                                   {"variant_id": 999999, "quantity": "1"}, item(shop["ghee"], "1")])
    codes = {i["code"] for i in r["issues"]}
    assert codes == {"whole_units", "unavailable", "not_found"}
    assert r["lines"][0]["quantity"] == "26" and r["out_of_stock"] == [shop["ghee"]["variants"][0]["id"]]   # duplicates merged
    assert r["can_checkout"] is False
    assert client.post(QUOTE, json={"items": [{"variant_id": 1, "quantity": "0"}]}).status_code == 422


def test_place_of_supply_from_address(client, shop, customer_token, superadmin_token):
    a = client.post("/api/v1/account/addresses", headers=auth(customer_token), json={**ADDR, "state": "Maharashtra", "state_code": "27"}).json()
    r = q(client, customer_token, [item(shop["ghee"])], address_id=a["id"])
    assert r["place_of_supply"] == {"company_state_code": "29", "state_code": "27", "interstate": True}
    assert (r["totals"]["igst"], r["totals"]["cgst"]) == ("180.00", "0.00")
    other = register(client, email="ravi@example.com", phone="9123456780", name="Ravi")["access_token"]
    r = client.post(QUOTE, headers=auth(other), json={"items": [item(shop["ghee"])], "address_id": a["id"]})
    assert r.status_code == 404                                               # another customer's address
    r = client.post("/api/v1/admin/pricing/quote", headers=auth(superadmin_token), json={"items": [item(shop["ghee"])], "state_code": "07"})
    assert r.json()["totals"]["igst"] == "180.00"


# ================================================================== voucher rules (spec 11, 12, 13)
def test_voucher_who_and_when_rules(client, shop, superadmin_token, customer_token, db, monkeypatch):
    basket = [item(shop["ghee"])]
    reason = lambda code: q(client, customer_token, basket, code)["voucher"]["message"]  # noqa: E731
    coupon(client, superadmin_token, code="EXPIRED", expires_on=(TODAY - timedelta(days=1)).isoformat())
    coupon(client, superadmin_token, code="LATER", starts_on=(TODAY + timedelta(days=2)).isoformat())
    coupon(client, superadmin_token, code="PAUSED", is_active=False)
    coupon(client, superadmin_token, code="MEMBERS", members_only=True)
    coupon(client, superadmin_token, code="FIRST", first_order_only=True)
    once = coupon(client, superadmin_token, code="ONCE", usage_limit_per_customer=1)
    full = coupon(client, superadmin_token, code="FULL", usage_limit_total=1)
    gold = make_plan(client, superadmin_token)
    coupon(client, superadmin_token, code="GOLDONLY", plan_ids=[gold["id"]])
    assert reason("nope-code") == "This voucher code isn't valid"                                     # 11. invalid
    assert reason("EXPIRED").startswith("This voucher expired on")                                     # 12. expired
    assert reason("LATER").startswith("This voucher can be used from")
    assert reason("PAUSED") == "This voucher is no longer active"
    assert reason("MEMBERS") == "This voucher is for members only"
    assert reason("GOLDONLY") == "This voucher is for Gold members"
    assert q(client, customer_token, basket, "first")["voucher"]["status"] == "applied"               # codes are case-insensitive
    monkeypatch.setattr(customer_stats, "order_count", lambda db, uid: 1)
    assert reason("FIRST") == "This voucher is only for your first order"
    uid = client.get("/api/v1/auth/me", headers=auth(customer_token)).json()["id"]
    coupon_service.redeem(db, once["id"], uid, D("100"))
    other = register(client, email="ravi@example.com", phone="9123456780", name="Ravi")
    oid = client.get("/api/v1/auth/me", headers=auth(other["access_token"])).json()["id"]
    coupon_service.redeem(db, full["id"], oid, D("100"))
    db.commit()
    assert reason("ONCE") == "You've already used this voucher"
    assert reason("FULL") == "This voucher has been fully redeemed"
    # a rejected voucher never changes the price
    assert q(client, customer_token, basket, "EXPIRED")["totals"]["grand_total"] == "1180.00"


def test_voucher_value_rules(client, shop, superadmin_token, customer_token):
    coupon(client, superadmin_token, code="MIN2000", dtype="fixed", value="100", min_purchase="2000")
    coupon(client, superadmin_token, code="GHEEONLY", product_ids=[shop["ghee"]["id"]])
    coupon(client, superadmin_token, code="GHEECAT", category_ids=[shop["ghee_sub"]["id"]])
    coupon(client, superadmin_token, code="SNACK", category_ids=[shop["snacks"]["id"]])
    coupon(client, superadmin_token, code="HUGE", dtype="fixed", value="99999")
    coupon(client, superadmin_token, code="HALF", value="50", max_discount="200")
    both = [item(shop["ghee"]), item(shop["chips"], "3")]
    r = q(client, customer_token, both, "MIN2000")
    assert r["voucher"]["message"] == "Add ₹702.01 more to your cart to use this voucher"             # 1180 + 117.99
    r = q(client, customer_token, both, "GHEEONLY")
    assert [l["voucher_discount"] for l in r["lines"]] == ["100.00", "0.00"]
    assert [l["voucher_discount"] for l in q(client, customer_token, both, "GHEECAT")["lines"]] == ["100.00", "0.00"]   # by subcategory
    assert q(client, customer_token, [item(shop["ghee"])], "SNACK")["voucher"]["message"] == "This voucher doesn't apply to any item in your cart"
    r = q(client, customer_token, both, "HUGE")                                                        # 13. more than permitted
    assert r["totals"]["voucher_discount"] == "1099.99" and r["totals"]["items_total"] == "0.00"
    assert q(client, customer_token, both, "HALF")["totals"]["voucher_discount"] == "200.00"


def test_free_shipping_voucher(client, shop, superadmin_token, customer_token):
    coupon(client, superadmin_token, code="SHIPFREE", dtype="free_shipping", value="0")
    r = q(client, customer_token, [item(shop["chips"], "3")], "SHIPFREE")
    assert (r["totals"]["shipping_charge"], r["totals"]["shipping_discount"], r["totals"]["grand_total"]) == ("40.00", "40.00", "117.99")
    assert r["voucher"]["free_shipping"] is True and r["voucher"]["summary"] == "Free shipping"


# ================================================================== membership + voucher (membership scenario 9)
def test_membership_and_voucher_combination(client, shop, superadmin_token, customer_token, db):
    member(client, superadmin_token, customer_token, value="10")
    basket = [item(shop["ghee"])]
    r = q(client, customer_token, basket)
    assert (r["totals"]["membership_discount"], r["totals"]["grand_total"], r["membership"]["plan_name"]) == ("100.00", "1062.00", "Gold")
    coupon(client, superadmin_token, code="SAVE10")
    coupon(client, superadmin_token, code="FLAT150", dtype="fixed", value="150")
    coupon(client, superadmin_token, code="SOLO", dtype="fixed", value="150", combinable_with_membership=False)
    # combinable (store default): voucher applies after the member discount
    r = q(client, customer_token, basket, "SAVE10")
    assert (r["totals"]["membership_discount"], r["totals"]["voucher_discount"], r["totals"]["grand_total"]) == ("100.00", "90.00", "955.80")
    # this voucher refuses to stack → best for customer: ₹150 voucher beats ₹100 membership
    r = q(client, customer_token, basket, "SOLO")
    assert (r["stacking"]["decision"], r["membership"]["status"], r["totals"]["grand_total"]) == ("voucher", "replaced_by_voucher", "1003.00")
    # store forbids stacking and rejects the voucher
    set_setting(db, "pricing", "allow_voucher_with_membership", "false")
    set_setting(db, "pricing", "non_stack_strategy", '"reject_voucher"')
    r = q(client, customer_token, basket, "FLAT150")
    assert r["voucher"]["status"] == "rejected" and r["totals"]["grand_total"] == "1062.00"
    set_setting(db, "pricing", "non_stack_strategy", '"voucher_replaces"')
    r = q(client, customer_token, basket, "SAVE10")
    assert (r["totals"]["membership_discount"], r["totals"]["voucher_discount"], r["totals"]["grand_total"]) == ("0.00", "100.00", "1062.00")


def test_members_only_and_plan_vouchers_for_members(client, shop, superadmin_token, customer_token):
    gold = member(client, superadmin_token, customer_token, value="10")
    silver = make_plan(client, superadmin_token, name="Silver", rank=1, value="5")
    coupon(client, superadmin_token, code="MEMBERS", members_only=True)
    coupon(client, superadmin_token, code="SILVERONLY", plan_ids=[silver["id"]])
    coupon(client, superadmin_token, code="GOLDONLY", plan_ids=[gold["id"]])
    basket = [item(shop["ghee"])]
    assert q(client, customer_token, basket, "MEMBERS")["voucher"]["status"] == "applied"
    assert q(client, customer_token, basket, "SILVERONLY")["voucher"]["message"] == "This voucher is for Silver members"
    assert q(client, customer_token, basket, "GOLDONLY")["voucher"]["status"] == "applied"


def test_member_cap_per_order_and_staff_quote_as_customer(client, shop, superadmin_token, customer_token):
    member(client, superadmin_token, customer_token, value="10", max_discount_per_order="150")
    r = q(client, customer_token, [item(shop["ghee"], "2")])
    assert (r["totals"]["membership_discount"], r["membership"]["capped"]) == ("150.00", True)
    cid = client.get("/api/v1/auth/me", headers=auth(customer_token)).json()["id"]
    r = client.post("/api/v1/admin/pricing/quote", headers=auth(superadmin_token), json={"items": [item(shop["ghee"])], "customer_id": cid})
    assert r.json()["membership"]["plan_name"] == "Gold" and r.json()["totals"]["membership_discount"] == "100.00"
    sid = client.get("/api/v1/auth/me", headers=auth(superadmin_token)).json()["id"]
    assert client.post("/api/v1/admin/pricing/quote", headers=auth(superadmin_token), json={"items": [], "customer_id": sid}).status_code == 404
    # staff shopping on the storefront are priced as guests
    r = q(client, superadmin_token, [item(shop["ghee"])])
    assert r["membership"] is None


# ================================================================== redemption & "My coupons"
def test_redeem_limits_and_release(client, superadmin_token, customer_token, db):
    c = coupon(client, superadmin_token, code="LAST1", usage_limit_total=2, usage_limit_per_customer=1)
    uid = client.get("/api/v1/auth/me", headers=auth(customer_token)).json()["id"]
    other = register(client, email="ravi@example.com", phone="9123456780", name="Ravi")["access_token"]
    oid = client.get("/api/v1/auth/me", headers=auth(other)).json()["id"]
    third = register(client, email="meena@example.com", phone="9988776655", name="Meena")["access_token"]
    tid = client.get("/api/v1/auth/me", headers=auth(third)).json()["id"]
    u = coupon_service.redeem(db, c["id"], uid, D("50"))
    db.commit()
    with pytest.raises(Conflict, match="already used"):
        coupon_service.redeem(db, c["id"], uid, D("50"))
    db.rollback()
    coupon_service.redeem(db, c["id"], oid, D("50"))
    db.commit()
    with pytest.raises(Conflict, match="fully redeemed"):
        coupon_service.redeem(db, c["id"], tid, D("50"))
    db.rollback()
    coupon_service.release(db, u.id)
    coupon_service.release(db, u.id)          # idempotent
    db.commit()
    assert client.get(f"{ADM}/{c['id']}", headers=auth(superadmin_token)).json()["used_count"] == 1
    coupon_service.redeem(db, c["id"], tid, D("50"))   # the released use is available again
    db.commit()


def test_my_coupons(client, superadmin_token, customer_token, admin_token):
    coupon(client, superadmin_token, code="LISTED", show_to_customers=True, description="Weekend special", max_discount="100")
    coupon(client, superadmin_token, code="MEMBERS", members_only=True, show_to_customers=True)
    coupon(client, superadmin_token, code="SECRET")
    coupon(client, superadmin_token, code="GONE", show_to_customers=True, expires_on=(TODAY - timedelta(days=1)).isoformat())
    mine = {c["code"]: c for c in client.get("/api/v1/coupons/mine", headers=auth(customer_token)).json()}
    assert set(mine) == {"LISTED", "MEMBERS"}
    assert mine["LISTED"]["usable"] is True and mine["LISTED"]["summary"] == "10% off up to ₹100"
    assert mine["MEMBERS"]["usable"] is False and mine["MEMBERS"]["reason"] == "This voucher is for members only"
    assert client.get("/api/v1/coupons/mine", headers=auth(admin_token)).status_code == 403
    assert client.get("/api/v1/coupons/mine").status_code == 401


def test_concurrent_redemptions_never_exceed_the_limit(client, superadmin_token, db):
    """12 customers race for the last 5 uses; each redemption runs in its own session and transaction."""
    import concurrent.futures

    from app.core.database import SessionLocal

    c = coupon(client, superadmin_token, code="RUSH5", usage_limit_total=5)
    ids = [client.get("/api/v1/auth/me", headers=auth(register(client, email=f"rush{i}@example.com", phone=f"98000000{i:02d}",
                                                                       name=f"Rush {i}")["access_token"])).json()["id"] for i in range(12)]

    def attempt(uid):
        with SessionLocal() as s:
            try:
                coupon_service.redeem(s, c["id"], uid, D("10"))
                s.commit()
                return True
            except Conflict:
                s.rollback()
                return False

    with concurrent.futures.ThreadPoolExecutor(max_workers=6) as ex:
        results = list(ex.map(attempt, ids))
    assert results.count(True) == 5
    db.rollback()
    assert db.execute(text("SELECT used_count FROM coupons WHERE id = :i"), {"i": c["id"]}).scalar() == 5
    assert db.execute(text("SELECT COUNT(*) FROM coupon_usage WHERE coupon_id = :i"), {"i": c["id"]}).scalar() == 5


def test_product_picker_open_to_voucher_and_membership_staff(client, superadmin_token, shop, db):
    roles = {r["code"]: r for r in client.get("/api/v1/admin/roles", headers=auth(superadmin_token)).json()}
    make_staff(db, email="promo@example.com")
    t = login(client, "promo@example.com")["access_token"]
    for perms, code in (([], 403), (["coupons.manage"], 200), (["memberships.manage"], 200)):
        client.put(f"/api/v1/admin/roles/{roles['admin']['id']}/permissions", headers=auth(superadmin_token), json={"permission_codes": perms})
        r = client.get("/api/v1/admin/inventory/variants/search", headers=auth(t), params={"q": "ghee"})
        assert r.status_code == code
    assert r.json()[0]["product_id"] == shop["ghee"]["id"] and "last_cost" not in r.json()[0]

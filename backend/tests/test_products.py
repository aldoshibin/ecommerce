from decimal import Decimal

import pytest
from sqlalchemy import select, text

from app.models import ProductPrice, StockTransaction
from tests.conftest import auth, login, make_brand, make_category, make_product, make_staff, product_payload

URL = "/api/v1/admin/products"


@pytest.fixture
def cat(client, admin_token):
    return make_category(client, admin_token, "Dairy")


def _grant(client, superadmin_token, codes):
    roles = {r["code"]: r for r in client.get("/api/v1/admin/roles", headers=auth(superadmin_token)).json()}
    client.put(f"/api/v1/admin/roles/{roles['admin']['id']}/permissions", headers=auth(superadmin_token),
               json={"permission_codes": codes})


# ------------------------------------------------------------------ create
def test_create_simple_product_with_opening_stock(client, superadmin_token, cat, db):
    sub = make_category(client, superadmin_token, "Ghee", cat["id"])
    brand = make_brand(client, superadmin_token, "Amul")
    p = make_product(client, superadmin_token, cat["id"], subcategory_id=sub["id"], brand_id=brand["id"],
                     product_code="gh-001", weight_grams="455", length_mm="80", variant={"purchase_cost": "200.00"})
    assert p["slug"] == "pure-cow-ghee-500-ml" and p["sku"] == "GHEE-500" and p["product_code"] == "GH-001"
    assert p["category"]["name"] == "Dairy" and p["subcategory"]["name"] == "Ghee" and p["brand"]["name"] == "Amul"
    assert p["has_variants"] is False and len(p["variants"]) == 1 and p["variants"][0]["is_default"] is True
    price = p["variants"][0]["price"]
    # MRP, sale value and cost are stored independently
    assert (price["mrp"], price["sale_value"], price["purchase_cost"]) == ("275.00", "250.00", "200.00")
    assert price["customer_pays"] == "250.00"  # GST-inclusive
    assert price["gst_amount"] == "11.90" and price["taxable_value"] == "238.10"
    assert price["margin"] == "38.10"
    assert p["variants"][0]["stock"]["quantity"] == "20.000" and p["stock_status"] == "ok"
    tx = db.execute(select(StockTransaction)).scalars().all()
    assert len(tx) == 1 and tx[0].type == "opening" and tx[0].quantity == Decimal("20") and tx[0].balance_after == Decimal("20")


def test_create_with_variants(client, admin_token, cat):
    body = product_payload(cat["id"], name="Basmati Rice", hsn_code="1006", has_variants=True, unit="pcs", variants=[
        {"sku": "RICE-1KG", "attributes": {"Weight": "1 kg"}, "name": "1 kg", "sale_value": "120", "mrp": "140", "opening_stock": "50"},
        {"sku": "RICE-5KG", "attributes": {"weight": "5 kg"}, "name": "5 kg", "sale_value": "560", "mrp": "650", "barcode": "4006381333931"},
    ])
    r = client.post(URL, headers=auth(admin_token), json=body)
    assert r.status_code == 201, r.text
    p = r.json()
    assert p["has_variants"] and [v["sku"] for v in p["variants"]] == ["RICE-1KG", "RICE-5KG"]
    assert p["variants"][0]["attributes"] == {"weight": "1 kg"}
    assert p["stock_available"] == "50.000"


@pytest.mark.parametrize("variants,msg", [
    ([{"sku": "A1", "attributes": {}, "sale_value": "1", "mrp": "1"}, {"sku": "A2", "attributes": {"s": "M"}, "sale_value": "1", "mrp": "1"}], "at least one attribute"),
    ([{"sku": "A1", "attributes": {"s": "M"}, "sale_value": "1", "mrp": "1"}, {"sku": "A2", "attributes": {"S": "M"}, "sale_value": "1", "mrp": "1"}], "same attributes"),
    ([{"sku": "A1", "attributes": {"s": "M"}, "sale_value": "1", "mrp": "1"}, {"sku": "a1", "attributes": {"s": "L"}, "sale_value": "1", "mrp": "1"}], "different SKU"),
])
def test_variant_rules(client, admin_token, cat, variants, msg):
    r = client.post(URL, headers=auth(admin_token), json=product_payload(cat["id"], has_variants=True, variants=variants))
    assert r.status_code == 422 and msg in r.text


@pytest.mark.parametrize("over,field", [
    ({"hsn_code": "12345"}, "hsn_code"),
    ({"gst_rate": "12"}, "gst_rate"),               # not in the allowed list by default (GST 2.0)
    ({"unit": "barrel"}, "unit"),
    ({"name": "x"}, "name"),
    ({"category_id": 999999}, "category_id"),
    ({"brand_id": 999999}, "brand_id"),
    ({"variant": {"sale_value": "300"}}, "variants.0"),                 # sale > MRP
    ({"variant": {"sale_value": "0"}}, "variants.0.sale_value"),
    ({"variant": {"sale_value": "10.555"}}, "variants.0.sale_value"),
    ({"variant": {"sale_value": "abc"}}, "variants.0.sale_value"),       # must be a 422, not a 500
    ({"variant": {"mrp": ""}}, "variants.0.mrp"),
    ({"variant": {"opening_stock": "lots"}}, "variants.0.opening_stock"),
    ({"weight_grams": "heavy"}, "weight_grams"),
    ({"variant": {"purchase_cost": "-1"}}, "variants.0.purchase_cost"),
    ({"variant": {"sku": "has space"}}, "variants.0.sku"),
    ({"variant": {"barcode": "4006381333932"}}, "variants.0.barcode"),  # bad check digit
    ({"variant": {"opening_stock": "-5"}}, "variants.0.opening_stock"),
    ({"variant": {"opening_stock": "2.5"}}, "variants.0.opening_stock"),  # pcs must be whole
    ({"variants": []}, "variants"),
])
def test_create_validation(client, admin_token, cat, over, field):
    body = product_payload(cat["id"])
    variant = over.pop("variant", None) if "variant" in over else None
    body.update(over)
    if variant:
        body["variants"][0].update(variant)
    r = client.post(URL, headers=auth(admin_token), json=body)
    assert r.status_code == 422, r.text
    assert any((e["field"] or "").startswith(field) for e in r.json()["errors"]), r.json()


def test_subcategory_must_belong_to_category(client, admin_token, cat):
    other = make_category(client, admin_token, "Snacks")
    sub = make_category(client, admin_token, "Chips", other["id"])
    r = client.post(URL, headers=auth(admin_token), json=product_payload(cat["id"], subcategory_id=sub["id"]))
    assert r.status_code == 422 and r.json()["errors"][0]["field"] == "subcategory_id"
    r = client.post(URL, headers=auth(admin_token), json=product_payload(sub["id"]))
    assert r.json()["errors"][0]["field"] == "category_id"


def test_fractional_stock_for_weighed_units(client, admin_token, cat):
    p = make_product(client, admin_token, cat["id"], unit="kg", variant={"opening_stock": "12.750"})
    assert p["variants"][0]["stock"]["quantity"] == "12.750"


def test_unique_sku_barcode_and_code(client, admin_token, cat):
    make_product(client, admin_token, cat["id"], product_code="P1", variant={"barcode": "036000291452"})
    r = client.post(URL, headers=auth(admin_token), json=product_payload(cat["id"], name="Other", product_code="p1",
                                                                       variant={"barcode": "036000291452"}))
    fields = {e["field"] for e in r.json()["errors"]}
    assert r.status_code == 422 and {"variants.0.sku", "variants.0.barcode", "product_code"} <= fields


def test_mrp_ceiling_for_gst_exclusive_prices(client, admin_token, superadmin_token, cat):
    # 250 + 5% = 262.50 ≤ 275 → ok
    make_product(client, admin_token, cat["id"], price_includes_gst=False)
    # 270 + 5% = 283.50 > 275 → blocked
    r = client.post(URL, headers=auth(admin_token), json=product_payload(cat["id"], sku="X2", price_includes_gst=False,
                                                                       variant={"sale_value": "270"}))
    assert r.status_code == 422 and "above the MRP" in r.text
    # inclusive pricing at the same numbers is fine
    make_product(client, admin_token, cat["id"], sku="X3", price_includes_gst=True, variant={"sale_value": "270"})
    # the rule can be switched off in settings
    client.put("/api/v1/admin/settings/tax", headers=auth(superadmin_token), json={"enforce_mrp_ceiling": False})
    make_product(client, admin_token, cat["id"], sku="X4", price_includes_gst=False, variant={"sale_value": "270"})


def test_changing_gst_rate_rechecks_mrp(client, admin_token, cat):
    p = make_product(client, admin_token, cat["id"], price_includes_gst=False)  # 250 + 5% = 262.50 vs MRP 275
    r = client.patch(f"{URL}/{p['id']}", headers=auth(admin_token), json={"gst_rate": "18"})  # 295 > 275
    assert r.status_code == 422 and r.json()["errors"][0]["field"] == "gst_rate"
    assert client.patch(f"{URL}/{p['id']}", headers=auth(admin_token), json={"price_includes_gst": True, "gst_rate": "18"}).status_code == 200


def test_default_price_mode_from_settings(client, admin_token, superadmin_token, cat):
    body = product_payload(cat["id"])
    del body["price_includes_gst"]
    assert client.post(URL, headers=auth(admin_token), json=body).json()["price_includes_gst"] is True
    client.put("/api/v1/admin/settings/tax", headers=auth(superadmin_token), json={"default_price_includes_gst": False})
    body = product_payload(cat["id"], sku="S2")
    del body["price_includes_gst"]
    assert client.post(URL, headers=auth(admin_token), json=body).json()["price_includes_gst"] is False


def test_activation_needs_an_active_priced_variant(client, admin_token, cat):
    r = client.post(URL, headers=auth(admin_token), json=product_payload(cat["id"], variant={"is_active": False}))
    assert r.status_code == 422 and r.json()["errors"][0]["field"] == "status"
    p = make_product(client, admin_token, cat["id"], status="draft", variant={"is_active": False})
    r = client.patch(f"{URL}/{p['id']}/status", headers=auth(admin_token), json={"status": "active"})
    assert r.status_code == 422


# ------------------------------------------------------------------ purchase cost visibility
def test_purchase_cost_hidden_without_permission(client, admin_token, superadmin_token, cat):
    p = make_product(client, superadmin_token, cat["id"], variant={"purchase_cost": "200.00"})
    seen = client.get(f"{URL}/{p['id']}", headers=auth(admin_token)).json()
    assert seen["can_view_cost"] is False
    assert "purchase_cost" not in seen["variants"][0]["price"] and "margin" not in seen["variants"][0]["price"]
    listing = client.get(URL, headers=auth(admin_token)).text
    assert "purchase_cost" not in listing and "200.00" not in listing
    hist = client.get(f"{URL}/{p['id']}/price-history", headers=auth(admin_token)).json()
    assert "purchase_cost" not in hist[0]
    prev = client.post(f"{URL}/price-preview", headers=auth(admin_token),
                       json={"sale_value": "250", "mrp": "275", "gst_rate": "5", "price_includes_gst": True, "purchase_cost": "200"}).json()
    assert "margin" not in prev

    # can't set it either
    r = client.post(URL, headers=auth(admin_token), json=product_payload(cat["id"], sku="NEW-1", variant={"purchase_cost": "1"}))
    assert r.status_code == 403
    assert client.post(URL, headers=auth(admin_token), json=product_payload(cat["id"], sku="NEW-2")).status_code == 201
    vid = p["variants"][0]["id"]
    assert client.patch(f"{URL}/{p['id']}/variants/{vid}", headers=auth(admin_token), json={"purchase_cost": "1"}).status_code == 403

    # price change by a cost-blind admin keeps the existing cost
    client.patch(f"{URL}/{p['id']}/variants/{vid}", headers=auth(admin_token), json={"sale_value": "260"})
    full = client.get(f"{URL}/{p['id']}", headers=auth(superadmin_token)).json()["variants"][0]["price"]
    assert full["sale_value"] == "260.00" and full["purchase_cost"] == "200.00"

    _grant(client, superadmin_token, ["products.manage", "products.view_cost"])
    assert "purchase_cost" in client.get(f"{URL}/{p['id']}", headers=auth(admin_token)).json()["variants"][0]["price"]


# ------------------------------------------------------------------ update, prices, history
def test_price_change_creates_history_and_audit(client, superadmin_token, cat, db):
    p = make_product(client, superadmin_token, cat["id"], variant={"purchase_cost": "200.00"})
    vid = p["variants"][0]["id"]
    r = client.patch(f"{URL}/{p['id']}/variants/{vid}", headers=auth(superadmin_token),
                     json={"sale_value": "240", "mrp": "280", "price_note": "Diwali offer"})
    assert r.status_code == 200
    v = r.json()["variants"][0]["price"]
    assert (v["sale_value"], v["mrp"], v["purchase_cost"]) == ("240.00", "280.00", "200.00")
    hist = client.get(f"{URL}/{p['id']}/price-history", headers=auth(superadmin_token)).json()
    assert len(hist) == 2 and hist[0]["is_current"] and hist[0]["note"] == "Diwali offer" and hist[0]["changed_by"] == "Super Admin"
    assert hist[1]["sale_value"] == "250.00" and hist[1]["effective_to"] is not None
    open_rows = db.execute(text("SELECT COUNT(*) FROM product_prices WHERE variant_id=:v AND effective_to IS NULL"), {"v": vid}).scalar()
    assert open_rows == 1
    # no-op update doesn't add history
    client.patch(f"{URL}/{p['id']}/variants/{vid}", headers=auth(superadmin_token), json={"sale_value": "240"})
    assert len(client.get(f"{URL}/{p['id']}/price-history", headers=auth(superadmin_token)).json()) == 2
    logs = client.get("/api/v1/admin/audit-logs", headers=auth(superadmin_token), params={"action": "product.variant_updated"}).json()
    assert logs["items"][0]["new_values"]["price"]["sale_value"] == "240"


def test_mrp_is_never_overwritten_by_sale_changes(client, admin_token, cat, db):
    p = make_product(client, admin_token, cat["id"], variant={"purchase_cost": None})
    vid = p["variants"][0]["id"]
    client.patch(f"{URL}/{p['id']}/variants/{vid}", headers=auth(admin_token), json={"sale_value": "199"})
    assert client.get(f"{URL}/{p['id']}", headers=auth(admin_token)).json()["variants"][0]["price"]["mrp"] == "275.00"
    r = client.patch(f"{URL}/{p['id']}/variants/{vid}", headers=auth(admin_token), json={"mrp": "150"})
    assert r.status_code == 422  # would put sale above MRP


def test_db_rejects_sale_above_mrp_even_if_app_checks_are_bypassed(client, admin_token, cat, db):
    p = make_product(client, admin_token, cat["id"], variant={"purchase_cost": None})
    from sqlalchemy.exc import IntegrityError, OperationalError

    with pytest.raises((IntegrityError, OperationalError)):
        db.execute(text("UPDATE product_prices SET sale_value = 999 WHERE variant_id=:v"), {"v": p["variants"][0]["id"]})
    db.rollback()


def test_update_product_fields(client, admin_token, cat):
    sub = make_category(client, admin_token, "Ghee", cat["id"])
    p = make_product(client, admin_token, cat["id"], subcategory_id=sub["id"], variant={"purchase_cost": None})
    r = client.patch(f"{URL}/{p['id']}", headers=auth(admin_token), json={"name": "A2 Cow Ghee", "is_featured": True, "min_stock": "25"})
    d = r.json()
    assert d["slug"] == "a2-cow-ghee" and d["is_featured"] and d["stock_status"] == "low"  # 20 ≤ 25
    other = make_category(client, admin_token, "Pantry")
    d = client.patch(f"{URL}/{p['id']}", headers=auth(admin_token), json={"category_id": other["id"]}).json()
    assert d["category"]["name"] == "Pantry" and d["subcategory"] is None  # stale subcategory cleared


def test_variant_lifecycle(client, admin_token, cat):
    p = make_product(client, admin_token, cat["id"], variant={"purchase_cost": None})
    vid = p["variants"][0]["id"]
    new = {"sku": "GHEE-1L", "attributes": {"size": "1 l"}, "sale_value": "480", "mrp": "520"}
    r = client.post(f"{URL}/{p['id']}/variants", headers=auth(admin_token), json=new)
    assert r.status_code == 422 and "existing item attributes" in r.text
    client.patch(f"{URL}/{p['id']}/variants/{vid}", headers=auth(admin_token), json={"attributes": {"size": "500 ml"}})
    r = client.post(f"{URL}/{p['id']}/variants", headers=auth(admin_token), json=new)
    assert r.status_code == 201 and r.json()["has_variants"] is True and len(r.json()["variants"]) == 2
    dup = client.post(f"{URL}/{p['id']}/variants", headers=auth(admin_token), json={**new, "sku": "GHEE-1L-B"})
    assert dup.status_code == 422 and "already has these attributes" in dup.text
    new_id = next(v["id"] for v in r.json()["variants"] if v["sku"] == "GHEE-1L")

    # can't delete a variant with stock; can delete one without
    assert client.delete(f"{URL}/{p['id']}/variants/{vid}", headers=auth(admin_token)).json()["code"] == "has_stock"
    d = client.delete(f"{URL}/{p['id']}/variants/{new_id}", headers=auth(admin_token)).json()
    assert [v["sku"] for v in d["variants"]] == ["GHEE-500"]
    assert client.delete(f"{URL}/{p['id']}/variants/{vid}", headers=auth(admin_token)).json()["code"] == "last_variant"
    # the only active variant of an active product can't be switched off
    r = client.patch(f"{URL}/{p['id']}/variants/{vid}", headers=auth(admin_token), json={"is_active": False})
    assert r.status_code == 422
    # deleted SKUs stay reserved
    assert client.post(f"{URL}/{p['id']}/variants", headers=auth(admin_token), json={**new, "attributes": {"size": "2 l"}}).status_code == 422


def test_delete_product_is_soft_and_keeps_skus_reserved(client, admin_token, cat, db):
    p = make_product(client, admin_token, cat["id"], variant={"purchase_cost": None})
    assert client.delete(f"{URL}/{p['id']}", headers=auth(admin_token)).status_code == 204
    assert client.get(f"{URL}/{p['id']}", headers=auth(admin_token)).status_code == 404
    assert db.execute(select(ProductPrice)).scalars().first() is not None  # history kept
    r = client.post(URL, headers=auth(admin_token), json=product_payload(cat["id"], variant={"purchase_cost": None}))
    assert r.status_code == 422 and r.json()["errors"][0]["field"] == "variants.0.sku"
    assert make_product(client, admin_token, cat["id"], sku="GHEE-500-V2", variant={"purchase_cost": None})["slug"] == "pure-cow-ghee-500-ml"


# ------------------------------------------------------------------ list
def test_list_search_filters_and_sort(client, superadmin_token, cat):
    snacks = make_category(client, superadmin_token, "Snacks")
    chips = make_category(client, superadmin_token, "Chips", snacks["id"])
    brand = make_brand(client, superadmin_token, "Haldiram")
    make_product(client, superadmin_token, cat["id"], name="Ghee", sku="G1", variant={"sale_value": "250", "opening_stock": "100"})
    make_product(client, superadmin_token, snacks["id"], subcategory_id=chips["id"], brand_id=brand["id"], name="Aloo Bhujia",
                 sku="B1", hsn_code="2106", variant={"sale_value": "55", "mrp": "60", "opening_stock": "3", "barcode": "73513537"})
    make_product(client, superadmin_token, snacks["id"], name="Salted Peanuts", sku="B2", status="draft", is_featured=True,
                 variant={"sale_value": "40", "mrp": "45", "opening_stock": "0"})
    h = auth(superadmin_token)

    names = lambda **params: [x["name"] for x in client.get(URL, headers=h, params=params).json()["items"]]  # noqa: E731
    assert names(q="bhujia") == ["Aloo Bhujia"]
    assert names(q="g1") == ["Ghee"]                    # by SKU
    assert names(q="73513537") == ["Aloo Bhujia"]      # by barcode
    assert set(names(category_id=snacks["id"])) == {"Aloo Bhujia", "Salted Peanuts"}
    assert names(category_id=chips["id"]) == ["Aloo Bhujia"]
    assert names(brand_id=brand["id"]) == ["Aloo Bhujia"]
    assert names(status="draft") == ["Salted Peanuts"]
    assert names(featured="true") == ["Salted Peanuts"]
    assert names(stock="out") == ["Salted Peanuts"]
    assert names(stock="low") == ["Aloo Bhujia"]       # 3 ≤ default min stock 5
    assert names(stock="in") == ["Ghee"]
    assert names(sort="price") == ["Salted Peanuts", "Aloo Bhujia", "Ghee"]
    assert names(sort="-price") == ["Ghee", "Aloo Bhujia", "Salted Peanuts"]
    assert names(sort="name") == ["Aloo Bhujia", "Ghee", "Salted Peanuts"]
    page = client.get(URL, headers=h, params={"page_size": 2}).json()
    assert page["total"] == 3 and page["pages"] == 2
    item = client.get(URL, headers=h, params={"q": "bhujia"}).json()["items"][0]
    assert item["min_sale_value"] == "55.00" and item["min_mrp"] == "60.00" and item["stock_status"] == "low"


def test_price_preview(client, superadmin_token):
    r = client.post(f"{URL}/price-preview", headers=auth(superadmin_token),
                    json={"sale_value": "1000", "mrp": "1150", "gst_rate": "18", "price_includes_gst": False, "purchase_cost": "1100"}).json()
    assert r["customer_pays"] == "1180.00" and r["above_mrp"] is True and r["cgst"] == "90.00"
    assert r["margin"] == "-100.00"
    assert any("above the MRP" in w for w in r["warnings"]) and any("below purchase cost" in w for w in r["warnings"])


def test_product_permissions(client, customer_token, superadmin_token, cat, db):
    assert client.get(URL, headers=auth(customer_token)).status_code == 403
    _grant(client, superadmin_token, ["categories.manage"])
    make_staff(db, email="cat@example.com")
    t = login(client, "cat@example.com")["access_token"]
    assert client.get(URL, headers=auth(t)).status_code == 403
    assert client.post(URL, headers=auth(t), json=product_payload(cat["id"])).status_code == 403


@pytest.mark.parametrize("body", [
    {"sale_value": "abc", "mrp": "10", "gst_rate": "5", "price_includes_gst": True},
    {"sale_value": "", "mrp": "10", "gst_rate": "5", "price_includes_gst": True},
    {"sale_value": "5", "mrp": "10", "gst_rate": "5", "price_includes_gst": True, "purchase_cost": "x"},
    {"sale_value": "5", "mrp": "10", "gst_rate": "abc", "price_includes_gst": True},
    {"sale_value": True, "mrp": "10", "gst_rate": "5", "price_includes_gst": True},
])
def test_price_preview_rejects_garbage_with_422(client, superadmin_token, body):
    r = client.post(f"{URL}/price-preview", headers=auth(superadmin_token), json=body)
    assert r.status_code == 422

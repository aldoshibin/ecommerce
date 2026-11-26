"""Storefront: listing, search, filters, facets, sorting, cards, details, reviews, wishlist, recently viewed,
comparison, banners, pages and the homepage."""
import pytest
from sqlalchemy import select

from app.models.system import AuditLog
from app.services import shopper_service
from tests.conftest import auth, login, make_brand, make_category, make_product, make_staff, product_payload, register, set_setting
from tests.test_memberships import buy, make_plan, pay
from tests.test_product_images import png

S = "/api/v1/store"


@pytest.fixture
def shop(client, superadmin_token):
    t = superadmin_token
    dairy = make_category(client, t, "Dairy")
    ghee_sub = make_category(client, t, "Ghee", dairy["id"])
    grains = make_category(client, t, "Grains")
    rice_sub = make_category(client, t, "Rice", grains["id"])
    hidden = make_category(client, t, "Seasonal")
    amul, patanjali, daawat = make_brand(client, t, "Amul"), make_brand(client, t, "Patanjali"), make_brand(client, t, "Daawat")
    ghee = make_product(client, t, dairy["id"], name="Amul Cow Ghee 1 L", sku="AMUL-GHEE", subcategory_id=ghee_sub["id"], brand_id=amul["id"],
                        gst_rate="18", price_includes_gst=False, is_featured=True, variant={"sale_value": "1000", "mrp": "1500", "opening_stock": "20"})
    pghee = make_product(client, t, dairy["id"], name="Patanjali Ghee 500 ml", sku="PAT-GHEE", subcategory_id=ghee_sub["id"],
                         brand_id=patanjali["id"], variant={"sale_value": "300", "mrp": "350", "opening_stock": "3"})
    r = client.post("/api/v1/admin/products", headers=auth(t), json=product_payload(
        grains["id"], name="Daawat Basmati Rice", hsn_code="1006", subcategory_id=rice_sub["id"], brand_id=daawat["id"], has_variants=True,
        variants=[{"sku": "RICE-1KG", "name": "1 kg", "attributes": {"weight": "1 kg"}, "sale_value": "120", "mrp": "140", "opening_stock": "50"},
                  {"sku": "RICE-5KG", "name": "5 kg", "attributes": {"weight": "5 kg"}, "sale_value": "560", "mrp": "650", "opening_stock": "0"}]))
    assert r.status_code == 201, r.text
    rice = r.json()
    paneer = make_product(client, t, dairy["id"], name="Amul Paneer 200 g", sku="PANEER", brand_id=amul["id"],
                          variant={"sale_value": "90", "mrp": "100", "opening_stock": "0"})
    make_product(client, t, dairy["id"], name="Draft Butter", sku="BUTTER", status="draft")
    make_product(client, t, hidden["id"], name="Seasonal Ghee Sweets", sku="SWEETS")
    client.patch(f"/api/v1/admin/categories/{hidden['id']}", headers=auth(t), json={"is_active": False})
    gone = make_product(client, t, dairy["id"], name="Old Ghee", sku="OLD-GHEE")
    client.delete(f"/api/v1/admin/products/{gone['id']}", headers=auth(t))
    return {"dairy": dairy, "ghee_sub": ghee_sub, "grains": grains, "ghee": ghee, "pghee": pghee, "rice": rice, "paneer": paneer}


def names(r):
    return [c["name"] for c in r.json()["items"]]


def get(client, path="/products", token=None, **params):
    r = client.get(f"{S}{path}", headers=auth(token) if token else {}, params=params)
    assert r.status_code == 200, r.text
    return r


# ================================================================== listing & cards
def test_listing_shows_only_sellable_products_with_server_prices(client, shop):
    r = get(client)
    body = r.json()
    assert body["total"] == 4 and body["sort"] == "popular"
    assert set(names(r)) == {"Amul Cow Ghee 1 L", "Patanjali Ghee 500 ml", "Daawat Basmati Rice", "Amul Paneer 200 g"}
    assert names(r)[-1] == "Amul Paneer 200 g"                    # out of stock always last
    cards = {c["name"]: c for c in body["items"]}
    g = cards["Amul Cow Ghee 1 L"]["price"]
    assert (g["mrp"], g["sale_value"], g["pays"], g["discount_pct"], g["gst_rate"], g["price_includes_gst"]) == \
        ("1500.00", "1000.00", "1180.00", "21", "18", False)
    assert cards["Amul Cow Ghee 1 L"]["availability"]["status"] == "in_stock"
    assert cards["Patanjali Ghee 500 ml"]["availability"] == {"status": "low_stock", "label": "Only 3 left", "available": "3"}
    assert cards["Amul Paneer 200 g"]["availability"]["status"] == "out_of_stock"
    rice = cards["Daawat Basmati Rice"]
    assert (rice["price"]["pays"], rice["variant_name"], rice["variants_count"], rice["price_varies"]) == ("120.00", "1 kg", 2, True)
    assert rice["availability"]["status"] == "in_stock" and rice["category"] == {"name": "Rice", "slug": "rice"}
    for secret in ("purchase_cost", "avg_cost", "last_cost", "margin"):
        assert secret not in r.text


def test_hide_out_of_stock_setting(client, shop, db):
    set_setting(db, "storefront", "show_out_of_stock", "false")
    assert "Amul Paneer 200 g" not in names(get(client))


def test_search(client, shop):
    assert set(names(get(client, q="ghee"))) == {"Amul Cow Ghee 1 L", "Patanjali Ghee 500 ml"}
    assert set(names(get(client, q="AMUL"))) == {"Amul Cow Ghee 1 L", "Amul Paneer 200 g"}       # brand, case-insensitive
    assert names(get(client, q="rice daawat")) == ["Daawat Basmati Rice"]                          # every word must match
    assert names(get(client, q="RICE-5KG")) == ["Daawat Basmati Rice"]                             # variant SKU
    assert names(get(client, q="grains")) == ["Daawat Basmati Rice"]                               # category name
    assert names(get(client, q="amul cow"))[0] == "Amul Cow Ghee 1 L"
    r = get(client, q="ghee")
    assert r.json()["sort"] == "relevance"
    assert get(client, q="%").json()["total"] == 0 and get(client, q="_").json()["total"] == 0  # wildcards are literal
    assert get(client, q="sweets").json()["total"] == 0                                            # hidden category
    s = get(client, "/search/suggest", q="gh").json()
    assert {p["name"] for p in s["products"]} == {"Amul Cow Ghee 1 L", "Patanjali Ghee 500 ml"} and s["categories"] == [{"slug": "ghee", "name": "Ghee"}]
    assert get(client, "/search/suggest", q="g").json() == {"products": [], "categories": []}


def test_filters_and_facets(client, shop):
    r = get(client, category="dairy").json()
    assert r["total"] == 3 and r["category"]["name"] == "Dairy" and r["category"]["parent"] is None
    assert r["facets"]["categories"] == [{"slug": "ghee", "name": "Ghee", "count": 2}] and r["facets"]["categories_parent"]["slug"] == "dairy"
    r = get(client, category="ghee").json()
    assert r["total"] == 2 and r["category"]["parent"] == {"slug": "dairy", "name": "Dairy"}
    top = get(client).json()["facets"]
    assert {c["slug"]: c["count"] for c in top["categories"]} == {"dairy": 3, "grains": 1}
    assert {b["slug"]: b["count"] for b in top["brands"]} == {"amul": 2, "daawat": 1, "patanjali": 1}
    assert top["price"] == {"min": "90.00", "max": "1180.00"} and top["in_stock"] == 3
    r = get(client, brand="amul,patanjali").json()
    assert r["total"] == 3 and {b["slug"]: b["count"] for b in r["facets"]["brands"]}["daawat"] == 1   # brand facet ignores its own filter
    assert set(names(get(client, max_price="200"))) == {"Daawat Basmati Rice", "Amul Paneer 200 g"}
    assert names(get(client, min_price="200", max_price="400")) == ["Patanjali Ghee 500 ml"]
    assert "Amul Paneer 200 g" not in names(get(client, in_stock="true"))
    assert names(get(client, featured="true")) == ["Amul Cow Ghee 1 L"]
    assert client.get(f"{S}/products", params={"category": "nope"}).status_code == 404
    assert client.get(f"{S}/products", params={"category": "seasonal"}).status_code == 404
    assert client.get(f"{S}/products", params={"sort": "cheapest"}).status_code == 422


def test_sorting_and_pagination(client, shop):
    assert names(get(client, sort="price_asc")) == ["Daawat Basmati Rice", "Patanjali Ghee 500 ml", "Amul Cow Ghee 1 L", "Amul Paneer 200 g"]
    assert names(get(client, sort="price_desc")) == ["Amul Cow Ghee 1 L", "Patanjali Ghee 500 ml", "Daawat Basmati Rice", "Amul Paneer 200 g"]
    assert names(get(client, sort="name"))[:3] == ["Amul Cow Ghee 1 L", "Daawat Basmati Rice", "Patanjali Ghee 500 ml"]
    assert names(get(client, sort="discount"))[0] == "Amul Cow Ghee 1 L"   # 21 % off MRP
    p1, p2 = get(client, sort="name", page_size=2).json(), get(client, sort="name", page_size=2, page=2).json()
    assert (p1["pages"], len(p1["items"]), len(p2["items"])) == (2, 2, 2)
    assert not {c["id"] for c in p1["items"]} & {c["id"] for c in p2["items"]}


def test_member_prices_on_cards(client, shop, superadmin_token, customer_token, db):
    make_plan(client, superadmin_token, name="Silver", fee="499", value="5", rank=1)
    gold = make_plan(client, superadmin_token, name="Gold", fee="999", value="10", rank=2)
    card = lambda token: next(c for c in get(client, token=token, q="cow ghee").json()["items"])  # noqa: E731
    anon = card(None)["price"]
    assert anon["member"] is None and anon["best_offer"]["plan_name"] == "Gold" and anon["best_offer"]["pays"] == "1062.00"
    m = buy(client, customer_token, gold["id"])
    pay(client, superadmin_token, m["id"], "999")
    mine = card(customer_token)["price"]
    assert mine["member"] == {"plan_name": "Gold", "pays": "1062.00", "saving": "118.00"} and mine["best_offer"] is None
    set_setting(db, "storefront", "show_member_prices", "false")
    assert card(None)["price"]["best_offer"] is None


# ================================================================== details
def test_product_detail(client, shop, superadmin_token):
    make_plan(client, superadmin_token, name="Silver", fee="499", value="5", rank=1)
    make_plan(client, superadmin_token, name="Gold", fee="999", value="10", rank=2)
    d = get(client, f"/products/{shop['ghee']['slug']}").json()
    assert d["breadcrumbs"] == [{"slug": "dairy", "name": "Dairy"}, {"slug": "ghee", "name": "Ghee"}]
    assert d["brand"] == {"name": "Amul", "slug": "amul"} and d["specs"]["HSN code"] == "0405"
    v = d["variants"][0]
    assert v["price"]["pays"] == "1180.00" and v["price"]["taxable_value"] == "1000.00" and v["price"]["gst_amount"] == "180.00"
    assert [(o["plan_name"], o["pays"]) for o in v["price"]["offers"]] == [("Silver", "1121.00"), ("Gold", "1062.00")]
    assert d["related"][0]["name"] == "Patanjali Ghee 500 ml"                     # same subcategory first
    assert shop["ghee"]["id"] not in [c["id"] for c in d["related"]]
    rice = get(client, f"/products/{shop['rice']['slug']}").json()
    assert [(x["name"], x["availability"]["status"]) for x in rice["variants"]] == [("1 kg", "in_stock"), ("5 kg", "out_of_stock")]
    assert rice["default_variant_id"] == rice["variants"][0]["id"]
    for slug in ("draft-butter", "old-ghee", "seasonal-ghee-sweets", "no-such-thing"):
        assert client.get(f"{S}/products/{slug}").status_code == 404, slug
    assert "purchase_cost" not in str(d)


def test_cards_and_compare(client, shop):
    ids = [shop["rice"]["id"], shop["ghee"]["id"], 999999, shop["paneer"]["id"]]
    r = get(client, "/cards", ids=",".join(map(str, ids))).json()
    assert [c["name"] for c in r] == ["Daawat Basmati Rice", "Amul Cow Ghee 1 L", "Amul Paneer 200 g"]   # order kept, unknown skipped
    assert client.get(f"{S}/cards", params={"ids": "1,abc"}).status_code == 422
    c = get(client, "/compare", ids=f"{shop['ghee']['id']},{shop['rice']['id']}").json()
    assert [x["name"] for x in c["items"]] == ["Amul Cow Ghee 1 L", "Daawat Basmati Rice"]
    assert "Weight" in c["spec_labels"] and c["items"][1]["specs"]["Options"] == "1 kg, 5 kg"
    assert c["items"][0]["specs"]["GST"] == "18% extra" and c["items"][1]["specs"]["GST"] == "5% included"


# ================================================================== reviews
def test_reviews_moderation_and_rating(client, shop, customer_token, superadmin_token, admin_token, db):
    slug = shop["ghee"]["slug"]
    url = f"{S}/products/{slug}/reviews"
    r = client.put(url, headers=auth(customer_token), json={"rating": 5, "title": "  Lovely aroma ", "body": "Tastes like home."})
    assert r.status_code == 200 and r.json()["status"] == "pending" and r.json()["title"] == "Lovely aroma"
    assert r.json()["author"] == "Asha R."                                        # never the full name
    pub = client.get(url, headers=auth(customer_token)).json()
    assert pub["total"] == 0 and pub["mine"]["status"] == "pending"
    queue = client.get("/api/v1/admin/reviews", headers=auth(admin_token), params={"status": "pending"}).json()
    assert queue["pending"] == 1 and queue["items"][0]["customer"]["email"] == "asha@example.com"
    rid = queue["items"][0]["id"]
    assert client.post(f"/api/v1/admin/reviews/{rid}/moderate", headers=auth(admin_token), json={"action": "reject"}).status_code == 409
    client.post(f"/api/v1/admin/reviews/{rid}/moderate", headers=auth(admin_token), json={"action": "approve"})
    other = register(client, email="ravi@example.com", phone="9123456780", name="Ravi Kumar")["access_token"]
    client.put(url, headers=auth(other), json={"rating": 3})
    rid2 = client.get("/api/v1/admin/reviews", headers=auth(admin_token), params={"status": "pending"}).json()["items"][0]["id"]
    client.post(f"/api/v1/admin/reviews/{rid2}/moderate", headers=auth(admin_token), json={"action": "approve"})
    d = get(client, f"/products/{slug}").json()
    assert d["rating"] == {"average": "4.0", "count": 2, "distribution": {"5": 1, "4": 0, "3": 1, "2": 0, "1": 0}}
    assert next(c for c in get(client).json()["items"] if c["slug"] == slug)["rating"] == {"average": "4.0", "count": 2}
    assert [x["rating"] for x in get(client, f"/products/{slug}/reviews").json()["items"]] == [3, 5]
    assert names(get(client, rating=4)) == ["Amul Cow Ghee 1 L"]
    # editing sends it back for approval and the average follows
    client.put(url, headers=auth(other), json={"rating": 1, "body": "Changed my mind"})
    assert get(client, f"/products/{slug}").json()["rating"]["count"] == 1
    r = client.post(f"/api/v1/admin/reviews/{rid2}/moderate", headers=auth(admin_token), json={"action": "reject", "reason": "Please describe the product"})
    assert r.json()["status"] == "rejected"
    assert client.get(url, headers=auth(other)).json()["mine"]["reject_reason"] == "Please describe the product"
    assert db.execute(select(AuditLog).where(AuditLog.action == "review.rejected")).scalars().first() is not None
    # customers delete their own; staff can't review; hidden products can't be reviewed
    assert client.delete(url, headers=auth(other)).status_code == 204
    assert client.delete(url, headers=auth(other)).status_code == 404
    assert client.put(url, headers=auth(superadmin_token), json={"rating": 5}).status_code == 403
    assert client.put(f"{S}/products/draft-butter/reviews", headers=auth(customer_token), json={"rating": 5}).status_code == 404
    assert client.put(url, headers=auth(customer_token), json={"rating": 6}).status_code == 422


def test_review_settings(client, shop, customer_token, db):
    url = f"{S}/products/{shop['ghee']['slug']}/reviews"
    set_setting(db, "storefront", "reviews_require_approval", "false")
    assert client.put(url, headers=auth(customer_token), json={"rating": 4}).json()["status"] == "approved"
    assert get(client, f"/products/{shop['ghee']['slug']}").json()["rating"]["count"] == 1
    set_setting(db, "storefront", "reviews_enabled", "false")
    assert client.put(url, headers=auth(customer_token), json={"rating": 4}).status_code == 403
    assert client.get(url).json()["can_review"] is False


# ================================================================== wishlist & recently viewed
def test_wishlist(client, shop, customer_token, superadmin_token):
    w = "/api/v1/account/wishlist"
    for slug in (shop["ghee"]["slug"], shop["rice"]["slug"], shop["ghee"]["slug"]):
        assert client.put(f"{w}/{slug}", headers=auth(customer_token)).json()["in_wishlist"] is True
    items = client.get(w, headers=auth(customer_token)).json()
    assert {c["name"] for c in items} == {"Amul Cow Ghee 1 L", "Daawat Basmati Rice"} and all(c["in_wishlist"] for c in items)
    cards = {c["name"]: c for c in get(client, token=customer_token).json()["items"]}
    assert cards["Amul Cow Ghee 1 L"]["in_wishlist"] and not cards["Amul Paneer 200 g"]["in_wishlist"]
    assert get(client, f"/products/{shop['ghee']['slug']}", token=customer_token).json()["in_wishlist"] is True
    client.delete(f"{w}/{shop['rice']['id']}", headers=auth(customer_token))
    assert [c["name"] for c in client.get(w, headers=auth(customer_token)).json()] == ["Amul Cow Ghee 1 L"]
    # a product taken off sale disappears from the list (and comes back if it returns)
    client.patch(f"/api/v1/admin/products/{shop['ghee']['id']}", headers=auth(superadmin_token), json={"status": "inactive"})
    assert client.get(w, headers=auth(customer_token)).json() == []
    assert client.put(f"{w}/draft-butter", headers=auth(customer_token)).status_code == 404
    assert client.get(w).status_code == 401
    assert client.get(w, headers=auth(superadmin_token)).status_code == 403


def test_recently_viewed(client, shop, customer_token, monkeypatch, db):
    r = "/api/v1/account/recently-viewed"
    for key in ("ghee", "rice", "pghee"):
        assert client.post(f"{r}/{shop[key]['slug']}", headers=auth(customer_token)).status_code == 204
    db.execute(__import__("sqlalchemy").text("UPDATE recently_viewed SET viewed_at = DATE_SUB(viewed_at, INTERVAL product_id SECOND)"))
    db.commit()
    client.post(f"{r}/{shop['ghee']['slug']}", headers=auth(customer_token))      # viewing again moves it to the front
    got = [c["name"] for c in client.get(r, headers=auth(customer_token)).json()]
    assert got[0] == "Amul Cow Ghee 1 L" and set(got) == {"Amul Cow Ghee 1 L", "Daawat Basmati Rice", "Patanjali Ghee 500 ml"}
    monkeypatch.setattr(shopper_service, "RECENT_KEEP", 2)
    client.post(f"{r}/{shop['paneer']['slug']}", headers=auth(customer_token))
    assert len(client.get(r, headers=auth(customer_token)).json()) == 2
    assert client.delete(r, headers=auth(customer_token)).status_code == 204
    assert client.get(r, headers=auth(customer_token)).json() == []


# ================================================================== banners, pages, homepage
def test_banners(client, superadmin_token, customer_token):
    b = "/api/v1/admin/banners"
    for bad in ({"link_url": "javascript:alert(1)"}, {"link_url": "//evil.example"}, {"link_url": "http://insecure.example"},
                {"starts_on": "2030-01-10", "ends_on": "2030-01-01"}, {"title": "   "}, {"placement": "sidebar"}):
        assert client.post(b, headers=auth(superadmin_token), json={"title": "Sale", **bad}).status_code == 422, bad
    hero = client.post(b, headers=auth(superadmin_token), json={"title": "Diwali sale", "subtitle": "Up to 30% off", "link_url": "/shop?sort=discount",
                                                                "cta_label": "Shop now"}).json()
    client.post(b, headers=auth(superadmin_token), json={"title": "Free delivery", "placement": "strip", "link_url": "https://example.com/offer"})
    client.post(b, headers=auth(superadmin_token), json={"title": "Later", "starts_on": "2099-01-01"})
    client.post(b, headers=auth(superadmin_token), json={"title": "Off", "is_active": False})
    up = client.post(f"{b}/{hero['id']}/image", headers=auth(superadmin_token), files={"file": ("hero.png", png(1800, 600), "image/png")})
    assert up.status_code == 200 and up.json()["image_url"].endswith(".webp")
    assert client.post(f"{b}/{hero['id']}/image", headers=auth(superadmin_token),
                       files={"file": ("x.png", b"not an image", "image/png")}).status_code in (415, 422)
    home = get(client, "/home").json()
    assert [x["title"] for x in home["banners"]["hero"]] == ["Diwali sale"] and [x["title"] for x in home["banners"]["strip"]] == ["Free delivery"]
    assert home["banners"]["hero"][0]["cta_label"] == "Shop now"
    lst = client.get(b, headers=auth(superadmin_token)).json()
    assert {x["title"]: x["live"] for x in lst} == {"Diwali sale": True, "Free delivery": True, "Later": False, "Off": False}
    assert client.delete(f"{b}/{hero['id']}", headers=auth(superadmin_token)).status_code == 204
    assert get(client, "/home").json()["banners"]["hero"] == []
    assert client.get(b, headers=auth(customer_token)).status_code == 403


def test_pages(client, superadmin_token, customer_token, db):
    assert get(client, "/pages/about").json()["title"] == "About us"
    assert client.get(f"{S}/pages/careers").status_code == 404
    assert [p["slug"] for p in client.get("/api/v1/admin/pages", headers=auth(superadmin_token)).json()] == ["about", "contact", "privacy", "terms", "returns"]
    r = client.put("/api/v1/admin/pages/returns", headers=auth(superadmin_token), json={"title": "Returns", "body": "# 7 days\nNo questions asked.",
                                                                                        "is_published": False})
    assert r.status_code == 200
    assert client.get(f"{S}/pages/returns").status_code == 404                      # unpublished
    assert client.get("/api/v1/admin/pages/returns", headers=auth(superadmin_token)).json()["body"].startswith("# 7 days")
    assert client.put("/api/v1/admin/pages/returns", headers=auth(customer_token), json={"title": "x"}).status_code == 403
    assert db.execute(select(AuditLog).where(AuditLog.action == "page.updated")).scalars().first() is not None


def test_home(client, shop, superadmin_token, db):
    h = get(client, "/home").json()
    assert h["hero"]["title"] == "Fresh groceries, honest prices"
    assert [(c["slug"], c["count"]) for c in h["categories"]] == [("dairy", 3), ("grains", 1)]
    assert h["featured"][0]["name"] == "Amul Cow Ghee 1 L" and len(h["featured"]) == 4      # topped up with best rated
    assert {c["name"] for c in h["new_arrivals"]} == {"Amul Cow Ghee 1 L", "Patanjali Ghee 500 ml", "Daawat Basmati Rice", "Amul Paneer 200 g"}
    assert h["membership"] is None                                                   # no plans yet
    make_plan(client, superadmin_token, name="Gold", value="10")
    assert [p["name"] for p in get(client, "/home").json()["membership"]["plans"]] == ["Gold"]
    set_setting(db, "storefront", "show_membership_section", "false")
    assert get(client, "/home").json()["membership"] is None
    set_setting(db, "storefront", "hero_title", '"Diwali at your door"')
    assert get(client, "/home").json()["hero"]["title"] == "Diwali at your door"


def test_content_permission(client, superadmin_token, db):
    roles = {r["code"]: r for r in client.get("/api/v1/admin/roles", headers=auth(superadmin_token)).json()}
    make_staff(db, email="content@example.com")
    t = login(client, "content@example.com")["access_token"]
    assert client.get("/api/v1/admin/reviews", headers=auth(t)).status_code == 200      # admins get content.manage by default
    client.put(f"/api/v1/admin/roles/{roles['admin']['id']}/permissions", headers=auth(superadmin_token), json={"permission_codes": ["products.manage"]})
    for path in ("/api/v1/admin/reviews", "/api/v1/admin/banners", "/api/v1/admin/pages"):
        assert client.get(path, headers=auth(t)).status_code == 403

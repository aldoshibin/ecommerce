import pytest

from tests.conftest import auth, login, make_brand, make_category, make_product, make_staff

CAT = "/api/v1/admin/categories"
BRAND = "/api/v1/admin/brands"


def test_category_tree_with_subcategories(client, admin_token):
    dairy = make_category(client, admin_token, "Dairy", sort_order=2)
    staples = make_category(client, admin_token, "Staples", sort_order=1)
    make_category(client, admin_token, "Ghee & Butter", dairy["id"])
    make_category(client, admin_token, "Milk", dairy["id"])
    assert dairy["slug"] == "dairy"
    tree = client.get(CAT, headers=auth(admin_token)).json()
    assert [c["name"] for c in tree] == ["Staples", "Dairy"]  # sort_order respected
    assert [c["name"] for c in tree[1]["children"]] == ["Ghee & Butter", "Milk"]
    assert tree[1]["children"][0]["slug"] == "ghee-butter"
    assert staples["children"] == []
    # search keeps the parent of a matching subcategory
    found = client.get(CAT, headers=auth(admin_token), params={"q": "milk"}).json()
    assert [c["name"] for c in found] == ["Dairy"] and [k["name"] for k in found[0]["children"]] == ["Milk"]


def test_only_two_levels(client, admin_token):
    a = make_category(client, admin_token, "Dairy")
    b = make_category(client, admin_token, "Milk", a["id"])
    r = client.post(CAT, headers=auth(admin_token), json={"name": "Toned", "parent_id": b["id"]})
    assert r.status_code == 422 and r.json()["code"] == "invalid_parent"
    r = client.patch(f"{CAT}/{a['id']}", headers=auth(admin_token), json={"parent_id": a["id"]})
    assert r.status_code == 422
    other = make_category(client, admin_token, "Snacks")
    r = client.patch(f"{CAT}/{a['id']}", headers=auth(admin_token), json={"parent_id": other["id"]})
    assert r.status_code == 422  # has children, can't become a subcategory


def test_duplicate_names_per_level(client, admin_token):
    a = make_category(client, admin_token, "Dairy")
    assert client.post(CAT, headers=auth(admin_token), json={"name": "dairy"}).status_code == 409
    make_category(client, admin_token, "Organic", a["id"])
    b = make_category(client, admin_token, "Snacks")
    make_category(client, admin_token, "Organic", b["id"])  # same name under another parent is fine


def test_category_validation(client, admin_token):
    assert client.post(CAT, headers=auth(admin_token), json={"name": "X"}).status_code == 422
    r = client.post(CAT, headers=auth(admin_token), json={"name": "Dairy", "default_hsn": "12"})
    assert r.status_code == 422
    r = client.post(CAT, headers=auth(admin_token), json={"name": "Dairy", "default_gst_rate": "7"})
    assert r.status_code == 422 and r.json()["errors"][0]["field"] == "default_gst_rate"
    r = client.post(CAT, headers=auth(admin_token), json={"name": "Dairy", "default_gst_rate": "5", "default_hsn": "0405"})
    assert r.status_code == 201


def test_update_rename_changes_slug_and_audits(client, admin_token, superadmin_token):
    a = make_category(client, admin_token, "Dairy")
    r = client.patch(f"{CAT}/{a['id']}", headers=auth(admin_token), json={"name": "Dairy & Eggs", "is_active": False})
    assert r.json()["slug"] == "dairy-eggs" and r.json()["is_active"] is False
    logs = client.get("/api/v1/admin/audit-logs", headers=auth(superadmin_token), params={"action": "category."}).json()
    assert {x["action"] for x in logs["items"]} == {"category.created", "category.updated"}


def test_delete_category_rules(client, admin_token):
    a = make_category(client, admin_token, "Dairy")
    sub = make_category(client, admin_token, "Milk", a["id"])
    r = client.delete(f"{CAT}/{a['id']}", headers=auth(admin_token))
    assert r.status_code == 409 and r.json()["code"] == "has_children"
    p = make_product(client, admin_token, a["id"], subcategory_id=sub["id"])
    r = client.delete(f"{CAT}/{sub['id']}", headers=auth(admin_token))
    assert r.status_code == 409 and r.json()["code"] == "has_products"
    client.delete(f"/api/v1/admin/products/{p['id']}", headers=auth(admin_token))
    assert client.delete(f"{CAT}/{sub['id']}", headers=auth(admin_token)).status_code == 204
    assert client.delete(f"{CAT}/{a['id']}", headers=auth(admin_token)).status_code == 204
    assert client.get(CAT, headers=auth(admin_token)).json() == []
    make_category(client, admin_token, "Dairy")  # name and slug free again
    assert client.get(CAT, headers=auth(admin_token)).json()[0]["slug"] == "dairy"


def test_brands_crud_search_and_delete_rules(client, admin_token):
    amul = make_brand(client, admin_token, "Amul")
    make_brand(client, admin_token, "Nestlé")
    assert client.post(BRAND, headers=auth(admin_token), json={"name": "AMUL"}).status_code == 409
    page = client.get(BRAND, headers=auth(admin_token), params={"q": "nest"}).json()
    assert [b["name"] for b in page["items"]] == ["Nestlé"] and page["items"][0]["slug"] == "nestle"

    r = client.patch(f"{BRAND}/{amul['id']}", headers=auth(admin_token), json={"is_active": False})
    assert r.json()["is_active"] is False
    assert [b["name"] for b in client.get(BRAND, headers=auth(admin_token), params={"status": "inactive"}).json()["items"]] == ["Amul"]

    cat = make_category(client, admin_token, "Dairy")
    p = make_product(client, admin_token, cat["id"], brand_id=amul["id"])
    assert client.get(BRAND, headers=auth(admin_token), params={"q": "amul"}).json()["items"][0]["product_count"] == 1
    assert client.delete(f"{BRAND}/{amul['id']}", headers=auth(admin_token)).status_code == 409
    client.delete(f"/api/v1/admin/products/{p['id']}", headers=auth(admin_token))
    assert client.delete(f"{BRAND}/{amul['id']}", headers=auth(admin_token)).status_code == 204


def test_permissions(client, customer_token, superadmin_token, db):
    assert client.get(CAT, headers=auth(customer_token)).status_code == 403
    assert client.post(BRAND, headers=auth(customer_token), json={"name": "X"}).status_code == 403
    # an admin with only products.manage may read but not change categories
    roles = {r["code"]: r for r in client.get("/api/v1/admin/roles", headers=auth(superadmin_token)).json()}
    client.put(f"/api/v1/admin/roles/{roles['admin']['id']}/permissions", headers=auth(superadmin_token),
               json={"permission_codes": ["products.manage"]})
    make_staff(db, email="editor@example.com")
    editor = login(client, "editor@example.com")["access_token"]
    assert client.get(CAT, headers=auth(editor)).status_code == 200
    assert client.get(BRAND, headers=auth(editor)).status_code == 200
    assert client.post(CAT, headers=auth(editor), json={"name": "Nope"}).status_code == 403


@pytest.mark.parametrize("path", ["/api/v1/admin/catalog/options"])
def test_catalog_options_come_from_settings(client, admin_token, superadmin_token, path):
    o = client.get(path, headers=auth(admin_token)).json()
    assert o["gst_rates"] == ["0", "0.25", "3", "5", "18", "40"] and "kg" in o["units"]
    client.put("/api/v1/admin/settings/tax", headers=auth(superadmin_token), json={"allowed_gst_rates": "5, 12, 18, 28"})
    client.put("/api/v1/admin/settings/catalog", headers=auth(superadmin_token), json={"units": "pcs, kg, tray"})
    o = client.get(path, headers=auth(admin_token)).json()
    assert o["gst_rates"] == ["5", "12", "18", "28"] and o["units"] == ["pcs", "kg", "tray"]


def test_brand_options_lists_every_brand_unpaginated(client, admin_token, customer_token):
    for i in range(105):
        client.post("/api/v1/admin/brands", headers=auth(admin_token), json={"name": f"Brand {i:03d}"})
    opts = client.get("/api/v1/admin/brands/options", headers=auth(admin_token)).json()
    assert len(opts) == 105 and opts[-1]["name"] == "Brand 104" and set(opts[0]) == {"id", "name", "is_active"}
    assert client.get("/api/v1/admin/brands/options", headers=auth(customer_token)).status_code == 403

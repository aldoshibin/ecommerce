"""Custom roles (e.g. "Purchase"): created by the Super Admin, given to staff, enforced on every route."""
import io

from PIL import Image

from app.core.settings_registry import gstin_problem, validate_gstin
from tests.conftest import auth, login, make_category, make_staff

API = "/api/v1"
ROLES = f"{API}/admin/roles"
PURCHASE = ["purchases.manage", "inventory.manage", "products.manage", "categories.manage"]


def _create_role(client, token, name="Purchase", codes=PURCHASE, **extra):
    r = client.post(ROLES, headers=auth(token), json={"name": name, "permission_codes": codes, **extra})
    assert r.status_code == 201, r.text
    return r.json()


def _buyer(client, superadmin_token, role):
    r = client.post(f"{API}/admin/staff", headers=auth(superadmin_token),
                    json={"full_name": "Ravi Buyer", "email": "buyer@example.com", "role": role["code"], "password": "Buyer-pass-1"})
    assert r.status_code == 201, r.text
    assert r.json()["role_name"] == role["name"]
    return login(client, "buyer@example.com", "Buyer-pass-1")["access_token"]


def test_super_admin_creates_renames_and_deletes_a_role(client, superadmin_token):
    role = _create_role(client, superadmin_token, description="Buys stock")
    assert role["code"] == "purchase" and not role["is_system"] and not role["locked"]
    assert sorted(p["code"] for p in role["permissions"]) == sorted(PURCHASE)
    # names are unique (case-insensitive), unknown permissions are refused
    r = client.post(ROLES, headers=auth(superadmin_token), json={"name": "purchase"})
    assert r.status_code == 422 and r.json()["errors"][0]["field"] == "name"
    assert client.post(ROLES, headers=auth(superadmin_token), json={"name": "X role", "permission_codes": ["nope"]}).status_code == 422
    # a role named like a built-in one gets its own code
    assert _create_role(client, superadmin_token, name="Admin team", codes=[])["code"] == "admin_team"
    assert _create_role(client, superadmin_token, name="Admin!", codes=[])["code"] == "admin_role"
    assert client.post(ROLES, headers=auth(superadmin_token), json={"name": "Customer"}).status_code == 422   # built-in names are taken

    r = client.patch(f"{ROLES}/{role['id']}", headers=auth(superadmin_token), json={"name": "Purchasing", "description": None})
    assert r.status_code == 200 and r.json()["name"] == "Purchasing" and r.json()["code"] == "purchase"
    r = client.put(f"{ROLES}/{role['id']}/permissions", headers=auth(superadmin_token), json={"permission_codes": ["purchases.manage"]})
    assert r.status_code == 200 and [p["code"] for p in r.json()["permissions"]] == ["purchases.manage"]

    roles = client.get(ROLES, headers=auth(superadmin_token)).json()
    assert [r["code"] for r in roles][:3] == ["super_admin", "admin", "customer"]       # built-in first
    assert {r["code"] for r in roles if r["locked"]} == {"super_admin", "customer"}

    assert client.delete(f"{ROLES}/{role['id']}", headers=auth(superadmin_token)).status_code == 204
    actions = [a["action"] for a in client.get(f"{API}/admin/audit-logs?module=roles", headers=auth(superadmin_token)).json()["items"]]
    assert {"roles.created", "roles.updated", "roles.permissions_updated", "roles.deleted"} <= set(actions)


def test_built_in_roles_cannot_be_renamed_or_deleted_and_used_roles_stay(client, superadmin_token):
    roles = {r["code"]: r for r in client.get(ROLES, headers=auth(superadmin_token)).json()}
    for code in ("super_admin", "admin", "customer"):
        assert client.patch(f"{ROLES}/{roles[code]['id']}", headers=auth(superadmin_token), json={"name": "XY"}).status_code == 400
        assert client.delete(f"{ROLES}/{roles[code]['id']}", headers=auth(superadmin_token)).status_code == 400
    role = _create_role(client, superadmin_token)
    _buyer(client, superadmin_token, role)
    r = client.delete(f"{ROLES}/{role['id']}", headers=auth(superadmin_token))
    assert r.status_code == 409 and r.json()["code"] == "role_in_use" and "1 staff member still has" in r.json()["detail"]


def test_only_super_admin_manages_roles_and_staff_screen_gets_options(client, superadmin_token, admin_token, db):
    assert client.post(ROLES, headers=auth(admin_token), json={"name": "Sneaky"}).status_code == 403
    _create_role(client, superadmin_token)
    # the Staff screen (admins.manage) can list staff roles without roles.manage; customers never appear
    from tests.conftest import set_setting  # noqa: F401
    make_staff(db, email="hr@example.com")
    from app.models.user import Permission, Role
    from sqlalchemy import select
    admin = db.execute(select(Role).where(Role.code == "admin")).scalar_one()
    admin.permissions = admin.permissions + [db.execute(select(Permission).where(Permission.code == "admins.manage")).scalar_one()]
    db.commit()
    hr = login(client, "hr@example.com")["access_token"]
    opts = client.get(f"{ROLES}/options", headers=auth(hr)).json()
    assert [o["code"] for o in opts] == ["admin", "super_admin", "purchase"] or {o["code"] for o in opts} == {"admin", "super_admin", "purchase"}
    assert "customer" not in {o["code"] for o in opts}
    assert client.get(ROLES, headers=auth(hr)).status_code == 403
    # staff can't be given the Customer role or an unknown one
    for bad in ("customer", "nope"):
        r = client.post(f"{API}/admin/staff", headers=auth(superadmin_token),
                        json={"full_name": "X Y", "email": f"{bad}@example.com", "role": bad, "password": "Pass-word-1"})
        assert r.status_code == 422 and r.json()["errors"][0]["field"] == "role"


def test_purchase_role_does_the_whole_purchase_job_and_nothing_else(client, superadmin_token):
    role = _create_role(client, superadmin_token)
    t = _buyer(client, superadmin_token, role)
    me = client.get(f"{API}/auth/me", headers=auth(t)).json()
    assert me["role"] == "purchase" and me["role_name"] == "Purchase" and set(me["permissions"]) == set(PURCHASE)
    assert client.get(f"{API}/admin/ping", headers=auth(t)).status_code == 200                # counts as staff

    # catalogue: category, product (no purchase cost without products.view_cost), image
    cat = make_category(client, t, name="Rice")
    r = client.post(f"{API}/admin/products", headers=auth(t), json={
        "name": "Sona Masoori 5 kg", "category_id": cat["id"], "hsn_code": "1006", "gst_rate": "5", "price_includes_gst": True,
        "unit": "pcs", "status": "active", "variants": [{"sku": "SM-5", "sale_value": "450", "mrp": "499", "opening_stock": "0"}]})
    assert r.status_code == 201, r.text
    product = r.json()
    vid = product["variants"][0]["id"]
    buf = io.BytesIO(); Image.new("RGB", (600, 600), (200, 160, 60)).save(buf, "PNG")
    r = client.post(f"{API}/admin/products/{product['id']}/images", headers=auth(t), files={"files": ("rice.png", buf.getvalue(), "image/png")})
    assert r.status_code in (200, 201), r.text

    # supplier with a real GSTIN, purchase order, goods receipt, payment, stock adjustment
    r = client.post(f"{API}/admin/suppliers", headers=auth(t), json={"name": "Deccan Grains", "state_code": "29", "gstin": "29abcde1234f1zw"})
    assert r.status_code == 201, r.text
    supplier = r.json()
    assert supplier["gstin"] == "29ABCDE1234F1ZW"
    r = client.post(f"{API}/admin/purchase-orders", headers=auth(t), json={"supplier_id": supplier["id"],
                    "items": [{"variant_id": vid, "quantity": "10", "unit_cost": "380", "gst_rate": "5"}]})
    assert r.status_code == 201, r.text
    po = r.json()
    assert client.post(f"{API}/admin/purchase-orders/{po['id']}/place", headers=auth(t)).status_code == 200
    r = client.post(f"{API}/admin/purchase-orders/{po['id']}/receipts", headers=auth(t),
                    json={"items": [{"po_item_id": po["items"][0]["id"], "quantity": "10"}]})
    assert r.status_code == 201, r.text
    rid = r.json()["receipts"][-1]["id"]
    r = client.post(f"{API}/admin/purchase-orders/{po['id']}/receipts/{rid}/confirm", headers=auth(t), json={})
    assert r.status_code == 200, r.text
    inv = client.get(f"{API}/admin/inventory", headers=auth(t), params={"q": "SM-5"}).json()["items"][0]
    assert float(inv["quantity"]) == 10
    r = client.post(f"{API}/admin/supplier-payments", headers=auth(t),
                    json={"supplier_id": supplier["id"], "purchase_order_id": po["id"], "amount": "1000", "mode": "cash"})
    assert r.status_code == 201, r.text
    r = client.post(f"{API}/admin/inventory/adjustments", headers=auth(t),
                    json={"variant_id": vid, "direction": "out", "quantity": "1", "reason": "damaged", "note": "Torn bag"})
    assert r.status_code == 201, r.text

    # ...and nothing outside the role
    for path in ("/admin/orders", "/admin/customers", "/admin/settings", "/admin/staff", "/admin/reports/sales",
                 "/admin/memberships/plans", "/admin/coupons", "/admin/audit-logs", "/admin/roles"):
        assert client.get(f"{API}{path}", headers=auth(t)).status_code == 403, path
    assert client.get(f"{API}/cart", headers=auth(t)).status_code == 403                    # not a customer either


def test_permission_changes_apply_to_signed_in_custom_role_staff_at_once(client, superadmin_token):
    role = _create_role(client, superadmin_token, codes=["purchases.manage"])
    t = _buyer(client, superadmin_token, role)
    assert client.get(f"{API}/admin/orders", headers=auth(t)).status_code == 403
    client.put(f"{ROLES}/{role['id']}/permissions", headers=auth(superadmin_token), json={"permission_codes": ["purchases.manage", "orders.manage"]})
    assert client.get(f"{API}/admin/orders", headers=auth(t)).status_code == 200


def test_gstin_messages_say_exactly_what_is_wrong():
    assert gstin_problem("29ABCDE1234F1ff") == "The 14th character of a GSTIN is always Z (you have F)"
    assert "check digit" in gstin_problem("29ABCDE1234F1Z5")
    assert "exactly 15 characters (you entered 14)" in gstin_problem("29ABCDE1234F1Z")
    assert "state code" in gstin_problem("99ABCDE1234F1ZW")
    assert "PAN" in gstin_problem("29ABCD11234F1ZW")
    assert "13th" in gstin_problem("29ABCDE1234F0ZW")
    assert "letters and digits" in gstin_problem("29ABCDE-234F1ZW")
    assert gstin_problem("29abcde1234f1zw") is None and validate_gstin(" 29abcde1234f1zw ") == "29ABCDE1234F1ZW"


def test_supplier_form_returns_the_precise_gstin_message(client, superadmin_token):
    r = client.post(f"{API}/admin/suppliers", headers=auth(superadmin_token),
                    json={"name": "Test", "state_code": "29", "gstin": "29ABCDE1234F1ff"})
    assert r.status_code == 422 and "14th character" in r.text


def test_role_of_removed_staff_explains_why_it_stays(client, superadmin_token):
    role = _create_role(client, superadmin_token)
    _buyer(client, superadmin_token, role)
    staff = client.get(f"{API}/admin/staff", headers=auth(superadmin_token), params={"role": role["code"]}).json()["items"][0]
    assert client.delete(f"{API}/admin/staff/{staff['id']}", headers=auth(superadmin_token)).status_code in (200, 204)
    assert next(r for r in client.get(ROLES, headers=auth(superadmin_token)).json() if r["id"] == role["id"])["user_count"] == 0
    r = client.delete(f"{ROLES}/{role['id']}", headers=auth(superadmin_token))
    assert r.status_code == 409 and r.json()["code"] == "role_in_history"

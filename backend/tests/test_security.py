"""Phase 11 security sweep. Routes are enumerated from the app itself, so a new endpoint is checked automatically:
- anonymous callers get 401 on everything that isn't public;
- customers get 403 on every admin route; staff get 403 on customer-only routes;
- a staff member with no permissions gets 403 on every admin route except their own landing data;
- one customer can never read or change another customer's rows (404);
- hostile input (SQL, wildcards, markup, spreadsheet formulas, mass assignment) is harmless.
"""
import csv
import io
import re

import pytest
from sqlalchemy import func, select

from app.main import app
from app.models import Role, User
from tests.conftest import auth, login, make_staff, register
from tests.test_fulfilment import ask_return, deliver, partner
from tests.test_memberships import buy, make_plan
from tests.test_orders import ADDR, API, add, cust, fake_gateway, pay_online, place, shop  # noqa: F401

PUBLIC = re.compile(r"^/api/v1/(health|auth/(register|login|refresh|logout)$|store/|settings/public|pricing/quote|cart/guest|"
                    r"memberships/plans$|payments/webhook/|payments/fake-checkout)")
CUSTOMER_ONLY = re.compile(r"^/api/v1/(account/|cart|orders|checkout/|payments(?!/webhook|/fake-checkout)|coupons/mine|memberships/(me|purchase))")
STAFF_OPEN = {"/api/v1/admin/ping", "/api/v1/admin/dashboard"}      # any signed-in staff member


def routes():
    out = []
    for path, ops in app.openapi()["paths"].items():
        for method in ops:
            out.append((method.upper(), path))
    return out


def fill(path):
    path = re.sub(r"\{(kind)\}", "category", path)
    path = re.sub(r"\{(group|key|slug)\}", "x", path)
    return re.sub(r"\{[^}]+\}", "1", path)


def call(client, method, path, token=None):
    return client.request(method, fill(path), headers=auth(token) if token else {})


ADMIN_ROUTES = [r for r in routes() if r[1].startswith("/api/v1/admin")]
PRIVATE_ROUTES = [r for r in routes() if not PUBLIC.match(r[1])]


def test_route_lists_are_not_empty():
    assert len(ADMIN_ROUTES) > 120 and len(PRIVATE_ROUTES) > 170


@pytest.mark.parametrize("method,path", PRIVATE_ROUTES, ids=[f"{m} {p}" for m, p in PRIVATE_ROUTES])
def test_anonymous_gets_401(client, method, path):
    r = call(client, method, path)
    assert r.status_code == 401, (method, path, r.status_code, r.text[:200])
    assert r.json()["code"] in ("not_authenticated", "token_invalid", "unauthorized")


def test_every_admin_route_refuses_customers_and_permissionless_staff(client, customer_token, db, superadmin_token):
    staff = make_staff(db, "nobody@example.com")
    role = db.execute(select(Role).where(Role.code == "admin")).scalar_one()
    r = client.put(f"{API}/admin/roles/{role.id}/permissions", headers=auth(superadmin_token), json={"permission_codes": []})
    assert r.status_code == 200, r.text
    nobody = login(client, staff.email)["access_token"]
    bad = []
    for method, path in ADMIN_ROUTES:
        if call(client, method, path, customer_token).status_code != 403:
            bad.append(("customer", method, path))
        if path not in STAFF_OPEN and call(client, method, path, nobody).status_code != 403:
            bad.append(("no-permission staff", method, path))
    assert bad == []
    d = client.get(f"{API}/admin/dashboard", headers=auth(nobody)).json()
    assert d["tiles"] == [] and d["charts"] == {}                     # sees nothing without permissions


def test_customer_only_routes_refuse_staff(client, superadmin_token):
    bad = []
    for method, path in routes():
        if CUSTOMER_ONLY.match(path) and not PUBLIC.match(path):
            code = call(client, method, path, superadmin_token).status_code
            if code != 403:
                bad.append((method, path, code))
    assert bad == []


def test_customers_cannot_touch_each_others_data(client, shop, cust, superadmin_token, db):
    a = cust["token"]
    # Asha: an order (delivered, invoice, return), a pending membership, a notification
    p = partner(client, superadmin_token)
    add(client, a, shop["ghee"], "2")
    o = place(client, cust, "online")
    pay_online(client, cust, o)
    deliver(client, superadmin_token, o["id"], p["id"])
    ret = ask_return(client, a, o["id"], [{"order_item_id": o["items"][0]["id"], "quantity": "1"}])
    plan = make_plan(client, superadmin_token)
    m = buy(client, a, plan["id"])
    inv = client.get(f"{API}/account/invoices", headers=auth(a)).json()["items"][0]
    note = client.get(f"{API}/account/notifications", headers=auth(a)).json()["items"][0]
    add(client, a, shop["oil"], "1")
    o2 = place(client, cust, "online")
    # Ravi tries everything with Asha's ids
    b = register(client, "ravi@example.com", "9876500000", name="Ravi Kumar")["access_token"]
    rb = client.post(f"{API}/account/addresses", headers=auth(b), json={**ADDR, "phone": "9876500000"}).json()
    attempts = [
        ("GET", f"/account/addresses/{cust['address_id']}", None), ("PATCH", f"/account/addresses/{cust['address_id']}", {"city": "Mysuru"}),
        ("DELETE", f"/account/addresses/{cust['address_id']}", None), ("POST", f"/account/addresses/{cust['address_id']}/default", None),
        ("GET", f"/orders/{o['id']}", None), ("POST", f"/orders/{o2['id']}/cancel", {"reason": "Changed my mind"}), ("POST", f"/orders/{o2['id']}/pay", None),
        ("GET", f"/orders/{o['id']}/returnable", None),
        ("POST", f"/orders/{o['id']}/returns", {"items": [{"order_item_id": o["items"][0]["id"], "quantity": "1"}], "reason": "damaged"}),
        ("GET", f"/account/returns/{ret['id']}", None), ("POST", f"/account/returns/{ret['id']}/cancel", None),
        ("GET", f"/account/invoices/{inv['id']}/pdf", None), ("POST", f"/memberships/me/{m['id']}/cancel", None),
        ("POST", f"/payments/membership/{m['id']}", None),
    ]
    for method, path, body in attempts:
        r = client.request(method, f"{API}{path}", headers=auth(b), json=body)
        assert r.status_code == 404, (method, path, r.status_code, r.text[:200])
    # marking someone else's notification as read does nothing
    client.post(f"{API}/account/notifications/{note['id']}/read", headers=auth(b))
    assert client.get(f"{API}/account/notifications", headers=auth(a)).json()["unread"] >= 1
    assert all(n["read"] is False for n in client.get(f"{API}/account/notifications", headers=auth(a)).json()["items"] if n["id"] == note["id"])
    # an order can't be placed to someone else's address
    add(client, b, shop["ghee"], "1")
    q = client.get(f"{API}/cart", headers=auth(b), params={"address_id": rb["id"]}).json()["quote"]
    r = client.post(f"{API}/orders", headers=auth(b), json={"payment_method": "cod", "shipping_method": "delivery", "address_id": cust["address_id"],
                                                             "expected_total": q["totals"]["grand_total"]})
    assert r.status_code in (404, 422), r.text
    # lists only ever show their own rows
    for path in ("/orders", "/account/invoices", "/account/returns", "/payments", "/account/notifications", "/account/addresses"):
        body = client.get(f"{API}{path}", headers=auth(b)).json()
        items = body["items"] if isinstance(body, dict) else body
        assert all(str(i.get("id")) not in {str(o["id"]), str(inv["id"]), str(ret["id"])} or path == "/account/addresses" for i in items), path
    assert client.get(f"{API}/orders", headers=auth(b)).json()["items"] == []
    # nothing of Asha's changed
    assert client.get(f"{API}/orders/{o2['id']}", headers=auth(a)).json()["status"] == "pending"
    assert client.get(f"{API}/account/returns/{ret['id']}", headers=auth(a)).json()["status"] == "requested"


HOSTILE = ["' OR '1'='1", "1; DROP TABLE users; --", "%", "_", "\\", "\" OR \"\"=\"", "<script>alert(1)</script>", "../../etc/passwd", "😀" * 30]


@pytest.mark.parametrize("path,token", [
    ("/store/products", None), ("/store/search/suggest", None), ("/admin/orders", "admin"), ("/admin/customers", "admin"),
    ("/admin/products", "admin"), ("/admin/suppliers", "admin"), ("/admin/audit-logs", "admin"), ("/admin/invoices", "admin"),
    ("/admin/notifications/outbox", "admin"), ("/admin/coupons", "admin"), ("/admin/inventory", "admin"), ("/admin/staff", "admin"),
])
def test_hostile_search_text_is_harmless(client, superadmin_token, db, path, token):
    register(client)
    users_before = db.execute(select(func.count()).select_from(User)).scalar_one()
    for q in HOSTILE:
        r = client.get(f"{API}{path}", params={"q": q}, headers=auth(superadmin_token) if token else {})
        assert r.status_code in (200, 422), (path, q, r.status_code)
        if r.status_code == 200:
            body = r.json()
            items = body.get("items", body.get("products", [])) if isinstance(body, dict) else body
            assert items == [], (path, q, items[:1])
    assert db.execute(select(func.count()).select_from(User)).scalar_one() == users_before


def test_like_wildcards_are_literal(client, superadmin_token):
    register(client, "asha@example.com", "9876543210", name="Asha Rao")
    r = client.get(f"{API}/admin/customers", headers=auth(superadmin_token), params={"q": "%"}).json()
    assert r["items"] == []                                           # "%" doesn't match everyone
    r = client.get(f"{API}/admin/customers", headers=auth(superadmin_token), params={"q": "Asha"}).json()
    assert len(r["items"]) == 1


def test_mass_assignment_is_ignored(client, db, customer_token):
    r = client.post(f"{API}/auth/register", json={"full_name": "Eve", "email": "eve@example.com", "password": "Passw0rd!", "role": "super_admin",
                                                  "role_id": 1, "is_active": True, "token_version": 99})
    assert r.status_code in (201, 422)
    if r.status_code == 201:
        assert r.json()["user"]["role"] == "customer"
    a = client.post(f"{API}/account/addresses", headers=auth(customer_token), json={**ADDR, "user_id": 1, "id": 999}).json()
    other = make_staff(db, "victim@example.com")
    client.patch(f"{API}/account/addresses/{a['id']}", headers=auth(customer_token), json={"user_id": other.id})
    assert client.get(f"{API}/account/addresses/{a['id']}", headers=auth(customer_token)).status_code == 200


def test_markup_in_names_is_stored_as_text_and_pdfs_still_render(client, shop, superadmin_token):
    tok = register(client, "x@example.com", "9876500009", name="<b>Bold</b> & <script>x()</script>")["access_token"]
    a = client.post(f"{API}/account/addresses", headers=auth(tok), json={**ADDR, "phone": "9876500009", "full_name": "<i>Asha</i> & Co"}).json()
    c = {"token": tok, "address_id": a["id"]}
    add(client, tok, shop["ghee"], "1")
    o = place(client, c, "online")
    pay_online(client, c, o)
    p = partner(client, superadmin_token)
    deliver(client, superadmin_token, o["id"], p["id"])
    me = client.get(f"{API}/auth/me", headers=auth(tok)).json()
    assert me["full_name"] == "<b>Bold</b> & <script>x()</script>"     # stored as plain text (the UI escapes it)
    inv = client.get(f"{API}/account/invoices", headers=auth(tok)).json()["items"][0]
    pdf = client.get(f"{API}/account/invoices/{inv['id']}/pdf", headers=auth(tok))
    assert pdf.status_code == 200 and pdf.content.startswith(b"%PDF")
    rep = client.get(f"{API}/admin/reports/customers/export", headers=auth(superadmin_token), params={"format": "pdf"})
    assert rep.status_code == 200 and rep.content.startswith(b"%PDF")


def test_spreadsheet_formulas_in_names_are_neutralised(client, shop, superadmin_token):
    name = '=HYPERLINK("https://evil.example","Click")'
    tok = register(client, "f@example.com", "9876500008", name=name)["access_token"]
    a = client.post(f"{API}/account/addresses", headers=auth(tok), json={**ADDR, "phone": "9876500008"}).json()
    add(client, tok, shop["ghee"], "1")
    place(client, {"token": tok, "address_id": a["id"]})
    r = client.get(f"{API}/admin/reports/customers/export", headers=auth(superadmin_token), params={"format": "csv"})
    rows = list(csv.reader(io.StringIO(r.content.decode("utf-8-sig"))))
    cell = next(c for row in rows for c in row if "HYPERLINK" in c)
    assert cell == "'" + name                                          # Excel shows it as text, never runs it
    assert not any(c.startswith(("=", "+", "@")) for row in rows for c in row)
    import openpyxl  # noqa: PLC0415
    x = client.get(f"{API}/admin/reports/customers/export", headers=auth(superadmin_token), params={"format": "xlsx"})
    ws = openpyxl.load_workbook(io.BytesIO(x.content)).active
    vals = [c.value for row in ws.iter_rows() for c in row if isinstance(c.value, str) and "HYPERLINK" in c.value]
    assert vals == ["'" + name] and all(c.data_type != "f" for row in ws.iter_rows() for c in row)


def test_security_headers_and_no_server_details(client):
    r = client.get(f"{API}/health")
    assert r.headers.get("x-content-type-options") == "nosniff"
    assert r.headers.get("x-frame-options") in ("DENY", "SAMEORIGIN")
    assert "referrer-policy" in r.headers
    r = client.get(f"{API}/does-not-exist")
    assert r.status_code == 404 and "Traceback" not in r.text


def test_unexpected_errors_return_a_clean_json_500(monkeypatch, db):
    from fastapi.testclient import TestClient  # noqa: PLC0415

    from app.services import storefront_service  # noqa: PLC0415

    def boom(*a, **k):
        raise RuntimeError("database password is hunter2")

    monkeypatch.setattr(storefront_service, "categories_tree", boom)
    with TestClient(app, raise_server_exceptions=False) as c:
        r = c.get(f"{API}/store/categories")
    assert r.status_code == 500
    assert r.json() == {"detail": "Something went wrong on our side. Please try again.", "code": "internal_error"}
    assert "hunter2" not in r.text

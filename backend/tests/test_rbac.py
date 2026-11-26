from sqlalchemy import func, select

from app.models import AuditLog
from tests.conftest import auth, login, make_staff

ADDR = {"full_name": "Asha Rao", "phone": "9876543210", "line1": "12 MG Road", "city": "Bengaluru",
        "state": "Karnataka", "state_code": "29", "pincode": "560001"}


def _roles(client, token):
    return client.get("/api/v1/admin/roles", headers=auth(token))


def test_customer_blocked_from_admin_apis(client, customer_token):
    assert client.get("/api/v1/admin/ping", headers=auth(customer_token)).status_code == 403
    assert _roles(client, customer_token).status_code == 403
    assert client.get("/api/v1/admin/permissions", headers=auth(customer_token)).status_code == 403
    assert client.put("/api/v1/admin/roles/2/permissions", headers=auth(customer_token),
                      json={"permission_codes": ["roles.manage"]}).status_code == 403


def test_anonymous_blocked_from_admin_apis(client):
    assert client.get("/api/v1/admin/ping").status_code == 401
    assert client.get("/api/v1/admin/roles").status_code == 401


def test_admin_has_staff_access_but_not_superadmin_permissions(client, admin_token):
    r = client.get("/api/v1/admin/ping", headers=auth(admin_token))
    assert r.status_code == 200 and r.json()["role"] == "admin"
    assert _roles(client, admin_token).status_code == 403


def test_superadmin_lists_roles_and_permissions(client, superadmin_token):
    roles = _roles(client, superadmin_token).json()
    assert [r["code"] for r in roles] == ["super_admin", "admin", "customer"]
    su = roles[0]
    perms = client.get("/api/v1/admin/permissions", headers=auth(superadmin_token)).json()
    assert len(su["permissions"]) == len(perms) == 21
    assert roles[2]["permissions"] == []


def test_superadmin_grants_and_revokes_admin_permission_live(client, db, superadmin_token, admin_token):
    admin_role = next(r for r in _roles(client, superadmin_token).json() if r["code"] == "admin")
    current = [p["code"] for p in admin_role["permissions"]]

    r = client.put(f"/api/v1/admin/roles/{admin_role['id']}/permissions", headers=auth(superadmin_token),
                   json={"permission_codes": current + ["roles.manage"]})
    assert r.status_code == 200
    assert _roles(client, admin_token).status_code == 200  # same token, new permission applies immediately

    r = client.put(f"/api/v1/admin/roles/{admin_role['id']}/permissions", headers=auth(superadmin_token),
                   json={"permission_codes": current})
    assert r.status_code == 200
    assert _roles(client, admin_token).status_code == 403
    assert db.execute(select(func.count()).select_from(AuditLog)
                      .where(AuditLog.action == "roles.permissions_updated")).scalar() == 2


def test_role_permission_guards(client, superadmin_token):
    roles = {r["code"]: r["id"] for r in _roles(client, superadmin_token).json()}
    url = "/api/v1/admin/roles/{}/permissions"
    r = client.put(url.format(roles["super_admin"]), headers=auth(superadmin_token), json={"permission_codes": []})
    assert r.status_code == 400 and r.json()["code"] == "role_locked"
    r = client.put(url.format(roles["customer"]), headers=auth(superadmin_token), json={"permission_codes": ["orders.manage"]})
    assert r.status_code == 400
    r = client.put(url.format(roles["admin"]), headers=auth(superadmin_token), json={"permission_codes": ["made.up"]})
    assert r.status_code == 422 and r.json()["code"] == "unknown_permission"
    r = client.put(url.format(99999), headers=auth(superadmin_token), json={"permission_codes": []})
    assert r.status_code == 404


def test_staff_cannot_use_customer_only_endpoints(client, admin_token):
    assert client.get("/api/v1/account/addresses", headers=auth(admin_token)).status_code == 403
    assert client.post("/api/v1/account/addresses", headers=auth(admin_token), json=ADDR).status_code == 403


def test_deactivated_admin_token_stops_working(client, db):
    u = make_staff(db, email="temp@example.com")
    token = login(client, "temp@example.com")["access_token"]
    assert client.get("/api/v1/admin/ping", headers=auth(token)).status_code == 200
    u.is_active = False
    db.commit()
    assert client.get("/api/v1/admin/ping", headers=auth(token)).status_code == 401

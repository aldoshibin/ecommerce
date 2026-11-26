import pytest
from sqlalchemy import func, select

from app.models import AuditLog, User
from tests.conftest import PASSWORD, auth, login, make_staff, register

URL = "/api/v1/admin/staff"
NEW = {"full_name": "Kiran Shah", "email": "Kiran@Example.com", "phone": "9000000001", "role": "admin", "password": "Staff1234"}


def _create(client, token, **over):
    r = client.post(URL, headers=auth(token), json={**NEW, **over})
    assert r.status_code == 201, r.text
    return r.json()


def test_superadmin_creates_admin_who_can_log_in(client, superadmin_token, db):
    s = _create(client, superadmin_token)
    assert s["email"] == "kiran@example.com" and s["role"] == "admin" and s["is_active"] is True
    assert "password" not in str(s)
    body = login(client, "kiran@example.com", "Staff1234")
    assert body["user"]["role"] == "admin"
    assert db.execute(select(func.count()).select_from(AuditLog).where(AuditLog.action == "staff.created")).scalar() == 1


def test_create_validation_and_duplicates(client, superadmin_token):
    _create(client, superadmin_token)
    r = client.post(URL, headers=auth(superadmin_token), json={**NEW, "phone": None})
    assert r.status_code == 409 and r.json()["code"] == "email_taken"
    r = client.post(URL, headers=auth(superadmin_token), json={**NEW, "email": "x@example.com"})
    assert r.status_code == 409 and r.json()["code"] == "phone_taken"
    r = client.post(URL, headers=auth(superadmin_token), json={**NEW, "email": "y@example.com", "phone": None, "role": "customer"})
    assert r.status_code == 422
    r = client.post(URL, headers=auth(superadmin_token), json={**NEW, "email": "z@example.com", "phone": None, "password": "weak"})
    assert r.status_code == 422


def test_admin_without_permission_is_forbidden(client, admin_token, customer_token):
    for token in (admin_token, customer_token):
        assert client.get(URL, headers=auth(token)).status_code == 403
        assert client.post(URL, headers=auth(token), json=NEW).status_code == 403


def test_list_search_filter_sort_and_paginate(client, superadmin_token):
    for i in range(5):
        _create(client, superadmin_token, full_name=f"Staff {chr(65 + i)}", email=f"s{i}@example.com", phone=f"900000001{i}")
    _create(client, superadmin_token, full_name="Zara Root", email="zara@example.com", phone=None, role="super_admin")

    r = client.get(URL, headers=auth(superadmin_token), params={"page_size": 2, "page": 1, "sort": "name"}).json()
    assert r["total"] == 7 and r["pages"] == 4 and len(r["items"]) == 2  # 6 + seeded super admin
    assert [x["full_name"] for x in r["items"]] == ["Staff A", "Staff B"]

    r = client.get(URL, headers=auth(superadmin_token), params={"role": "super_admin"}).json()
    assert {x["email"] for x in r["items"]} == {"root@example.com", "zara@example.com"}

    r = client.get(URL, headers=auth(superadmin_token), params={"q": "s3@exa"}).json()
    assert [x["email"] for x in r["items"]] == ["s3@example.com"]

    r = client.get(URL, headers=auth(superadmin_token), params={"q": "%"}).json()  # wildcard is literal
    assert r["total"] == 0

    assert client.get(URL, headers=auth(superadmin_token), params={"page_size": 500}).status_code == 422


def test_customers_never_appear_in_staff_list(client, superadmin_token, customer_token):
    emails = {x["email"] for x in client.get(URL, headers=auth(superadmin_token)).json()["items"]}
    assert "asha@example.com" not in emails
    cust_id = client.get("/api/v1/auth/me", headers=auth(customer_token)).json()["id"]
    assert client.get(f"{URL}/{cust_id}", headers=auth(superadmin_token)).status_code == 404
    assert client.patch(f"{URL}/{cust_id}", headers=auth(superadmin_token), json={"role": "admin"}).status_code == 404


def test_deactivate_and_role_change_revoke_sessions(client, superadmin_token):
    s = _create(client, superadmin_token)
    token = login(client, "kiran@example.com", "Staff1234")["access_token"]
    assert client.get("/api/v1/admin/ping", headers=auth(token)).status_code == 200

    r = client.patch(f"{URL}/{s['id']}", headers=auth(superadmin_token), json={"is_active": False})
    assert r.status_code == 200 and r.json()["is_active"] is False
    assert client.get("/api/v1/admin/ping", headers=auth(token)).status_code == 401
    assert client.post("/api/v1/auth/login", json={"email": "kiran@example.com", "password": "Staff1234"}).status_code == 401

    client.patch(f"{URL}/{s['id']}", headers=auth(superadmin_token), json={"is_active": True})
    token = login(client, "kiran@example.com", "Staff1234")["access_token"]
    r = client.patch(f"{URL}/{s['id']}", headers=auth(superadmin_token), json={"role": "super_admin", "full_name": "Kiran S"})
    assert r.json()["role"] == "super_admin" and r.json()["full_name"] == "Kiran S"
    assert client.get("/api/v1/admin/ping", headers=auth(token)).status_code == 401  # must sign in again
    assert login(client, "kiran@example.com", "Staff1234")["user"]["role"] == "super_admin"


def test_cannot_lock_yourself_out(client, superadmin_token):
    me = client.get("/api/v1/auth/me", headers=auth(superadmin_token)).json()
    for body in ({"is_active": False}, {"role": "admin"}):
        r = client.patch(f"{URL}/{me['id']}", headers=auth(superadmin_token), json=body)
        assert r.status_code == 400 and r.json()["code"] == "self_lockout"
    assert client.delete(f"{URL}/{me['id']}", headers=auth(superadmin_token)).json()["code"] == "self_lockout"
    # editing own name is fine
    assert client.patch(f"{URL}/{me['id']}", headers=auth(superadmin_token), json={"full_name": "Root User"}).status_code == 200


def test_super_admin_can_be_deactivated_only_while_another_remains(client, superadmin_token):
    # The service also refuses to remove the last active Super Admin (code "last_super_admin");
    # through the API that case always surfaces first as self_lockout, since only an active
    # Super Admin can act on Super Admins.
    other = _create(client, superadmin_token, email="second@example.com", phone=None, role="super_admin")
    token2 = login(client, "second@example.com", "Staff1234")["access_token"]
    me = client.get("/api/v1/auth/me", headers=auth(superadmin_token)).json()
    # second super admin may deactivate the first while two are active...
    assert client.patch(f"{URL}/{me['id']}", headers=auth(token2), json={"is_active": False}).status_code == 200
    # ...but now only one remains, so it can't be removed by anyone
    assert other["id"]
    r = client.patch(f"{URL}/{other['id']}", headers=auth(token2), json={"is_active": False})
    assert r.status_code == 400 and r.json()["code"] in ("self_lockout", "last_super_admin")


def test_delegated_admin_cannot_manage_super_admins(client, superadmin_token, db):
    roles = {r["code"]: r for r in client.get("/api/v1/admin/roles", headers=auth(superadmin_token)).json()}
    codes = [p["code"] for p in roles["admin"]["permissions"]] + ["admins.manage"]
    client.put(f"/api/v1/admin/roles/{roles['admin']['id']}/permissions", headers=auth(superadmin_token), json={"permission_codes": codes})
    make_staff(db, email="lead@example.com")
    lead = login(client, "lead@example.com")["access_token"]

    assert client.post(URL, headers=auth(lead), json={**NEW, "role": "super_admin"}).status_code == 403
    created = client.post(URL, headers=auth(lead), json=NEW)
    assert created.status_code == 201  # admins are fine
    root_id = client.get("/api/v1/auth/me", headers=auth(superadmin_token)).json()["id"]
    assert client.patch(f"{URL}/{root_id}", headers=auth(lead), json={"is_active": False}).status_code == 403
    assert client.post(f"{URL}/{root_id}/reset-password", headers=auth(lead), json={"new_password": "Hijack123"}).status_code == 403
    assert client.delete(f"{URL}/{root_id}", headers=auth(lead)).status_code == 403
    r = client.patch(f"{URL}/{created.json()['id']}", headers=auth(lead), json={"role": "super_admin"})
    assert r.status_code == 403


def test_reset_password_signs_user_out(client, superadmin_token):
    s = _create(client, superadmin_token)
    token = login(client, "kiran@example.com", "Staff1234")["access_token"]
    r = client.post(f"{URL}/{s['id']}/reset-password", headers=auth(superadmin_token), json={"new_password": "Fresh1234"})
    assert r.status_code == 200
    assert client.get("/api/v1/auth/me", headers=auth(token)).status_code == 401
    login(client, "kiran@example.com", "Fresh1234")
    assert client.post(f"{URL}/{s['id']}/reset-password", headers=auth(superadmin_token), json={"new_password": "short"}).status_code == 422


def test_delete_is_soft_and_frees_email(client, superadmin_token, db):
    s = _create(client, superadmin_token)
    assert client.delete(f"{URL}/{s['id']}", headers=auth(superadmin_token)).status_code == 204
    assert client.get(f"{URL}/{s['id']}", headers=auth(superadmin_token)).status_code == 404
    row = db.get(User, s["id"])
    assert row is not None and row.deleted_at is not None and row.is_active is False
    assert client.post("/api/v1/auth/login", json={"email": "kiran@example.com", "password": "Staff1234"}).status_code == 401
    _create(client, superadmin_token)  # same email & phone can be reused


@pytest.mark.parametrize("missing", ["full_name", "email", "password"])
def test_create_requires_fields(client, superadmin_token, missing):
    body = {k: v for k, v in NEW.items() if k != missing}
    r = client.post(URL, headers=auth(superadmin_token), json=body)
    assert r.status_code == 422 and missing in [e["field"] for e in r.json()["errors"]]


def test_register_customer_not_affected(client):
    assert register(client)["user"]["role"] == "customer"


def test_password_for_staff_never_returned(client, superadmin_token):
    _create(client, superadmin_token)
    text = client.get(URL, headers=auth(superadmin_token)).text
    assert "password" not in text and "$2b$" not in text and PASSWORD not in text

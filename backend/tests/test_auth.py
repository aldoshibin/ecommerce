from datetime import datetime, timedelta, timezone

import jwt
import pytest
from sqlalchemy import func, select

from app.core.config import settings
from app.models import AuditLog, RefreshToken, User
from tests.conftest import PASSWORD, auth, login, make_staff, register, set_setting

REFRESH_COOKIE = settings.REFRESH_COOKIE_NAME


# ------------------------------------------------------------ registration
def test_register_creates_customer_and_returns_tokens(client, db):
    r = client.post("/api/v1/auth/register", json={
        "full_name": "  Asha   Rao ", "email": "Asha@Example.com", "phone": "+91 98765-43210", "password": PASSWORD})
    assert r.status_code == 201
    body = r.json()
    assert body["token_type"] == "bearer" and body["access_token"]
    assert body["user"]["role"] == "customer"
    assert body["user"]["email"] == "asha@example.com"
    assert body["user"]["phone"] == "9876543210"
    assert body["user"]["full_name"] == "Asha Rao"
    assert body["user"]["permissions"] == []
    assert "password" not in r.text and "password_hash" not in r.text

    set_cookie = r.headers["set-cookie"]
    assert f"{REFRESH_COOKIE}=" in set_cookie and "HttpOnly" in set_cookie and "Path=/api/v1/auth" in set_cookie

    user = db.execute(select(User).where(User.email == "asha@example.com")).scalar_one()
    assert user.password_hash.startswith("$2") and PASSWORD not in user.password_hash
    assert db.execute(select(AuditLog).where(AuditLog.action == "auth.register", AuditLog.user_id == user.id)).scalar_one()


def test_register_cannot_escalate_role(client):
    r = client.post("/api/v1/auth/register", json={
        "full_name": "Eve", "email": "eve@example.com", "password": PASSWORD, "role": "super_admin", "role_id": 1})
    assert r.status_code == 201
    assert r.json()["user"]["role"] == "customer"


def test_register_duplicate_email_is_case_insensitive(client):
    register(client)
    r = client.post("/api/v1/auth/register", json={"full_name": "Other", "email": "ASHA@example.com", "password": PASSWORD})
    assert r.status_code == 409 and r.json()["code"] == "email_taken"


def test_register_duplicate_phone(client):
    register(client)
    r = client.post("/api/v1/auth/register", json={
        "full_name": "Other", "email": "other@example.com", "phone": "09876543210", "password": PASSWORD})
    assert r.status_code == 409 and r.json()["code"] == "phone_taken"


@pytest.mark.parametrize("payload,field", [
    ({"full_name": "A", "email": "a@example.com", "password": PASSWORD}, "full_name"),
    ({"full_name": "Asha", "email": "not-an-email", "password": PASSWORD}, "email"),
    ({"full_name": "Asha", "email": "a@example.com", "password": "short1"}, "password"),
    ({"full_name": "Asha", "email": "a@example.com", "password": "onlyletters"}, "password"),
    ({"full_name": "Asha", "email": "a@example.com", "password": "12345678"}, "password"),
    ({"full_name": "Asha", "email": "a@example.com", "phone": "12345", "password": PASSWORD}, "phone"),
    ({"full_name": "Asha", "email": "a@example.com", "phone": "5876543210", "password": PASSWORD}, "phone"),
    ({"email": "a@example.com", "password": PASSWORD}, "full_name"),
])
def test_register_validation_errors(client, payload, field):
    r = client.post("/api/v1/auth/register", json=payload)
    assert r.status_code == 422
    body = r.json()
    assert body["code"] == "validation_error"
    assert field in [e["field"] for e in body["errors"]]


def test_register_respects_registration_setting(client, db):
    set_setting(db, "registration", "enabled", "false")
    r = client.post("/api/v1/auth/register", json={"full_name": "Asha", "email": "a@example.com", "password": PASSWORD})
    assert r.status_code == 403 and r.json()["code"] == "registration_disabled"


# ------------------------------------------------------------ login
def test_login_success_updates_last_login(client, db):
    register(client)
    body = login(client, "ASHA@example.com")
    assert body["user"]["last_login_at"] is not None
    assert db.execute(select(func.count()).select_from(AuditLog).where(AuditLog.action == "auth.login")).scalar() == 1


def test_login_wrong_password_and_unknown_email_look_identical(client, db):
    register(client)
    r1 = client.post("/api/v1/auth/login", json={"email": "asha@example.com", "password": "Wrong1234"})
    r2 = client.post("/api/v1/auth/login", json={"email": "nobody@example.com", "password": "Wrong1234"})
    assert r1.status_code == r2.status_code == 401
    assert r1.json() == r2.json() == {"detail": "Invalid email or password", "code": "invalid_credentials"}
    assert db.execute(select(func.count()).select_from(AuditLog).where(AuditLog.action == "auth.login_failed")).scalar() == 1


def test_inactive_user_cannot_login(client, db):
    register(client)
    u = db.execute(select(User).where(User.email == "asha@example.com")).scalar_one()
    u.is_active = False
    db.commit()
    r = client.post("/api/v1/auth/login", json={"email": "asha@example.com", "password": PASSWORD})
    assert r.status_code == 401 and r.json()["code"] == "account_inactive"


def test_soft_deleted_user_cannot_login(client, db):
    register(client)
    u = db.execute(select(User).where(User.email == "asha@example.com")).scalar_one()
    u.deleted_at = datetime.now()
    db.commit()
    r = client.post("/api/v1/auth/login", json={"email": "asha@example.com", "password": PASSWORD})
    assert r.status_code == 401


def test_staff_login_returns_role_and_permissions(client, db):
    make_staff(db)
    body = login(client, "admin@example.com")
    assert body["user"]["role"] == "admin"
    assert "products.manage" in body["user"]["permissions"]
    assert "products.view_cost" not in body["user"]["permissions"]


# ------------------------------------------------------------ access tokens
def test_me_requires_valid_token(client, customer_token):
    assert client.get("/api/v1/auth/me", headers=auth(customer_token)).json()["email"] == "asha@example.com"
    assert client.get("/api/v1/auth/me").status_code == 401
    assert client.get("/api/v1/auth/me", headers=auth("garbage")).status_code == 401
    assert client.get("/api/v1/auth/me", headers={"Authorization": f"Basic {customer_token}"}).status_code == 401


def test_tampered_token_rejected(client, customer_token):
    payload = jwt.decode(customer_token, options={"verify_signature": False})
    payload["role"] = "super_admin"
    forged = jwt.encode(payload, "wrong-secret-wrong-secret-wrong-secret!!", algorithm="HS256")
    assert client.get("/api/v1/auth/me", headers=auth(forged)).status_code == 401


def test_alg_none_token_rejected(client, customer_token):
    payload = jwt.decode(customer_token, options={"verify_signature": False})
    forged = jwt.encode(payload, None, algorithm="none")
    assert client.get("/api/v1/auth/me", headers=auth(forged)).status_code == 401


def test_expired_token_rejected(client, customer_token):
    payload = jwt.decode(customer_token, options={"verify_signature": False})
    payload["exp"] = datetime.now(timezone.utc) - timedelta(seconds=5)
    expired = jwt.encode(payload, settings.JWT_SECRET_KEY, algorithm="HS256")
    r = client.get("/api/v1/auth/me", headers=auth(expired))
    assert r.status_code == 401 and r.json()["detail"] == "Token expired"


def test_refresh_token_cannot_be_used_as_access_token(client):
    register(client)
    refresh = client.cookies.get(REFRESH_COOKIE)
    assert client.get("/api/v1/auth/me", headers=auth(refresh)).status_code == 401


# ------------------------------------------------------------ refresh rotation
def test_refresh_rotates_cookie_and_returns_new_access_token(client, db):
    register(client)
    old = client.cookies.get(REFRESH_COOKIE)
    r = client.post("/api/v1/auth/refresh")
    assert r.status_code == 200 and r.json()["access_token"]
    new = client.cookies.get(REFRESH_COOKIE)
    assert new and new != old
    assert client.get("/api/v1/auth/me", headers=auth(r.json()["access_token"])).status_code == 200
    rows = db.execute(select(RefreshToken)).scalars().all()
    assert len(rows) == 2 and sum(1 for t in rows if t.revoked_at is None) == 1
    assert len({t.family_id for t in rows}) == 1


def test_refresh_token_reuse_revokes_whole_family(client):
    register(client)
    stolen = client.cookies.get(REFRESH_COOKIE)
    assert client.post("/api/v1/auth/refresh").status_code == 200  # legit rotation
    current = client.cookies.get(REFRESH_COOKIE)

    client.cookies.clear()
    r = client.post("/api/v1/auth/refresh", json={"refresh_token": stolen})  # attacker replays old token
    assert r.status_code == 401 and r.json()["code"] == "refresh_reused"

    r = client.post("/api/v1/auth/refresh", json={"refresh_token": current})  # legit token also dead now
    assert r.status_code == 401


def test_refresh_via_body_for_native_clients(client):
    register(client)
    token = client.cookies.get(REFRESH_COOKIE)
    client.cookies.clear()
    assert client.post("/api/v1/auth/refresh", json={"refresh_token": token}).status_code == 200


def test_refresh_without_token_or_with_garbage(client):
    assert client.post("/api/v1/auth/refresh").json()["code"] == "refresh_missing"
    assert client.post("/api/v1/auth/refresh", json={"refresh_token": "abc"}).status_code == 401


def test_refresh_rejected_for_deactivated_user(client, db):
    register(client)
    db.execute(User.__table__.update().values(is_active=False))
    db.commit()
    assert client.post("/api/v1/auth/refresh").status_code == 401


# ------------------------------------------------------------ logout
def test_logout_revokes_refresh_and_clears_cookie(client):
    register(client)
    token = client.cookies.get(REFRESH_COOKIE)
    r = client.post("/api/v1/auth/logout")
    assert r.status_code == 200
    assert client.cookies.get(REFRESH_COOKIE) is None
    assert client.post("/api/v1/auth/refresh", json={"refresh_token": token}).status_code == 401


def test_logout_all_invalidates_existing_access_tokens(client):
    access = register(client)["access_token"]
    other_device = login(client, "asha@example.com")["access_token"]
    assert client.post("/api/v1/auth/logout-all", headers=auth(access)).status_code == 200
    for t in (access, other_device):
        r = client.get("/api/v1/auth/me", headers=auth(t))
        assert r.status_code == 401 and r.json()["code"] == "token_revoked"


# ------------------------------------------------------------ change password
def test_change_password_flow(client):
    access = register(client)["access_token"]
    r = client.post("/api/v1/auth/change-password", headers=auth(access),
                    json={"current_password": "Wrong1234", "new_password": "NewPass456"})
    assert r.status_code == 400 and r.json()["code"] == "invalid_password"

    r = client.post("/api/v1/auth/change-password", headers=auth(access),
                    json={"current_password": PASSWORD, "new_password": PASSWORD})
    assert r.status_code == 400 and r.json()["code"] == "password_reused"

    r = client.post("/api/v1/auth/change-password", headers=auth(access),
                    json={"current_password": PASSWORD, "new_password": "weak"})
    assert r.status_code == 422

    r = client.post("/api/v1/auth/change-password", headers=auth(access),
                    json={"current_password": PASSWORD, "new_password": "NewPass456"})
    assert r.status_code == 200
    assert client.get("/api/v1/auth/me", headers=auth(access)).status_code == 401  # old token dead
    assert client.get("/api/v1/auth/me", headers=auth(r.json()["access_token"])).status_code == 200
    assert client.post("/api/v1/auth/login", json={"email": "asha@example.com", "password": PASSWORD}).status_code == 401
    login(client, "asha@example.com", "NewPass456")

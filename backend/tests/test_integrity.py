"""Database relationships, delete policies, transaction rollback and rate limiting."""

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select, text
from sqlalchemy.exc import IntegrityError

from app.core.rate_limit import limiter
from app.main import app
from app.models import AuditLog, RefreshToken, Role, User, UserAddress
from app.services import auth_service
from tests.conftest import PASSWORD, auth, register

ADDR = {"full_name": "Asha Rao", "phone": "9876543210", "line1": "12 MG Road", "city": "Bengaluru",
        "state": "Karnataka", "state_code": "29", "pincode": "560001"}


def test_role_with_users_cannot_be_deleted(client, db):
    register(client)
    with pytest.raises(IntegrityError):
        db.execute(text("DELETE FROM roles WHERE code='customer'"))
    db.rollback()


def test_deleting_user_cascades_children_and_nulls_audit(client, db):
    token = register(client)["access_token"]
    client.post("/api/v1/account/addresses", headers=auth(token), json=ADDR)
    uid = db.execute(select(User.id).where(User.email == "asha@example.com")).scalar_one()
    assert db.execute(select(func.count()).select_from(UserAddress).where(UserAddress.user_id == uid)).scalar() == 1

    db.execute(text("DELETE FROM users WHERE id=:id"), {"id": uid})
    db.commit()
    assert db.execute(select(func.count()).select_from(UserAddress).where(UserAddress.user_id == uid)).scalar() == 0
    assert db.execute(select(func.count()).select_from(RefreshToken).where(RefreshToken.user_id == uid)).scalar() == 0
    logs = db.execute(select(AuditLog).where(AuditLog.action == "auth.register")).scalars().all()
    assert logs and all(log.user_id is None for log in logs)  # history kept, link nulled


def test_address_fk_rejects_unknown_user(db):
    with pytest.raises(IntegrityError):
        db.execute(text("INSERT INTO user_addresses (user_id, full_name, phone, line1, city, state, state_code, pincode, country, is_default, created_at, updated_at) "
                        "VALUES (999999,'x','9876543210','line','c','s','29','560001','IN',0,NOW(),NOW())"))
    db.rollback()


def test_registration_rolls_back_when_a_later_step_fails(monkeypatch, db):
    def boom(*a, **k):
        raise RuntimeError("token service down")

    monkeypatch.setattr(auth_service, "issue_tokens", boom)
    with TestClient(app, raise_server_exceptions=False) as c:
        r = c.post("/api/v1/auth/register", json={"full_name": "Asha", "email": "rollback@example.com", "password": PASSWORD})
    assert r.status_code == 500
    db.expire_all()
    assert db.execute(select(func.count()).select_from(User).where(User.email == "rollback@example.com")).scalar() == 0
    assert db.execute(select(func.count()).select_from(AuditLog).where(AuditLog.action == "auth.register")).scalar() == 0


def test_login_rate_limit(client):
    limiter.enabled = True
    limiter.reset()
    try:
        codes = [client.post("/api/v1/auth/login", json={"email": "x@example.com", "password": "Wrong1234"}).status_code
                 for _ in range(11)]
        assert codes[:10] == [401] * 10
        assert codes[10] == 429
    finally:
        limiter.reset()
        limiter.enabled = False


def test_sql_injection_attempt_is_harmless(client, db):
    r = client.post("/api/v1/auth/login", json={"email": "a@b.com' OR '1'='1", "password": "x"})
    assert r.status_code == 422  # rejected by validation
    r = client.post("/api/v1/auth/login", json={"email": "admin@example.com", "password": "' OR '1'='1"})
    assert r.status_code == 401
    assert db.execute(select(func.count()).select_from(Role)).scalar() == 3

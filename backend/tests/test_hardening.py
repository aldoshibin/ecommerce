"""Phase 12 security hardening: production start-up guards, response headers, per-account login lockout,
JSON 429s, and switching off the API docs."""
from datetime import timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import update

from app.core.config import Settings, production_problems, settings
from app.core.rate_limit import limiter
from app.models.base import utcnow
from app.models.system import AuditLog
from tests.conftest import PASSWORD, register

API = "/api/v1"
SAFE = dict(ENVIRONMENT="production", JWT_SECRET_KEY="x" * 48, PAYMENT_GATEWAY="razorpay", RAZORPAY_KEY_ID="rzp_live_a",
            RAZORPAY_KEY_SECRET="s", RAZORPAY_WEBHOOK_SECRET="w", COOKIE_SECURE=True, CORS_ORIGINS=["https://shop.example.in"],
            PUBLIC_SITE_URL="https://shop.example.in", DATABASE_URL="mysql+pymysql://shop:Str0ng-and-l0ng@db:3306/shop")


def test_production_settings_must_be_safe():
    assert production_problems(Settings(**SAFE)) == []
    assert production_problems(Settings(**{**SAFE, "ENVIRONMENT": "development", "COOKIE_SECURE": False})) == []   # dev is free
    cases = {
        "JWT_SECRET_KEY": ("change-me", "JWT_SECRET_KEY"), "PAYMENT_GATEWAY": ("fake", "PAYMENT_GATEWAY"),
        "RAZORPAY_WEBHOOK_SECRET": ("", "RAZORPAY_"), "COOKIE_SECURE": (False, "COOKIE_SECURE"),
        "CORS_ORIGINS": (["*"], "CORS_ORIGINS"), "PUBLIC_SITE_URL": ("http://shop.example.in", "PUBLIC_SITE_URL"),
        "DATABASE_URL": ("mysql+pymysql://ecom:ecom_pass@db/ecom", "DATABASE_URL"),
    }
    for key, (value, expect) in cases.items():
        problems = production_problems(Settings(**{**SAFE, key: value}))
        assert len(problems) == 1 and problems[0].startswith(expect), (key, problems)
    for origins in (["http://shop.example.in"], ["https://shop.example.in", "http://localhost:3000"], []):
        assert any("CORS_ORIGINS" in p for p in production_problems(Settings(**{**SAFE, "CORS_ORIGINS": origins}))), origins


def test_security_and_cache_headers(client, monkeypatch):
    r = client.get(f"{API}/health")
    assert r.headers["cache-control"] == "no-store"                     # personal API data is never cached by proxies
    assert r.headers["permissions-policy"].startswith("camera=()")
    assert "strict-transport-security" not in r.headers                 # not on plain-HTTP development
    monkeypatch.setattr(settings, "ENVIRONMENT", "production")
    assert client.get(f"{API}/health").headers["strict-transport-security"].startswith("max-age=31536000")


def test_uploaded_files_are_cached_long_and_cannot_run_scripts(client, superadmin_token):
    from tests.conftest import auth, make_category, make_product  # noqa: PLC0415
    from tests.test_product_images import png  # noqa: PLC0415
    cat = make_category(client, superadmin_token)
    p = make_product(client, superadmin_token, cat["id"])
    img = client.post(f"{API}/admin/products/{p['id']}/images", headers=auth(superadmin_token),
                      files=[("files", ("a.png", png(), "image/png"))]).json()["images"][0]
    r = client.get(img["url"].replace("http://testserver", ""))
    assert r.status_code == 200 and r.headers["content-type"] == "image/webp"
    assert r.headers["cache-control"] == "public, max-age=31536000, immutable"
    assert r.headers["content-security-policy"].startswith("default-src 'none'")
    assert r.headers["x-content-type-options"] == "nosniff"


def test_account_locks_after_repeated_wrong_passwords(client, db):
    register(client, "asha@example.com")
    for _ in range(settings.LOGIN_MAX_FAILURES):
        assert client.post(f"{API}/auth/login", json={"email": "asha@example.com", "password": "Wrong-123"}).status_code == 401
    r = client.post(f"{API}/auth/login", json={"email": "asha@example.com", "password": PASSWORD})   # even the right password
    assert r.status_code == 429 and r.json()["code"] == "account_locked"
    assert "15 minutes" in r.json()["detail"]
    # other accounts are unaffected
    register(client, "ravi@example.com", "9876500000")
    assert client.post(f"{API}/auth/login", json={"email": "ravi@example.com", "password": PASSWORD}).status_code == 200
    # once the window has passed, the right password works and the count starts again
    db.execute(update(AuditLog).where(AuditLog.action == "auth.login_failed")
               .values(created_at=utcnow() - timedelta(minutes=settings.LOGIN_LOCK_MINUTES + 1)))
    db.commit()
    assert client.post(f"{API}/auth/login", json={"email": "asha@example.com", "password": PASSWORD}).status_code == 200
    assert client.post(f"{API}/auth/login", json={"email": "asha@example.com", "password": "Wrong-123"}).status_code == 401
    assert client.post(f"{API}/auth/login", json={"email": "asha@example.com", "password": PASSWORD}).status_code == 200


def test_failures_before_a_successful_sign_in_do_not_count(client):
    register(client, "asha@example.com")
    for _ in range(settings.LOGIN_MAX_FAILURES - 1):
        client.post(f"{API}/auth/login", json={"email": "asha@example.com", "password": "Wrong-123"})
    assert client.post(f"{API}/auth/login", json={"email": "asha@example.com", "password": PASSWORD}).status_code == 200
    for _ in range(settings.LOGIN_MAX_FAILURES - 1):
        client.post(f"{API}/auth/login", json={"email": "asha@example.com", "password": "Wrong-123"})
    assert client.post(f"{API}/auth/login", json={"email": "asha@example.com", "password": PASSWORD}).status_code == 200


@pytest.fixture
def rate_limits_on():
    limiter.enabled = True
    limiter.reset()
    yield
    limiter.enabled = settings.RATE_LIMIT_ENABLED
    limiter.reset()


def test_rate_limit_answers_in_the_standard_error_format(client, rate_limits_on):
    codes = [client.post(f"{API}/auth/login", json={"email": "nobody@example.com", "password": "Wrong-123"}).status_code for _ in range(12)]
    assert codes[:10] == [401] * 10 and codes[10] == 429
    r = client.post(f"{API}/auth/login", json={"email": "nobody@example.com", "password": "Wrong-123"})
    assert r.json() == {"detail": "Too many requests. Please wait a minute and try again.", "code": "rate_limited"}
    assert r.headers["retry-after"] == "60"


def test_docs_can_be_switched_off(monkeypatch):
    from app import main  # noqa: PLC0415
    assert TestClient(main.create_app()).get("/docs").status_code == 200
    monkeypatch.setattr(settings, "DOCS_ENABLED", False)
    c = TestClient(main.create_app())
    assert c.get("/docs").status_code == 404 and c.get(f"{API}/openapi.json").status_code == 404
    assert c.get(f"{API}/health").status_code == 200


def test_cors_origins_from_the_environment_in_both_documented_forms(monkeypatch):
    for raw in ("https://shop.example.in, https://www.shop.example.in", '["https://shop.example.in", "https://www.shop.example.in"]'):
        monkeypatch.setenv("CORS_ORIGINS", raw)
        assert Settings().CORS_ORIGINS == ["https://shop.example.in", "https://www.shop.example.in"], raw


def test_json_is_compressed_except_auth_responses(client, superadmin_token):
    from tests.conftest import auth, make_category, make_product  # noqa: PLC0415
    cat = make_category(client, superadmin_token)
    for i in range(12):
        make_product(client, superadmin_token, cat["id"], name=f"Product {i}", sku=f"P-{i}")
    r = client.get(f"{API}/store/products", headers={"Accept-Encoding": "gzip"})
    assert r.headers.get("content-encoding") == "gzip" and len(r.json()["items"]) == 12      # httpx decodes it transparently
    r = client.post(f"{API}/auth/login", headers={"Accept-Encoding": "gzip"},
                    json={"email": settings.SUPERADMIN_EMAIL, "password": settings.SUPERADMIN_PASSWORD})
    assert r.status_code == 200 and "content-encoding" not in r.headers                       # tokens are never compressed
    assert client.get(f"{API}/store/products", headers={"Accept-Encoding": "identity"}).headers.get("content-encoding") is None   # only when asked


def test_first_production_start_refuses_the_default_super_admin_password(db, monkeypatch):
    from app.seeds import seed  # noqa: PLC0415
    existing = settings.SUPERADMIN_EMAIL.lower()
    monkeypatch.setattr(seed.settings, "ENVIRONMENT", "production")
    monkeypatch.setattr(seed.settings, "SUPERADMIN_EMAIL", "owner-new@example.com")
    monkeypatch.setattr(seed.settings, "SUPERADMIN_PASSWORD", "ChangeMe@123")
    with pytest.raises(RuntimeError, match="SUPERADMIN_PASSWORD"):
        seed.ensure_super_admin(db)
    db.rollback()
    monkeypatch.setattr(seed.settings, "SUPERADMIN_PASSWORD", "A-Strong-One-9!x")
    assert seed.ensure_super_admin(db).email == "owner-new@example.com"
    db.rollback()
    # an existing super admin is never touched, whatever the env value says
    monkeypatch.setattr(seed.settings, "SUPERADMIN_EMAIL", existing)
    monkeypatch.setattr(seed.settings, "SUPERADMIN_PASSWORD", "ChangeMe@123")
    assert seed.ensure_super_admin(db).email == existing

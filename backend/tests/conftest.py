"""Test harness: real MySQL test database, real Alembic migrations, real HTTP calls via httpx.

The test DB is rebuilt from migrations once per session (upgrade → downgrade → upgrade,
which also proves the migration is reversible) and cleaned between tests.
"""

import json
import os
import subprocess
import sys
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parents[1]

# Must be set before the app (and its settings/engine) are imported.
os.environ.setdefault("TEST_DATABASE_URL", "mysql+pymysql://ecom:ecom_pass@127.0.0.1:3306/ecom_test?charset=utf8mb4")
os.environ["DATABASE_URL"] = os.environ["TEST_DATABASE_URL"]
os.environ["BCRYPT_ROUNDS"] = "4"
os.environ["JWT_SECRET_KEY"] = "test-secret-key-that-is-long-enough-for-hs256-0123456789"
os.environ["RATE_LIMIT_ENABLED"] = "false"
os.environ["SUPERADMIN_EMAIL"] = "root@example.com"
os.environ["SUPERADMIN_PASSWORD"] = "RootPass123"
import tempfile  # noqa: E402

os.environ["UPLOAD_DIR"] = tempfile.mkdtemp(prefix="ecom-test-uploads-")

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from sqlalchemy import delete, select, text  # noqa: E402

from app.core.database import SessionLocal, engine  # noqa: E402
from app.core.permissions import ADMIN_DEFAULT_PERMISSIONS, RoleCode  # noqa: E402
from app.core.security import hash_password  # noqa: E402
from app.main import app  # noqa: E402
from app.models import AuditLog, Permission, RefreshToken, Role, SystemSetting, User, UserAddress  # noqa: E402
from app.seeds import seed  # noqa: E402

PASSWORD = "Secret123"

# ---- optional: record which API routes the suite calls (ROUTE_COVERAGE=/path/to/file.json)
_ROUTES_HIT: set[tuple[str, str]] = set()
if os.environ.get("ROUTE_COVERAGE"):
    @app.middleware("http")
    async def _record_route(request, call_next):
        response = await call_next(request)
        route = request.scope.get("route")
        if route is not None and getattr(route, "path", None):
            _ROUTES_HIT.add((request.method, route.path))
        return response


def pytest_sessionfinish(session, exitstatus):
    out = os.environ.get("ROUTE_COVERAGE")
    if out:
        Path(out).write_text(json.dumps(sorted(_ROUTES_HIT), indent=0))


def _alembic(*args: str) -> None:
    env = {**os.environ, "ALEMBIC_DATABASE_URL": os.environ["TEST_DATABASE_URL"]}
    subprocess.run([sys.executable, "-m", "alembic", *args], cwd=BACKEND_DIR, env=env, check=True, capture_output=True)


@pytest.fixture(scope="session", autouse=True)
def database():
    with engine.connect() as conn:
        conn.execute(text("SET FOREIGN_KEY_CHECKS=0"))
        for (t,) in conn.execute(text("SHOW TABLES")).all():
            conn.execute(text(f"DROP TABLE `{t}`"))
        conn.execute(text("SET FOREIGN_KEY_CHECKS=1"))
        conn.commit()
    _alembic("upgrade", "head")
    _alembic("downgrade", "base")
    _alembic("upgrade", "head")
    with SessionLocal() as db:
        seed.run(db)
    yield
    engine.dispose()


@pytest.fixture(autouse=True)
def clean_db():
    yield
    with SessionLocal() as db:
        for table in ("product_reviews", "wishlists", "recently_viewed", "banners", "content_pages"):
            db.execute(text(f"DELETE FROM {table}"))
        db.execute(text("DELETE FROM coupon_usage"))
        db.execute(text("SET FOREIGN_KEY_CHECKS=0"))  # returns ↔ refunds point at each other
        for table in ("notifications", "notification_outbox", "campaigns", "notification_templates", "shipment_events", "shipments", "invoices", "return_items", "returns", "payment_webhook_events", "refunds", "payments",
                      "order_status_history", "order_items", "orders", "cart_items", "carts", "delivery_partners", "serviceable_pincodes",
                      "shipping_methods"):
            db.execute(text(f"DELETE FROM {table}"))
        db.execute(text("SET FOREIGN_KEY_CHECKS=1"))
        for table in ("coupon_products", "coupon_categories", "coupon_membership_plans", "coupons"):
            db.execute(text(f"DELETE FROM {table}"))
        for table in ("membership_transactions", "customer_memberships", "membership_product_prices",
                      "membership_category_discounts", "membership_plans"):
            db.execute(text(f"DELETE FROM {table}"))
        for table in ("purchase_return_items", "purchase_returns", "purchase_receipt_items", "purchase_receipts",
                      "supplier_payments", "purchase_order_items", "purchase_orders", "suppliers", "document_sequences"):
            db.execute(text(f"DELETE FROM {table}"))
        for table in ("stock_transactions", "product_stock", "product_prices", "product_images", "product_variants",
                      "products", "brands"):
            db.execute(text(f"DELETE FROM {table}"))
        db.execute(text("DELETE FROM categories WHERE parent_id IS NOT NULL"))
        db.execute(text("DELETE FROM categories"))
        db.execute(delete(AuditLog))
        db.execute(delete(RefreshToken))
        db.execute(delete(UserAddress))
        db.execute(delete(User).where(User.email != os.environ["SUPERADMIN_EMAIL"]))
        root = db.execute(select(User).where(User.email == os.environ["SUPERADMIN_EMAIL"])).scalar_one()
        root.token_version, root.is_active, root.full_name = 0, True, "Super Admin"
        db.execute(delete(Role).where(Role.is_system.is_(False)))       # custom roles made by a test
        admin = db.execute(select(Role).where(Role.code == RoleCode.ADMIN)).scalar_one()
        admin.permissions = list(db.execute(select(Permission).where(Permission.code.in_(ADMIN_DEFAULT_PERMISSIONS))).scalars())
        db.commit()
        # put every setting back to its registry default
        from app.core.settings_registry import SETTINGS

        for d in SETTINGS:
            db.execute(text("UPDATE system_settings SET value = :v WHERE `group`=:g AND `key`=:k"),
                       {"v": json.dumps(d.default), "g": d.group, "k": d.key})
        seed.sync_pages(db)  # information pages back to their starter text
        seed.ensure_shipping_defaults(db)
        from app.services.notification_service import sync_templates
        sync_templates(db)  # templates back to their starter text
        db.commit()


@pytest.fixture
def client():
    with TestClient(app) as c:
        yield c


@pytest.fixture
def db():
    with SessionLocal() as s:
        yield s


# ------------------------------------------------------------------ helpers
def auth(token: str) -> dict:
    return {"Authorization": f"Bearer {token}"}


def register(client, email="asha@example.com", phone="9876543210", password=PASSWORD, name="Asha Rao"):
    r = client.post("/api/v1/auth/register", json={"full_name": name, "email": email, "phone": phone, "password": password})
    assert r.status_code == 201, r.text
    return r.json()


def login(client, email, password=PASSWORD):
    r = client.post("/api/v1/auth/login", json={"email": email, "password": password})
    assert r.status_code == 200, r.text
    return r.json()


def make_staff(db, email="admin@example.com", role_code=RoleCode.ADMIN, password=PASSWORD) -> User:
    role = db.execute(select(Role).where(Role.code == role_code)).scalar_one()
    u = User(role_id=role.id, full_name="Store Admin", email=email, password_hash=hash_password(password), is_email_verified=True)
    db.add(u)
    db.commit()
    return u


@pytest.fixture
def customer_token(client):
    return register(client)["access_token"]


@pytest.fixture
def admin_token(client, db):
    make_staff(db)
    return login(client, "admin@example.com")["access_token"]


@pytest.fixture
def superadmin_token(client):
    return login(client, "root@example.com", "RootPass123")["access_token"]


def set_setting(db, group, key, value_json: str):
    db.execute(
        text("UPDATE system_settings SET value = CAST(:v AS JSON) WHERE `group`=:g AND `key`=:k"),
        {"v": value_json, "g": group, "k": key},
    )
    db.commit()


__all__ = ["auth", "register", "login", "make_staff", "set_setting", "PASSWORD", "SystemSetting"]


# ------------------------------------------------------------------ catalogue helpers
def make_category(client, token, name="Groceries", parent_id=None, **extra):
    r = client.post("/api/v1/admin/categories", headers=auth(token), json={"name": name, "parent_id": parent_id, **extra})
    assert r.status_code == 201, r.text
    return r.json()


def make_brand(client, token, name="Amul"):
    r = client.post("/api/v1/admin/brands", headers=auth(token), json={"name": name})
    assert r.status_code == 201, r.text
    return r.json()


def product_payload(category_id, sku="GHEE-500", **over):
    # purchase_cost is opt-in: only users with products.view_cost may send it
    variant = {"sku": sku, "sale_value": "250.00", "mrp": "275.00", "opening_stock": "20"}
    variant.update(over.pop("variant", {}))
    body = {"name": "Pure Cow Ghee 500 ml", "category_id": category_id, "hsn_code": "0405", "gst_rate": "5",
            "price_includes_gst": True, "unit": "pcs", "status": "active", "variants": [variant]}
    body.update(over)
    return body


def make_product(client, token, category_id, **over):
    r = client.post("/api/v1/admin/products", headers=auth(token), json=product_payload(category_id, **over))
    assert r.status_code == 201, r.text
    return r.json()


# ------------------------------------------------------------------ purchasing helpers
def make_supplier(client, token, name="Fresh Farms", state_code="29", **extra):
    r = client.post("/api/v1/admin/suppliers", headers=auth(token), json={"name": name, "state_code": state_code, **extra})
    assert r.status_code == 201, r.text
    return r.json()


def make_po(client, token, supplier_id, items, place=True, **extra):
    r = client.post("/api/v1/admin/purchase-orders", headers=auth(token), json={"supplier_id": supplier_id, "items": items, **extra})
    assert r.status_code == 201, r.text
    po = r.json()
    if place:
        r = client.post(f"/api/v1/admin/purchase-orders/{po['id']}/place", headers=auth(token))
        assert r.status_code == 200, r.text
        po = r.json()
    return po


def receive(client, token, po, lines, confirm=True, **extra):
    """lines: {po_item_id: qty} or list of dicts."""
    items = [{"po_item_id": k, "quantity": str(v)} for k, v in lines.items()] if isinstance(lines, dict) else lines
    r = client.post(f"/api/v1/admin/purchase-orders/{po['id']}/receipts", headers=auth(token), json={"items": items, **extra})
    assert r.status_code == 201, r.text
    po = r.json()
    if confirm:
        rid = po["receipts"][-1]["id"]
        r = client.post(f"/api/v1/admin/purchase-orders/{po['id']}/receipts/{rid}/confirm", headers=auth(token), json={})
        assert r.status_code == 200, r.text
        po = r.json()
    return po

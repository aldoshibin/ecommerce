from sqlalchemy import inspect, text

from app.core.database import engine


def test_health_checks_database(client):
    r = client.get("/api/v1/health")
    assert r.status_code == 200
    assert r.json() == {"status": "ok", "database": "ok"}


def test_security_headers_present(client):
    r = client.get("/api/v1/health")
    assert r.headers["X-Content-Type-Options"] == "nosniff"
    assert r.headers["X-Frame-Options"] == "DENY"


def test_openapi_documents_phase1_routes(client):
    r = client.get("/api/v1/openapi.json")
    assert r.status_code == 200
    paths = r.json()["paths"]
    for p in ["/api/v1/auth/register", "/api/v1/auth/login", "/api/v1/auth/refresh", "/api/v1/auth/me",
              "/api/v1/account/addresses", "/api/v1/admin/roles"]:
        assert p in paths
    assert client.get("/docs").status_code == 200


def test_public_settings_hide_private_values(client):
    data = client.get("/api/v1/settings/public").json()
    assert data["regional"]["currency"] == "INR"
    assert "gstin" not in data.get("company", {})
    assert "tax" not in data  # tax config is admin-only


def test_cors_allows_frontend_origin_with_credentials(client):
    r = client.options(
        "/api/v1/auth/login",
        headers={"Origin": "http://localhost:3000", "Access-Control-Request-Method": "POST"},
    )
    assert r.headers["access-control-allow-origin"] == "http://localhost:3000"
    assert r.headers["access-control-allow-credentials"] == "true"


def test_cors_rejects_unknown_origin(client):
    r = client.options(
        "/api/v1/auth/login",
        headers={"Origin": "https://evil.example", "Access-Control-Request-Method": "POST"},
    )
    assert "access-control-allow-origin" not in r.headers


def test_migration_at_head_and_schema_complete():
    insp = inspect(engine)
    tables = set(insp.get_table_names())
    assert {"users", "roles", "permissions", "role_permissions", "refresh_tokens", "user_addresses",
            "system_settings", "audit_logs", "alembic_version", "coupons", "coupon_usage", "coupon_products",
            "coupon_categories", "coupon_membership_plans", "product_reviews", "wishlists", "recently_viewed",
            "banners", "content_pages", "carts", "cart_items", "orders", "order_items", "order_status_history",
            "payments", "refunds", "payment_webhook_events", "shipping_methods", "serviceable_pincodes", "delivery_partners",
            "shipments", "shipment_events", "invoices", "returns", "return_items", "notifications", "notification_outbox",
            "notification_templates", "campaigns"} <= tables
    with engine.connect() as c:
        assert c.execute(text("SELECT version_num FROM alembic_version")).scalar() == "0011"
    fks = {fk["referred_table"]: fk["options"].get("ondelete") for fk in insp.get_foreign_keys("users")}
    assert fks["roles"] == "RESTRICT"
    uniques = {tuple(i["column_names"]) for i in insp.get_indexes("users") if i["unique"]}
    assert ("email",) in uniques and ("phone",) in uniques


def test_seed_is_idempotent(db):
    from app.seeds import seed

    before = db.execute(text("SELECT (SELECT COUNT(*) FROM roles), (SELECT COUNT(*) FROM permissions), (SELECT COUNT(*) FROM system_settings), (SELECT COUNT(*) FROM users)")).one()
    seed.run(db)
    after = db.execute(text("SELECT (SELECT COUNT(*) FROM roles), (SELECT COUNT(*) FROM permissions), (SELECT COUNT(*) FROM system_settings), (SELECT COUNT(*) FROM users)")).one()
    assert tuple(before) == tuple(after)
    assert before[0] == 3


def test_cors_exposes_download_file_name(client):
    from app.core.config import settings
    origin = settings.CORS_ORIGINS[0]
    r = client.get("/api/v1/health", headers={"Origin": origin})
    assert "content-disposition" in r.headers.get("access-control-expose-headers", "").lower()

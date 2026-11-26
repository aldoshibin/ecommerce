from datetime import date, datetime, timedelta

from sqlalchemy import update

from app.models import AuditLog
from tests.conftest import auth, login, register

URL = "/api/v1/admin/audit-logs"


def test_audit_requires_permission(client, admin_token, customer_token):
    for t in (admin_token, customer_token):
        assert client.get(URL, headers=auth(t)).status_code == 403


def test_lists_newest_first_with_actor(client, superadmin_token):
    register(client)
    client.post("/api/v1/auth/login", json={"email": "asha@example.com", "password": "WrongPass1"})
    data = client.get(URL, headers=auth(superadmin_token)).json()
    actions = [x["action"] for x in data["items"]]
    # newest first: root login (fixture) → register → failed login are all present
    assert {"auth.register", "auth.login_failed", "auth.login"} <= set(actions)
    assert data["items"][0]["created_at"] >= data["items"][-1]["created_at"]
    reg = next(x for x in data["items"] if x["action"] == "auth.register")
    assert reg["actor_email"] == "asha@example.com" and reg["ip_address"]


def test_filters(client, superadmin_token, db):
    register(client)
    register(client, email="ravi@example.com", phone="9123456780", name="Ravi")
    login(client, "ravi@example.com")

    r = client.get(URL, headers=auth(superadmin_token), params={"action": "auth.register"}).json()
    assert r["total"] == 2
    r = client.get(URL, headers=auth(superadmin_token), params={"action": "auth."}).json()  # module prefix
    assert r["total"] >= 4 and all(x["action"].startswith("auth.") for x in r["items"])
    r = client.get(URL, headers=auth(superadmin_token), params={"q": "ravi@"}).json()
    assert {x["actor_email"] for x in r["items"]} == {"ravi@example.com"}

    db.execute(update(AuditLog).where(AuditLog.action == "auth.register").values(created_at=datetime.now() - timedelta(days=10)))
    db.commit()
    r = client.get(URL, headers=auth(superadmin_token), params={"date_to": (date.today() - timedelta(days=5)).isoformat()}).json()
    assert r["total"] == 2 and {x["action"] for x in r["items"]} == {"auth.register"}
    r = client.get(URL, headers=auth(superadmin_token), params={"date_from": date.today().isoformat(), "action": "auth.register"}).json()
    assert r["total"] == 0
    bad = client.get(URL, headers=auth(superadmin_token), params={"date_from": "2026-02-01", "date_to": "2026-01-01"})
    assert bad.status_code == 422


def test_pagination_and_actions_list(client, superadmin_token):
    for i in range(6):
        register(client, email=f"u{i}@example.com", phone=f"91234567{i}0", name=f"User {i}")
    p1 = client.get(URL, headers=auth(superadmin_token), params={"page_size": 4}).json()
    p2 = client.get(URL, headers=auth(superadmin_token), params={"page_size": 4, "page": 2}).json()
    assert p1["total"] == p2["total"] >= 7 and len(p1["items"]) == 4
    assert not {x["id"] for x in p1["items"]} & {x["id"] for x in p2["items"]}
    actions = client.get(f"{URL}/actions", headers=auth(superadmin_token)).json()
    assert "auth.register" in actions and actions == sorted(actions)


def test_audit_log_is_read_only_via_api(client, superadmin_token):
    assert client.delete(URL, headers=auth(superadmin_token)).status_code == 405
    assert client.post(URL, headers=auth(superadmin_token), json={}).status_code == 405

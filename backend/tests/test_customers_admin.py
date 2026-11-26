from datetime import date, datetime, timedelta

from sqlalchemy import select

from app.models import User
from tests.conftest import auth, login, register

URL = "/api/v1/admin/customers"
ADDR = {"full_name": "Asha Rao", "phone": "9876543210", "line1": "12 MG Road", "city": "Bengaluru",
        "state": "Karnataka", "state_code": "29", "pincode": "560001"}


def _seed_customers(client):
    a = register(client)  # asha
    register(client, email="ravi@example.com", phone="9123456780", name="Ravi Kumar")
    register(client, email="neha@example.com", phone=None, name="Neha Singh")
    return a


def test_admin_lists_and_searches_customers(client, admin_token):
    _seed_customers(client)
    r = client.get(URL, headers=auth(admin_token)).json()
    assert r["total"] == 3 and {c["email"] for c in r["items"]} == {"asha@example.com", "ravi@example.com", "neha@example.com"}
    assert all("password" not in str(c) for c in r["items"])

    assert [c["email"] for c in client.get(URL, headers=auth(admin_token), params={"q": "ravi"}).json()["items"]] == ["ravi@example.com"]
    assert [c["email"] for c in client.get(URL, headers=auth(admin_token), params={"q": "98765"}).json()["items"]] == ["asha@example.com"]
    names = [c["full_name"] for c in client.get(URL, headers=auth(admin_token), params={"sort": "name"}).json()["items"]]
    assert names == sorted(names)


def test_staff_are_not_listed_as_customers(client, admin_token, superadmin_token):
    _seed_customers(client)
    emails = {c["email"] for c in client.get(URL, headers=auth(superadmin_token)).json()["items"]}
    assert "admin@example.com" not in emails and "root@example.com" not in emails


def test_joined_date_filter(client, admin_token, db):
    _seed_customers(client)
    old = db.execute(select(User).where(User.email == "neha@example.com")).scalar_one()
    old.created_at = datetime.now() - timedelta(days=40)
    db.commit()
    since = (date.today() - timedelta(days=7)).isoformat()
    r = client.get(URL, headers=auth(admin_token), params={"joined_from": since}).json()
    assert {c["email"] for c in r["items"]} == {"asha@example.com", "ravi@example.com"}
    until = (date.today() - timedelta(days=30)).isoformat()
    r = client.get(URL, headers=auth(admin_token), params={"joined_to": until}).json()
    assert [c["email"] for c in r["items"]] == ["neha@example.com"]
    r = client.get(URL, headers=auth(admin_token), params={"joined_from": since, "joined_to": until})
    assert r.status_code == 422


def test_customer_detail_includes_addresses(client, admin_token):
    a = _seed_customers(client)
    client.post("/api/v1/account/addresses", headers=auth(a["access_token"]), json=ADDR)
    d = client.get(f"{URL}/{a['user']['id']}", headers=auth(admin_token)).json()
    assert d["email"] == "asha@example.com" and len(d["addresses"]) == 1 and d["addresses"][0]["pincode"] == "560001"
    assert client.get(f"{URL}/999999", headers=auth(admin_token)).status_code == 404


def test_deactivating_customer_blocks_access_immediately(client, admin_token):
    a = _seed_customers(client)
    cid, token = a["user"]["id"], a["access_token"]
    r = client.patch(f"{URL}/{cid}/status", headers=auth(admin_token), json={"is_active": False, "reason": "Chargeback fraud"})
    assert r.status_code == 200 and r.json()["is_active"] is False
    assert client.get("/api/v1/auth/me", headers=auth(token)).status_code == 401
    assert client.post("/api/v1/auth/login", json={"email": "asha@example.com", "password": "Secret123"}).json()["code"] == "account_inactive"

    inactive = client.get(URL, headers=auth(admin_token), params={"status": "inactive"}).json()["items"]
    assert [c["id"] for c in inactive] == [cid]

    client.patch(f"{URL}/{cid}/status", headers=auth(admin_token), json={"is_active": True})
    login(client, "asha@example.com")

    logs = client.get("/api/v1/admin/audit-logs", headers=auth(_root(client)), params={"entity_id": str(cid)}).json()["items"]
    actions = [x["action"] for x in logs]
    assert "customer.deactivated" in actions and "customer.activated" in actions
    deact = next(x for x in logs if x["action"] == "customer.deactivated")
    assert deact["new_values"] == {"reason": "Chargeback fraud"} and deact["actor_email"] == "admin@example.com"


def _root(client):
    return login(client, "root@example.com", "RootPass123")["access_token"]


def test_customer_admin_requires_permission(client, customer_token, superadmin_token, db):
    assert client.get(URL, headers=auth(customer_token)).status_code == 403
    roles = {r["code"]: r for r in client.get("/api/v1/admin/roles", headers=auth(superadmin_token)).json()}
    codes = [p["code"] for p in roles["admin"]["permissions"] if p["code"] != "customers.manage"]
    client.put(f"/api/v1/admin/roles/{roles['admin']['id']}/permissions", headers=auth(superadmin_token), json={"permission_codes": codes})
    from tests.conftest import make_staff

    make_staff(db, email="limited@example.com")
    limited = login(client, "limited@example.com")["access_token"]
    assert client.get(URL, headers=auth(limited)).status_code == 403

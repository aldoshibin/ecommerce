import pytest

from tests.conftest import auth, register

URL = "/api/v1/account/addresses"
ADDR = {"label": "Home", "full_name": "Asha Rao", "phone": "9876543210", "line1": "12 MG Road", "city": "Bengaluru",
        "state": "Karnataka", "state_code": "29", "pincode": "560001"}


def _create(client, token, **over):
    r = client.post(URL, headers=auth(token), json={**ADDR, **over})
    assert r.status_code == 201, r.text
    return r.json()


def test_address_crud(client, customer_token):
    a = _create(client, customer_token)
    assert a["is_default"] is True  # first address becomes default
    assert a["country"] == "IN"

    got = client.get(f"{URL}/{a['id']}", headers=auth(customer_token)).json()
    assert got["line1"] == "12 MG Road"

    r = client.patch(f"{URL}/{a['id']}", headers=auth(customer_token), json={"city": "Mysuru", "pincode": "570001"})
    assert r.status_code == 200 and r.json()["city"] == "Mysuru" and r.json()["pincode"] == "570001"

    assert client.delete(f"{URL}/{a['id']}", headers=auth(customer_token)).status_code == 204
    assert client.get(f"{URL}/{a['id']}", headers=auth(customer_token)).status_code == 404
    assert client.get(URL, headers=auth(customer_token)).json() == []


def test_only_one_default_address(client, customer_token):
    a = _create(client, customer_token)
    b = _create(client, customer_token, label="Office", is_default=True)
    items = client.get(URL, headers=auth(customer_token)).json()
    assert [x["id"] for x in items if x["is_default"]] == [b["id"]]

    client.post(f"{URL}/{a['id']}/default", headers=auth(customer_token))
    items = client.get(URL, headers=auth(customer_token)).json()
    assert [x["id"] for x in items if x["is_default"]] == [a["id"]]
    assert items[0]["id"] == a["id"]  # default listed first


def test_deleting_default_promotes_another(client, customer_token):
    a = _create(client, customer_token)
    b = _create(client, customer_token, label="Office")
    client.delete(f"{URL}/{a['id']}", headers=auth(customer_token))
    items = client.get(URL, headers=auth(customer_token)).json()
    assert len(items) == 1 and items[0]["id"] == b["id"] and items[0]["is_default"] is True


def test_customer_cannot_touch_another_customers_address(client, customer_token):
    a = _create(client, customer_token)
    other = register(client, email="ravi@example.com", phone="9123456780", name="Ravi")["access_token"]
    assert client.get(f"{URL}/{a['id']}", headers=auth(other)).status_code == 404
    assert client.patch(f"{URL}/{a['id']}", headers=auth(other), json={"city": "Hacked"}).status_code == 404
    assert client.post(f"{URL}/{a['id']}/default", headers=auth(other)).status_code == 404
    assert client.delete(f"{URL}/{a['id']}", headers=auth(other)).status_code == 404
    assert client.get(URL, headers=auth(other)).json() == []
    assert client.get(f"{URL}/{a['id']}", headers=auth(customer_token)).json()["city"] == "Bengaluru"


@pytest.mark.parametrize("field,value", [
    ("pincode", "12345"), ("pincode", "012345"), ("pincode", "56000A"),
    ("state_code", "99"), ("state_code", "AB"),
    ("phone", "123"), ("line1", "x"), ("full_name", ""),
])
def test_address_validation(client, customer_token, field, value):
    r = client.post(URL, headers=auth(customer_token), json={**ADDR, field: value})
    assert r.status_code == 422
    assert field in [e["field"] for e in r.json()["errors"]]


def test_address_requires_auth(client):
    assert client.get(URL).status_code == 401
    assert client.post(URL, json=ADDR).status_code == 401

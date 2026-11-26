from datetime import date, timedelta
from decimal import Decimal as D

import pytest

from tests.conftest import auth, login, make_category, make_po, make_product, make_staff, make_supplier, receive

INV = "/api/v1/admin/inventory"


@pytest.fixture
def items(client, superadmin_token):
    cat = make_category(client, superadmin_token, "Grocery")
    ghee = make_product(client, superadmin_token, cat["id"], variant={"purchase_cost": "200.00"})                      # 20 on hand, min 5
    rice = make_product(client, superadmin_token, cat["id"], name="Sona Rice", sku="RICE", unit="kg", hsn_code="1006",
                        min_stock="10", variant={"sale_value": "60", "mrp": "65", "opening_stock": "7.5", "purchase_cost": "48"})  # low
    salt = make_product(client, superadmin_token, cat["id"], name="Salt", sku="SALT", hsn_code="2501",
                        variant={"sale_value": "20", "mrp": "22", "opening_stock": "0", "purchase_cost": "12"})     # out
    return {"ghee": ghee["variants"][0]["id"], "rice": rice["variants"][0]["id"], "salt": salt["variants"][0]["id"]}


def _adjust(client, token, **body):
    return client.post(f"{INV}/adjustments", headers=auth(token), json=body)


def test_stock_list_statuses_and_filters(client, superadmin_token, items):
    rows = {r["sku"]: r for r in client.get(INV, headers=auth(superadmin_token)).json()["items"]}
    assert (rows["GHEE-500"]["status"], rows["RICE"]["status"], rows["SALT"]["status"]) == ("ok", "low", "out")
    assert rows["RICE"]["quantity"] == "7.500" and rows["RICE"]["unit"] == "kg"
    assert rows["GHEE-500"]["avg_cost"] == "200.00" and rows["GHEE-500"]["stock_value"] == "4000.00"
    sku = lambda **kw: sorted(r["sku"] for r in client.get(INV, headers=auth(superadmin_token), params=kw).json()["items"])  # noqa: E731
    assert sku(stock="low") == ["RICE"]
    assert sku(stock="out") == ["SALT"]
    assert sku(stock="alerts") == ["RICE", "SALT"]
    assert sku(stock="in") == ["GHEE-500"]
    assert sku(q="rice") == ["RICE"]
    vals = [r["sku"] for r in client.get(INV, headers=auth(superadmin_token), params={"sort": "-value"}).json()["items"]]
    assert vals[0] == "GHEE-500"


def test_summary_and_valuation(client, superadmin_token, items):
    s = client.get(f"{INV}/summary", headers=auth(superadmin_token)).json()
    # 20 × 200 + 7.5 × 48 + 0 = 4360.00
    assert s == {"sku_count": 3, "out_of_stock": 1, "low_stock": 1, "units_on_hand": "27.500", "stock_value": "4360.00"}


def test_costs_hidden_without_permission(client, admin_token, items):
    row = client.get(INV, headers=auth(admin_token)).json()["items"][0]
    assert "avg_cost" not in row and "stock_value" not in row
    assert "stock_value" not in client.get(f"{INV}/summary", headers=auth(admin_token)).json()
    led = client.get(f"{INV}/ledger", headers=auth(admin_token)).json()["items"]
    assert led and "unit_cost" not in led[0]
    r = _adjust(client, admin_token, variant_id=items["salt"], direction="in", quantity="5", reason="found", unit_cost="10")
    assert r.status_code == 403


def test_adjustments_in_out_and_rules(client, superadmin_token, items):
    r = _adjust(client, superadmin_token, variant_id=items["ghee"], direction="out", quantity="3", reason="damaged", note="Leaking jars")
    assert r.status_code == 201 and r.json()["balance_after"] == "17.000"
    r = _adjust(client, superadmin_token, variant_id=items["ghee"], direction="out", quantity="18", reason="lost")
    assert r.status_code == 409 and r.json()["code"] == "insufficient_stock" and "17 available" in r.json()["detail"]
    for body in (
        {"direction": "in", "quantity": "1", "reason": "damaged"},            # damaged only goes out
        {"direction": "out", "quantity": "1", "reason": "found"},             # found only comes in
        {"direction": "in", "quantity": "1", "reason": "other"},              # needs a note
        {"direction": "in", "quantity": "1.5", "reason": "found"},            # pcs must be whole
        {"direction": "in", "quantity": "-1", "reason": "found"},
        {"direction": "out", "quantity": "1", "reason": "lost", "unit_cost": "5"},
    ):
        assert _adjust(client, superadmin_token, variant_id=items["ghee"], **body).status_code == 422, body
    # weighed goods accept decimals
    r = _adjust(client, superadmin_token, variant_id=items["rice"], direction="in", quantity="2.25", reason="count_correction", note="Recount")
    assert r.json()["balance_after"] == "9.750"
    assert _adjust(client, superadmin_token, variant_id=999999, direction="in", quantity="1", reason="found").status_code == 404


def test_adjustment_in_uses_cost_for_average(client, superadmin_token, items):
    # salt: 0 on hand, product cost 12 → found stock valued at 12
    _adjust(client, superadmin_token, variant_id=items["salt"], direction="in", quantity="10", reason="found")
    row = next(r for r in client.get(INV, headers=auth(superadmin_token)).json()["items"] if r["sku"] == "SALT")
    assert row["avg_cost"] == "12.00" and row["stock_value"] == "120.00"
    # explicit cost moves the average: (10 × 12 + 10 × 14) / 20 = 13
    _adjust(client, superadmin_token, variant_id=items["salt"], direction="in", quantity="10", reason="found", unit_cost="14")
    row = next(r for r in client.get(INV, headers=auth(superadmin_token)).json()["items"] if r["sku"] == "SALT")
    assert row["avg_cost"] == "13.00"
    # removing stock never changes the average cost
    _adjust(client, superadmin_token, variant_id=items["salt"], direction="out", quantity="5", reason="expired")
    row = next(r for r in client.get(INV, headers=auth(superadmin_token)).json()["items"] if r["sku"] == "SALT")
    assert row["avg_cost"] == "13.00" and row["stock_value"] == "195.00"


def test_ledger_history_and_filters(client, superadmin_token, items):
    s = make_supplier(client, superadmin_token)
    po = make_po(client, superadmin_token, s["id"], [{"variant_id": items["ghee"], "quantity": "5", "unit_cost": "180"}])
    receive(client, superadmin_token, po, {po["items"][0]["id"]: 5})
    _adjust(client, superadmin_token, variant_id=items["ghee"], direction="out", quantity="2", reason="expired")
    led = client.get(f"{INV}/ledger", headers=auth(superadmin_token), params={"variant_id": items["ghee"]}).json()
    types = [x["type"] for x in led["items"]]
    assert types == ["adjustment_out", "purchase_receipt", "opening"]                 # newest first
    assert [x["balance_after"] for x in led["items"]] == ["23.000", "25.000", "20.000"]
    assert led["items"][0]["reason"] == "expired" and led["items"][0]["by"] == "Super Admin"
    assert led["items"][1]["unit_cost"] == "180.00" and led["items"][1]["type_label"] == "Purchase receipt"
    assert client.get(f"{INV}/ledger", headers=auth(superadmin_token), params={"type": "adjustment"}).json()["total"] == 1
    tomorrow = (date.today() + timedelta(days=1)).isoformat()
    assert client.get(f"{INV}/ledger", headers=auth(superadmin_token), params={"date_from": tomorrow}).json()["total"] == 0
    # the ledger reconciles with the stock figure
    total = sum(D(x["quantity"]) for x in led["items"])
    assert total == D("23")


def test_variant_search_for_pickers(client, admin_token, superadmin_token, items, db):
    r = client.get(f"{INV}/variants/search", headers=auth(admin_token), params={"q": "rice"}).json()
    assert r[0]["sku"] == "RICE" and r[0]["unit"] == "kg" and r[0]["last_cost"] == "48.00"  # admin has purchases.manage
    roles = {x["code"]: x for x in client.get("/api/v1/admin/roles", headers=auth(superadmin_token)).json()}
    client.put(f"/api/v1/admin/roles/{roles['admin']['id']}/permissions", headers=auth(superadmin_token),
               json={"permission_codes": ["inventory.manage"]})
    make_staff(db, email="stock@example.com")
    t = login(client, "stock@example.com")["access_token"]
    r = client.get(f"{INV}/variants/search", headers=auth(t), params={"q": "rice"}).json()
    assert "last_cost" not in r[0]


def test_inventory_permissions(client, customer_token, superadmin_token, items, db):
    assert client.get(INV, headers=auth(customer_token)).status_code == 403
    roles = {x["code"]: x for x in client.get("/api/v1/admin/roles", headers=auth(superadmin_token)).json()}
    client.put(f"/api/v1/admin/roles/{roles['admin']['id']}/permissions", headers=auth(superadmin_token),
               json={"permission_codes": ["products.manage"]})
    make_staff(db, email="viewer@example.com")
    t = login(client, "viewer@example.com")["access_token"]
    assert client.get(INV, headers=auth(t)).status_code == 200               # can see stock levels
    assert _adjust(client, t, variant_id=items["ghee"], direction="in", quantity="1", reason="found").status_code == 403

import concurrent.futures
from datetime import date, timedelta
from decimal import Decimal as D

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.main import app
from app.models import ProductStock, StockTransaction
from app.services.numbering import financial_year
from tests.conftest import auth, make_category, make_po, make_product, make_supplier, receive

PO = "/api/v1/admin/purchase-orders"
SUP = "/api/v1/admin/suppliers"
PAY = "/api/v1/admin/supplier-payments"
FY = financial_year(date.today())


@pytest.fixture
def catalog(client, superadmin_token):
    """Ghee (5 % GST, 20 in stock at cost 200) and Biscuits (18 % GST, 0 in stock)."""
    cat = make_category(client, superadmin_token, "Grocery")
    ghee = make_product(client, superadmin_token, cat["id"], variant={"purchase_cost": "200.00"})
    bisc = make_product(client, superadmin_token, cat["id"], name="Cream Biscuits", sku="BISC-1", hsn_code="1905", gst_rate="18",
                        variant={"sale_value": "30", "mrp": "35", "opening_stock": "0", "purchase_cost": "20"})
    return {"ghee": ghee["variants"][0]["id"], "bisc": bisc["variants"][0]["id"], "ghee_product": ghee["id"]}


def stock_of(db, vid):
    # end the test session's transaction so MySQL (REPEATABLE READ) shows the latest committed data
    db.rollback()
    db.expire_all()
    return db.get(ProductStock, vid)


ITEMS = lambda c: [  # noqa: E731
    {"variant_id": c["ghee"], "quantity": "10", "unit_cost": "200", "discount": "100"},
    {"variant_id": c["bisc"], "quantity": "3", "unit_cost": "99.99"},
]


# ------------------------------------------------------------------ unit: numbering
@pytest.mark.parametrize("d,fy", [(date(2026, 4, 1), "2026-27"), (date(2026, 3, 31), "2025-26"), (date(2027, 2, 10), "2026-27"),
                                  (date(2099, 12, 31), "2099-00")])
def test_financial_year(d, fy):
    assert financial_year(d) == fy


# ------------------------------------------------------------------ suppliers
def test_supplier_crud_and_validation(client, admin_token):
    s = make_supplier(client, admin_token, gstin="29aagcb7383j1z4", phone="+91 98450 12345", email="Sales@FreshFarms.in")
    assert s["code"] == "SUP-0001" and s["gstin"] == "29AAGCB7383J1Z4" and s["phone"] == "9845012345"
    assert s["balance"]["outstanding"] == "0.00"
    assert make_supplier(client, admin_token, name="Second")["code"] == "SUP-0002"

    r = client.post(SUP, headers=auth(admin_token), json={"name": "Other", "state_code": "29", "gstin": "29AAGCB7383J1Z4"})
    assert r.status_code == 409 and r.json()["errors"][0]["field"] == "gstin"
    r = client.post(SUP, headers=auth(admin_token), json={"name": "fresh farms", "state_code": "29"})
    assert r.status_code == 409
    for bad in ({"gstin": "29AAGCB7383J1Z5"}, {"state_code": "27", "gstin": "29AAGCB7383J1Z4"}, {"state_code": "99"},
                {"pincode": "0123"}, {"email": "x"}, {"opening_balance": "-5"}):
        r = client.post(SUP, headers=auth(admin_token), json={"name": "Bad Co", "state_code": "29", **bad})
        assert r.status_code == 422, bad

    r = client.patch(f"{SUP}/{s['id']}", headers=auth(admin_token), json={"payment_terms_days": 45, "contact_person": "Ravi"})
    assert r.json()["payment_terms_days"] == 45
    r = client.patch(f"{SUP}/{s['id']}", headers=auth(admin_token), json={"state_code": "27"})  # would mismatch GSTIN
    assert r.status_code == 422

    page = client.get(SUP, headers=auth(admin_token), params={"q": "SUP-0002"}).json()
    assert [x["name"] for x in page["items"]] == ["Second"]


def test_supplier_delete_rules(client, admin_token, catalog):
    s = make_supplier(client, admin_token, gstin="29AAGCB7383J1Z4")
    lone = make_supplier(client, admin_token, name="Unused")
    assert client.delete(f"{SUP}/{lone['id']}", headers=auth(admin_token)).status_code == 204
    make_po(client, admin_token, s["id"], ITEMS(catalog), place=False)
    r = client.delete(f"{SUP}/{s['id']}", headers=auth(admin_token))
    assert r.status_code == 409 and r.json()["code"] == "has_history"


# ------------------------------------------------------------------ purchase orders & GST
def test_po_totals_intra_state(client, admin_token, catalog):
    s = make_supplier(client, admin_token, state_code="29")      # company is in 29 → CGST + SGST
    po = make_po(client, admin_token, s["id"], ITEMS(catalog), place=False)
    assert po["po_number"] == f"PO/{FY}/00001" and po["status"] == "draft" and po["is_interstate"] is False
    ghee, bisc = po["items"]
    # ghee: 10 × 200 = 2000 − 100 discount = 1900 taxable; 5 % = 95.00
    assert (ghee["taxable_value"], ghee["tax_amount"], ghee["line_total"]) == ("1900.00", "95.00", "1995.00")
    # biscuits: 3 × 99.99 = 299.97; 18 % = 53.9946 → 53.99
    assert (bisc["taxable_value"], bisc["tax_amount"], bisc["line_total"]) == ("299.97", "53.99", "353.96")
    assert po["subtotal"] == "2299.97" and po["discount_total"] == "100.00" and po["taxable_value"] == "2199.97"
    # CGST per line: 47.50 + 27.00 (26.995 rounds half-up); SGST is the remainder so nothing is lost
    assert (po["cgst"], po["sgst"], po["igst"]) == ("74.50", "74.49", "0.00")
    assert po["total"] == "2348.96"


def test_po_totals_inter_state_and_preview(client, admin_token, catalog):
    s = make_supplier(client, admin_token, state_code="27")      # Maharashtra → IGST
    prev = client.post(f"{PO}/preview", headers=auth(admin_token), json={"supplier_id": s["id"], "items": ITEMS(catalog)}).json()
    assert prev["is_interstate"] is True and (prev["cgst"], prev["sgst"], prev["igst"]) == ("0.00", "0.00", "148.99")
    assert prev["total"] == "2348.96"
    assert client.get(PO, headers=auth(admin_token)).json()["total"] == 0  # preview saves nothing


@pytest.mark.parametrize("items,field", [
    (lambda c: [{"variant_id": c["ghee"], "quantity": "1", "unit_cost": "1"}, {"variant_id": c["ghee"], "quantity": "2", "unit_cost": "1"}], None),
    (lambda c: [{"variant_id": c["ghee"], "quantity": "2", "unit_cost": "10", "discount": "25"}], "items.0.discount"),
    (lambda c: [{"variant_id": c["ghee"], "quantity": "1.5", "unit_cost": "10"}], "items.0.quantity"),
    (lambda c: [{"variant_id": c["ghee"], "quantity": "0", "unit_cost": "10"}], "items.0.quantity"),
    (lambda c: [{"variant_id": 999999, "quantity": "1", "unit_cost": "10"}], "items.0.variant_id"),
    (lambda c: [{"variant_id": c["ghee"], "quantity": "1", "unit_cost": "10", "gst_rate": "7"}], "items.0.gst_rate"),
    (lambda c: [{"variant_id": c["ghee"], "quantity": "1", "unit_cost": "abc"}], "items.0.unit_cost"),
])
def test_po_validation(client, admin_token, catalog, items, field):
    s = make_supplier(client, admin_token)
    r = client.post(PO, headers=auth(admin_token), json={"supplier_id": s["id"], "items": items(catalog)})
    assert r.status_code == 422, r.text
    if field:
        assert field in [e["field"] for e in r.json()["errors"]]


def test_po_lifecycle_rules(client, admin_token, catalog):
    s = make_supplier(client, admin_token)
    po = make_po(client, admin_token, s["id"], ITEMS(catalog), place=False)
    # draft: editable and deletable, can't receive yet
    r = client.put(f"{PO}/{po['id']}", headers=auth(admin_token), json={"supplier_id": s["id"], "items": ITEMS(catalog)[:1]})
    assert r.status_code == 200 and len(r.json()["items"]) == 1 and r.json()["total"] == "1995.00"
    r = client.post(f"{PO}/{po['id']}/receipts", headers=auth(admin_token), json={"items": [{"po_item_id": r.json()["items"][0]["id"], "quantity": "1"}]})
    assert r.status_code == 409
    placed = client.post(f"{PO}/{po['id']}/place", headers=auth(admin_token)).json()
    assert placed["status"] == "ordered" and placed["ordered_at"]
    assert client.put(f"{PO}/{po['id']}", headers=auth(admin_token), json={"supplier_id": s["id"], "items": ITEMS(catalog)}).status_code == 409
    assert client.delete(f"{PO}/{po['id']}", headers=auth(admin_token)).status_code == 409
    assert client.post(f"{PO}/{po['id']}/close", headers=auth(admin_token), json={}).status_code == 409  # nothing received
    r = client.post(f"{PO}/{po['id']}/cancel", headers=auth(admin_token), json={"reason": "Supplier out of stock"})
    assert r.json()["status"] == "cancelled"

    draft = make_po(client, admin_token, s["id"], ITEMS(catalog), place=False)
    assert client.delete(f"{PO}/{draft['id']}", headers=auth(admin_token)).status_code == 204


def test_inactive_supplier_blocked(client, admin_token, catalog):
    s = make_supplier(client, admin_token)
    client.patch(f"{SUP}/{s['id']}", headers=auth(admin_token), json={"is_active": False})
    r = client.post(PO, headers=auth(admin_token), json={"supplier_id": s["id"], "items": ITEMS(catalog)})
    assert r.status_code == 422 and r.json()["errors"][0]["field"] == "supplier_id"


# ------------------------------------------------------------------ receiving
def test_draft_receipt_changes_nothing_confirm_adds_stock(client, superadmin_token, catalog, db):
    s = make_supplier(client, superadmin_token)
    po = make_po(client, superadmin_token, s["id"], ITEMS(catalog))
    ghee_line = po["items"][0]["id"]
    po = receive(client, superadmin_token, po, {ghee_line: 4}, confirm=False, supplier_invoice_no="INV-778")
    r = po["receipts"][0]
    assert r["status"] == "draft" and r["grn_number"] == f"GRN/{FY}/00001"
    assert r["items"][0]["unit_cost"] == "190.00"           # net of the PO discount: 1900 / 10
    assert stock_of(db, catalog["ghee"]).quantity == D("20")
    assert po["items"][0]["quantity_received"] == "0.000"

    po = client.post(f"{PO}/{po['id']}/receipts/{r['id']}/confirm", headers=auth(superadmin_token), json={}).json()
    assert po["status"] == "partially_received" and po["items"][0]["quantity_received"] == "4.000"
    st = stock_of(db, catalog["ghee"])
    assert st.quantity == D("24")
    # weighted average: (20 × 200 + 4 × 190) / 24 = 198.3333
    assert st.avg_cost == D("198.3333")
    tx = db.execute(select(StockTransaction).where(StockTransaction.type == "purchase_receipt")).scalar_one()
    assert tx.quantity == D("4") and tx.balance_after == D("24") and tx.unit_cost == D("190.00")
    assert client.post(f"{PO}/{po['id']}/receipts/{r['id']}/confirm", headers=auth(superadmin_token), json={}).status_code == 409
    assert client.delete(f"{PO}/{po['id']}/receipts/{r['id']}", headers=auth(superadmin_token)).status_code == 409


def test_receipt_updates_product_purchase_cost_with_history(client, superadmin_token, catalog):
    s = make_supplier(client, superadmin_token)
    po = make_po(client, superadmin_token, s["id"], ITEMS(catalog))
    receive(client, superadmin_token, po, {po["items"][0]["id"]: 10})
    p = client.get(f"/api/v1/admin/products/{catalog['ghee_product']}", headers=auth(superadmin_token)).json()
    assert p["variants"][0]["price"]["purchase_cost"] == "190.00"
    assert p["variants"][0]["price"]["sale_value"] == "250.00"  # sale value and MRP untouched
    hist = client.get(f"/api/v1/admin/products/{catalog['ghee_product']}/price-history", headers=auth(superadmin_token)).json()
    assert hist[0]["note"].startswith("Cost from GRN/")


def test_receipt_can_skip_cost_update(client, superadmin_token, catalog):
    s = make_supplier(client, superadmin_token)
    po = make_po(client, superadmin_token, s["id"], ITEMS(catalog))
    po = receive(client, superadmin_token, po, {po["items"][0]["id"]: 10}, confirm=False)
    rid = po["receipts"][0]["id"]
    client.post(f"{PO}/{po['id']}/receipts/{rid}/confirm", headers=auth(superadmin_token), json={"update_product_cost": False})
    p = client.get(f"/api/v1/admin/products/{catalog['ghee_product']}", headers=auth(superadmin_token)).json()
    assert p["variants"][0]["price"]["purchase_cost"] == "200.00"


def test_cannot_over_receive_and_stale_drafts_are_rechecked(client, admin_token, catalog, db):
    s = make_supplier(client, admin_token)
    po = make_po(client, admin_token, s["id"], ITEMS(catalog))
    line = po["items"][1]["id"]  # 3 biscuits ordered
    r = client.post(f"{PO}/{po['id']}/receipts", headers=auth(admin_token), json={"items": [{"po_item_id": line, "quantity": "4"}]})
    assert r.status_code == 422 and "Only 3" in r.text
    # two drafts for the full quantity: the second can't be confirmed after the first
    a = receive(client, admin_token, po, {line: 3}, confirm=False)
    b = receive(client, admin_token, po, {line: 3}, confirm=False)
    first, second = b["receipts"][0]["id"], b["receipts"][1]["id"]
    client.post(f"{PO}/{po['id']}/receipts/{first}/confirm", headers=auth(admin_token), json={})
    r = client.post(f"{PO}/{po['id']}/receipts/{second}/confirm", headers=auth(admin_token), json={})
    assert r.status_code == 422 and r.json()["detail"] == "Quantities changed since this draft was saved"
    assert stock_of(db, catalog["bisc"]).quantity == D("3")
    assert a["id"] == po["id"]
    assert client.delete(f"{PO}/{po['id']}/receipts/{second}", headers=auth(admin_token)).status_code == 200


def test_full_receipt_completes_order(client, admin_token, catalog):
    s = make_supplier(client, admin_token)
    po = make_po(client, admin_token, s["id"], ITEMS(catalog))
    g, b = (i["id"] for i in po["items"])
    po = receive(client, admin_token, po, {g: 6, b: 3})
    assert po["status"] == "partially_received"
    po = receive(client, admin_token, po, {g: 4})
    assert po["status"] == "received" and po["received_value"] == po["total"] == "2348.96"
    r = client.post(f"{PO}/{po['id']}/receipts", headers=auth(admin_token), json={"items": [{"po_item_id": g, "quantity": "1"}]})
    assert r.status_code == 409


def test_close_partially_received(client, admin_token, catalog):
    s = make_supplier(client, admin_token)
    po = make_po(client, admin_token, s["id"], ITEMS(catalog))
    po = receive(client, admin_token, po, {po["items"][0]["id"]: 5})
    assert client.post(f"{PO}/{po['id']}/cancel", headers=auth(admin_token), json={}).status_code == 409
    r = client.post(f"{PO}/{po['id']}/close", headers=auth(admin_token), json={"reason": "Rest discontinued"})
    assert r.json()["status"] == "closed"


# ------------------------------------------------------------------ payments
def test_payments_against_received_value(client, admin_token, catalog):
    s = make_supplier(client, admin_token)
    po = make_po(client, admin_token, s["id"], ITEMS(catalog))
    r = client.post(PAY, headers=auth(admin_token), json={"supplier_id": s["id"], "purchase_order_id": po["id"], "amount": "1", "mode": "cash"})
    assert r.status_code == 422  # nothing received yet → nothing outstanding
    po = receive(client, admin_token, po, {po["items"][0]["id"]: 10})       # 1995.00 received
    assert po["payable"] == "1995.00" and po["payment_status"] == "unpaid"

    r = client.post(PAY, headers=auth(admin_token), json={"supplier_id": s["id"], "purchase_order_id": po["id"], "amount": "2000", "mode": "cash"})
    assert r.status_code == 422 and "1995.00" in r.text
    r = client.post(PAY, headers=auth(admin_token), json={"supplier_id": s["id"], "purchase_order_id": po["id"], "amount": "1000", "mode": "upi"})
    assert r.status_code == 422  # UPI needs a reference
    r = client.post(PAY, headers=auth(admin_token), json={"supplier_id": s["id"], "purchase_order_id": po["id"], "amount": "1000",
                                                          "mode": "upi", "reference_no": "UTR12345"})
    assert r.status_code == 201 and r.json()["payment_number"] == f"PAY/{FY}/00001"
    po = client.get(f"{PO}/{po['id']}", headers=auth(admin_token)).json()
    assert (po["paid"], po["outstanding"], po["payment_status"]) == ("1000.00", "995.00", "partial")
    client.post(PAY, headers=auth(admin_token), json={"supplier_id": s["id"], "purchase_order_id": po["id"], "amount": "995", "mode": "cash"})
    assert client.get(f"{PO}/{po['id']}", headers=auth(admin_token)).json()["payment_status"] == "paid"

    # advance without an order is allowed; future date and another supplier's order are not
    assert client.post(PAY, headers=auth(admin_token), json={"supplier_id": s["id"], "amount": "500", "mode": "cash"}).status_code == 201
    tomorrow = (date.today() + timedelta(days=1)).isoformat()
    assert client.post(PAY, headers=auth(admin_token), json={"supplier_id": s["id"], "amount": "5", "mode": "cash", "paid_on": tomorrow}).status_code == 422
    other = make_supplier(client, admin_token, name="Other")
    r = client.post(PAY, headers=auth(admin_token), json={"supplier_id": other["id"], "purchase_order_id": po["id"], "amount": "5", "mode": "cash"})
    assert r.status_code == 422

    sup = client.get(f"{SUP}/{s['id']}", headers=auth(admin_token)).json()
    # opening 0 + purchased 1995 − paid (1000 + 995 + 500) = −500 (an advance)
    assert sup["balance"]["purchased"] == "1995.00" and sup["balance"]["paid"] == "2495.00" and sup["balance"]["outstanding"] == "-500.00"
    listing = client.get(PAY, headers=auth(admin_token), params={"supplier_id": s["id"]}).json()
    assert listing["total"] == 3


# ------------------------------------------------------------------ returns
def test_purchase_return_reduces_stock_and_payable(client, admin_token, catalog, db):
    s = make_supplier(client, admin_token)
    po = make_po(client, admin_token, s["id"], ITEMS(catalog))
    b = po["items"][1]["id"]
    po = receive(client, admin_token, po, {b: 3})
    r = client.post(f"{PO}/{po['id']}/returns", headers=auth(admin_token), json={"reason": "Damaged", "items": [{"po_item_id": b, "quantity": "4"}]})
    assert r.status_code == 422 and "Only 3" in r.text
    r = client.post(f"{PO}/{po['id']}/returns", headers=auth(admin_token), json={"reason": "Damaged packs", "items": [{"po_item_id": b, "quantity": "1"}]})
    assert r.status_code == 201
    po = r.json()
    ret = po["returns"][0]
    assert ret["return_number"] == f"PRN/{FY}/00001" and ret["total"] == "117.99"   # 99.99 + 18 % = 117.9882 → 117.99
    assert po["items"][1]["quantity_returned"] == "1.000"
    assert po["payable"] == "235.97"                                              # 353.96 − 117.99
    assert stock_of(db, catalog["bisc"]).quantity == D("2")
    tx = db.execute(select(StockTransaction).where(StockTransaction.type == "purchase_return")).scalar_one()
    assert tx.quantity == D("-1") and "Damaged packs" in tx.note


def test_return_is_atomic_when_stock_is_short(client, admin_token, catalog, db):
    s = make_supplier(client, admin_token)
    po = make_po(client, admin_token, s["id"], ITEMS(catalog))
    g, b = (i["id"] for i in po["items"])
    po = receive(client, admin_token, po, {g: 10, b: 3})
    # sell-through simulated by an adjustment: biscuits drop to 1 on hand
    client.post("/api/v1/admin/inventory/adjustments", headers=auth(admin_token),
                json={"variant_id": catalog["bisc"], "direction": "out", "quantity": "2", "reason": "damaged"})
    ghee_before = stock_of(db, catalog["ghee"]).quantity
    r = client.post(f"{PO}/{po['id']}/returns", headers=auth(admin_token),
                    json={"reason": "Wrong items", "items": [{"po_item_id": g, "quantity": "2"}, {"po_item_id": b, "quantity": "3"}]})
    assert r.status_code == 409 and r.json()["code"] == "insufficient_stock"
    assert stock_of(db, catalog["ghee"]).quantity == ghee_before        # first line rolled back too
    po = client.get(f"{PO}/{po['id']}", headers=auth(admin_token)).json()
    assert po["returns"] == [] and po["items"][0]["quantity_returned"] == "0.000"


def test_cancel_discards_draft_receipts(client, admin_token, catalog):
    s = make_supplier(client, admin_token)
    po = make_po(client, admin_token, s["id"], ITEMS(catalog))
    po = receive(client, admin_token, po, {po["items"][0]["id"]: 1}, confirm=False)
    # drafts are discarded when an order is cancelled
    r = client.post(f"{PO}/{po['id']}/cancel", headers=auth(admin_token), json={})
    assert r.json()["status"] == "cancelled" and r.json()["receipts"] == []


# ------------------------------------------------------------------ lists, permissions, numbering
def test_po_list_filters(client, admin_token, catalog):
    a = make_supplier(client, admin_token, name="Alpha")
    b = make_supplier(client, admin_token, name="Beta")
    make_po(client, admin_token, a["id"], ITEMS(catalog), place=False)
    p2 = make_po(client, admin_token, b["id"], ITEMS(catalog))
    receive(client, admin_token, p2, {p2["items"][0]["id"]: 1})
    names = lambda **kw: [x["supplier"]["name"] for x in client.get(PO, headers=auth(admin_token), params=kw).json()["items"]]  # noqa: E731
    assert names(status="draft") == ["Alpha"]
    assert names(status="open") == ["Beta"]
    assert names(supplier_id=a["id"]) == ["Alpha"]
    assert names(q="beta") == ["Beta"]
    assert names(q=f"PO/{FY}/00001") == ["Alpha"]


def test_purchasing_permissions(client, customer_token, superadmin_token, db):
    from tests.conftest import login, make_staff

    for path in (SUP, PO, PAY):
        assert client.get(path, headers=auth(customer_token)).status_code == 403
    roles = {r["code"]: r for r in client.get("/api/v1/admin/roles", headers=auth(superadmin_token)).json()}
    client.put(f"/api/v1/admin/roles/{roles['admin']['id']}/permissions", headers=auth(superadmin_token),
               json={"permission_codes": ["products.manage"]})
    make_staff(db, email="noperm@example.com")
    t = login(client, "noperm@example.com")["access_token"]
    assert client.get(PO, headers=auth(t)).status_code == 403
    assert client.post(SUP, headers=auth(t), json={"name": "X Co", "state_code": "29"}).status_code == 403


def test_concurrent_numbering_is_gap_free_and_unique(client, admin_token, catalog):
    s = make_supplier(client, admin_token)

    def create(_):
        with TestClient(app) as c:
            r = c.post(PO, headers=auth(admin_token), json={"supplier_id": s["id"], "items": ITEMS(catalog)})
            return r.status_code, r.json().get("po_number")

    with concurrent.futures.ThreadPoolExecutor(max_workers=6) as ex:
        results = list(ex.map(create, range(12)))
    assert all(code == 201 for code, _ in results), results
    numbers = sorted(n for _, n in results)
    assert numbers == [f"PO/{FY}/{i:05d}" for i in range(1, 13)]


def test_audit_trail(client, superadmin_token, catalog):
    s = make_supplier(client, superadmin_token)
    po = make_po(client, superadmin_token, s["id"], ITEMS(catalog))
    receive(client, superadmin_token, po, {po["items"][0]["id"]: 2})
    actions = {x["action"] for x in client.get("/api/v1/admin/audit-logs", headers=auth(superadmin_token),
                                               params={"entity_type": "purchase_order", "page_size": 50}).json()["items"]}
    assert {"purchase_order.created", "purchase_order.placed", "purchase_receipt.drafted", "purchase_receipt.confirmed"} <= actions

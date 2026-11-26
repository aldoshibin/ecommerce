"""Phase 12: no N+1 queries. Each list/detail endpoint is measured with a small dataset and again with three
times as much data; the number of SQL statements must not grow with the number of rows shown."""
from contextlib import contextmanager

import pytest
from sqlalchemy import event

from app.core.database import engine
from tests.conftest import auth, make_category, make_product, register
from tests.test_fulfilment import deliver, partner
from tests.test_memberships import buy, make_plan, pay
from tests.test_orders import ADDR, API, fake_gateway, pay_online, place  # noqa: F401

CUSTOMER_PAGES = ["/orders", "/account/invoices", "/account/notifications", "/payments", "/cart", "/account/wishlist",
                  "/account/recently-viewed"]
STORE_PAGES = ["/store/products", "/store/products?sort=price_asc", "/store/home", "/store/search/suggest?q=Item"]
ADMIN_PAGES = ["/admin/orders", "/admin/products", "/admin/inventory", "/admin/customers", "/admin/invoices", "/admin/payments",
               "/admin/memberships/members", "/admin/notifications/outbox", "/admin/dashboard", "/admin/reports/products",
               "/admin/reports/customers", "/admin/reports/gst", "/admin/reports/inventory", "/admin/shipping/shipments",
               "/admin/coupons", "/admin/audit-logs"]


@contextmanager
def counting():
    n = {"q": 0}

    def before(*a, **k):
        n["q"] += 1

    event.listen(engine, "before_cursor_execute", before)
    try:
        yield n
    finally:
        event.remove(engine, "before_cursor_execute", before)


TRACE = {}


def measure(client, token, path):
    client.get(f"{API}{path}", headers=auth(token))          # warm caches (settings) so both runs are comparable
    import collections, os, re  # noqa
    stmts = collections.Counter()

    def rec(conn, cursor, statement, *a):
        stmts[re.sub(r"\s+", " ", statement)[:160]] += 1

    if os.environ.get("TRACE_PATH") == path:
        event.listen(engine, "before_cursor_execute", rec)
    with counting() as n:
        r = client.get(f"{API}{path}", headers=auth(token))
    if os.environ.get("TRACE_PATH") == path:
        event.remove(engine, "before_cursor_execute", rec)
        print("\nTRACE", n["q"], *[f"\n{c} × {q}" for q, c in stmts.most_common(12)])
    assert r.status_code == 200, (path, r.text[:200])
    return n["q"]


def grow(client, superadmin_token, tokens, cat, plan, p, k, offset):
    """Add k products, k customers each with a paid + delivered order (invoice, payment, shipment, notifications),
    a membership, a wishlist item and a viewed product."""
    for i in range(k):
        j = offset + i
        prod = make_product(client, superadmin_token, cat["id"], name=f"Item {j}", sku=f"ITEM-{j}",
                            variant={"sale_value": "100.00", "mrp": "120.00", "opening_stock": "50", "purchase_cost": "70.00"})
        tok = register(client, f"c{j}@example.com", f"98765{j:05d}", name=f"Customer {j}")["access_token"]
        a = client.post(f"{API}/account/addresses", headers=auth(tok), json={**ADDR, "phone": f"98765{j:05d}"}).json()
        c = {"token": tok, "address_id": a["id"]}
        for q in (prod, *[x for x in tokens["products"][:2]]):
            client.put(f"{API}/cart/items", headers=auth(tok), json={"variant_id": q["variants"][0]["id"], "quantity": "1"})
        o = place(client, c, "online")
        pay_online(client, c, o)
        deliver(client, superadmin_token, o["id"], p["id"])
        client.put(f"{API}/cart/items", headers=auth(tok), json={"variant_id": prod["variants"][0]["id"], "quantity": "1"})
        m = buy(client, tok, plan["id"])
        pay(client, superadmin_token, m["id"], m["amount_due"])
        # the measuring customer also accumulates rows
        main = tokens["main"]
        client.put(f"{API}/cart/items", headers=auth(main["token"]), json={"variant_id": prod["variants"][0]["id"], "quantity": "1"})
        client.post(f"{API}/account/wishlist/{prod['id']}", headers=auth(main["token"]))
        client.get(f"{API}/store/products/{prod['slug']}", headers=auth(main["token"]))
        mo = place(client, main, "online")
        pay_online(client, main, mo)
        deliver(client, superadmin_token, mo["id"], p["id"])
        client.put(f"{API}/cart/items", headers=auth(main["token"]), json={"variant_id": prod["variants"][0]["id"], "quantity": "1"})
        tokens["products"].append(prod)


def fill_cart(client, tokens):
    """Every product in the measuring customer's cart, so the cart page grows with the data too."""
    for prod in tokens["products"]:
        r = client.put(f"{API}/cart/items", headers=auth(tokens["main"]["token"]), json={"variant_id": prod["variants"][0]["id"], "quantity": "1"})
        assert r.status_code == 200, r.text
    n = len(client.get(f"{API}/cart", headers=auth(tokens["main"]["token"])).json()["items"])
    assert n == len(tokens["products"])


@pytest.fixture
def world(client, superadmin_token, fake_gateway):
    cat = make_category(client, superadmin_token, "Pantry")
    plan = make_plan(client, superadmin_token, fee="99")
    p = partner(client, superadmin_token)
    main = register(client, "main@example.com", "9876599999", name="Main Shopper")["access_token"]
    a = client.post(f"{API}/account/addresses", headers=auth(main), json={**ADDR, "phone": "9876599999"}).json()
    tokens = {"main": {"token": main, "address_id": a["id"]}, "products": []}
    return client, superadmin_token, tokens, cat, plan, p


def test_query_counts_do_not_grow_with_data(world):
    client, admin, tokens, cat, plan, p = world
    grow(client, admin, tokens, cat, plan, p, 2, 0)
    pages = [(path, tokens["main"]["token"]) for path in CUSTOMER_PAGES] + [(path, None) for path in STORE_PAGES] + \
            [(path, admin) for path in ADMIN_PAGES]
    fill_cart(client, tokens)
    small = {path: measure(client, tok, path) for path, tok in pages}
    grow(client, admin, tokens, cat, plan, p, 4, 2)                          # three times as many rows everywhere
    fill_cart(client, tokens)
    large = {path: measure(client, tok, path) for path, tok in pages}
    grew = {path: (small[path], large[path]) for path in small if large[path] > small[path]}
    print("\nQUERIES", {k: v for k, v in large.items()})
    assert grew == {}, f"query count grows with data (N+1): {grew}"
    assert max(large.values()) <= 40, large

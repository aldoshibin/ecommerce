"""Build a large, realistic database for performance testing (never run against your real database).

    PERF_DATABASE_URL=mysql+pymysql://ecom:ecom_pass@127.0.0.1:3306/ecom_perf?charset=utf8mb4 \
        python scripts/perf_seed.py --products 300 --customers 1000 --days 365

1. Wipes the target database and migrates it.
2. Creates the catalogue and ~60 real orders through the API (COD and online; packed, shipped, delivered, cancelled;
   invoices, payments, shipments, stock movements) — so every figure is produced by the real code.
3. Clones those orders across the past year (orders, items, invoices, payments, shipments, stock ledger) with SQL,
   spreading them over the customers, until there are ~60 × days orders.
"""
import argparse
import os
import random
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

p = argparse.ArgumentParser()
p.add_argument("--products", type=int, default=300)
p.add_argument("--customers", type=int, default=1000)
p.add_argument("--days", type=int, default=365)
args = p.parse_args()

url = os.environ.get("PERF_DATABASE_URL")
if not url or "perf" not in url:
    sys.exit("Set PERF_DATABASE_URL to a database whose name contains 'perf' (it will be wiped).")
os.environ.update(DATABASE_URL=url, PAYMENT_GATEWAY="fake", RATE_LIMIT_ENABLED="false", EMAIL_BACKEND="console", SMS_BACKEND="console")

import subprocess  # noqa: E402

from sqlalchemy import create_engine, text  # noqa: E402

eng = create_engine(url)
with eng.begin() as c:
    c.execute(text("SET FOREIGN_KEY_CHECKS=0"))
    for (t,) in c.execute(text("SHOW TABLES")).all():
        c.execute(text(f"DROP TABLE `{t}`"))
    c.execute(text("SET FOREIGN_KEY_CHECKS=1"))
subprocess.run([sys.executable, "-m", "alembic", "upgrade", "head"], cwd=ROOT, check=True, env={**os.environ, "ALEMBIC_DATABASE_URL": url},
               capture_output=True)
subprocess.run([sys.executable, "-m", "app.seeds.seed", "--demo-plans"], cwd=ROOT, check=True, env=os.environ, capture_output=True)

from fastapi.testclient import TestClient  # noqa: E402

from app.core.config import settings  # noqa: E402
from app.main import app  # noqa: E402

t0 = time.time()
c = TestClient(app)
API = "/api/v1"
tok = c.post(f"{API}/auth/login", json={"email": settings.SUPERADMIN_EMAIL, "password": settings.SUPERADMIN_PASSWORD}).json()["access_token"]
H = {"Authorization": f"Bearer {tok}"}


def ok(r, code=(200, 201)):
    assert r.status_code in code, r.text[:400]
    return r.json()


rng = random.Random(42)
cats = [ok(c.post(f"{API}/admin/categories", headers=H, json={"name": n, "default_gst_rate": g}))
        for n, g in (("Dairy", "5"), ("Staples", "5"), ("Snacks", "5"), ("Beverages", "18"), ("Household", "18"), ("Personal care", "18"),
                     ("Fruits", "0"), ("Bakery", "5"), ("Frozen", "5"), ("Baby care", "5"))]
variants = []
for i in range(args.products):
    cat = cats[i % len(cats)]
    sale = rng.choice([25, 40, 55, 89, 120, 150, 199, 249, 320, 450, 599, 899])
    prod = ok(c.post(f"{API}/admin/products", headers=H, json={
        "name": f"{cat['name']} item {i:04d}", "category_id": cat["id"], "hsn_code": "2106", "gst_rate": cat["default_gst_rate"],
        "price_includes_gst": True, "unit": "pcs", "status": "active", "is_featured": i < 12,
        "variants": [{"sku": f"PERF-{i:05d}", "sale_value": f"{sale}.00", "mrp": f"{int(sale * 1.15)}.00", "opening_stock": "100000",
                      "purchase_cost": f"{sale * 0.7:.2f}"}]}))
    variants.append(prod["variants"][0]["id"])
partner = ok(c.post(f"{API}/admin/shipping/partners", headers=H, json={"name": "Blue Dart", "tracking_url": "https://t.example/{tracking}"}))
print(f"catalogue: {len(variants)} products in {time.time() - t0:.0f}s")

# customers: a handful through the API (to get one real password hash), the rest copied in bulk
base = []
for i in range(8):
    r = ok(c.post(f"{API}/auth/register", json={"full_name": f"Template Customer {i}", "email": f"tc{i}@perf.example", "phone": f"90000000{i:02d}",
                                                "password": "Perf-12345"}), (201,))
    t = r["access_token"]
    a = ok(c.post(f"{API}/account/addresses", headers={"Authorization": f"Bearer {t}"}, json={
        "label": "Home", "full_name": f"Template Customer {i}", "phone": f"90000000{i:02d}", "line1": "1 MG Road", "city": "Bengaluru",
        "state": "Karnataka", "state_code": "29" if i % 3 else "27", "pincode": "560001", "is_default": True}))
    base.append({"token": t, "address_id": a["id"]})
with eng.begin() as conn:
    tmpl = conn.execute(text("SELECT role_id, password_hash FROM users WHERE email='tc0@perf.example'")).one()
    rows = [{"r": tmpl.role_id, "n": f"Customer {i:05d}", "e": f"c{i:05d}@perf.example", "p": f"91{i:08d}", "h": tmpl.password_hash}
            for i in range(args.customers)]
    conn.execute(text("INSERT INTO users (role_id, full_name, email, phone, password_hash, is_active, is_email_verified, is_phone_verified, "
                      "token_version, marketing_email, marketing_sms, created_at, updated_at) VALUES (:r, :n, :e, :p, :h, 1, 0, 0, 0, 1, 0, "
                      "NOW() - INTERVAL FLOOR(RAND()*400) DAY, NOW())"), rows)
    user_ids = [r[0] for r in conn.execute(text("SELECT id FROM users WHERE email LIKE 'c%@perf.example'")).all()]

# ~60 real orders through the API
orders = []
for i in range(60):
    cu = base[i % len(base)]
    h = {"Authorization": f"Bearer {cu['token']}"}
    for v in rng.sample(variants, rng.randint(1, 6)):
        ok(c.put(f"{API}/cart/items", headers=h, json={"variant_id": v, "quantity": str(rng.randint(1, 3))}))
    q = ok(c.get(f"{API}/cart", headers=h, params={"address_id": cu["address_id"]}))["quote"]
    method = "online" if i % 2 or float(q["totals"]["grand_total"]) > 5000 else "cod"   # COD has a ₹5,000 limit
    o = ok(c.post(f"{API}/orders", headers=h, json={"payment_method": method, "address_id": cu["address_id"],
                                                     "expected_total": q["totals"]["grand_total"]}), (201,))
    if method == "online":
        pay = ok(c.post(f"{API}/orders/{o['id']}/pay", headers=h))
        done = ok(c.post(f"{API}/payments/fake-checkout", headers=h, json={"gateway_order_id": pay["gateway_order_id"], "outcome": "success"}))
        ok(c.post(f"{API}/payments/verify", headers=h, json=done))
    fate = i % 10
    if fate == 9:
        ok(c.post(f"{API}/admin/orders/{o['id']}/cancel", headers=H, json={"reason": "Customer changed their mind"}))
    elif fate >= 1:
        for s in ("processing", "packed"):
            ok(c.post(f"{API}/admin/orders/{o['id']}/status", headers=H, json={"status": s}))
        ok(c.post(f"{API}/admin/orders/{o['id']}/ship", headers=H, json={"partner_id": partner["id"], "tracking_number": f"AWB{i:06d}"}))
        if fate >= 3:
            ok(c.post(f"{API}/admin/orders/{o['id']}/shipment-events", headers=H, json={"status": "delivered"}))
    orders.append(o["id"])
print(f"{len(orders)} template orders through the API in {time.time() - t0:.0f}s")


def cols(conn, table, skip=("id",)):
    return [r[0] for r in conn.execute(text(f"SHOW COLUMNS FROM `{table}`")).all() if r[0] not in skip]


ids = ",".join(map(str, orders))
with eng.begin() as conn:
    oc, ic, vc, pc, sc = (cols(conn, t) for t in ("orders", "order_items", "invoices", "payments", "shipments"))
    tc = cols(conn, "stock_transactions")
    for k in range(1, args.days):
        sel_o = []
        for col in oc:
            if col == "order_number":
                sel_o.append(f"CONCAT('P', {k}, '-', o.order_number)")
            elif col == "user_id":
                sel_o.append(f"ELT(1 + FLOOR(RAND() * {min(len(user_ids), 200)}), {','.join(map(str, rng.sample(user_ids, min(len(user_ids), 200))))})")
            elif col.endswith("_at") or col == "payment_due_by":
                sel_o.append(f"o.{col} - INTERVAL {k} DAY + INTERVAL FLOOR(RAND()*600) MINUTE")
            else:
                sel_o.append(f"o.`{col}`")
        conn.execute(text(f"INSERT INTO orders ({','.join('`'+x+'`' for x in oc)}) SELECT {','.join(sel_o)} FROM orders o WHERE o.id IN ({ids})"))
        # map template → clone by order number
        m = f"JOIN orders n ON n.order_number = CONCAT('P', {k}, '-', o.order_number)"
        sel_i = ["n.id" if x == "order_id" else f"i.`{x}`" for x in ic]
        conn.execute(text(f"INSERT INTO order_items ({','.join('`'+x+'`' for x in ic)}) SELECT {','.join(sel_i)} "
                          f"FROM order_items i JOIN orders o ON o.id = i.order_id {m} WHERE o.id IN ({ids})"))
        sel_v = []
        for x in vc:
            sel_v.append({"order_id": "n.id", "user_id": "n.user_id", "number": f"CONCAT('P', {k}, '-', v.number)",
                          "original_invoice_id": "NULL", "return_id": "NULL"}.get(x, f"v.`{x}` - INTERVAL {k} DAY" if x.endswith("_at") else f"v.`{x}`"))
        conn.execute(text(f"INSERT INTO invoices ({','.join('`'+x+'`' for x in vc)}) SELECT {','.join(sel_v)} "
                          f"FROM invoices v JOIN orders o ON o.id = v.order_id {m} WHERE o.id IN ({ids}) AND v.doc_type = 'invoice'"))
        sel_p = []
        for x in pc:
            sel_p.append({"order_id": "n.id", "user_id": "n.user_id",
                          "gateway_order_id": f"IF(p.gateway_order_id IS NULL, NULL, CONCAT('P', {k}, '-', p.gateway_order_id))",
                          "gateway_payment_id": f"IF(p.gateway_payment_id IS NULL, NULL, CONCAT('P', {k}, '-', p.gateway_payment_id))"}
                         .get(x, f"p.`{x}` - INTERVAL {k} DAY" if x.endswith("_at") else f"p.`{x}`"))
        conn.execute(text(f"INSERT INTO payments ({','.join('`'+x+'`' for x in pc)}) SELECT {','.join(sel_p)} "
                          f"FROM payments p JOIN orders o ON o.id = p.order_id {m} WHERE o.id IN ({ids})"))
        sel_s = ["n.id" if x == "order_id" else (f"s.`{x}` - INTERVAL {k} DAY" if x.endswith("_at") else f"s.`{x}`") for x in sc]
        conn.execute(text(f"INSERT INTO shipments ({','.join('`'+x+'`' for x in sc)}) SELECT {','.join(sel_s)} "
                          f"FROM shipments s JOIN orders o ON o.id = s.order_id {m} WHERE o.id IN ({ids})"))
        sel_t = [{"reference_id": "(CAST(n.id AS CHAR) COLLATE utf8mb4_unicode_ci)"}.get(x, f"t.`{x}` - INTERVAL {k} DAY" if x.endswith("_at") else f"t.`{x}`") for x in tc]
        conn.execute(text(f"INSERT INTO stock_transactions ({','.join('`'+x+'`' for x in tc)}) SELECT {','.join(sel_t)} "
                          f"FROM stock_transactions t JOIN orders o ON t.reference_type = 'order' AND t.reference_id = (CAST(o.id AS CHAR) COLLATE utf8mb4_unicode_ci) {m} "
                          f"WHERE o.id IN ({ids})"))
        if k % 50 == 0:
            print(f"  cloned {k} days…")
    n = conn.execute(text("SELECT COUNT(*) FROM orders")).scalar()
    ni = conn.execute(text("SELECT COUNT(*) FROM order_items")).scalar()
    nv = conn.execute(text("SELECT COUNT(*) FROM invoices")).scalar()
    conn.execute(text("ANALYZE TABLE orders, order_items, invoices, payments, shipments, stock_transactions, users"))
print(f"done in {time.time() - t0:.0f}s: {n} orders, {ni} order lines, {nv} invoices, {len(user_ids) + 8} customers")

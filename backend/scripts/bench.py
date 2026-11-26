"""Time the heaviest API calls against the performance database built by scripts/perf_seed.py.

    PERF_DATABASE_URL=mysql+pymysql://ecom:ecom_pass@127.0.0.1:3306/ecom_perf?charset=utf8mb4 python scripts/bench.py [--json out.json]

Each call runs once to warm up and then 5 times; the median and the slowest are reported, with the number of SQL statements.
"""
import argparse
import json
import os
import statistics
import sys
import time
from datetime import date, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
url = os.environ.get("PERF_DATABASE_URL")
if not url:
    sys.exit("Set PERF_DATABASE_URL (see scripts/perf_seed.py)")
os.environ.update(DATABASE_URL=url, RATE_LIMIT_ENABLED="false")

from fastapi.testclient import TestClient  # noqa: E402
from sqlalchemy import event  # noqa: E402

from app.core.config import settings  # noqa: E402
from app.core.database import engine  # noqa: E402
from app.main import app  # noqa: E402

ap = argparse.ArgumentParser()
ap.add_argument("--json")
args = ap.parse_args()

c = TestClient(app)
API = "/api/v1"
admin = {"Authorization": "Bearer " + c.post(f"{API}/auth/login", json={"email": settings.SUPERADMIN_EMAIL,
                                                                         "password": settings.SUPERADMIN_PASSWORD}).json()["access_token"]}
cust = {"Authorization": "Bearer " + c.post(f"{API}/auth/login", json={"email": "tc1@perf.example", "password": "Perf-12345"}).json()["access_token"]}
today = date.today()
year = {"date_from": (today - timedelta(days=364)).isoformat(), "date_to": today.isoformat()}

CALLS = [
    ("Store: product listing", "/store/products", None, {}),
    ("Store: listing, price sort + filter", "/store/products", None, {"sort": "price_asc", "price_max": "300", "in_stock": "true"}),
    ("Store: search", "/store/products", None, {"q": "item 01"}),
    ("Store: search suggestions", "/store/search/suggest", None, {"q": "dairy"}),
    ("Store: home page", "/store/home", None, {}),
    ("Customer: my orders", "/orders", cust, {}),
    ("Customer: cart", "/cart", cust, {}),
    ("Admin: dashboard", "/admin/dashboard", admin, {}),
    ("Admin: orders list", "/admin/orders", admin, {}),
    ("Admin: orders, status filter", "/admin/orders", admin, {"status": "delivered"}),
    ("Admin: orders, search", "/admin/orders", admin, {"q": "Customer 0042"}),
    ("Admin: orders, date range", "/admin/orders", admin, {"date_from": (today - timedelta(days=30)).isoformat()}),
    ("Admin: customers search", "/admin/customers", admin, {"q": "c0042"}),
    ("Admin: products", "/admin/products", admin, {}),
    ("Admin: inventory", "/admin/inventory", admin, {}),
    ("Admin: invoices register", "/admin/invoices", admin, {}),
    ("Admin: payments", "/admin/payments", admin, {}),
    ("Report: sales by day (this month)", "/admin/reports/sales", admin, {}),
    ("Report: sales by month (year)", "/admin/reports/sales", admin, {**year, "group": "month"}),
    ("Report: products (year)", "/admin/reports/products", admin, year),
    ("Report: categories (year)", "/admin/reports/categories", admin, year),
    ("Report: customers (year)", "/admin/reports/customers", admin, year),
    ("Report: GST (year)", "/admin/reports/gst", admin, year),
    ("Report: P&L (year)", "/admin/reports/pnl", admin, year),
    ("Report: inventory (year)", "/admin/reports/inventory", admin, year),
    ("Export: products (year) Excel", "/admin/reports/products/export", admin, {**year, "format": "xlsx"}),
    ("Export: GST (year) PDF", "/admin/reports/gst/export", admin, {**year, "format": "pdf"}),
]

n = {"q": 0}
event.listen(engine, "before_cursor_execute", lambda *a, **k: n.__setitem__("q", n["q"] + 1))
results = []
for label, path, h, params in CALLS:
    r = c.get(f"{API}{path}", headers=h or {}, params=params)
    assert r.status_code == 200, (label, r.status_code, r.text[:300])
    times = []
    for _ in range(5):
        n["q"] = 0
        t = time.perf_counter()
        c.get(f"{API}{path}", headers=h or {}, params=params)
        times.append((time.perf_counter() - t) * 1000)
    results.append({"call": label, "median_ms": round(statistics.median(times)), "max_ms": round(max(times)), "queries": n["q"]})
    print(f"{label:40s} {statistics.median(times):8.0f} ms  (max {max(times):6.0f})  {n['q']:3d} queries")
if args.json:
    Path(args.json).write_text(json.dumps(results, indent=1))

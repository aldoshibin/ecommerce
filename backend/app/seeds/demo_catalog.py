"""Optional demo catalogue so the storefront has something to show.

    python -m app.seeds.demo_catalog

Creates categories, brands, ~20 products with simple generated packshot images, opening stock,
a few approved reviews and homepage banners. Everything goes through the real API (with the
Super Admin account from .env), so the same validation applies as in the admin. Skips itself if
the demo categories already exist. Not for production data.
"""
from decimal import Decimal
import io
import os
import sys
from pathlib import Path
from random import Random

os.environ.setdefault("RATE_LIMIT_ENABLED", "false")  # many API calls in a row from one script

from fastapi.testclient import TestClient  # noqa: E402
from PIL import Image, ImageDraw, ImageFont  # noqa: E402

from app.core.config import settings  # noqa: E402
from app.main import app  # noqa: E402

# Fonts bundled with the app (also used for invoice PDFs), so this works on Windows, macOS and Linux.
_FONTS = Path(__file__).resolve().parents[1] / "assets" / "fonts"
FONT = str(_FONTS / "DejaVuSans-Bold.ttf")
FONT_REG = str(_FONTS / "DejaVuSans.ttf")

CATEGORIES = {
    "Dairy & Eggs": ["Milk", "Ghee & Butter", "Paneer & Curd"],
    "Staples": ["Rice", "Atta & Flour", "Dal & Pulses"],
    "Snacks": ["Namkeen", "Biscuits"],
    "Beverages": ["Tea & Coffee", "Juices"],
    "Household": ["Cleaning"],
}
BRANDS = {"Amul": "#1f4fa3", "Nandini": "#2e7d32", "Daawat": "#8e1b1b", "Aashirvaad": "#c46a1b", "Tata": "#123b7a",
          "Haldiram's": "#c62828", "Britannia": "#b71c1c", "Real": "#e65100", "Surf Excel": "#0d47a1", "Organic Tattva": "#5d7a1f"}

# name, brand, (category, sub), gst, incl, unit, variants[(name, sale, mrp, stock)], featured, description
PRODUCTS = [
    ("Amul Taaza Toned Milk", "Amul", ("Dairy & Eggs", "Milk"), "0", True, "pcs", [("1 L", "56", "56", 120)], False, "Pasteurised toned milk, 3% fat."),
    ("Nandini Good Life Milk", "Nandini", ("Dairy & Eggs", "Milk"), "5", True, "pcs", [("500 ml", "34", "35", 80), ("1 L", "66", "68", 60)], False, "UHT treated milk with a long shelf life."),
    ("Amul Pure Ghee", "Amul", ("Dairy & Eggs", "Ghee & Butter"), "5", True, "pcs", [("500 ml", "310", "345", 40), ("1 L", "599", "665", 25)], True, "Rich, granular ghee made from fresh cream."),
    ("Amul Butter", "Amul", ("Dairy & Eggs", "Ghee & Butter"), "5", True, "pcs", [("100 g", "58", "60", 70), ("500 g", "275", "285", 4)], False, "Pasteurised salted butter."),
    ("Amul Malai Paneer", "Amul", ("Dairy & Eggs", "Paneer & Curd"), "5", True, "pcs", [("200 g", "90", "95", 0)], False, "Soft, fresh cottage cheese."),
    ("Nandini Thick Curd", "Nandini", ("Dairy & Eggs", "Paneer & Curd"), "5", True, "pcs", [("400 g", "30", "32", 50)], False, "Set curd made from toned milk."),
    ("Daawat Rozana Basmati Rice", "Daawat", ("Staples", "Rice"), "5", True, "pcs", [("1 kg", "105", "129", 90), ("5 kg", "499", "610", 30)], True, "Everyday basmati with long, fluffy grains."),
    ("Daawat Sona Masoori", "Daawat", ("Staples", "Rice"), "5", True, "pcs", [("5 kg", "385", "450", 3)], False, "Light, aromatic South Indian rice."),
    ("Aashirvaad Whole Wheat Atta", "Aashirvaad", ("Staples", "Atta & Flour"), "5", True, "pcs", [("5 kg", "265", "295", 60), ("10 kg", "510", "560", 20)], True, "Made from whole grains for soft rotis."),
    ("Organic Tattva Toor Dal", "Organic Tattva", ("Staples", "Dal & Pulses"), "5", True, "pcs", [("1 kg", "189", "225", 35)], False, "Certified organic, unpolished toor dal."),
    ("Tata Sampann Moong Dal", "Tata", ("Staples", "Dal & Pulses"), "5", True, "pcs", [("500 g", "92", "105", 45)], False, "Unpolished yellow moong dal."),
    ("Haldiram's Aloo Bhujia", "Haldiram's", ("Snacks", "Namkeen"), "5", True, "pcs", [("200 g", "55", "60", 100), ("1 kg", "235", "260", 12)], True, "Crispy potato and gram flour noodles."),
    ("Haldiram's Moong Dal", "Haldiram's", ("Snacks", "Namkeen"), "5", True, "pcs", [("150 g", "45", "50", 70)], False, "Salted, fried moong dal."),
    ("Britannia Good Day Cashew", "Britannia", ("Snacks", "Biscuits"), "18", True, "pcs", [("200 g", "40", "45", 150)], False, "Butter cookies with cashew bits."),
    ("Britannia Marie Gold", "Britannia", ("Snacks", "Biscuits"), "18", True, "pcs", [("250 g", "35", "40", 2)], False, "Light tea-time biscuits."),
    ("Tata Tea Gold", "Tata", ("Beverages", "Tea & Coffee"), "5", True, "pcs", [("500 g", "285", "320", 40), ("1 kg", "545", "610", 15)], True, "Assam CTC blended with long leaves."),
    ("Real Mixed Fruit Juice", "Real", ("Beverages", "Juices"), "18", False, "pcs", [("1 L", "99", "130", 55)], False, "No added preservatives."),
    ("Surf Excel Easy Wash", "Surf Excel", ("Household", "Cleaning"), "18", False, "pcs", [("1 kg", "120", "150", 80)], False, "Detergent powder that removes tough stains."),
    ("Surf Excel Matic Liquid", "Surf Excel", ("Household", "Cleaning"), "18", False, "pcs", [("1 L", "199", "250", 0)], False, "For front-load washing machines."),
]
REVIEWS = [(5, "Excellent quality", "Fresh and exactly as described. Will buy again."), (4, "Good value", "Good product for the price."),
           (5, "Family favourite", "We order this every week."), (3, "Okay", "Decent, packaging could be better.")]


def packshot(name: str, variant: str, colour: str, seed: int) -> bytes:
    """A clean, simple product image: a coloured pack with the product name on a white background."""
    rnd = Random(seed)
    W = 900
    img = Image.new("RGB", (W, W), "white")
    d = ImageDraw.Draw(img)
    rgb = tuple(int(colour[i:i + 2], 16) for i in (1, 3, 5))
    light = tuple(min(255, c + 70) for c in rgb)
    d.ellipse((140, 700, 760, 780), fill=(236, 236, 236))
    shape = rnd.choice(["box", "jar", "pouch"])
    if shape == "jar":
        d.rounded_rectangle((250, 220, 650, 740), 70, fill=rgb)
        d.rounded_rectangle((280, 150, 620, 250), 30, fill=light)
    elif shape == "pouch":
        d.polygon([(230, 170), (670, 170), (700, 740), (200, 740)], fill=rgb)
        d.rectangle((230, 170, 670, 215), fill=light)
    else:
        d.rounded_rectangle((220, 160, 680, 740), 28, fill=rgb)
    d.rounded_rectangle((250, 380, 650, 600), 22, fill="white")
    words, lines, cur = name.split(), [], ""
    font = ImageFont.truetype(FONT, 38)
    for w in words:
        test = f"{cur} {w}".strip()
        if d.textlength(test, font=font) > 360 and cur:
            lines.append(cur)
            cur = w
        else:
            cur = test
    lines.append(cur)
    y = 490 - 24 * len(lines)
    for ln in lines[:3]:
        d.text((450, y), ln, font=font, fill=rgb, anchor="mm")
        y += 48
    d.text((450, 650), variant, font=ImageFont.truetype(FONT_REG, 34), fill="white", anchor="mm")
    buf = io.BytesIO()
    img.save(buf, "PNG")
    return buf.getvalue()


def banner(title: str, colours: tuple[str, str], seed: int) -> bytes:
    W, H = 2400, 800
    a = tuple(int(colours[0][i:i + 2], 16) for i in (1, 3, 5))
    b = tuple(int(colours[1][i:i + 2], 16) for i in (1, 3, 5))
    img = Image.new("RGB", (W, H))
    d = ImageDraw.Draw(img)
    for x in range(W):
        t = x / W
        d.line([(x, 0), (x, H)], fill=tuple(int(a[i] + (b[i] - a[i]) * t) for i in range(3)))
    rnd = Random(seed)
    for _ in range(14):
        r = rnd.randint(60, 220)
        cx, cy = rnd.randint(1300, 2350), rnd.randint(-50, 850)
        d.ellipse((cx - r, cy - r, cx + r, cy + r), outline=(255, 255, 255), width=6)
    buf = io.BytesIO()
    img.save(buf, "PNG")
    return buf.getvalue()


def main() -> int:
    with TestClient(app) as c:
        def call(method, path, token=None, **kw):
            r = c.request(method, f"/api/v1{path}", headers={"Authorization": f"Bearer {token}"} if token else {}, **kw)
            if r.status_code >= 400:
                raise SystemExit(f"{method} {path} → {r.status_code}: {r.text[:300]}")
            return r.json() if r.content else None

        t = call("POST", "/auth/login", json={"email": settings.SUPERADMIN_EMAIL, "password": settings.SUPERADMIN_PASSWORD})["access_token"]
        existing = {x["name"] for x in call("GET", "/admin/categories", t)}
        if "Dairy & Eggs" in existing:
            print("Demo catalogue already present — nothing to do.")
            return 0

        cats = {}
        for i, (top, subs) in enumerate(CATEGORIES.items()):
            parent = call("POST", "/admin/categories", t, json={"name": top, "sort_order": i})
            cats[(top, None)] = parent["id"]
            for j, s in enumerate(subs):
                cats[(top, s)] = call("POST", "/admin/categories", t, json={"name": s, "parent_id": parent["id"], "sort_order": j})["id"]
        have_brands = {b["name"]: b["id"] for b in call("GET", "/admin/brands", t, params={"page_size": 100})["items"]}
        brands = {n: have_brands.get(n) or call("POST", "/admin/brands", t, json={"name": n})["id"] for n in BRANDS}

        created = []
        for k, (name, brand, (top, sub), gst, incl, unit, variants, featured, desc) in enumerate(PRODUCTS):
            body = {"name": name, "brand_id": brands[brand], "category_id": cats[(top, None)], "subcategory_id": cats[(top, sub)],
                    "hsn_code": "0401" if top == "Dairy & Eggs" else "1006" if sub == "Rice" else "2106", "gst_rate": gst,
                    "price_includes_gst": incl, "unit": unit, "status": "active", "is_featured": featured, "description": desc,
                    "has_variants": len(variants) > 1,
                    "variants": [{"sku": f"DEMO-{k:02d}-{i}", "name": vn, "attributes": {"size": vn}, "sale_value": s, "mrp": m,
                                  "opening_stock": str(q), "is_default": i == 0,
                                  # a typical grocery cost: about 78 % of the selling price before GST
                                  "purchase_cost": str((Decimal(s) / (1 + Decimal(gst) / 100 if incl else 1) * Decimal("0.78")).quantize(Decimal("0.01")))}
                                 for i, (vn, s, m, q) in enumerate(variants)]}
            p = call("POST", "/admin/products", t, json=body)
            img = packshot(name, variants[0][0], BRANDS[brand], k)
            call("POST", f"/admin/products/{p['id']}/images", t, files=[("files", (f"{k}.png", img, "image/png"))])
            created.append(p)

        hero = [("Fresh deals every morning", "Up to 25% off staples this week", "/category/staples", "Shop staples", ("#14532d", "#3f9d6b")),
                ("Members save more", "Silver, Gold and Platinum plans from ₹499", "/membership", "See plans", ("#7c4a03", "#d4a017"))]
        for i, (title, sub, link, cta, cols) in enumerate(hero):
            b = call("POST", "/admin/banners", t, json={"title": title, "subtitle": sub, "link_url": link, "cta_label": cta, "theme": "dark", "sort_order": i})
            call("POST", f"/admin/banners/{b['id']}/image", t, files={"file": ("b.png", banner(title, cols, i), "image/png")})
        for i, (title, sub, link) in enumerate([("Free delivery", "On orders of ₹499 or more", "/shop"),
                                                ("New: organic dals", "Unpolished and certified", "/category/dal-pulses"),
                                                ("Tea-time favourites", "Biscuits and namkeen", "/category/snacks")]):
            call("POST", "/admin/banners", t, json={"title": title, "subtitle": sub, "link_url": link, "placement": "strip", "sort_order": i})

        rnd = Random(7)
        shoppers = []
        for i, nm in enumerate(["Meera Iyer", "Arjun Rao", "Fatima Khan"]):
            email = f"demo.shopper{i + 1}@example.com"
            r = c.post("/api/v1/auth/register", json={"full_name": nm, "email": email, "password": "Demo@12345", "phone": f"98450000{i:02d}"})
            tok = r.json()["access_token"] if r.status_code == 201 else call("POST", "/auth/login", json={"email": email, "password": "Demo@12345"})["access_token"]
            shoppers.append(tok)
        for p in created[:12]:
            for tok in rnd.sample(shoppers, rnd.randint(1, 3)):
                rating, title, text = rnd.choice(REVIEWS)
                call("PUT", f"/store/products/{p['slug']}/reviews", tok, json={"rating": rating, "title": title, "body": text})
        pending = call("GET", "/admin/reviews", t, params={"status": "pending", "page_size": 100})["items"]
        for r in pending:
            call("POST", f"/admin/reviews/{r['id']}/moderate", t, json={"action": "approve"})
        print(f"Demo catalogue: {len(created)} products, {sum(len(v) for v in CATEGORIES.values())} subcategories, "
              f"{len(pending)} reviews, 5 banners, 3 demo shoppers (password Demo@12345).")
    return 0


if __name__ == "__main__":
    sys.exit(main())

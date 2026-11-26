"""The public catalogue: listing with search, filters, facets and sorting, product details, cards with
server-side prices, comparison and the homepage.

Visibility: a product is shown when it is active, not deleted, its category (and subcategory) are active
and it has at least one active variant with a current price. Purchase cost is never read here.

Prices on cards are per unit, before vouchers and shipping, computed with the same helpers as the
pricing engine (app/pricing). SQL only approximates "price incl. GST" for filtering and sorting;
the amounts shown always come from Python Decimal maths.
"""
from decimal import ROUND_DOWN, Decimal

from sqlalchemy import and_, case, exists, func, literal, or_, select
from sqlalchemy.orm import Session, aliased

from app.core.exceptions import NotFound
from app.models.catalog import Brand, Category, Product, ProductPrice, ProductStock, ProductVariant
from app.models.membership import MembershipPlan
from app.models.storefront import ProductReview, WishlistItem
from app.models.user import User
from app.pricing.gst import money, unit_breakdown
from app.pricing.membership import member_unit_price
from app.schemas.common import like_term
from app.services import membership_service
from app.services.settings_service import get_setting

P, V, PP, S = Product, ProductVariant, ProductPrice, ProductStock
Cat = aliased(Category, name="cat")
Sub = aliased(Category, name="sub")
SORTS = ("relevance", "popular", "newest", "price_asc", "price_desc", "discount", "rating", "name")
ZERO = Decimal("0")


def _s(v):
    return None if v is None else format(money(v), "f")


# ---------------------------------------------------------------- SQL building blocks
def _pays_expr():
    """Approximate customer price incl. GST for one unit (for filtering/sorting only)."""
    return case((P.price_includes_gst.is_(True), PP.sale_value), else_=func.round(PP.sale_value * (100 + P.gst_rate) / 100, 2))


def _variant_scope():
    return and_(V.product_id == P.id, V.is_active.is_(True), V.deleted_at.is_(None))


def price_from_sq():
    return (select(func.min(_pays_expr())).select_from(V)
            .join(PP, and_(PP.variant_id == V.id, PP.effective_to.is_(None)))
            .where(_variant_scope()).correlate(P).scalar_subquery())


def discount_sq():
    return (select(func.max((PP.mrp - _pays_expr()) / PP.mrp)).select_from(V)
            .join(PP, and_(PP.variant_id == V.id, PP.effective_to.is_(None)))
            .where(_variant_scope(), PP.mrp > 0).correlate(P).scalar_subquery())


def in_stock_clause():
    return exists(select(V.id).join(S, S.variant_id == V.id)
                  .where(_variant_scope(), (S.quantity - S.reserved_quantity) > 0).correlate(P))


def _base(stmt):
    return (stmt.select_from(P).join(Cat, Cat.id == P.category_id).outerjoin(Sub, Sub.id == P.subcategory_id)
            .outerjoin(Brand, Brand.id == P.brand_id)
            .where(P.status == "active", P.deleted_at.is_(None), Cat.is_active.is_(True),
                   or_(Sub.id.is_(None), Sub.is_active.is_(True)), price_from_sq().isnot(None)))


def _tokens(q: str) -> list[str]:
    return [t for t in q.replace(",", " ").split() if t][:6]


def _search_clause(q: str):
    clauses = []
    for tok in _tokens(q):
        t = like_term(tok)
        variant_hit = exists(select(V.id).where(_variant_scope(), or_(V.sku.like(t), V.name.like(t), V.barcode == tok)).correlate(P))
        clauses.append(or_(P.name.like(t), Brand.name.like(t), Cat.name.like(t), Sub.name.like(t), P.product_code.like(t), variant_hit))
    return and_(*clauses) if clauses else None


def _relevance(q: str):
    q = q.strip()
    score = case((P.name.like(like_term(q)[1:]), 100), else_=0) + case((P.name.like(like_term(q)), 40), else_=0)
    for tok in _tokens(q):
        t = like_term(tok)
        score = score + case((P.name.like(t), 10), else_=0) + case((Brand.name.like(t), 4), else_=0) \
            + case((or_(Cat.name.like(t), Sub.name.like(t)), 2), else_=0)
    return score


# ---------------------------------------------------------------- pricing for display
class Viewer:
    """Who is looking: their active membership (if any) and the store's active plans, loaded once."""

    def __init__(self, db: Session, user: User | None):
        self.user = user
        self.membership = None
        if user is not None and user.role_code == "customer":
            membership_service.expire_due(db, user.id)
            self.membership = membership_service.current_membership(db, user.id)
        self.plan = self.membership.plan if self.membership else None
        self.plans = list(db.execute(select(MembershipPlan).where(MembershipPlan.deleted_at.is_(None), MembershipPlan.status == "active")
                                     .order_by(MembershipPlan.rank, MembershipPlan.id)).unique().scalars())
        self.show_member_prices = bool(get_setting(db, "storefront", "show_member_prices"))
        self.low_stock = int(get_setting(db, "storefront", "low_stock_threshold") or 0)
        self.wishlist: set[int] = set()
        if user is not None:
            self.wishlist = set(db.execute(select(WishlistItem.product_id).where(WishlistItem.user_id == user.id)).scalars())


def _available(v: ProductVariant) -> Decimal:
    s = v.stock
    return max((s.quantity - s.reserved_quantity) if s else ZERO, ZERO)


def _availability(total: Decimal, viewer: Viewer) -> dict:
    if total <= 0:
        return {"status": "out_of_stock", "label": "Out of stock", "available": None}
    if viewer.low_stock and total <= viewer.low_stock:
        n = format(total.normalize(), "f")
        return {"status": "low_stock", "label": f"Only {n} left", "available": n}
    return {"status": "in_stock", "label": "In stock", "available": None}


def variant_price(p: Product, v: ProductVariant, viewer: Viewer, all_offers: bool = False) -> dict | None:
    cur = v.current_price
    if cur is None:
        return None
    reg = unit_breakdown(cur.sale_value, cur.mrp, p.gst_rate, p.price_includes_gst)
    out = {
        "mrp": _s(cur.mrp), "sale_value": _s(cur.sale_value), "pays": _s(reg.customer_pays),
        # whole percent, rounded down so the badge never overstates the saving
        "discount_pct": format(reg.saving_vs_mrp_pct.to_integral_value(rounding=ROUND_DOWN), "f") if reg.saving_vs_mrp_pct >= 1 else None,
        "taxable_value": _s(reg.taxable_value), "gst_amount": _s(reg.gst_amount),
        "gst_rate": format(Decimal(p.gst_rate).normalize(), "f"), "price_includes_gst": p.price_includes_gst,
        "member": None, "best_offer": None,
    }
    if not viewer.show_member_prices and not all_offers:
        return out
    offers = []
    for plan in viewer.plans:
        m = member_unit_price(membership_service.rule_for(plan, v), cur.sale_value, cur.mrp, p.gst_rate, p.price_includes_gst)
        if Decimal(m["member_saving"]) > 0:
            offers.append({"plan_id": plan.id, "plan_name": plan.name, "badge_color": plan.badge_color,
                           "pays": m["customer_pays"], "saving": m["member_saving"]})
    if viewer.plan is not None:
        m = member_unit_price(membership_service.rule_for(viewer.plan, v), cur.sale_value, cur.mrp, p.gst_rate, p.price_includes_gst)
        if Decimal(m["member_saving"]) > 0:
            out["member"] = {"plan_name": viewer.plan.name, "pays": m["customer_pays"], "saving": m["member_saving"]}
    elif offers and viewer.show_member_prices:
        out["best_offer"] = min(offers, key=lambda o: (Decimal(o["pays"]), o["plan_id"]))
    if all_offers:
        out["offers"] = offers
    return out


def _sellable(p: Product) -> list[ProductVariant]:
    return [v for v in p.variants if v.is_active and v.deleted_at is None and v.current_price is not None]


def _primary_image(p: Product) -> dict | None:
    if not p.images:
        return None
    img = next((i for i in p.images if i.is_primary), p.images[0])
    return {"url": img.url, "thumb_url": img.thumb_url, "alt": img.alt_text or p.name, "width": img.width, "height": img.height}


def card(p: Product, viewer: Viewer) -> dict | None:
    variants = _sellable(p)
    if not variants:
        return None
    priced = [(variant_price(p, v, viewer), v) for v in variants]
    price, cheapest = min(priced, key=lambda x: (Decimal(x[0]["pays"]), x[1].sort_order, x[1].id))
    total = sum((_available(v) for v in variants), ZERO)
    return {
        "id": p.id, "slug": p.slug, "name": p.name,
        "brand": {"name": p.brand.name, "slug": p.brand.slug} if p.brand else None,
        "category": {"name": (p.subcategory or p.category).name, "slug": (p.subcategory or p.category).slug},
        "image": _primary_image(p), "unit": p.unit,
        "variant_id": cheapest.id, "variant_name": cheapest.name, "variants_count": len(variants),
        "price_varies": len({x[0]["pays"] for x in priced}) > 1,
        "price": price, "availability": _availability(total, viewer),
        "rating": {"average": format(Decimal(p.rating_avg).quantize(Decimal("0.1")), "f"), "count": p.rating_count} if p.rating_count else None,
        "is_featured": p.is_featured, "in_wishlist": p.id in viewer.wishlist,
    }


def cards_for(db: Session, ids: list[int], viewer: Viewer) -> list[dict]:
    """Cards for these product ids, in the given order, skipping any no longer visible."""
    if not ids:
        return []
    visible = set(db.execute(_base(select(P.id)).where(P.id.in_(ids))).scalars())
    rows = {p.id: p for p in db.execute(select(P).where(P.id.in_(visible))).unique().scalars()} if visible else {}
    out = []
    for i in ids:
        if i in rows and (c := card(rows[i], viewer)):
            out.append(c)
    return out


# ---------------------------------------------------------------- listing
def _category_by_slug(db: Session, slug: str) -> Category:
    c = db.execute(select(Category).where(Category.slug == slug, Category.is_active.is_(True))).unique().scalar_one_or_none()
    if c is None or (c.parent is not None and not c.parent.is_active):
        raise NotFound("Category not found")
    return c


def list_products(db: Session, viewer: Viewer, *, q: str | None = None, category: str | None = None, brands: list[str] | None = None,
                  min_price: Decimal | None = None, max_price: Decimal | None = None, in_stock: bool = False,
                  min_rating: int | None = None, featured: bool = False, sort: str | None = None,
                  page: int = 1, page_size: int | None = None) -> dict:
    page_size = page_size or int(get_setting(db, "storefront", "products_per_page") or 24)
    q = (q or "").strip()[:100]
    sort = sort if sort in SORTS else ("relevance" if q else "popular")
    if sort == "relevance" and not q:
        sort = "popular"

    cat = _category_by_slug(db, category) if category else None
    price = price_from_sq()
    stock = in_stock_clause()
    f: dict[str, object] = {}
    if q:
        f["q"] = _search_clause(q)
    if cat is not None:
        f["category"] = (P.category_id == cat.id) if cat.parent_id is None else (P.subcategory_id == cat.id)
    if brands:
        f["brand"] = Brand.slug.in_(brands)
    if min_price is not None:
        f["price_min"] = price >= min_price
    if max_price is not None:
        f["price_max"] = price <= max_price
    if in_stock or not get_setting(db, "storefront", "show_out_of_stock"):
        f["stock"] = stock
    if min_rating:
        f["rating"] = and_(P.rating_count > 0, P.rating_avg >= min_rating)
    if featured:
        f["featured"] = P.is_featured.is_(True)

    def where(stmt, *skip):
        return stmt.where(*[c for k, c in f.items() if k not in skip and not (k.startswith("price") and "price" in skip)])

    total = db.execute(where(_base(select(func.count(func.distinct(P.id)))))).scalar_one()
    order = [case((stock, 0), else_=1)]  # in stock first, whatever the sort
    order += {
        "relevance": [_relevance(q).desc() if q else literal(0), P.rating_count.desc()],
        "popular": [P.is_featured.desc(), P.rating_count.desc(), P.rating_avg.desc()],
        "newest": [P.created_at.desc()],
        "price_asc": [price.asc()],
        "price_desc": [price.desc()],
        "discount": [discount_sq().desc()],
        "rating": [P.rating_avg.desc(), P.rating_count.desc()],
        "name": [P.name.asc()],
    }[sort]
    ids = list(db.execute(where(_base(select(P.id))).order_by(*order, P.id.desc())
                          .limit(page_size).offset((max(page, 1) - 1) * page_size)).scalars())
    items = cards_for(db, ids, viewer)

    # facets — each ignores its own filter so the shopper can widen the choice
    brand_rows = db.execute(where(_base(select(Brand.slug, Brand.name, func.count(func.distinct(P.id)))), "brand")
                            .where(Brand.id.isnot(None), Brand.is_active.is_(True)).group_by(Brand.id, Brand.slug, Brand.name)
                            .order_by(Brand.name)).all()
    if cat is None:
        group_col, parent = P.category_id, None
    else:
        parent = cat if cat.parent_id is None else cat.parent
        group_col = P.subcategory_id
    cstmt = where(_base(select(group_col, func.count(func.distinct(P.id)))), "category")
    if parent is not None:
        cstmt = cstmt.where(P.category_id == parent.id)
    counts = dict(db.execute(cstmt.group_by(group_col)).all())
    if parent is None:
        cats = db.execute(select(Category).where(Category.parent_id.is_(None), Category.is_active.is_(True))
                          .order_by(Category.sort_order, Category.name)).unique().scalars()
    else:
        cats = [c for c in parent.children if c.is_active]
    cat_facet = [{"slug": c.slug, "name": c.name, "count": counts.get(c.id, 0)} for c in cats if counts.get(c.id)]
    pmin, pmax = db.execute(where(_base(select(func.min(price), func.max(price))), "price")).one()
    in_stock_count = db.execute(where(_base(select(func.count(func.distinct(P.id)))), "stock").where(stock)).scalar_one()

    return {
        "items": items, "total": total, "page": page, "page_size": page_size, "pages": max((total + page_size - 1) // page_size, 1),
        "sort": sort, "q": q or None,
        "category": None if cat is None else {
            "slug": cat.slug, "name": cat.name, "description": cat.description, "image_url": cat.image_url,
            "parent": {"slug": cat.parent.slug, "name": cat.parent.name} if cat.parent else None,
        },
        "facets": {
            "brands": [{"slug": s, "name": n, "count": c} for s, n, c in brand_rows],
            "categories": cat_facet, "categories_parent": None if parent is None else {"slug": parent.slug, "name": parent.name},
            "price": {"min": _s(pmin), "max": _s(pmax)}, "in_stock": in_stock_count,
        },
    }


def suggest(db: Session, q: str, limit: int = 6) -> dict:
    q = (q or "").strip()[:60]
    if len(q) < 2:
        return {"products": [], "categories": []}
    clause = _search_clause(q)
    rows = db.execute(_base(select(P.id, P.slug, P.name)).where(clause)
                      .order_by(_relevance(q).desc(), P.rating_count.desc(), P.name).limit(limit)).all()
    cats = db.execute(select(Category.slug, Category.name).where(Category.is_active.is_(True), Category.name.like(like_term(q)))
                      .order_by(Category.parent_id.isnot(None), Category.name).limit(4)).all()
    return {"products": [{"slug": s, "name": n} for _, s, n in rows], "categories": [{"slug": s, "name": n} for s, n in cats]}


def categories_tree(db: Session) -> list[dict]:
    counts_top = dict(db.execute(_base(select(P.category_id, func.count(func.distinct(P.id)))).group_by(P.category_id)).all())
    counts_sub = dict(db.execute(_base(select(P.subcategory_id, func.count(func.distinct(P.id)))).group_by(P.subcategory_id)).all())
    tops = db.execute(select(Category).where(Category.parent_id.is_(None), Category.is_active.is_(True))
                      .order_by(Category.sort_order, Category.name)).unique().scalars()
    return [{"slug": c.slug, "name": c.name, "image_url": c.image_url, "count": counts_top.get(c.id, 0),
             "children": [{"slug": s.slug, "name": s.name, "count": counts_sub.get(s.id, 0)} for s in c.children if s.is_active]}
            for c in tops]


# ---------------------------------------------------------------- details
def get_visible(db: Session, slug: str) -> Product:
    pid = db.execute(_base(select(P.id)).where(P.slug == slug)).scalar_one_or_none()
    if pid is None:
        raise NotFound("Product not found")
    return db.get(P, pid)


def related(db: Session, p: Product, viewer: Viewer, limit: int = 8) -> list[dict]:
    same = (P.subcategory_id == p.subcategory_id) if p.subcategory_id else (P.category_id == p.category_id)
    ids = list(db.execute(_base(select(P.id)).where(P.id != p.id, or_(same, P.category_id == p.category_id))
                          .order_by(case((same, 0), else_=1), case((in_stock_clause(), 0), else_=1), P.rating_count.desc(), P.id.desc())
                          .limit(limit)).scalars())
    return cards_for(db, ids, viewer)


def rating_summary(db: Session, p: Product) -> dict:
    dist = dict(db.execute(select(ProductReview.rating, func.count()).where(ProductReview.product_id == p.id, ProductReview.status == "approved")
                           .group_by(ProductReview.rating)).all())
    return {"average": format(Decimal(p.rating_avg).quantize(Decimal("0.1")), "f"), "count": p.rating_count,
            "distribution": {str(k): dist.get(k, 0) for k in (5, 4, 3, 2, 1)}}


def product_detail(db: Session, slug: str, viewer: Viewer) -> dict:
    p = get_visible(db, slug)
    variants = _sellable(p)
    vrows = []
    for v in variants:
        avail = _available(v)
        vrows.append({"id": v.id, "sku": v.sku, "name": v.name, "attributes": v.attributes or {}, "is_default": v.is_default,
                      "price": variant_price(p, v, viewer, all_offers=True), "availability": _availability(avail, viewer),
                      "image_ids": [i.id for i in p.images if i.variant_id == v.id]})
    default = next((r for r in vrows if r["is_default"]), vrows[0])
    crumbs = [{"slug": p.category.slug, "name": p.category.name}] + ([{"slug": p.subcategory.slug, "name": p.subcategory.name}] if p.subcategory else [])
    return {
        "id": p.id, "slug": p.slug, "name": p.name, "description": p.description,
        "brand": {"name": p.brand.name, "slug": p.brand.slug} if p.brand else None,
        "breadcrumbs": crumbs, "hsn_code": p.hsn_code, "unit": p.unit,
        "specs": {k: v for k, v in (("Weight", f"{Decimal(p.weight_grams).normalize():f} g" if p.weight_grams else None),
                                     ("Dimensions", " × ".join(f"{Decimal(x).normalize():f}" for x in (p.length_mm, p.width_mm, p.height_mm)) + " mm"
                                      if all((p.length_mm, p.width_mm, p.height_mm)) else None),
                                     ("Product code", p.product_code), ("HSN code", p.hsn_code)) if v},
        "images": [{"id": i.id, "url": i.url, "thumb_url": i.thumb_url, "alt": i.alt_text or p.name, "width": i.width, "height": i.height,
                    "variant_id": i.variant_id} for i in p.images],
        "variants": vrows, "default_variant_id": default["id"],
        "rating": rating_summary(db, p), "in_wishlist": p.id in viewer.wishlist,
        "membership": None if viewer.plan is None else {"plan_name": viewer.plan.name, "ends_at": viewer.membership.ends_at.isoformat()},
        "related": related(db, p, viewer),
    }


def compare(db: Session, ids: list[int], viewer: Viewer) -> dict:
    ids = list(dict.fromkeys(ids))[:4]
    cards = cards_for(db, ids, viewer)
    products = {p.id: p for p in db.execute(select(P).where(P.id.in_([c["id"] for c in cards]))).unique().scalars()} if cards else {}
    rows = []
    attr_keys: list[str] = []
    for c in cards:
        for v in _sellable(products[c["id"]]):
            for k in (v.attributes or {}):
                if k not in attr_keys:
                    attr_keys.append(k)
    for c in cards:
        p = products[c["id"]]
        vs = _sellable(p)
        rows.append({**c, "specs": {
            "Brand": p.brand.name if p.brand else "—", "Category": (p.subcategory or p.category).name, "Unit": p.unit,
            "Options": ", ".join(v.name for v in vs if v.name) or "—",
            "GST": f"{Decimal(p.gst_rate).normalize():f}% {'included' if p.price_includes_gst else 'extra'}",
            "Weight": f"{Decimal(p.weight_grams).normalize():f} g" if p.weight_grams else "—",
            **{k.capitalize(): ", ".join(sorted({str((v.attributes or {}).get(k)) for v in vs if (v.attributes or {}).get(k)})) or "—"
               for k in attr_keys},
        }})
    return {"items": rows, "spec_labels": ["Brand", "Category", "Unit", "Options", "GST", "Weight", *[k.capitalize() for k in attr_keys]]}

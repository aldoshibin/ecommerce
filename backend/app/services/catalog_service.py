"""Categories (two levels) and brands."""

from decimal import Decimal

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.core.deps import ClientInfo
from app.core.exceptions import AppError, Conflict, FieldErrors, NotFound
from app.models.base import utcnow
from app.models.catalog import Brand, Category, Product
from app.models.user import User
from app.schemas.catalog import BrandIn, BrandOut, BrandUpdate, CategoryIn, CategoryOut, CategoryUpdate
from app.schemas.common import PageParams, like_term, paginate
from app.services import audit_service
from app.services.settings_service import get_setting
from app.services.slug import unique_slug


def allowed_gst_rates(db: Session) -> list[Decimal]:
    return [Decimal(r) for r in get_setting(db, "tax", "allowed_gst_rates")]


def check_gst_rate(db: Session, rate: Decimal | None, field: str = "gst_rate") -> None:
    if rate is None:
        return
    allowed = allowed_gst_rates(db)
    if Decimal(rate) not in allowed:
        raise FieldErrors({field: f"GST rate must be one of: {', '.join(format(r, 'f') + '%' for r in allowed)}"})


# ------------------------------------------------------------------ categories
def _live_categories():
    return select(Category).where(Category.deleted_at.is_(None))


def _product_counts(db: Session) -> dict[int, int]:
    counts: dict[int, int] = {}
    for col in (Product.category_id, Product.subcategory_id):
        for cid, n in db.execute(
            select(col, func.count()).where(Product.deleted_at.is_(None), col.is_not(None)).group_by(col)
        ).all():
            counts[cid] = counts.get(cid, 0) + n
    return counts


def _cat_out(c: Category, counts: dict[int, int], children=None) -> CategoryOut:
    return CategoryOut(
        id=c.id, parent_id=c.parent_id, name=c.name, slug=c.slug, description=c.description, image_url=c.image_url,
        sort_order=c.sort_order, is_active=c.is_active, default_gst_rate=c.default_gst_rate, default_hsn=c.default_hsn,
        product_count=counts.get(c.id, 0), children=children or [], created_at=c.created_at,
    )


def category_tree(db: Session, q: str | None = None, active_only: bool = False) -> list[CategoryOut]:
    rows = list(db.execute(_live_categories().order_by(Category.sort_order, Category.name)).scalars())
    counts = _product_counts(db)
    if active_only:
        rows = [r for r in rows if r.is_active]
    by_parent: dict[int | None, list[Category]] = {}
    for r in rows:
        by_parent.setdefault(r.parent_id, []).append(r)
    tree = []
    term = q.lower().strip() if q else None
    for top in by_parent.get(None, []):
        kids = by_parent.get(top.id, [])
        if term and term not in top.name.lower():
            kids = [k for k in kids if term in k.name.lower()]
            if not kids:
                continue
        tree.append(_cat_out(top, counts, [_cat_out(k, counts) for k in kids]))
    return tree


def get_category(db: Session, category_id: int) -> Category:
    c = db.execute(_live_categories().where(Category.id == category_id)).scalar_one_or_none()
    if c is None:
        raise NotFound("Category not found")
    return c


def _validate_parent(db: Session, parent_id: int | None, self_id: int | None = None) -> None:
    if parent_id is None:
        return
    if parent_id == self_id:
        raise AppError("A category cannot be its own parent", "invalid_parent", 422)
    parent = get_category(db, parent_id)
    if parent.parent_id is not None:
        raise AppError("Subcategories can only be created under a top-level category", "invalid_parent", 422)
    if self_id is not None and db.execute(_live_categories().where(Category.parent_id == self_id)).first():
        raise AppError("This category has subcategories, so it can't become a subcategory itself", "invalid_parent", 422)


def _dup_name(db: Session, name: str, parent_id: int | None, exclude: int | None = None) -> None:
    q = _live_categories().where(func.lower(Category.name) == name.lower())
    q = q.where(Category.parent_id.is_(None) if parent_id is None else Category.parent_id == parent_id)
    if exclude:
        q = q.where(Category.id != exclude)
    if db.execute(q).first():
        raise Conflict("A category with this name already exists here", "duplicate_name")


def create_category(db: Session, data: CategoryIn, actor: User, client: ClientInfo) -> Category:
    _validate_parent(db, data.parent_id)
    _dup_name(db, data.name, data.parent_id)
    check_gst_rate(db, data.default_gst_rate, "default_gst_rate")
    c = Category(**data.model_dump(), slug=unique_slug(db, Category, data.name))
    db.add(c)
    db.flush()
    audit_service.record(db, "category.created", user_id=actor.id, entity_type="category", entity_id=c.id,
                         new_values={"name": c.name, "parent_id": c.parent_id}, client=client)
    return c


def update_category(db: Session, category_id: int, data: CategoryUpdate, actor: User, client: ClientInfo) -> Category:
    c = get_category(db, category_id)
    changes = data.model_dump(exclude_unset=True)
    if "parent_id" in changes:
        _validate_parent(db, changes["parent_id"], c.id)
        if changes["parent_id"] != c.parent_id and db.execute(
            select(Product.id).where(Product.deleted_at.is_(None), or_(Product.category_id == c.id, Product.subcategory_id == c.id))
        ).first():
            raise AppError("Move or remove this category's products before changing its level", "has_products", 409)
    if changes.get("name"):
        _dup_name(db, changes["name"], changes.get("parent_id", c.parent_id), c.id)
    check_gst_rate(db, changes.get("default_gst_rate"), "default_gst_rate")
    old = {k: getattr(c, k) for k in changes}
    for k, v in changes.items():
        if k in ("name", "sort_order", "is_active") and v is None:
            continue
        setattr(c, k, v)
    if changes.get("name"):
        c.slug = unique_slug(db, Category, c.name, exclude_id=c.id)
    audit_service.record(db, "category.updated", user_id=actor.id, entity_type="category", entity_id=c.id,
                         old_values={k: str(v) if isinstance(v, Decimal) else v for k, v in old.items()},
                         new_values={k: str(v) if isinstance(v, Decimal) else v for k, v in changes.items()}, client=client)
    db.flush()
    return c


def delete_category(db: Session, category_id: int, actor: User, client: ClientInfo) -> None:
    c = get_category(db, category_id)
    if db.execute(_live_categories().where(Category.parent_id == c.id)).first():
        raise AppError("Delete or move its subcategories first", "has_children", 409)
    if db.execute(select(Product.id).where(Product.deleted_at.is_(None), or_(Product.category_id == c.id, Product.subcategory_id == c.id))).first():
        raise AppError("This category still has products. Move them to another category first.", "has_products", 409)
    c.deleted_at = utcnow()
    c.slug = f"{c.slug}--deleted-{c.id}"
    audit_service.record(db, "category.deleted", user_id=actor.id, entity_type="category", entity_id=c.id,
                         old_values={"name": c.name}, client=client)


# ------------------------------------------------------------------ brands
def _live_brands():
    return select(Brand).where(Brand.deleted_at.is_(None))


def brand_out(db: Session, b: Brand, counts: dict[int, int] | None = None) -> BrandOut:
    if counts is None:
        counts = dict(db.execute(select(Product.brand_id, func.count()).where(Product.deleted_at.is_(None), Product.brand_id == b.id)
                                 .group_by(Product.brand_id)).all())
    return BrandOut(id=b.id, name=b.name, slug=b.slug, description=b.description, logo_url=b.logo_url,
                    is_active=b.is_active, product_count=counts.get(b.id, 0), created_at=b.created_at)


def brand_options(db: Session) -> list[dict]:
    rows = db.execute(_live_brands().order_by(Brand.name, Brand.id)).scalars()
    return [{"id": b.id, "name": b.name, "is_active": b.is_active} for b in rows]


def list_brands(db: Session, params: PageParams, q: str | None, status: str | None, sort: str) -> dict:
    stmt = _live_brands()
    if q:
        stmt = stmt.where(Brand.name.like(like_term(q)))
    if status in ("active", "inactive"):
        stmt = stmt.where(Brand.is_active.is_(status == "active"))
    stmt = stmt.order_by(Brand.name.desc() if sort == "-name" else Brand.created_at.desc() if sort == "-created" else Brand.name.asc())
    counts = dict(db.execute(select(Product.brand_id, func.count()).where(Product.deleted_at.is_(None), Product.brand_id.is_not(None))
                             .group_by(Product.brand_id)).all())
    return paginate(db, stmt, params, lambda b: brand_out(db, b, counts))


def get_brand(db: Session, brand_id: int) -> Brand:
    b = db.execute(_live_brands().where(Brand.id == brand_id)).scalar_one_or_none()
    if b is None:
        raise NotFound("Brand not found")
    return b


def _dup_brand(db: Session, name: str, exclude: int | None = None):
    q = _live_brands().where(func.lower(Brand.name) == name.lower())
    if exclude:
        q = q.where(Brand.id != exclude)
    if db.execute(q).first():
        raise Conflict("A brand with this name already exists", "duplicate_name")


def create_brand(db: Session, data: BrandIn, actor: User, client: ClientInfo) -> Brand:
    _dup_brand(db, data.name)
    b = Brand(**data.model_dump(), slug=unique_slug(db, Brand, data.name))
    db.add(b)
    db.flush()
    audit_service.record(db, "brand.created", user_id=actor.id, entity_type="brand", entity_id=b.id,
                         new_values={"name": b.name}, client=client)
    return b


def update_brand(db: Session, brand_id: int, data: BrandUpdate, actor: User, client: ClientInfo) -> Brand:
    b = get_brand(db, brand_id)
    changes = {k: v for k, v in data.model_dump(exclude_unset=True).items() if not (k in ("name", "is_active") and v is None)}
    if changes.get("name"):
        _dup_brand(db, changes["name"], b.id)
    old = {k: getattr(b, k) for k in changes}
    for k, v in changes.items():
        setattr(b, k, v)
    if changes.get("name"):
        b.slug = unique_slug(db, Brand, b.name, exclude_id=b.id)
    audit_service.record(db, "brand.updated", user_id=actor.id, entity_type="brand", entity_id=b.id,
                         old_values=old, new_values=changes, client=client)
    db.flush()
    return b


def delete_brand(db: Session, brand_id: int, actor: User, client: ClientInfo) -> None:
    b = get_brand(db, brand_id)
    if db.execute(select(Product.id).where(Product.deleted_at.is_(None), Product.brand_id == b.id)).first():
        raise AppError("This brand still has products. Reassign them first.", "has_products", 409)
    b.deleted_at = utcnow()
    b.slug = f"{b.slug}--deleted-{b.id}"
    audit_service.record(db, "brand.deleted", user_id=actor.id, entity_type="brand", entity_id=b.id,
                         old_values={"name": b.name}, client=client)

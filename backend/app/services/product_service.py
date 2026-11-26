"""Products, variants, prices (with history), opening stock and images."""

from datetime import date, datetime, time
from decimal import Decimal

from fastapi import UploadFile
from sqlalchemy import and_, func, or_, select
from sqlalchemy.orm import Session

from app.core.deps import ClientInfo
from app.core.exceptions import AppError, FieldErrors, Forbidden, NotFound
from app.core.permissions import RoleCode
from app.models.base import utcnow
from app.models.catalog import (
    Brand,
    Category,
    Product,
    ProductImage,
    ProductPrice,
    ProductStock,
    ProductVariant,
)
from app.models.user import User
from app.pricing.gst import margin, unit_breakdown
from app.schemas.catalog import (
    ImageUpdate,
    PricePreviewIn,
    ProductCreate,
    ProductUpdate,
    VariantCreate,
    VariantUpdate,
)
from app.schemas.common import PageParams, like_term
from app.services import audit_service, image_service, stock_service
from app.services.catalog_service import check_gst_rate
from app.services.settings_service import get_setting
from app.services.slug import unique_slug

FRACTIONAL_UNITS = {"kg", "g", "l", "ml", "m"}


def can_view_cost(user: User) -> bool:
    return user.role_code == RoleCode.SUPER_ADMIN or "products.view_cost" in user.permission_codes


def _s(d: Decimal | None) -> str | None:
    return None if d is None else str(d)


# ================================================================== serialisation
def _stock(v: ProductVariant) -> dict:
    q = v.stock.quantity if v.stock else Decimal("0")
    r = v.stock.reserved_quantity if v.stock else Decimal("0")
    return {"quantity": _s(q), "reserved": _s(r), "available": _s(q - r)}


def variant_out(v: ProductVariant, p: Product, show_cost: bool) -> dict:
    price = v.current_price
    out = {
        "id": v.id, "sku": v.sku, "barcode": v.barcode, "name": v.name, "attributes": v.attributes or {},
        "is_default": v.is_default, "is_active": v.is_active, "sort_order": v.sort_order,
        "stock": _stock(v), "price": None,
    }
    if price:
        b = unit_breakdown(price.sale_value, price.mrp, p.gst_rate, p.price_includes_gst)
        pr = {"sale_value": _s(price.sale_value), "mrp": _s(price.mrp), "effective_from": price.effective_from,
              "customer_pays": _s(b.customer_pays), "taxable_value": _s(b.taxable_value), "gst_amount": _s(b.gst_amount),
              "saving_vs_mrp_pct": _s(b.saving_vs_mrp_pct)}
        if show_cost:
            m, pct = margin(price.purchase_cost, price.sale_value, p.gst_rate, p.price_includes_gst)
            pr.update(purchase_cost=_s(price.purchase_cost), margin=_s(m), margin_pct=_s(pct))
        out["price"] = pr
    return out


def _image_out(i: ProductImage) -> dict:
    return {"id": i.id, "url": i.url, "thumb_url": i.thumb_url, "alt_text": i.alt_text, "width": i.width,
            "height": i.height, "sort_order": i.sort_order, "is_primary": i.is_primary, "variant_id": i.variant_id}


def _live_variants(p: Product) -> list[ProductVariant]:
    return [v for v in p.variants if v.deleted_at is None]


def _total_stock(p: Product) -> Decimal:
    return sum((Decimal(v.stock.quantity) - Decimal(v.stock.reserved_quantity) for v in _live_variants(p) if v.stock and v.is_active),
               Decimal("0"))


def product_out(p: Product, show_cost: bool) -> dict:
    variants = _live_variants(p)
    default = next((v for v in variants if v.is_default), variants[0] if variants else None)
    stock = _total_stock(p)
    return {
        "id": p.id, "name": p.name, "slug": p.slug, "sku": default.sku if default else None,
        "barcode": default.barcode if default else None, "product_code": p.product_code,
        "category": {"id": p.category.id, "name": p.category.name} if p.category else None,
        "subcategory": {"id": p.subcategory.id, "name": p.subcategory.name} if p.subcategory else None,
        "brand": {"id": p.brand.id, "name": p.brand.name} if p.brand else None,
        "description": p.description, "hsn_code": p.hsn_code, "gst_rate": _s(p.gst_rate),
        "price_includes_gst": p.price_includes_gst, "unit": p.unit, "weight_grams": _s(p.weight_grams),
        "length_mm": _s(p.length_mm), "width_mm": _s(p.width_mm), "height_mm": _s(p.height_mm),
        "status": p.status, "is_featured": p.is_featured, "is_returnable": p.is_returnable, "has_variants": p.has_variants,
        "min_stock": _s(p.min_stock), "stock_available": _s(stock),
        "stock_status": "out" if stock <= 0 else "low" if stock <= p.min_stock else "ok",
        "variants": [variant_out(v, p, show_cost) for v in variants],
        "images": [_image_out(i) for i in p.images],
        "can_view_cost": show_cost,
        "created_at": p.created_at, "updated_at": p.updated_at,
    }


def product_list_item(p: Product, show_cost: bool) -> dict:
    variants = [v for v in _live_variants(p)]
    prices = [v.current_price for v in variants if v.is_active and v.current_price]
    stock = _total_stock(p)
    primary = next((i for i in p.images if i.is_primary), p.images[0] if p.images else None)
    default = next((v for v in variants if v.is_default), variants[0] if variants else None)
    item = {
        "id": p.id, "name": p.name, "sku": default.sku if default else None, "status": p.status, "is_featured": p.is_featured,
        "has_variants": p.has_variants, "variant_count": len(variants),
        "category": p.category.name if p.category else None, "subcategory": p.subcategory.name if p.subcategory else None,
        "brand": p.brand.name if p.brand else None, "gst_rate": _s(p.gst_rate), "unit": p.unit,
        "min_sale_value": _s(min((x.sale_value for x in prices), default=None)),
        "max_sale_value": _s(max((x.sale_value for x in prices), default=None)),
        "min_mrp": _s(min((x.mrp for x in prices), default=None)),
        "stock_available": _s(stock), "min_stock": _s(p.min_stock),
        "stock_status": "out" if stock <= 0 else "low" if stock <= p.min_stock else "ok",
        "thumb_url": primary.thumb_url if primary else None, "updated_at": p.updated_at,
    }
    if show_cost:
        item["min_purchase_cost"] = _s(min((x.purchase_cost for x in prices), default=None))
    return item


# ================================================================== queries
def _live_products():
    return select(Product).where(Product.deleted_at.is_(None))


def get_product(db: Session, product_id: int) -> Product:
    p = db.execute(_live_products().where(Product.id == product_id)).unique().scalar_one_or_none()
    if p is None:
        raise NotFound("Product not found")
    return p


def list_products(db: Session, params: PageParams, *, q=None, category_id=None, brand_id=None, status=None,
                  featured=None, stock=None, updated_from: date | None = None, sort="-updated", show_cost=False) -> dict:
    stock_sq = (
        select(ProductVariant.product_id.label("pid"),
               func.coalesce(func.sum(ProductStock.quantity - ProductStock.reserved_quantity), 0).label("avail"))
        .select_from(ProductVariant)
        .outerjoin(ProductStock, ProductStock.variant_id == ProductVariant.id)
        .where(ProductVariant.deleted_at.is_(None), ProductVariant.is_active.is_(True))
        .group_by(ProductVariant.product_id).subquery()
    )
    price_sq = (
        select(ProductVariant.product_id.label("pid"), func.min(ProductPrice.sale_value).label("price"))
        .join(ProductPrice, and_(ProductPrice.variant_id == ProductVariant.id, ProductPrice.effective_to.is_(None)))
        .where(ProductVariant.deleted_at.is_(None))
        .group_by(ProductVariant.product_id).subquery()
    )
    stmt = (_live_products().outerjoin(stock_sq, stock_sq.c.pid == Product.id).outerjoin(price_sq, price_sq.c.pid == Product.id))
    if q:
        t = like_term(q)
        sku_match = select(ProductVariant.product_id).where(
            ProductVariant.deleted_at.is_(None), or_(ProductVariant.sku.like(t), ProductVariant.barcode.like(t)))
        stmt = stmt.where(or_(Product.name.like(t), Product.product_code.like(t), Product.hsn_code.like(t), Product.id.in_(sku_match)))
    if category_id:
        stmt = stmt.where(or_(Product.category_id == category_id, Product.subcategory_id == category_id))
    if brand_id:
        stmt = stmt.where(Product.brand_id == brand_id)
    if status in ("draft", "active", "inactive"):
        stmt = stmt.where(Product.status == status)
    if featured is not None:
        stmt = stmt.where(Product.is_featured.is_(featured))
    avail = func.coalesce(stock_sq.c.avail, 0)
    if stock == "out":
        stmt = stmt.where(avail <= 0)
    elif stock == "low":
        stmt = stmt.where(avail > 0, avail <= Product.min_stock)
    elif stock == "in":
        stmt = stmt.where(avail > Product.min_stock)
    if updated_from:
        stmt = stmt.where(Product.updated_at >= datetime.combine(updated_from, time.min))
    order = {
        "name": Product.name.asc(), "-name": Product.name.desc(), "price": price_sq.c.price.asc(),
        "-price": price_sq.c.price.desc(), "stock": avail.asc(), "-stock": avail.desc(),
        "created": Product.created_at.asc(), "-created": Product.created_at.desc(),
        "-updated": Product.updated_at.desc(),
    }.get(sort, Product.updated_at.desc())
    stmt = stmt.order_by(order, Product.id.desc())

    total = db.execute(select(func.count()).select_from(stmt.order_by(None).subquery())).scalar_one()
    rows = db.execute(stmt.limit(params.page_size).offset((params.page - 1) * params.page_size)).unique().scalars().all()
    return {"items": [product_list_item(p, show_cost) for p in rows], "total": total, "page": params.page,
            "page_size": params.page_size, "pages": (total + params.page_size - 1) // params.page_size if total else 0}


# ================================================================== validation helpers
def _ceiling_message(sale: Decimal, mrp: Decimal, rate: Decimal, includes: bool) -> str | None:
    b = unit_breakdown(sale, mrp, rate, includes)
    if b.above_mrp:
        return (f"With GST at {format(Decimal(rate).normalize(), 'f')}% added, the customer would pay ₹{b.customer_pays}, "
                f"which is above the MRP of ₹{b.mrp}. Lower the sale value or mark the price as GST-inclusive.")
    return None


def _check_ceiling(db: Session, errors: dict, key: str, sale, mrp, rate, includes) -> None:
    if get_setting(db, "tax", "enforce_mrp_ceiling", True):
        msg = _ceiling_message(Decimal(sale), Decimal(mrp), Decimal(rate), includes)
        if msg:
            errors[key] = msg


def _check_qty_for_unit(errors: dict, key: str, qty: Decimal | None, unit: str) -> None:
    if qty is not None and unit.lower() not in FRACTIONAL_UNITS and qty != qty.to_integral_value():
        errors[key] = f"Use a whole number for items sold in '{unit}'"


def _check_refs(db: Session, errors: dict, category_id, subcategory_id, brand_id) -> None:
    if category_id is not None:
        cat = db.get(Category, category_id)
        if cat is None or cat.deleted_at is not None:
            errors["category_id"] = "Category not found"
        elif cat.parent_id is not None:
            errors["category_id"] = "Choose a top-level category (pick the subcategory separately)"
    if subcategory_id is not None:
        sub = db.get(Category, subcategory_id)
        if sub is None or sub.deleted_at is not None:
            errors["subcategory_id"] = "Subcategory not found"
        elif sub.parent_id != category_id:
            errors["subcategory_id"] = "This subcategory doesn't belong to the chosen category"
    if brand_id is not None:
        b = db.get(Brand, brand_id)
        if b is None or b.deleted_at is not None:
            errors["brand_id"] = "Brand not found"


def _check_unit(db: Session, errors: dict, unit: str | None) -> None:
    if unit is not None and unit not in get_setting(db, "catalog", "units"):
        errors["unit"] = "Choose a unit from the list (Settings → Catalogue)"


def _sku_taken(db: Session, sku: str, exclude_variant: int | None = None) -> bool:
    q = select(ProductVariant.id).where(ProductVariant.sku == sku)
    if exclude_variant:
        q = q.where(ProductVariant.id != exclude_variant)
    return db.execute(q).first() is not None


def _barcode_taken(db: Session, code: str | None, exclude_variant: int | None = None) -> bool:
    if not code:
        return False
    q = select(ProductVariant.id).where(ProductVariant.barcode == code)
    if exclude_variant:
        q = q.where(ProductVariant.id != exclude_variant)
    return db.execute(q).first() is not None


def _code_taken(db: Session, code: str | None, exclude: int | None = None) -> bool:
    if not code:
        return False
    q = select(Product.id).where(Product.product_code == code)
    if exclude:
        q = q.where(Product.id != exclude)
    return db.execute(q).first() is not None


def _guard_cost(user: User, value) -> None:
    if value is not None and not can_view_cost(user):
        raise Forbidden("You don't have permission to set purchase cost")


def _post_stock(db: Session, variant: ProductVariant, qty: Decimal, tx_type: str, unit_cost, actor: User, note=None) -> None:
    """Opening stock for a new variant, through the shared stock service (ledger + average cost)."""
    stock = stock_service.lock_stock(db, [variant.id])[variant.id]
    if qty:
        stock_service.post(db, stock, variant, qty, tx_type, actor, unit_cost=unit_cost if unit_cost is not None else Decimal("0"),
                           reference_type="product", reference_id=variant.product_id, note=note)


def _activation_errors(p: Product) -> dict:
    active = [v for v in _live_variants(p) if v.is_active and v.current_price]
    if not active:
        return {"status": "Add at least one active variant with a price before activating"}
    return {}


# ================================================================== create / update product
def create_product(db: Session, data: ProductCreate, actor: User, client: ClientInfo) -> Product:
    errors: dict[str, str] = {}
    _check_refs(db, errors, data.category_id, data.subcategory_id, data.brand_id)
    _check_unit(db, errors, data.unit)
    try:
        check_gst_rate(db, data.gst_rate)
    except FieldErrors as e:
        errors.update(e.errors)
    if _code_taken(db, data.product_code):
        errors["product_code"] = "This product code is already used"
    includes = data.price_includes_gst if data.price_includes_gst is not None else bool(
        get_setting(db, "tax", "default_price_includes_gst", True))
    for i, v in enumerate(data.variants):
        _guard_cost(actor, v.purchase_cost)
        if _sku_taken(db, v.sku):
            errors[f"variants.{i}.sku"] = "This SKU is already used by another product"
        if _barcode_taken(db, v.barcode):
            errors[f"variants.{i}.barcode"] = "This barcode is already used by another product"
        if "gst_rate" not in errors:
            _check_ceiling(db, errors, f"variants.{i}.sale_value", v.sale_value, v.mrp, data.gst_rate, includes)
        _check_qty_for_unit(errors, f"variants.{i}.opening_stock", v.opening_stock, data.unit)
    if errors:
        raise FieldErrors(errors)

    fields = data.model_dump(exclude={"variants", "price_includes_gst", "min_stock"})
    min_stock = data.min_stock if data.min_stock is not None else Decimal(get_setting(db, "catalog", "low_stock_default", 5))
    p = Product(**fields, price_includes_gst=includes, min_stock=min_stock, slug=unique_slug(db, Product, data.name),
                created_by=actor.id)
    db.add(p)
    db.flush()
    now = utcnow()
    for i, v in enumerate(data.variants):
        var = ProductVariant(product_id=p.id, sku=v.sku, barcode=v.barcode, name=v.name, attributes=v.attributes,
                             is_active=v.is_active, sort_order=v.sort_order or i, is_default=(i == 0))
        db.add(var)
        db.flush()
        db.add(ProductPrice(variant_id=var.id, purchase_cost=v.purchase_cost or Decimal("0"), sale_value=v.sale_value,
                            mrp=v.mrp, effective_from=now, created_by=actor.id, note="Initial price"))
        _post_stock(db, var, v.opening_stock, "opening", v.purchase_cost, actor, "Opening stock")
    db.flush()
    db.refresh(p)
    if p.status == "active":
        errs = _activation_errors(p)
        if errs:
            raise FieldErrors(errs)
    audit_service.record(db, "product.created", user_id=actor.id, entity_type="product", entity_id=p.id,
                         new_values={"name": p.name, "skus": [v.sku for v in data.variants], "status": p.status}, client=client)
    return p


def update_product(db: Session, product_id: int, data: ProductUpdate, actor: User, client: ClientInfo) -> Product:
    p = get_product(db, product_id)
    changes = {k: v for k, v in data.model_dump(exclude_unset=True).items()
               if not (k in ("name", "category_id", "hsn_code", "gst_rate", "unit", "status", "is_featured", "is_returnable", "min_stock") and v is None)}
    errors: dict[str, str] = {}
    cat = changes.get("category_id", p.category_id)
    sub = changes["subcategory_id"] if "subcategory_id" in changes else p.subcategory_id
    if "category_id" in changes and "subcategory_id" not in changes and p.subcategory_id:
        sub = None  # category changed without a subcategory → clear the old one
        changes["subcategory_id"] = None
    _check_refs(db, errors, cat, sub, changes.get("brand_id"))
    _check_unit(db, errors, changes.get("unit"))
    if "gst_rate" in changes:
        try:
            check_gst_rate(db, changes["gst_rate"])
        except FieldErrors as e:
            errors.update(e.errors)
    if _code_taken(db, changes.get("product_code"), p.id):
        errors["product_code"] = "This product code is already used"
    rate = changes.get("gst_rate", p.gst_rate)
    includes = changes["price_includes_gst"] if changes.get("price_includes_gst") is not None else p.price_includes_gst
    if ("gst_rate" in changes or "price_includes_gst" in changes) and "gst_rate" not in errors:
        for v in _live_variants(p):
            if v.current_price:
                _check_ceiling(db, errors, "gst_rate", v.current_price.sale_value, v.current_price.mrp, rate, includes)
    if errors:
        raise FieldErrors(errors)

    old = {}
    for k, v in changes.items():
        if k == "price_includes_gst" and v is None:
            continue
        cur = getattr(p, k)
        if cur != v:
            old[k] = cur
            setattr(p, k, v)
    if "name" in old:
        p.slug = unique_slug(db, Product, p.name, exclude_id=p.id)
    if p.status == "active":
        errs = _activation_errors(p)
        if errs:
            raise FieldErrors(errs)
    if old:
        p.updated_at = utcnow()
        audit_service.record(db, "product.updated", user_id=actor.id, entity_type="product", entity_id=p.id,
                             old_values={k: _jsonable(v) for k, v in old.items()},
                             new_values={k: _jsonable(getattr(p, k)) for k in old}, client=client)
    db.flush()
    return p


def _jsonable(v):
    return str(v) if isinstance(v, Decimal) else v


def delete_product(db: Session, product_id: int, actor: User, client: ClientInfo) -> None:
    p = get_product(db, product_id)
    p.deleted_at = utcnow()
    p.status = "inactive"
    p.is_featured = False
    p.slug = f"{p.slug}--deleted-{p.id}"
    # SKUs and barcodes stay reserved so they can never be reused for a different product.
    audit_service.record(db, "product.deleted", user_id=actor.id, entity_type="product", entity_id=p.id,
                         old_values={"name": p.name}, client=client)


# ================================================================== variants & prices
def get_variant(db: Session, product: Product, variant_id: int) -> ProductVariant:
    v = next((x for x in _live_variants(product) if x.id == variant_id), None)
    if v is None:
        raise NotFound("Variant not found")
    return v


def add_variant(db: Session, product_id: int, data: VariantCreate, actor: User, client: ClientInfo) -> ProductVariant:
    p = get_product(db, product_id)
    _guard_cost(actor, data.purchase_cost)
    errors: dict[str, str] = {}
    live = _live_variants(p)
    if not data.attributes:
        errors["attributes"] = "Give the variant at least one attribute (e.g. size: 1 kg)"
    if not p.has_variants and any(not v.attributes for v in live):
        errors["attributes"] = "Before adding variants, give the existing item attributes too (edit it first)"
    if data.attributes and any((v.attributes or {}) == data.attributes for v in live):
        errors["attributes"] = "Another variant already has these attributes"
    if _sku_taken(db, data.sku):
        errors["sku"] = "This SKU is already used"
    if _barcode_taken(db, data.barcode):
        errors["barcode"] = "This barcode is already used"
    _check_ceiling(db, errors, "sale_value", data.sale_value, data.mrp, p.gst_rate, p.price_includes_gst)
    _check_qty_for_unit(errors, "opening_stock", data.opening_stock, p.unit)
    if errors:
        raise FieldErrors(errors)
    var = ProductVariant(product_id=p.id, sku=data.sku, barcode=data.barcode, name=data.name, attributes=data.attributes,
                         is_active=data.is_active, sort_order=data.sort_order or len(live), is_default=not live)
    db.add(var)
    db.flush()
    db.add(ProductPrice(variant_id=var.id, purchase_cost=data.purchase_cost or Decimal("0"), sale_value=data.sale_value,
                        mrp=data.mrp, effective_from=utcnow(), created_by=actor.id, note="Initial price"))
    _post_stock(db, var, data.opening_stock, "opening", data.purchase_cost, actor, "Opening stock")
    p.has_variants = True
    p.updated_at = utcnow()
    audit_service.record(db, "product.variant_added", user_id=actor.id, entity_type="product", entity_id=p.id,
                         new_values={"sku": var.sku, "attributes": var.attributes}, client=client)
    db.flush()
    return var


def update_variant(db: Session, product_id: int, variant_id: int, data: VariantUpdate, actor: User,
                   client: ClientInfo) -> ProductVariant:
    p = get_product(db, product_id)
    v = get_variant(db, p, variant_id)
    ch = data.model_dump(exclude_unset=True)
    _guard_cost(actor, ch.get("purchase_cost"))
    errors: dict[str, str] = {}
    if ch.get("sku") and _sku_taken(db, ch["sku"], v.id):
        errors["sku"] = "This SKU is already used"
    if ch.get("barcode") and _barcode_taken(db, ch["barcode"], v.id):
        errors["barcode"] = "This barcode is already used"
    if ch.get("attributes") is not None:
        if p.has_variants and not ch["attributes"]:
            errors["attributes"] = "Variants need at least one attribute"
        elif ch["attributes"] and any((o.attributes or {}) == ch["attributes"] for o in _live_variants(p) if o.id != v.id):
            errors["attributes"] = "Another variant already has these attributes"

    cur = v.current_price
    new_sale = ch.get("sale_value") or cur.sale_value
    new_mrp = ch.get("mrp") or cur.mrp
    new_cost = ch["purchase_cost"] if ch.get("purchase_cost") is not None else cur.purchase_cost
    price_changed = (new_sale, new_mrp, new_cost) != (cur.sale_value, cur.mrp, cur.purchase_cost)
    if price_changed:
        if new_sale > new_mrp:
            errors["sale_value"] = "Sale value cannot be higher than MRP"
        else:
            _check_ceiling(db, errors, "sale_value", new_sale, new_mrp, p.gst_rate, p.price_includes_gst)
    if ch.get("is_active") is False and p.status == "active" and not any(
            o.is_active for o in _live_variants(p) if o.id != v.id):
        errors["is_active"] = "This is the product's only active variant. Deactivate the product instead."
    if errors:
        raise FieldErrors(errors)

    old, new = {}, {}
    for k in ("sku", "barcode", "name", "attributes", "is_active", "sort_order"):
        if k not in ch:
            continue
        val = ch[k]
        if val is None and k not in ("barcode", "name"):  # only barcode/name can be cleared
            continue
        if getattr(v, k) != val:
            old[k], new[k] = getattr(v, k), val
            setattr(v, k, val)
    if price_changed:
        now = utcnow()
        cur.effective_to = now
        db.add(ProductPrice(variant_id=v.id, purchase_cost=new_cost, sale_value=new_sale, mrp=new_mrp, effective_from=now,
                            created_by=actor.id, note=ch.get("price_note")))
        old["price"] = {"sale_value": str(cur.sale_value), "mrp": str(cur.mrp)}
        new["price"] = {"sale_value": str(new_sale), "mrp": str(new_mrp)}
        if can_view_cost(actor):
            old["price"]["purchase_cost"], new["price"]["purchase_cost"] = str(cur.purchase_cost), str(new_cost)
    if new:
        p.updated_at = utcnow()
        audit_service.record(db, "product.variant_updated", user_id=actor.id, entity_type="product", entity_id=p.id,
                             old_values={"variant": v.id, **old}, new_values={"variant": v.id, **new}, client=client)
    db.flush()
    db.refresh(v)
    return v


def delete_variant(db: Session, product_id: int, variant_id: int, actor: User, client: ClientInfo) -> None:
    p = get_product(db, product_id)
    v = get_variant(db, p, variant_id)
    live = _live_variants(p)
    if len(live) == 1:
        raise AppError("A product needs at least one variant. Delete the product instead.", "last_variant", 409)
    if v.stock and Decimal(v.stock.quantity) != 0:
        raise AppError("This variant still has stock. Adjust it to zero before deleting.", "has_stock", 409)
    if p.status == "active" and not any(o.is_active for o in live if o.id != v.id):
        raise AppError("This is the only active variant of an active product.", "last_active_variant", 409)
    v.deleted_at = utcnow()
    v.is_active = False
    if v.is_default:
        v.is_default = False
        nxt = next(o for o in live if o.id != v.id)
        nxt.is_default = True
    for img in p.images:
        if img.variant_id == v.id:
            img.variant_id = None
    p.updated_at = utcnow()
    audit_service.record(db, "product.variant_deleted", user_id=actor.id, entity_type="product", entity_id=p.id,
                         old_values={"sku": v.sku}, client=client)


def price_history(db: Session, product_id: int, show_cost: bool) -> list[dict]:
    p = get_product(db, product_id)
    users = {}
    out = []
    for v in p.variants:
        for pr in v.prices:
            if pr.created_by and pr.created_by not in users:
                u = db.get(User, pr.created_by)
                users[pr.created_by] = u.full_name if u else None
            row = {"id": pr.id, "variant_id": v.id, "sku": v.sku, "variant_name": v.name, "sale_value": _s(pr.sale_value),
                   "mrp": _s(pr.mrp), "effective_from": pr.effective_from, "effective_to": pr.effective_to,
                   "changed_by": users.get(pr.created_by), "note": pr.note, "is_current": pr.effective_to is None}
            if show_cost:
                row["purchase_cost"] = _s(pr.purchase_cost)
            out.append(row)
    return sorted(out, key=lambda r: (r["effective_from"], r["id"]), reverse=True)


def price_preview(db: Session, data: PricePreviewIn, show_cost: bool) -> dict:
    b = unit_breakdown(data.sale_value, data.mrp, data.gst_rate, data.price_includes_gst)
    out = b.as_dict()
    out["warnings"] = []
    if data.sale_value > data.mrp:
        out["warnings"].append("Sale value is higher than MRP.")
    msg = _ceiling_message(data.sale_value, data.mrp, data.gst_rate, data.price_includes_gst)
    out["mrp_ceiling_enforced"] = bool(get_setting(db, "tax", "enforce_mrp_ceiling", True))
    if msg:
        out["warnings"].append(msg)
    if show_cost and data.purchase_cost is not None:
        m, pct = margin(data.purchase_cost, data.sale_value, data.gst_rate, data.price_includes_gst)
        out.update(purchase_cost=str(data.purchase_cost), margin=str(m), margin_pct=_s(pct))
        if m < 0:
            out["warnings"].append("You would sell this below purchase cost.")
    return out


# ================================================================== images
async def upload_images(db: Session, product_id: int, files: list[UploadFile], actor: User, client: ClientInfo) -> list[ProductImage]:
    p = get_product(db, product_id)
    limit = int(get_setting(db, "catalog", "max_images_per_product", 10))
    if not files:
        raise AppError("Choose at least one image", "no_files", 422)
    if len(p.images) + len(files) > limit:
        raise AppError(f"A product can have at most {limit} images", "too_many_images", 422)
    stored: list[image_service.StoredImage] = []
    try:
        for f in files:
            stored.append(await image_service.store_image(f, f"products/{p.id}"))
    except Exception:
        for s in stored:
            image_service.delete_image(s.url, s.thumb_url)
        raise
    start = max((i.sort_order for i in p.images), default=-1) + 1
    has_primary = any(i.is_primary for i in p.images)
    created = []
    for n, s in enumerate(stored):
        img = ProductImage(product_id=p.id, url=s.url, thumb_url=s.thumb_url, width=s.width, height=s.height,
                           sort_order=start + n, is_primary=not has_primary and n == 0, alt_text=p.name)
        p.images.append(img)
        created.append(img)
    p.updated_at = utcnow()
    db.flush()
    audit_service.record(db, "product.images_added", user_id=actor.id, entity_type="product", entity_id=p.id,
                         new_values={"count": len(created)}, client=client)
    return created


def _get_image(p: Product, image_id: int) -> ProductImage:
    img = next((i for i in p.images if i.id == image_id), None)
    if img is None:
        raise NotFound("Image not found")
    return img


def update_image(db: Session, product_id: int, image_id: int, data: ImageUpdate) -> None:
    p = get_product(db, product_id)
    img = _get_image(p, image_id)
    ch = data.model_dump(exclude_unset=True)
    if "alt_text" in ch:
        img.alt_text = (ch["alt_text"] or "").strip() or None
    if "variant_id" in ch:
        if ch["variant_id"] is not None:
            get_variant(db, p, ch["variant_id"])
        img.variant_id = ch["variant_id"]
    if ch.get("is_primary"):
        for i in p.images:
            i.is_primary = i.id == img.id
    p.updated_at = utcnow()


def reorder_images(db: Session, product_id: int, ids: list[int]) -> None:
    p = get_product(db, product_id)
    current = {i.id for i in p.images}
    if set(ids) != current or len(ids) != len(current):
        raise AppError("Send every image of this product exactly once", "invalid_order", 422)
    pos = {iid: n for n, iid in enumerate(ids)}
    for i in p.images:
        i.sort_order = pos[i.id]
    p.updated_at = utcnow()


def delete_image(db: Session, product_id: int, image_id: int, actor: User, client: ClientInfo) -> tuple[str, str]:
    p = get_product(db, product_id)
    img = _get_image(p, image_id)
    was_primary = img.is_primary
    p.images.remove(img)
    db.flush()
    if was_primary and p.images:
        first = min(p.images, key=lambda i: (i.sort_order, i.id))
        first.is_primary = True
    p.updated_at = utcnow()
    audit_service.record(db, "product.image_deleted", user_id=actor.id, entity_type="product", entity_id=p.id, client=client)
    return img.url, img.thumb_url


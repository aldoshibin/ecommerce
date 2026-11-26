"""Stock levels, alerts, valuation, manual adjustments and the stock ledger."""

from datetime import date, datetime, time, timedelta
from decimal import Decimal

from sqlalchemy import and_, func, or_, select
from sqlalchemy.orm import Session

from app.core.deps import ClientInfo
from app.core.exceptions import FieldErrors, Forbidden, NotFound
from app.models.catalog import Category, Product, ProductPrice, ProductStock, ProductVariant, StockTransaction
from app.models.base import utcnow
from app.models.user import User
from app.pricing.gst import money
from app.schemas.common import PageParams, like_term
from app.schemas.purchasing import AdjustmentIn
from app.services import audit_service, stock_service
from app.services.product_service import FRACTIONAL_UNITS, can_view_cost

ZERO = Decimal("0")


def _base(q=None, category_id=None, stock=None):
    qty = func.coalesce(ProductStock.quantity, 0)
    reserved = func.coalesce(ProductStock.reserved_quantity, 0)
    avail = qty - reserved
    stmt = (
        select(ProductVariant, Product, ProductStock, avail.label("avail"))
        .join(Product, Product.id == ProductVariant.product_id)
        .outerjoin(ProductStock, ProductStock.variant_id == ProductVariant.id)
        .where(ProductVariant.deleted_at.is_(None), Product.deleted_at.is_(None))
    )
    if q:
        t = like_term(q)
        stmt = stmt.where(or_(Product.name.like(t), ProductVariant.sku.like(t), ProductVariant.barcode.like(t), ProductVariant.name.like(t)))
    if category_id:
        stmt = stmt.where(or_(Product.category_id == category_id, Product.subcategory_id == category_id))
    if stock == "out":
        stmt = stmt.where(avail <= 0)
    elif stock == "low":
        stmt = stmt.where(avail > 0, avail <= Product.min_stock)
    elif stock == "alerts":
        stmt = stmt.where(avail <= Product.min_stock)
    elif stock == "in":
        stmt = stmt.where(avail > Product.min_stock)
    return stmt, avail


def _status(avail: Decimal, min_stock: Decimal) -> str:
    return "out" if avail <= 0 else "low" if avail <= min_stock else "ok"


def list_stock(db: Session, params: PageParams, user: User, q=None, category_id=None, stock=None, sort="name") -> dict:
    stmt, avail = _base(q, category_id, stock)
    order = {"name": (Product.name.asc(), ProductVariant.sort_order), "-name": (Product.name.desc(), ProductVariant.sort_order),
             "stock": (avail.asc(),), "-stock": (avail.desc(),),
             "value": ((func.coalesce(ProductStock.quantity, 0) * func.coalesce(ProductStock.avg_cost, 0)).asc(),),
             "-value": ((func.coalesce(ProductStock.quantity, 0) * func.coalesce(ProductStock.avg_cost, 0)).desc(),)}.get(sort)
    if order is None or (sort.lstrip("-") == "value" and not can_view_cost(user)):
        order = (Product.name.asc(), ProductVariant.sort_order)
    stmt = stmt.order_by(*order, ProductVariant.id)
    total = db.execute(select(func.count()).select_from(stmt.subquery())).scalar_one()
    rows = db.execute(stmt.limit(params.page_size).offset((params.page - 1) * params.page_size)).all()
    show_cost = can_view_cost(user)
    items = []
    for v, p, s, av in rows:
        qty = Decimal(s.quantity) if s else ZERO
        item = {"variant_id": v.id, "product_id": p.id, "product_name": p.name, "variant_name": v.name, "sku": v.sku,
                "barcode": v.barcode, "unit": p.unit, "is_active": v.is_active and p.status == "active",
                "quantity": str(qty), "reserved": str(Decimal(s.reserved_quantity) if s else ZERO), "available": str(Decimal(av)),
                "min_stock": str(p.min_stock), "status": _status(Decimal(av), Decimal(p.min_stock))}
        if show_cost:
            avg = Decimal(s.avg_cost) if s else ZERO
            item.update(avg_cost=str(money(avg)), stock_value=str(money(qty * avg)))
        items.append(item)
    return {"items": items, "total": total, "page": params.page, "page_size": params.page_size,
            "pages": (total + params.page_size - 1) // params.page_size if total else 0}


def summary(db: Session, user: User) -> dict:
    stmt, avail = _base()
    sq = stmt.with_only_columns(avail.label("avail"), Product.min_stock.label("threshold"),
                                func.coalesce(ProductStock.quantity, 0).label("qty"),
                                func.coalesce(ProductStock.avg_cost, 0).label("avg")).subquery()
    row = db.execute(select(
        func.count(),
        func.coalesce(func.sum(func.if_(sq.c.avail <= 0, 1, 0)), 0),
        func.coalesce(func.sum(func.if_(and_(sq.c.avail > 0, sq.c.avail <= sq.c.threshold), 1, 0)), 0),
        func.coalesce(func.sum(sq.c.qty), 0),
        func.coalesce(func.sum(sq.c.qty * sq.c.avg), 0),
    ).select_from(sq)).one()
    out = {"sku_count": row[0], "out_of_stock": int(row[1]), "low_stock": int(row[2]), "units_on_hand": str(Decimal(row[3]))}
    if can_view_cost(user):
        out["stock_value"] = str(money(Decimal(row[4])))
    return out


def adjust(db: Session, data: AdjustmentIn, actor: User, client: ClientInfo) -> StockTransaction:
    v = db.get(ProductVariant, data.variant_id)
    if v is None or v.deleted_at is not None or v.product.deleted_at is not None:
        raise NotFound("Product not found")
    if data.unit_cost is not None and not can_view_cost(actor):
        raise Forbidden("You don't have permission to set costs")
    if data.direction == "out" and data.unit_cost is not None:
        raise FieldErrors({"unit_cost": "Cost applies only when adding stock"})
    if v.product.unit.lower() not in FRACTIONAL_UNITS and data.quantity != data.quantity.to_integral_value():
        raise FieldErrors({"quantity": f"Use a whole number for items sold in '{v.product.unit}'"})
    stock = stock_service.lock_stock(db, [v.id])[v.id]
    unit_cost = data.unit_cost
    if data.direction == "in" and unit_cost is None and Decimal(stock.quantity) <= 0:
        cur = db.execute(select(ProductPrice).where(ProductPrice.variant_id == v.id, ProductPrice.effective_to.is_(None))).scalar_one_or_none()
        unit_cost = cur.purchase_cost if cur else None  # nothing on hand to average with: use the product's cost
    qty = data.quantity if data.direction == "in" else -data.quantity
    tx = stock_service.post(db, stock, v, qty, f"adjustment_{data.direction}", actor, unit_cost=unit_cost, reason=data.reason,
                            reference_type="adjustment", note=data.note, label=f"{v.product.name} ({v.sku})")
    v.product.updated_at = utcnow()
    db.flush()
    audit_service.record(db, "inventory.adjusted", user_id=actor.id, entity_type="variant", entity_id=v.id,
                         new_values={"sku": v.sku, "quantity": str(qty), "reason": data.reason, "note": data.note,
                                     "balance_after": str(tx.balance_after)}, client=client)
    return tx


TX_LABEL = {"opening": "Opening stock", "purchase_receipt": "Purchase receipt", "purchase_return": "Return to supplier",
            "adjustment_in": "Adjustment (in)", "adjustment_out": "Adjustment (out)", "sale": "Sale", "sale_return": "Customer return",
            "cancellation": "Order cancelled"}


def ledger(db: Session, params: PageParams, user: User, variant_id=None, product_id=None, q=None, tx_type=None,
           date_from: date | None = None, date_to: date | None = None) -> dict:
    stmt = (select(StockTransaction, ProductVariant, Product, User)
            .join(ProductVariant, ProductVariant.id == StockTransaction.variant_id)
            .join(Product, Product.id == ProductVariant.product_id)
            .outerjoin(User, User.id == StockTransaction.created_by))
    if variant_id:
        stmt = stmt.where(StockTransaction.variant_id == variant_id)
    if product_id:
        stmt = stmt.where(Product.id == product_id)
    if q:
        t = like_term(q)
        stmt = stmt.where(or_(Product.name.like(t), ProductVariant.sku.like(t), StockTransaction.note.like(t)))
    if tx_type:
        stmt = stmt.where(StockTransaction.type.like(f"{tx_type}%") if tx_type == "adjustment" else StockTransaction.type == tx_type)
    if date_from:
        stmt = stmt.where(StockTransaction.created_at >= datetime.combine(date_from, time.min))
    if date_to:
        stmt = stmt.where(StockTransaction.created_at < datetime.combine(date_to + timedelta(days=1), time.min))
    total = db.execute(select(func.count()).select_from(stmt.subquery())).scalar_one()
    rows = db.execute(stmt.order_by(StockTransaction.created_at.desc(), StockTransaction.id.desc())
                      .limit(params.page_size).offset((params.page - 1) * params.page_size)).all()
    show_cost = can_view_cost(user)
    items = []
    for tx, v, p, u in rows:
        it = {"id": tx.id, "created_at": tx.created_at, "type": tx.type, "type_label": TX_LABEL.get(tx.type, tx.type),
              "reason": tx.reason, "variant_id": v.id, "sku": v.sku, "product_name": p.name, "variant_name": v.name, "unit": p.unit,
              "quantity": str(tx.quantity), "balance_after": str(tx.balance_after), "reference_type": tx.reference_type,
              "reference_id": tx.reference_id, "note": tx.note, "by": u.full_name if u else None}
        if show_cost:
            it["unit_cost"] = str(tx.unit_cost) if tx.unit_cost is not None else None
        items.append(it)
    return {"items": items, "total": total, "page": params.page, "page_size": params.page_size,
            "pages": (total + params.page_size - 1) // params.page_size if total else 0}


def search_variants(db: Session, q: str, user: User, limit: int = 20, active_only: bool = False) -> list[dict]:
    """Variant picker for purchase orders and adjustments."""
    stmt, avail = _base(q)
    if active_only:
        stmt = stmt.where(ProductVariant.is_active.is_(True))
    rows = db.execute(stmt.order_by(Product.name, ProductVariant.sort_order).limit(limit)).all()
    out = []
    for v, p, s, av in rows:
        cur = v.current_price
        item = {"variant_id": v.id, "product_id": p.id, "label": f"{p.name}{' – ' + v.name if v.name else ''}", "sku": v.sku, "unit": p.unit,
                "gst_rate": str(p.gst_rate), "available": str(Decimal(av)), "category": db.get(Category, p.category_id).name}
        # purchasing staff need the last cost to raise orders; it's the cost they are entering anyway
        if cur is not None and (can_view_cost(user) or "purchases.manage" in user.permission_codes):
            item["last_cost"] = str(cur.purchase_cost)
        out.append(item)
    return out

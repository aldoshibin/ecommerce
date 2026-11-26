"""The single place where stock quantities change.

Every change: locks the stock rows (SELECT … FOR UPDATE, in variant-id order to avoid deadlocks),
refuses to go below zero or below reserved stock, maintains the weighted average cost, and writes
an immutable stock_transactions row in the same database transaction as the business event.
"""

from decimal import ROUND_HALF_UP, Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.exceptions import AppError
from app.models.catalog import ProductStock, ProductVariant, StockTransaction
from app.models.user import User

FOUR = Decimal("0.0001")


def lock_stock(db: Session, variant_ids) -> dict[int, ProductStock]:
    ids = sorted(set(variant_ids))
    existing = {s.variant_id for s in db.execute(select(ProductStock).where(ProductStock.variant_id.in_(ids))).scalars()}
    for vid in ids:
        if vid not in existing:
            db.add(ProductStock(variant_id=vid, quantity=Decimal("0"), reserved_quantity=Decimal("0"), avg_cost=Decimal("0")))
    db.flush()
    rows = db.execute(
        select(ProductStock).where(ProductStock.variant_id.in_(ids)).order_by(ProductStock.variant_id)
        .with_for_update().execution_options(populate_existing=True)
    ).scalars().all()
    return {r.variant_id: r for r in rows}


def post(db: Session, stock: ProductStock, variant: ProductVariant, qty: Decimal, tx_type: str, actor: User | None, *,
         unit_cost: Decimal | None = None, reason: str | None = None, reference_type: str | None = None,
         reference_id: str | None = None, note: str | None = None, label: str | None = None) -> StockTransaction:
    """Apply a signed quantity to a locked stock row and record it."""
    qty = Decimal(qty)
    old_qty = Decimal(stock.quantity)
    new_qty = old_qty + qty
    if qty < 0:
        free = old_qty - Decimal(stock.reserved_quantity)
        if -qty > free:
            name = label or variant.sku
            raise AppError(f"Not enough stock for {name}: {free.normalize()} available, {(-qty).normalize()} needed",
                           "insufficient_stock", 409)
    if qty > 0 and unit_cost is not None:
        base_qty = max(old_qty, Decimal("0"))
        stock.avg_cost = ((base_qty * Decimal(stock.avg_cost) + qty * Decimal(unit_cost)) / (base_qty + qty)).quantize(FOUR, ROUND_HALF_UP)
    stock.quantity = new_qty
    tx = StockTransaction(variant_id=variant.id, type=tx_type, quantity=qty, balance_after=new_qty,
                          unit_cost=(Decimal(unit_cost) if unit_cost is not None else Decimal(stock.avg_cost)).quantize(Decimal("0.01"), ROUND_HALF_UP),
                          reason=reason, reference_type=reference_type, reference_id=str(reference_id) if reference_id is not None else None,
                          note=note, created_by=actor.id if actor else None)
    db.add(tx)
    return tx


# ---------------------------------------------------------------- reservations (online orders awaiting payment)
def reserve(stock: ProductStock, qty: Decimal, label: str) -> None:
    """Hold stock for an order that is waiting for payment. Reserved stock can't be sold to anyone else
    but isn't a stock movement yet, so no ledger row is written. The row must be locked (lock_stock)."""
    qty = Decimal(qty)
    free = Decimal(stock.quantity) - Decimal(stock.reserved_quantity)
    if qty > free:
        raise AppError(f"Not enough stock for {label}: {max(free, Decimal('0')).normalize()} available, {qty.normalize()} needed",
                       "insufficient_stock", 409)
    stock.reserved_quantity = Decimal(stock.reserved_quantity) + qty


def release(stock: ProductStock, qty: Decimal) -> None:
    """Give back a reservation (payment failed or the order was cancelled before payment)."""
    stock.reserved_quantity = max(Decimal(stock.reserved_quantity) - Decimal(qty), Decimal("0"))


def commit_reservation(db: Session, stock: ProductStock, variant: ProductVariant, qty: Decimal, actor: User | None, **ledger) -> StockTransaction:
    """Payment confirmed: the reservation becomes a sale (stock leaves the shelf, ledger row written)."""
    release(stock, qty)
    return post(db, stock, variant, -Decimal(qty), "sale", actor, **ledger)

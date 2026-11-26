"""Order-based facts about a customer, used by membership eligibility, first-order vouchers and
"verified purchase" reviews. One place, so every rule that depends on them agrees."""
from decimal import Decimal

from sqlalchemy import exists, func, select
from sqlalchemy.orm import Session

ACTIVE_EXCLUDED = ("cancelled",)


def order_count(db: Session, user_id: int) -> int:
    """Orders placed and not cancelled (a first-order voucher stays usable after a cancelled order)."""
    from app.models.order import Order
    return db.execute(select(func.count()).select_from(Order).where(Order.user_id == user_id, Order.status.not_in(ACTIVE_EXCLUDED))).scalar_one()


def completed_orders(db: Session, user_id: int) -> int:
    """Delivered orders (used for membership eligibility)."""
    from app.models.order import Order
    return db.execute(select(func.count()).select_from(Order).where(Order.user_id == user_id, Order.status == "delivered")).scalar_one()


def lifetime_spend(db: Session, user_id: int) -> Decimal:
    """Money actually paid and kept on delivered orders."""
    from app.models.order import Order
    v = db.execute(select(func.coalesce(func.sum(Order.amount_paid - Order.amount_refunded), 0))
                   .where(Order.user_id == user_id, Order.status == "delivered")).scalar_one()
    return Decimal(v)


def has_purchased(db: Session, user_id: int, product_id: int) -> bool:
    """Whether the customer has a delivered order containing the product (marks reviews "verified purchase")."""
    from app.models.order import Order, OrderItem
    return db.execute(select(exists().where(OrderItem.order_id == Order.id, Order.user_id == user_id, Order.status == "delivered",
                                            OrderItem.product_id == product_id))).scalar()

"""Carts, orders, payments and refunds.

An order is a frozen record: addresses, membership, voucher, every line's prices and GST, and the full
pricing-engine result are copied in when it is placed. Later changes to products, prices, plans or
vouchers never change an existing order (or its invoice).
"""
from datetime import datetime
from decimal import Decimal

from sqlalchemy import JSON, Boolean, CheckConstraint, DateTime, ForeignKey, Index, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base, BigIntPK, IdMixin, Money, Rate, TimestampMixin, utcnow
from app.models.catalog import Qty

ORDER_STATUSES = ("pending", "confirmed", "processing", "packed", "shipped", "out_for_delivery", "delivered",
                  "cancelled", "returned", "refunded")
PAYMENT_STATUSES = ("pending", "paid", "cod_pending", "failed", "partially_refunded", "refunded", "void")


class Cart(IdMixin, TimestampMixin, Base):
    __tablename__ = "carts"
    user_id: Mapped[int] = mapped_column(BigIntPK, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, unique=True)
    coupon_code: Mapped[str | None] = mapped_column(String(30))
    items: Mapped[list["CartItem"]] = relationship(back_populates="cart", cascade="all, delete-orphan", lazy="selectin",
                                                   order_by="CartItem.id")


class CartItem(IdMixin, Base):
    """Only what and how many — never a price (prices are always recalculated)."""
    __tablename__ = "cart_items"
    __table_args__ = (UniqueConstraint("cart_id", "variant_id", name="uq_cart_variant"), CheckConstraint("quantity > 0", name="ck_cart_qty"))
    cart_id: Mapped[int] = mapped_column(BigIntPK, ForeignKey("carts.id", ondelete="CASCADE"), nullable=False)
    variant_id: Mapped[int] = mapped_column(BigIntPK, ForeignKey("product_variants.id", ondelete="CASCADE"), nullable=False, index=True)
    quantity: Mapped[Decimal] = mapped_column(Qty, nullable=False)
    added_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=utcnow)
    cart: Mapped[Cart] = relationship(back_populates="items")


class Order(IdMixin, TimestampMixin, Base):
    __tablename__ = "orders"
    __table_args__ = (
        Index("ix_orders_user_placed", "user_id", "placed_at"),
        Index("ix_orders_status_placed", "status", "placed_at"),
        Index("ix_orders_payment_status", "payment_status", "placed_at"),
        Index("ix_orders_due", "status", "payment_due_by"),
        # Phase 12 (measured on a year of orders): newest-first lists and date ranges, and a narrow copy of the money
        # columns so dashboard totals and sales reports don't read the wide rows (pricing snapshots are ~5 KB each)
        Index("ix_orders_placed", "placed_at"),
        Index("ix_orders_sales", "status", "placed_at", "grand_total", "total_sale_value", "membership_discount", "voucher_discount",
              "shipping_discount", "shipping_total", "taxable_value", "total_gst", "amount_refunded", "user_id"),
        CheckConstraint("grand_total >= 0", name="ck_orders_total"),
        CheckConstraint("amount_refunded <= amount_paid", name="ck_orders_refund"),
    )

    order_number: Mapped[str] = mapped_column(String(40), nullable=False, unique=True)
    user_id: Mapped[int] = mapped_column(BigIntPK, ForeignKey("users.id", ondelete="RESTRICT"), nullable=False)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="pending")
    payment_status: Mapped[str] = mapped_column(String(20), nullable=False, default="pending")
    payment_method: Mapped[str] = mapped_column(String(10), nullable=False)          # online | cod
    shipping_method: Mapped[str] = mapped_column(String(10), nullable=False)         # delivery | pickup
    delivery_method_id: Mapped[int | None] = mapped_column(BigIntPK, ForeignKey("shipping_methods.id", ondelete="SET NULL", name="fk_orders_delivery_method"))
    delivery_method_name: Mapped[str | None] = mapped_column(String(80))            # snapshot, e.g. "Standard delivery"
    delivery_days: Mapped[dict | None] = mapped_column(JSON)                         # {"min": 2, "max": 5} at order time
    shipping_address: Mapped[dict | None] = mapped_column(JSON)                      # snapshot (None for pickup)
    contact: Mapped[dict] = mapped_column(JSON, nullable=False)                      # name, email, phone at order time
    place_of_supply: Mapped[str] = mapped_column(String(2), nullable=False)
    is_interstate: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    membership_snapshot: Mapped[dict | None] = mapped_column(JSON)
    coupon_id: Mapped[int | None] = mapped_column(BigIntPK, ForeignKey("coupons.id", ondelete="RESTRICT"))
    coupon_code: Mapped[str | None] = mapped_column(String(30))

    total_mrp: Mapped[Decimal] = mapped_column(Money, nullable=False)
    total_sale_value: Mapped[Decimal] = mapped_column(Money, nullable=False)
    membership_discount: Mapped[Decimal] = mapped_column(Money, nullable=False, default=0)
    voucher_discount: Mapped[Decimal] = mapped_column(Money, nullable=False, default=0)
    taxable_value: Mapped[Decimal] = mapped_column(Money, nullable=False)
    cgst: Mapped[Decimal] = mapped_column(Money, nullable=False, default=0)
    sgst: Mapped[Decimal] = mapped_column(Money, nullable=False, default=0)
    igst: Mapped[Decimal] = mapped_column(Money, nullable=False, default=0)
    total_gst: Mapped[Decimal] = mapped_column(Money, nullable=False, default=0)
    shipping_charge: Mapped[Decimal] = mapped_column(Money, nullable=False, default=0)
    shipping_discount: Mapped[Decimal] = mapped_column(Money, nullable=False, default=0)
    shipping_total: Mapped[Decimal] = mapped_column(Money, nullable=False, default=0)
    round_off: Mapped[Decimal] = mapped_column(Money, nullable=False, default=0)
    grand_total: Mapped[Decimal] = mapped_column(Money, nullable=False)
    amount_paid: Mapped[Decimal] = mapped_column(Money, nullable=False, default=0)
    amount_refunded: Mapped[Decimal] = mapped_column(Money, nullable=False, default=0)
    pricing_snapshot: Mapped[dict] = mapped_column(JSON, nullable=False)              # the full engine result
    engine_version: Mapped[str] = mapped_column(String(10), nullable=False)

    stock_state: Mapped[str] = mapped_column(String(10), nullable=False)               # reserved | deducted | released | restored
    customer_note: Mapped[str | None] = mapped_column(String(500))
    placed_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=utcnow)
    payment_due_by: Mapped[datetime | None] = mapped_column(DateTime)                # online orders: pay before this
    confirmed_at: Mapped[datetime | None] = mapped_column(DateTime)
    delivered_at: Mapped[datetime | None] = mapped_column(DateTime)
    cancelled_at: Mapped[datetime | None] = mapped_column(DateTime)
    cancel_reason: Mapped[str | None] = mapped_column(String(255))
    cancelled_by: Mapped[str | None] = mapped_column(String(10))                      # customer | staff | system
    needs_attention: Mapped[str | None] = mapped_column(String(255))                 # e.g. payment received after cancellation

    items: Mapped[list["OrderItem"]] = relationship(back_populates="order", cascade="all, delete-orphan", lazy="selectin", order_by="OrderItem.id")
    history: Mapped[list["OrderStatusHistory"]] = relationship(cascade="all, delete-orphan", lazy="selectin",
                                                               order_by="OrderStatusHistory.id")
    customer = relationship("User", foreign_keys=[user_id], lazy="selectin")   # selectin: lists stay on the placed_at index (Phase 12)


class OrderItem(IdMixin, Base):
    __tablename__ = "order_items"
    # Phase 12: everything the profit and category figures need, without reading the item rows
    __table_args__ = (Index("ix_order_items_money", "order_id", "product_id", "quantity", "taxable_value", "unit_purchase_cost", "line_total"),)
    order_id: Mapped[int] = mapped_column(BigIntPK, ForeignKey("orders.id", ondelete="CASCADE"), nullable=False, index=True)
    variant_id: Mapped[int] = mapped_column(BigIntPK, ForeignKey("product_variants.id", ondelete="RESTRICT"), nullable=False, index=True)
    product_id: Mapped[int] = mapped_column(BigIntPK, ForeignKey("products.id", ondelete="RESTRICT"), nullable=False, index=True)
    product_name: Mapped[str] = mapped_column(String(200), nullable=False)
    variant_name: Mapped[str | None] = mapped_column(String(120))
    sku: Mapped[str] = mapped_column(String(64), nullable=False)
    hsn_code: Mapped[str] = mapped_column(String(8), nullable=False)
    unit: Mapped[str] = mapped_column(String(20), nullable=False)
    image_url: Mapped[str | None] = mapped_column(String(255))
    quantity: Mapped[Decimal] = mapped_column(Qty, nullable=False)
    unit_mrp: Mapped[Decimal] = mapped_column(Money, nullable=False)
    unit_sale_value: Mapped[Decimal] = mapped_column(Money, nullable=False)
    unit_purchase_cost: Mapped[Decimal] = mapped_column(Money, nullable=False, default=0)   # weighted average cost at sale (profit reports)
    gst_rate: Mapped[Decimal] = mapped_column(Rate, nullable=False)
    price_includes_gst: Mapped[bool] = mapped_column(Boolean, nullable=False)
    membership_discount: Mapped[Decimal] = mapped_column(Money, nullable=False, default=0)
    member_rule_source: Mapped[str | None] = mapped_column(String(12))
    voucher_discount: Mapped[Decimal] = mapped_column(Money, nullable=False, default=0)
    taxable_value: Mapped[Decimal] = mapped_column(Money, nullable=False)
    cgst: Mapped[Decimal] = mapped_column(Money, nullable=False, default=0)
    sgst: Mapped[Decimal] = mapped_column(Money, nullable=False, default=0)
    igst: Mapped[Decimal] = mapped_column(Money, nullable=False, default=0)
    gst_amount: Mapped[Decimal] = mapped_column(Money, nullable=False)
    line_total: Mapped[Decimal] = mapped_column(Money, nullable=False)
    order: Mapped[Order] = relationship(back_populates="items")


class OrderStatusHistory(IdMixin, Base):
    __tablename__ = "order_status_history"
    order_id: Mapped[int] = mapped_column(BigIntPK, ForeignKey("orders.id", ondelete="CASCADE"), nullable=False, index=True)
    from_status: Mapped[str | None] = mapped_column(String(20))
    to_status: Mapped[str] = mapped_column(String(20), nullable=False)
    note: Mapped[str | None] = mapped_column(String(255))
    actor_type: Mapped[str] = mapped_column(String(10), nullable=False)               # customer | staff | system | gateway
    changed_by: Mapped[int | None] = mapped_column(BigIntPK, ForeignKey("users.id", ondelete="SET NULL"))
    created_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=utcnow)


class Payment(IdMixin, TimestampMixin, Base):
    """One payment attempt / collection. For an order or a membership (exactly one of the two)."""
    __tablename__ = "payments"
    __table_args__ = (
        CheckConstraint("(order_id IS NULL) <> (customer_membership_id IS NULL)", name="ck_payments_target"),
        Index("ix_payments_status_created", "status", "created_at"),
    )
    order_id: Mapped[int | None] = mapped_column(BigIntPK, ForeignKey("orders.id", ondelete="RESTRICT"), index=True)
    customer_membership_id: Mapped[int | None] = mapped_column(BigIntPK, ForeignKey("customer_memberships.id", ondelete="RESTRICT"), index=True)
    user_id: Mapped[int] = mapped_column(BigIntPK, ForeignKey("users.id", ondelete="RESTRICT"), nullable=False, index=True)
    gateway: Mapped[str] = mapped_column(String(12), nullable=False)        # razorpay | fake | cod | manual
    method: Mapped[str | None] = mapped_column(String(20))                   # upi | card | netbanking | wallet | cash ...
    gateway_order_id: Mapped[str | None] = mapped_column(String(64), unique=True)
    gateway_payment_id: Mapped[str | None] = mapped_column(String(64), unique=True)
    amount: Mapped[Decimal] = mapped_column(Money, nullable=False)
    currency: Mapped[str] = mapped_column(String(3), nullable=False, default="INR")
    status: Mapped[str] = mapped_column(String(12), nullable=False, default="created")   # created | captured | failed
    failure_reason: Mapped[str | None] = mapped_column(String(255))
    reference: Mapped[str | None] = mapped_column(String(100))
    raw: Mapped[dict | None] = mapped_column(JSON)
    verified_at: Mapped[datetime | None] = mapped_column(DateTime)
    verified_via: Mapped[str | None] = mapped_column(String(10))             # checkout | webhook | staff


class Refund(IdMixin, TimestampMixin, Base):
    __tablename__ = "refunds"
    __table_args__ = (CheckConstraint("amount > 0", name="ck_refunds_amount"), Index("ix_refunds_created", "created_at"))
    payment_id: Mapped[int] = mapped_column(BigIntPK, ForeignKey("payments.id", ondelete="RESTRICT"), nullable=False, index=True)
    order_id: Mapped[int | None] = mapped_column(BigIntPK, ForeignKey("orders.id", ondelete="RESTRICT"), index=True)
    amount: Mapped[Decimal] = mapped_column(Money, nullable=False)
    gateway_refund_id: Mapped[str | None] = mapped_column(String(64), unique=True)
    status: Mapped[str] = mapped_column(String(12), nullable=False, default="pending")   # pending | processed | failed
    method: Mapped[str] = mapped_column(String(20), nullable=False)          # gateway | cash | upi | bank_transfer
    reference: Mapped[str | None] = mapped_column(String(100))
    reason: Mapped[str] = mapped_column(String(255), nullable=False)
    created_by: Mapped[int | None] = mapped_column(BigIntPK, ForeignKey("users.id", ondelete="SET NULL"))
    processed_at: Mapped[datetime | None] = mapped_column(DateTime)
    return_id: Mapped[int | None] = mapped_column(BigIntPK, ForeignKey("returns.id", ondelete="SET NULL", name="fk_refunds_return"), index=True)
    payment: Mapped[Payment] = relationship(lazy="joined")


class PaymentWebhookEvent(IdMixin, Base):
    """Every gateway webhook, stored once (the event id makes repeats harmless)."""
    __tablename__ = "payment_webhook_events"
    event_id: Mapped[str] = mapped_column(String(80), nullable=False, unique=True)
    event_type: Mapped[str] = mapped_column(String(60), nullable=False)
    payload: Mapped[dict] = mapped_column(JSON, nullable=False)
    received_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=utcnow)
    processed_at: Mapped[datetime | None] = mapped_column(DateTime)
    result: Mapped[str | None] = mapped_column(String(255))

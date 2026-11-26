from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import Boolean, CheckConstraint, Date, DateTime, ForeignKey, Index, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base, BigIntPK, IdMixin, Money, SoftDeleteMixin, TimestampMixin, utcnow


class CouponProduct(Base):
    __tablename__ = "coupon_products"
    coupon_id: Mapped[int] = mapped_column(BigIntPK, ForeignKey("coupons.id", ondelete="CASCADE"), primary_key=True)
    product_id: Mapped[int] = mapped_column(BigIntPK, ForeignKey("products.id", ondelete="CASCADE"), primary_key=True, index=True)


class CouponCategory(Base):
    __tablename__ = "coupon_categories"
    coupon_id: Mapped[int] = mapped_column(BigIntPK, ForeignKey("coupons.id", ondelete="CASCADE"), primary_key=True)
    category_id: Mapped[int] = mapped_column(BigIntPK, ForeignKey("categories.id", ondelete="CASCADE"), primary_key=True, index=True)


class CouponMembershipPlan(Base):
    __tablename__ = "coupon_membership_plans"
    coupon_id: Mapped[int] = mapped_column(BigIntPK, ForeignKey("coupons.id", ondelete="CASCADE"), primary_key=True)
    plan_id: Mapped[int] = mapped_column(BigIntPK, ForeignKey("membership_plans.id", ondelete="CASCADE"), primary_key=True, index=True)


class Coupon(IdMixin, TimestampMixin, SoftDeleteMixin, Base):
    """A voucher code. Valid from `starts_on` to `expires_on` inclusive, in the store's time zone (IST).
    Empty product / category / plan sets mean "no restriction"."""
    __tablename__ = "coupons"
    __table_args__ = (
        CheckConstraint("discount_value >= 0", name="ck_coupons_value"),
        CheckConstraint("used_count >= 0", name="ck_coupons_used"),
        Index("ix_coupons_active_dates", "is_active", "starts_on", "expires_on"),
    )

    code: Mapped[str] = mapped_column(String(30), nullable=False, unique=True)  # stored upper-case
    description: Mapped[str | None] = mapped_column(Text)
    discount_type: Mapped[str] = mapped_column(String(15), nullable=False)       # percentage | fixed | free_shipping
    discount_value: Mapped[Decimal] = mapped_column(Money, nullable=False, default=Decimal("0"))
    max_discount: Mapped[Decimal | None] = mapped_column(Money)
    min_purchase: Mapped[Decimal | None] = mapped_column(Money)
    starts_on: Mapped[date | None] = mapped_column(Date)
    expires_on: Mapped[date | None] = mapped_column(Date)
    usage_limit_total: Mapped[int | None] = mapped_column(Integer)
    usage_limit_per_customer: Mapped[int | None] = mapped_column(Integer)
    used_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    first_order_only: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    members_only: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    combinable_with_membership: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    show_to_customers: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)  # listed under "My coupons"
    created_by: Mapped[int | None] = mapped_column(BigIntPK, ForeignKey("users.id", ondelete="SET NULL"))

    products = relationship("Product", secondary="coupon_products", lazy="selectin", order_by="Product.name")
    categories = relationship("Category", secondary="coupon_categories", lazy="selectin", order_by="Category.name")
    plans = relationship("MembershipPlan", secondary="coupon_membership_plans", lazy="selectin", order_by="MembershipPlan.rank")


class CouponUsage(IdMixin, Base):
    """One row per order that used a coupon. Written inside the order transaction (Phase 8);
    `order_id` is NULL only for uses recorded outside an order (e.g. tests of the redemption rules)."""
    __tablename__ = "coupon_usage"
    __table_args__ = (
        UniqueConstraint("coupon_id", "order_id", name="uq_coupon_usage_order"),
        Index("ix_coupon_usage_coupon_user", "coupon_id", "user_id"),
        Index("ix_coupon_usage_used", "used_at"),
    )

    coupon_id: Mapped[int] = mapped_column(BigIntPK, ForeignKey("coupons.id", ondelete="RESTRICT"), nullable=False)
    user_id: Mapped[int] = mapped_column(BigIntPK, ForeignKey("users.id", ondelete="RESTRICT"), nullable=False, index=True)
    order_id: Mapped[int | None] = mapped_column(BigIntPK, ForeignKey("orders.id", ondelete="RESTRICT", name="fk_coupon_usage_order"))
    order_number: Mapped[str | None] = mapped_column(String(40))
    discount_amount: Mapped[Decimal] = mapped_column(Money, nullable=False, default=Decimal("0"))
    used_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=utcnow)
    reversed_at: Mapped[datetime | None] = mapped_column(DateTime)  # order cancelled before fulfilment → use given back

    coupon: Mapped[Coupon] = relationship(lazy="joined")

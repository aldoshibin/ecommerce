from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import JSON, Boolean, Date, DateTime, ForeignKey, Index, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base, BigIntPK, IdMixin, Money, Rate, SoftDeleteMixin, TimestampMixin


class MembershipPlan(IdMixin, TimestampMixin, SoftDeleteMixin, Base):
    __tablename__ = "membership_plans"

    code: Mapped[str] = mapped_column(String(30), nullable=False, unique=True)
    name: Mapped[str] = mapped_column(String(80), nullable=False)
    description: Mapped[str | None] = mapped_column(Text)
    # Fee is what the customer pays, GST included at fee_gst_rate (memberships are a taxable service).
    fee: Mapped[Decimal] = mapped_column(Money, nullable=False, default=Decimal("0"))
    fee_gst_rate: Mapped[Decimal] = mapped_column(Rate, nullable=False, default=Decimal("18"))
    duration_days: Mapped[int] = mapped_column(Integer, nullable=False)
    # Plan-wide default discount; category and product rules override it.
    discount_type: Mapped[str] = mapped_column(String(12), nullable=False, default="percentage")  # percentage | fixed
    discount_value: Mapped[Decimal] = mapped_column(Money, nullable=False, default=Decimal("0"))
    max_discount_per_order: Mapped[Decimal | None] = mapped_column(Money)
    status: Mapped[str] = mapped_column(String(10), nullable=False, default="active")  # active | inactive
    available_from: Mapped[date | None] = mapped_column(Date)
    available_to: Mapped[date | None] = mapped_column(Date)
    renewable: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    renewal_window_days: Mapped[int] = mapped_column(Integer, nullable=False, default=30)
    rank: Mapped[int] = mapped_column(Integer, nullable=False, default=1)  # higher = better tier (upgrades go up)
    eligibility: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    benefits: Mapped[list] = mapped_column(JSON, nullable=False, default=list)
    badge_color: Mapped[str | None] = mapped_column(String(20))
    is_recommended: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    sort_order: Mapped[int] = mapped_column(Integer, nullable=False, default=0)

    category_rules: Mapped[list["MembershipCategoryDiscount"]] = relationship(
        back_populates="plan", cascade="all, delete-orphan", lazy="selectin")
    product_rules: Mapped[list["MembershipProductPrice"]] = relationship(
        back_populates="plan", cascade="all, delete-orphan", lazy="selectin")


class MembershipCategoryDiscount(IdMixin, TimestampMixin, Base):
    __tablename__ = "membership_category_discounts"
    __table_args__ = (UniqueConstraint("plan_id", "category_id", name="uq_mcd_plan_category"),)

    plan_id: Mapped[int] = mapped_column(BigIntPK, ForeignKey("membership_plans.id", ondelete="CASCADE"), nullable=False)
    category_id: Mapped[int] = mapped_column(BigIntPK, ForeignKey("categories.id", ondelete="CASCADE"), nullable=False, index=True)
    discount_type: Mapped[str] = mapped_column(String(12), nullable=False)  # percentage | fixed
    discount_value: Mapped[Decimal] = mapped_column(Money, nullable=False)

    plan: Mapped[MembershipPlan] = relationship(back_populates="category_rules")


class MembershipProductPrice(IdMixin, TimestampMixin, Base):
    __tablename__ = "membership_product_prices"
    __table_args__ = (UniqueConstraint("plan_id", "variant_id", name="uq_mpp_plan_variant"),)

    plan_id: Mapped[int] = mapped_column(BigIntPK, ForeignKey("membership_plans.id", ondelete="CASCADE"), nullable=False)
    variant_id: Mapped[int] = mapped_column(BigIntPK, ForeignKey("product_variants.id", ondelete="CASCADE"), nullable=False, index=True)
    discount_type: Mapped[str] = mapped_column(String(12), nullable=False)  # percentage | fixed | price (fixed member sale value)
    discount_value: Mapped[Decimal] = mapped_column(Money, nullable=False)

    plan: Mapped[MembershipPlan] = relationship(back_populates="product_rules")


class CustomerMembership(IdMixin, TimestampMixin, Base):
    """One period of membership. Renewals and upgrades create new rows linked to the previous one."""

    __tablename__ = "customer_memberships"
    __table_args__ = (Index("ix_cm_user_status_ends", "user_id", "status", "ends_at"), Index("ix_cm_activated", "activated_at"))

    number: Mapped[str] = mapped_column(String(30), nullable=False, unique=True)
    user_id: Mapped[int] = mapped_column(BigIntPK, ForeignKey("users.id", ondelete="RESTRICT"), nullable=False)
    plan_id: Mapped[int] = mapped_column(BigIntPK, ForeignKey("membership_plans.id", ondelete="RESTRICT"), nullable=False, index=True)
    kind: Mapped[str] = mapped_column(String(20), nullable=False, default="new")  # new | renewal | upgrade | complimentary
    # pending (awaiting payment) → active ; active → expired | cancelled | upgraded ; pending → cancelled
    status: Mapped[str] = mapped_column(String(10), nullable=False, default="pending")
    starts_at: Mapped[datetime | None] = mapped_column(DateTime)
    ends_at: Mapped[datetime | None] = mapped_column(DateTime)
    list_fee: Mapped[Decimal] = mapped_column(Money, nullable=False)          # plan fee at the time
    credit_applied: Mapped[Decimal] = mapped_column(Money, nullable=False, default=Decimal("0"))  # upgrade credit
    amount_due: Mapped[Decimal] = mapped_column(Money, nullable=False)        # list_fee − credit (GST inclusive)
    fee_taxable: Mapped[Decimal] = mapped_column(Money, nullable=False)
    fee_gst: Mapped[Decimal] = mapped_column(Money, nullable=False)
    amount_paid: Mapped[Decimal] = mapped_column(Money, nullable=False, default=Decimal("0"))
    plan_snapshot: Mapped[dict] = mapped_column(JSON, nullable=False)
    previous_id: Mapped[int | None] = mapped_column(BigIntPK, ForeignKey("customer_memberships.id", ondelete="SET NULL"))
    payment_method: Mapped[str | None] = mapped_column(String(20))
    payment_reference: Mapped[str | None] = mapped_column(String(60))
    activated_by: Mapped[int | None] = mapped_column(BigIntPK, ForeignKey("users.id", ondelete="SET NULL"))
    activated_at: Mapped[datetime | None] = mapped_column(DateTime)
    cancelled_at: Mapped[datetime | None] = mapped_column(DateTime)
    cancel_reason: Mapped[str | None] = mapped_column(String(255))
    refund_amount: Mapped[Decimal] = mapped_column(Money, nullable=False, default=Decimal("0"))
    expiry_reminded_at: Mapped[datetime | None] = mapped_column(DateTime)   # "expires in N days" sent
    expired_notified_at: Mapped[datetime | None] = mapped_column(DateTime)  # "has expired" sent

    plan: Mapped[MembershipPlan] = relationship(lazy="joined")


class MembershipTransaction(IdMixin, TimestampMixin, Base):
    __tablename__ = "membership_transactions"
    __table_args__ = (Index("ix_membership_tx_created", "created_at"),)

    customer_membership_id: Mapped[int] = mapped_column(BigIntPK, ForeignKey("customer_memberships.id", ondelete="RESTRICT"), nullable=False, index=True)
    type: Mapped[str] = mapped_column(String(12), nullable=False)  # payment | refund
    amount: Mapped[Decimal] = mapped_column(Money, nullable=False)
    method: Mapped[str] = mapped_column(String(20), nullable=False)
    reference: Mapped[str | None] = mapped_column(String(60))
    note: Mapped[str | None] = mapped_column(String(255))
    created_by: Mapped[int | None] = mapped_column(BigIntPK, ForeignKey("users.id", ondelete="SET NULL"))


__all__ = ["MembershipPlan", "MembershipCategoryDiscount", "MembershipProductPrice", "CustomerMembership", "MembershipTransaction"]

"""Shipping (delivery methods, serviceable PIN codes, delivery partners, shipments), GST invoices and
credit notes, and customer returns.

Invoices and credit notes are frozen documents: seller, buyer, every line and every tax figure are copied
in when they are issued, and the PDF is always drawn from that copy. Nothing about them changes later.
"""
from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import JSON, Boolean, CheckConstraint, Date, DateTime, ForeignKey, Index, Integer, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base, BigIntPK, IdMixin, Money, TimestampMixin, utcnow
from app.models.catalog import Qty

SHIPMENT_STATUSES = ("shipped", "in_transit", "out_for_delivery", "failed_attempt", "delivered", "returned_to_origin")
RETURN_STATUSES = ("requested", "approved", "rejected", "received", "refunded", "cancelled")
RETURN_REASONS = ("damaged", "defective", "wrong_item", "missing_parts", "quality", "expired", "not_needed", "other")


# ------------------------------------------------------------------ shipping
class ShippingMethod(IdMixin, TimestampMixin, Base):
    """A home-delivery option with its own charge (GST-inclusive) and free-delivery threshold."""
    __tablename__ = "shipping_methods"
    __table_args__ = (CheckConstraint("charge >= 0", name="ck_ship_charge"), CheckConstraint("days_min <= days_max", name="ck_ship_days"))
    code: Mapped[str] = mapped_column(String(30), nullable=False, unique=True)
    name: Mapped[str] = mapped_column(String(80), nullable=False)
    description: Mapped[str | None] = mapped_column(String(255))
    charge: Mapped[Decimal] = mapped_column(Money, nullable=False, default=0)
    free_above: Mapped[Decimal | None] = mapped_column(Money)                        # None = never free
    days_min: Mapped[int] = mapped_column(Integer, nullable=False, default=2)
    days_max: Mapped[int] = mapped_column(Integer, nullable=False, default=5)
    cod_allowed: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    is_default: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    sort_order: Mapped[int] = mapped_column(Integer, nullable=False, default=0)


class ServiceablePincode(IdMixin, TimestampMixin, Base):
    """Used only when Settings → Shipping → "Deliver only to listed PIN codes" is on."""
    __tablename__ = "serviceable_pincodes"
    pincode: Mapped[str] = mapped_column(String(6), nullable=False, unique=True)
    city: Mapped[str | None] = mapped_column(String(100))
    state_code: Mapped[str | None] = mapped_column(String(2))
    cod_available: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    extra_days: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)


class DeliveryPartner(IdMixin, TimestampMixin, Base):
    __tablename__ = "delivery_partners"
    name: Mapped[str] = mapped_column(String(80), nullable=False, unique=True)
    contact_phone: Mapped[str | None] = mapped_column(String(20))
    contact_email: Mapped[str | None] = mapped_column(String(120))
    tracking_url: Mapped[str | None] = mapped_column(String(255))                    # https://…{tracking}…
    notes: Mapped[str | None] = mapped_column(String(255))
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)


class Shipment(IdMixin, TimestampMixin, Base):
    """One shipment per home-delivery order, created when staff hand the parcel to a delivery partner."""
    __tablename__ = "shipments"
    __table_args__ = (Index("ix_shipments_status", "status", "shipped_at"), Index("ix_shipments_partner", "partner_id", "shipped_at"))
    order_id: Mapped[int] = mapped_column(BigIntPK, ForeignKey("orders.id", ondelete="RESTRICT"), nullable=False, unique=True)
    partner_id: Mapped[int] = mapped_column(BigIntPK, ForeignKey("delivery_partners.id", ondelete="RESTRICT"), nullable=False)
    partner_name: Mapped[str] = mapped_column(String(80), nullable=False)             # snapshot
    tracking_number: Mapped[str] = mapped_column(String(60), nullable=False)
    tracking_url: Mapped[str | None] = mapped_column(String(300))
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="shipped")
    shipped_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=utcnow)
    expected_by: Mapped[date | None] = mapped_column(Date)
    delivered_at: Mapped[datetime | None] = mapped_column(DateTime)
    created_by: Mapped[int | None] = mapped_column(BigIntPK, ForeignKey("users.id", ondelete="SET NULL"))
    events: Mapped[list["ShipmentEvent"]] = relationship(back_populates="shipment", cascade="all, delete-orphan",
                                                         order_by="ShipmentEvent.id", lazy="selectin")


class ShipmentEvent(IdMixin, Base):
    __tablename__ = "shipment_events"
    shipment_id: Mapped[int] = mapped_column(BigIntPK, ForeignKey("shipments.id", ondelete="CASCADE"), nullable=False, index=True)
    status: Mapped[str] = mapped_column(String(20), nullable=False)
    location: Mapped[str | None] = mapped_column(String(120))
    note: Mapped[str | None] = mapped_column(String(255))
    happened_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=utcnow)
    created_by: Mapped[int | None] = mapped_column(BigIntPK, ForeignKey("users.id", ondelete="SET NULL"))
    shipment: Mapped[Shipment] = relationship(back_populates="events")


# ------------------------------------------------------------------ invoices & credit notes
class Invoice(IdMixin, TimestampMixin, Base):
    """A GST tax invoice or a credit note, with everything needed to print it frozen inside."""
    __tablename__ = "invoices"
    __table_args__ = (
        Index("ix_invoices_type_issued", "doc_type", "issued_at"),
        Index("ix_invoices_order", "order_id", "doc_type"),
        Index("ix_invoices_issued", "issued_at"),                         # Phase 12: register (newest first), GST report
        Index("ix_invoices_totals", "doc_type", "issued_at", "taxable_value", "total_gst", "total_amount"),
        CheckConstraint("doc_type IN ('invoice','credit_note')", name="ck_invoice_type"),
    )
    number: Mapped[str] = mapped_column(String(40), nullable=False, unique=True)
    doc_type: Mapped[str] = mapped_column(String(12), nullable=False)               # invoice | credit_note
    financial_year: Mapped[str] = mapped_column(String(7), nullable=False)
    order_id: Mapped[int] = mapped_column(BigIntPK, ForeignKey("orders.id", ondelete="RESTRICT"), nullable=False)
    user_id: Mapped[int] = mapped_column(BigIntPK, ForeignKey("users.id", ondelete="RESTRICT"), nullable=False, index=True)
    original_invoice_id: Mapped[int | None] = mapped_column(BigIntPK, ForeignKey("invoices.id", ondelete="RESTRICT"))
    return_id: Mapped[int | None] = mapped_column(BigIntPK, ForeignKey("returns.id", ondelete="SET NULL"))
    issued_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=utcnow)
    reason: Mapped[str | None] = mapped_column(String(255))
    seller: Mapped[dict] = mapped_column(JSON, nullable=False)
    buyer: Mapped[dict] = mapped_column(JSON, nullable=False)
    place_of_supply: Mapped[str] = mapped_column(String(2), nullable=False)
    is_interstate: Mapped[bool] = mapped_column(Boolean, nullable=False)
    lines: Mapped[list] = mapped_column(JSON, nullable=False)
    taxable_value: Mapped[Decimal] = mapped_column(Money, nullable=False)
    cgst: Mapped[Decimal] = mapped_column(Money, nullable=False)
    sgst: Mapped[Decimal] = mapped_column(Money, nullable=False)
    igst: Mapped[Decimal] = mapped_column(Money, nullable=False)
    total_gst: Mapped[Decimal] = mapped_column(Money, nullable=False)
    round_off: Mapped[Decimal] = mapped_column(Money, nullable=False, default=0)
    total_amount: Mapped[Decimal] = mapped_column(Money, nullable=False)
    created_by: Mapped[int | None] = mapped_column(BigIntPK, ForeignKey("users.id", ondelete="SET NULL"))


# ------------------------------------------------------------------ returns
class Return(IdMixin, TimestampMixin, Base):
    __tablename__ = "returns"
    __table_args__ = (Index("ix_returns_status", "status", "requested_at"), Index("ix_returns_order", "order_id"))
    number: Mapped[str] = mapped_column(String(40), nullable=False, unique=True)
    order_id: Mapped[int] = mapped_column(BigIntPK, ForeignKey("orders.id", ondelete="RESTRICT"), nullable=False)
    user_id: Mapped[int] = mapped_column(BigIntPK, ForeignKey("users.id", ondelete="RESTRICT"), nullable=False, index=True)
    status: Mapped[str] = mapped_column(String(12), nullable=False, default="requested")
    reason: Mapped[str] = mapped_column(String(20), nullable=False)
    comments: Mapped[str | None] = mapped_column(String(1000))
    refund_amount: Mapped[Decimal] = mapped_column(Money, nullable=False, default=0)   # worked out from the order snapshot
    includes_shipping: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    staff_note: Mapped[str | None] = mapped_column(String(255))
    reject_reason: Mapped[str | None] = mapped_column(String(255))
    requested_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=utcnow)
    approved_at: Mapped[datetime | None] = mapped_column(DateTime)
    received_at: Mapped[datetime | None] = mapped_column(DateTime)
    refunded_at: Mapped[datetime | None] = mapped_column(DateTime)
    closed_at: Mapped[datetime | None] = mapped_column(DateTime)
    handled_by: Mapped[int | None] = mapped_column(BigIntPK, ForeignKey("users.id", ondelete="SET NULL"))
    refund_id: Mapped[int | None] = mapped_column(BigIntPK, ForeignKey("refunds.id", ondelete="SET NULL", name="fk_returns_refund", use_alter=True))
    items: Mapped[list["ReturnItem"]] = relationship(back_populates="ret", cascade="all, delete-orphan", order_by="ReturnItem.id",
                                                     lazy="selectin")


class ReturnItem(IdMixin, Base):
    __tablename__ = "return_items"
    __table_args__ = (UniqueConstraint("return_id", "order_item_id", name="uq_return_item"), CheckConstraint("quantity > 0", name="ck_return_qty"))
    return_id: Mapped[int] = mapped_column(BigIntPK, ForeignKey("returns.id", ondelete="CASCADE"), nullable=False)
    order_item_id: Mapped[int] = mapped_column(BigIntPK, ForeignKey("order_items.id", ondelete="RESTRICT"), nullable=False, index=True)
    quantity: Mapped[Decimal] = mapped_column(Qty, nullable=False)
    refund_amount: Mapped[Decimal] = mapped_column(Money, nullable=False, default=0)
    condition: Mapped[str | None] = mapped_column(String(12))                         # resaleable | damaged (set on receipt)
    restocked: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    ret: Mapped[Return] = relationship(back_populates="items")


__all__ = ["ShippingMethod", "ServiceablePincode", "DeliveryPartner", "Shipment", "ShipmentEvent", "Invoice", "Return", "ReturnItem",
           "SHIPMENT_STATUSES", "RETURN_STATUSES", "RETURN_REASONS"]

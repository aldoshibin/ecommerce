from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import Boolean, Date, DateTime, ForeignKey, Index, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base, BigIntPK, IdMixin, Money, Rate, SoftDeleteMixin, TimestampMixin
from app.models.catalog import ProductVariant, Qty


class DocumentSequence(IdMixin, TimestampMixin, Base):
    """Gap-free numbering per document type and financial year (row-locked while issuing)."""

    __tablename__ = "document_sequences"
    __table_args__ = (UniqueConstraint("doc_type", "financial_year", name="uq_docseq_type_fy"),)

    doc_type: Mapped[str] = mapped_column(String(20), nullable=False)
    financial_year: Mapped[str] = mapped_column(String(7), nullable=False)  # "2026-27"
    last_number: Mapped[int] = mapped_column(Integer, nullable=False, default=0)


class Supplier(IdMixin, TimestampMixin, SoftDeleteMixin, Base):
    __tablename__ = "suppliers"
    __table_args__ = (Index("ix_suppliers_name", "name"),)

    code: Mapped[str] = mapped_column(String(20), nullable=False, unique=True)
    name: Mapped[str] = mapped_column(String(150), nullable=False)
    contact_person: Mapped[str | None] = mapped_column(String(120))
    email: Mapped[str | None] = mapped_column(String(255))
    phone: Mapped[str | None] = mapped_column(String(20))
    gstin: Mapped[str | None] = mapped_column(String(15), unique=True)
    state_code: Mapped[str] = mapped_column(String(2), nullable=False)
    address: Mapped[str | None] = mapped_column(String(500))
    city: Mapped[str | None] = mapped_column(String(100))
    pincode: Mapped[str | None] = mapped_column(String(6))
    payment_terms_days: Mapped[int] = mapped_column(Integer, nullable=False, default=30)
    opening_balance: Mapped[Decimal] = mapped_column(Money, nullable=False, default=Decimal("0"))
    notes: Mapped[str | None] = mapped_column(Text)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)


class PurchaseOrder(IdMixin, TimestampMixin, Base):
    __tablename__ = "purchase_orders"
    __table_args__ = (
        Index("ix_po_supplier_date", "supplier_id", "order_date"),
        Index("ix_po_status", "status"),
    )

    po_number: Mapped[str] = mapped_column(String(30), nullable=False, unique=True)
    supplier_id: Mapped[int] = mapped_column(BigIntPK, ForeignKey("suppliers.id", ondelete="RESTRICT"), nullable=False)
    # draft → ordered → partially_received → received ; cancelled (nothing received) ; closed (short-closed)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="draft")
    order_date: Mapped[date] = mapped_column(Date, nullable=False)
    expected_date: Mapped[date | None] = mapped_column(Date)
    is_interstate: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    subtotal: Mapped[Decimal] = mapped_column(Money, nullable=False, default=Decimal("0"))
    discount_total: Mapped[Decimal] = mapped_column(Money, nullable=False, default=Decimal("0"))
    taxable_value: Mapped[Decimal] = mapped_column(Money, nullable=False, default=Decimal("0"))
    cgst: Mapped[Decimal] = mapped_column(Money, nullable=False, default=Decimal("0"))
    sgst: Mapped[Decimal] = mapped_column(Money, nullable=False, default=Decimal("0"))
    igst: Mapped[Decimal] = mapped_column(Money, nullable=False, default=Decimal("0"))
    total: Mapped[Decimal] = mapped_column(Money, nullable=False, default=Decimal("0"))
    notes: Mapped[str | None] = mapped_column(Text)
    created_by: Mapped[int | None] = mapped_column(BigIntPK, ForeignKey("users.id", ondelete="SET NULL"))
    ordered_at: Mapped[datetime | None] = mapped_column(DateTime)
    closed_at: Mapped[datetime | None] = mapped_column(DateTime)

    supplier: Mapped[Supplier] = relationship(lazy="joined")
    items: Mapped[list["PurchaseOrderItem"]] = relationship(
        back_populates="order", order_by="PurchaseOrderItem.id", lazy="selectin", cascade="all, delete-orphan")


class PurchaseOrderItem(IdMixin, TimestampMixin, Base):
    __tablename__ = "purchase_order_items"

    purchase_order_id: Mapped[int] = mapped_column(BigIntPK, ForeignKey("purchase_orders.id", ondelete="CASCADE"), nullable=False, index=True)
    variant_id: Mapped[int] = mapped_column(BigIntPK, ForeignKey("product_variants.id", ondelete="RESTRICT"), nullable=False, index=True)
    quantity_ordered: Mapped[Decimal] = mapped_column(Qty, nullable=False)
    quantity_received: Mapped[Decimal] = mapped_column(Qty, nullable=False, default=Decimal("0"))
    quantity_returned: Mapped[Decimal] = mapped_column(Qty, nullable=False, default=Decimal("0"))
    unit_cost: Mapped[Decimal] = mapped_column(Money, nullable=False)  # ex-GST
    discount: Mapped[Decimal] = mapped_column(Money, nullable=False, default=Decimal("0"))  # line discount amount
    gst_rate: Mapped[Decimal] = mapped_column(Rate, nullable=False)
    taxable_value: Mapped[Decimal] = mapped_column(Money, nullable=False)
    tax_amount: Mapped[Decimal] = mapped_column(Money, nullable=False)
    line_total: Mapped[Decimal] = mapped_column(Money, nullable=False)

    order: Mapped[PurchaseOrder] = relationship(back_populates="items")
    variant: Mapped[ProductVariant] = relationship(lazy="joined")


class PurchaseReceipt(IdMixin, TimestampMixin, Base):
    """Goods receipt note (GRN). Draft receipts change nothing; confirming one adds the stock."""

    __tablename__ = "purchase_receipts"

    grn_number: Mapped[str] = mapped_column(String(30), nullable=False, unique=True)
    purchase_order_id: Mapped[int] = mapped_column(BigIntPK, ForeignKey("purchase_orders.id", ondelete="RESTRICT"), nullable=False, index=True)
    supplier_id: Mapped[int] = mapped_column(BigIntPK, ForeignKey("suppliers.id", ondelete="RESTRICT"), nullable=False, index=True)
    status: Mapped[str] = mapped_column(String(10), nullable=False, default="draft")  # draft | confirmed
    supplier_invoice_no: Mapped[str | None] = mapped_column(String(50))
    supplier_invoice_date: Mapped[date | None] = mapped_column(Date)
    received_date: Mapped[date] = mapped_column(Date, nullable=False)
    taxable_value: Mapped[Decimal] = mapped_column(Money, nullable=False, default=Decimal("0"))
    cgst: Mapped[Decimal] = mapped_column(Money, nullable=False, default=Decimal("0"))
    sgst: Mapped[Decimal] = mapped_column(Money, nullable=False, default=Decimal("0"))
    igst: Mapped[Decimal] = mapped_column(Money, nullable=False, default=Decimal("0"))
    total: Mapped[Decimal] = mapped_column(Money, nullable=False, default=Decimal("0"))
    notes: Mapped[str | None] = mapped_column(Text)
    created_by: Mapped[int | None] = mapped_column(BigIntPK, ForeignKey("users.id", ondelete="SET NULL"))
    confirmed_by: Mapped[int | None] = mapped_column(BigIntPK, ForeignKey("users.id", ondelete="SET NULL"))
    confirmed_at: Mapped[datetime | None] = mapped_column(DateTime)

    items: Mapped[list["PurchaseReceiptItem"]] = relationship(
        back_populates="receipt", order_by="PurchaseReceiptItem.id", lazy="selectin", cascade="all, delete-orphan")


class PurchaseReceiptItem(IdMixin, TimestampMixin, Base):
    __tablename__ = "purchase_receipt_items"

    receipt_id: Mapped[int] = mapped_column(BigIntPK, ForeignKey("purchase_receipts.id", ondelete="CASCADE"), nullable=False, index=True)
    po_item_id: Mapped[int] = mapped_column(BigIntPK, ForeignKey("purchase_order_items.id", ondelete="RESTRICT"), nullable=False, index=True)
    variant_id: Mapped[int] = mapped_column(BigIntPK, ForeignKey("product_variants.id", ondelete="RESTRICT"), nullable=False)
    quantity: Mapped[Decimal] = mapped_column(Qty, nullable=False)
    unit_cost: Mapped[Decimal] = mapped_column(Money, nullable=False)
    gst_rate: Mapped[Decimal] = mapped_column(Rate, nullable=False)
    taxable_value: Mapped[Decimal] = mapped_column(Money, nullable=False)
    tax_amount: Mapped[Decimal] = mapped_column(Money, nullable=False)
    line_total: Mapped[Decimal] = mapped_column(Money, nullable=False)

    receipt: Mapped[PurchaseReceipt] = relationship(back_populates="items")


class SupplierPayment(IdMixin, TimestampMixin, Base):
    __tablename__ = "supplier_payments"
    __table_args__ = (Index("ix_supplier_payments_supplier_date", "supplier_id", "paid_on"),)

    payment_number: Mapped[str] = mapped_column(String(30), nullable=False, unique=True)
    supplier_id: Mapped[int] = mapped_column(BigIntPK, ForeignKey("suppliers.id", ondelete="RESTRICT"), nullable=False)
    purchase_order_id: Mapped[int | None] = mapped_column(BigIntPK, ForeignKey("purchase_orders.id", ondelete="RESTRICT"), index=True)
    amount: Mapped[Decimal] = mapped_column(Money, nullable=False)
    mode: Mapped[str] = mapped_column(String(20), nullable=False)  # cash | bank_transfer | upi | cheque | card
    reference_no: Mapped[str | None] = mapped_column(String(60))
    paid_on: Mapped[date] = mapped_column(Date, nullable=False)
    notes: Mapped[str | None] = mapped_column(String(255))
    created_by: Mapped[int | None] = mapped_column(BigIntPK, ForeignKey("users.id", ondelete="SET NULL"))


class PurchaseReturn(IdMixin, TimestampMixin, Base):
    """Goods sent back to the supplier (debit note). Reduces stock when created."""

    __tablename__ = "purchase_returns"

    return_number: Mapped[str] = mapped_column(String(30), nullable=False, unique=True)
    purchase_order_id: Mapped[int] = mapped_column(BigIntPK, ForeignKey("purchase_orders.id", ondelete="RESTRICT"), nullable=False, index=True)
    supplier_id: Mapped[int] = mapped_column(BigIntPK, ForeignKey("suppliers.id", ondelete="RESTRICT"), nullable=False, index=True)
    return_date: Mapped[date] = mapped_column(Date, nullable=False)
    reason: Mapped[str] = mapped_column(String(255), nullable=False)
    taxable_value: Mapped[Decimal] = mapped_column(Money, nullable=False, default=Decimal("0"))
    cgst: Mapped[Decimal] = mapped_column(Money, nullable=False, default=Decimal("0"))
    sgst: Mapped[Decimal] = mapped_column(Money, nullable=False, default=Decimal("0"))
    igst: Mapped[Decimal] = mapped_column(Money, nullable=False, default=Decimal("0"))
    total: Mapped[Decimal] = mapped_column(Money, nullable=False, default=Decimal("0"))
    created_by: Mapped[int | None] = mapped_column(BigIntPK, ForeignKey("users.id", ondelete="SET NULL"))

    items: Mapped[list["PurchaseReturnItem"]] = relationship(
        back_populates="purchase_return", order_by="PurchaseReturnItem.id", lazy="selectin", cascade="all, delete-orphan")


class PurchaseReturnItem(IdMixin, TimestampMixin, Base):
    __tablename__ = "purchase_return_items"

    purchase_return_id: Mapped[int] = mapped_column(BigIntPK, ForeignKey("purchase_returns.id", ondelete="CASCADE"), nullable=False, index=True)
    po_item_id: Mapped[int] = mapped_column(BigIntPK, ForeignKey("purchase_order_items.id", ondelete="RESTRICT"), nullable=False)
    variant_id: Mapped[int] = mapped_column(BigIntPK, ForeignKey("product_variants.id", ondelete="RESTRICT"), nullable=False)
    quantity: Mapped[Decimal] = mapped_column(Qty, nullable=False)
    unit_cost: Mapped[Decimal] = mapped_column(Money, nullable=False)
    gst_rate: Mapped[Decimal] = mapped_column(Rate, nullable=False)
    taxable_value: Mapped[Decimal] = mapped_column(Money, nullable=False)
    tax_amount: Mapped[Decimal] = mapped_column(Money, nullable=False)
    line_total: Mapped[Decimal] = mapped_column(Money, nullable=False)

    purchase_return: Mapped[PurchaseReturn] = relationship(back_populates="items")


__all__ = ["DocumentSequence", "Supplier", "PurchaseOrder", "PurchaseOrderItem", "PurchaseReceipt", "PurchaseReceiptItem",
           "SupplierPayment", "PurchaseReturn", "PurchaseReturnItem"]

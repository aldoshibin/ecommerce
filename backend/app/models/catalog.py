from datetime import datetime
from decimal import Decimal

from sqlalchemy import (
    JSON,
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    String,
    Text,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base, BigIntPK, IdMixin, Money, Rate, SoftDeleteMixin, TimestampMixin

Qty = Numeric(12, 3, asdecimal=True)


class Category(IdMixin, TimestampMixin, SoftDeleteMixin, Base):
    """Two levels: a category (parent_id NULL) and its subcategories."""

    __tablename__ = "categories"
    __table_args__ = (Index("ix_categories_parent_sort", "parent_id", "sort_order"),)

    parent_id: Mapped[int | None] = mapped_column(BigIntPK, ForeignKey("categories.id", ondelete="RESTRICT"))
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    slug: Mapped[str] = mapped_column(String(140), nullable=False, unique=True)
    description: Mapped[str | None] = mapped_column(Text)
    image_url: Mapped[str | None] = mapped_column(String(255))
    sort_order: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    default_gst_rate: Mapped[Decimal | None] = mapped_column(Rate)
    default_hsn: Mapped[str | None] = mapped_column(String(8))

    parent: Mapped["Category | None"] = relationship(remote_side="Category.id", back_populates="children")
    children: Mapped[list["Category"]] = relationship(back_populates="parent", order_by="Category.sort_order")


class Brand(IdMixin, TimestampMixin, SoftDeleteMixin, Base):
    __tablename__ = "brands"

    name: Mapped[str] = mapped_column(String(120), nullable=False)
    slug: Mapped[str] = mapped_column(String(140), nullable=False, unique=True)
    description: Mapped[str | None] = mapped_column(Text)
    logo_url: Mapped[str | None] = mapped_column(String(255))
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)


class Product(IdMixin, TimestampMixin, SoftDeleteMixin, Base):
    __tablename__ = "products"
    __table_args__ = (
        Index("ix_products_status_featured", "status", "is_featured"),
        Index("ix_products_category", "category_id"),
        Index("ix_products_subcategory", "subcategory_id"),
        Index("ix_products_brand", "brand_id"),
        Index("ix_products_name", "name"),
    )

    name: Mapped[str] = mapped_column(String(200), nullable=False)
    slug: Mapped[str] = mapped_column(String(220), nullable=False, unique=True)
    product_code: Mapped[str | None] = mapped_column(String(50), unique=True)
    category_id: Mapped[int] = mapped_column(BigIntPK, ForeignKey("categories.id", ondelete="RESTRICT"), nullable=False)
    subcategory_id: Mapped[int | None] = mapped_column(BigIntPK, ForeignKey("categories.id", ondelete="RESTRICT"))
    brand_id: Mapped[int | None] = mapped_column(BigIntPK, ForeignKey("brands.id", ondelete="RESTRICT"))
    description: Mapped[str | None] = mapped_column(Text)
    hsn_code: Mapped[str] = mapped_column(String(8), nullable=False)
    gst_rate: Mapped[Decimal] = mapped_column(Rate, nullable=False)
    price_includes_gst: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    unit: Mapped[str] = mapped_column(String(20), nullable=False, default="pcs")
    weight_grams: Mapped[Decimal | None] = mapped_column(Numeric(10, 2))
    length_mm: Mapped[Decimal | None] = mapped_column(Numeric(10, 2))
    width_mm: Mapped[Decimal | None] = mapped_column(Numeric(10, 2))
    height_mm: Mapped[Decimal | None] = mapped_column(Numeric(10, 2))
    status: Mapped[str] = mapped_column(String(10), nullable=False, default="draft")  # draft | active | inactive
    is_featured: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    is_returnable: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True, server_default="1")
    has_variants: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    min_stock: Mapped[Decimal] = mapped_column(Qty, nullable=False, default=0)
    # Kept up to date by review_service whenever a review is approved, rejected or removed.
    rating_avg: Mapped[Decimal] = mapped_column(Numeric(3, 2), nullable=False, default=0, server_default="0")
    rating_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default="0")
    created_by: Mapped[int | None] = mapped_column(BigIntPK, ForeignKey("users.id", ondelete="SET NULL"))

    category: Mapped[Category] = relationship(foreign_keys=[category_id], lazy="joined")
    subcategory: Mapped[Category | None] = relationship(foreign_keys=[subcategory_id], lazy="joined")
    brand: Mapped[Brand | None] = relationship(lazy="joined")
    variants: Mapped[list["ProductVariant"]] = relationship(
        back_populates="product", order_by="ProductVariant.sort_order, ProductVariant.id", lazy="selectin"
    )
    images: Mapped[list["ProductImage"]] = relationship(
        back_populates="product", order_by="ProductImage.sort_order, ProductImage.id", lazy="selectin",
        cascade="all, delete-orphan",
    )


class ProductVariant(IdMixin, TimestampMixin, SoftDeleteMixin, Base):
    """Every product has at least one variant; simple products have exactly one (is_default)."""

    __tablename__ = "product_variants"

    product_id: Mapped[int] = mapped_column(BigIntPK, ForeignKey("products.id", ondelete="CASCADE"), nullable=False, index=True)
    sku: Mapped[str] = mapped_column(String(64), nullable=False, unique=True)
    barcode: Mapped[str | None] = mapped_column(String(32), unique=True)
    name: Mapped[str | None] = mapped_column(String(120))  # e.g. "500 g" / "Red, XL"
    attributes: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    is_default: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    sort_order: Mapped[int] = mapped_column(Integer, nullable=False, default=0)

    product: Mapped[Product] = relationship(back_populates="variants")
    prices: Mapped[list["ProductPrice"]] = relationship(
        back_populates="variant", order_by="ProductPrice.effective_from.desc(), ProductPrice.id.desc()", lazy="selectin"
    )
    stock: Mapped["ProductStock | None"] = relationship(back_populates="variant", lazy="joined", uselist=False)

    @property
    def current_price(self) -> "ProductPrice | None":
        return next((p for p in self.prices if p.effective_to is None), None)


class ProductPrice(IdMixin, TimestampMixin, Base):
    """Price history. Exactly one open row (effective_to IS NULL) per variant is the current price.
    Purchase cost, sale value and MRP are independent values; MRP is never derived or overwritten."""

    __tablename__ = "product_prices"
    __table_args__ = (
        Index("ix_product_prices_variant_from", "variant_id", "effective_from"),
        CheckConstraint("sale_value <= mrp", name="ck_price_sale_le_mrp"),
        CheckConstraint("sale_value > 0 AND mrp > 0 AND purchase_cost >= 0", name="ck_price_positive"),
    )

    variant_id: Mapped[int] = mapped_column(BigIntPK, ForeignKey("product_variants.id", ondelete="CASCADE"), nullable=False)
    purchase_cost: Mapped[Decimal] = mapped_column(Money, nullable=False, default=Decimal("0"))
    sale_value: Mapped[Decimal] = mapped_column(Money, nullable=False)
    mrp: Mapped[Decimal] = mapped_column(Money, nullable=False)
    effective_from: Mapped[datetime] = mapped_column(DateTime, nullable=False)
    effective_to: Mapped[datetime | None] = mapped_column(DateTime)
    created_by: Mapped[int | None] = mapped_column(BigIntPK, ForeignKey("users.id", ondelete="SET NULL"))
    note: Mapped[str | None] = mapped_column(String(255))

    variant: Mapped[ProductVariant] = relationship(back_populates="prices")


class ProductImage(IdMixin, TimestampMixin, Base):
    __tablename__ = "product_images"

    product_id: Mapped[int] = mapped_column(BigIntPK, ForeignKey("products.id", ondelete="CASCADE"), nullable=False, index=True)
    variant_id: Mapped[int | None] = mapped_column(BigIntPK, ForeignKey("product_variants.id", ondelete="SET NULL"))
    url: Mapped[str] = mapped_column(String(255), nullable=False)
    thumb_url: Mapped[str] = mapped_column(String(255), nullable=False)
    alt_text: Mapped[str | None] = mapped_column(String(200))
    width: Mapped[int] = mapped_column(Integer, nullable=False)
    height: Mapped[int] = mapped_column(Integer, nullable=False)
    sort_order: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    is_primary: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)

    product: Mapped[Product] = relationship(back_populates="images")


class ProductStock(TimestampMixin, Base):
    """Current stock per variant. Only changed together with a stock_transactions row."""

    __tablename__ = "product_stock"

    variant_id: Mapped[int] = mapped_column(BigIntPK, ForeignKey("product_variants.id", ondelete="CASCADE"), primary_key=True)
    quantity: Mapped[Decimal] = mapped_column(Qty, nullable=False, default=0)
    reserved_quantity: Mapped[Decimal] = mapped_column(Qty, nullable=False, default=0)
    # Weighted average cost of the units on hand (ex-GST), used for stock valuation.
    avg_cost: Mapped[Decimal] = mapped_column(Numeric(14, 4), nullable=False, default=0, server_default="0")

    variant: Mapped[ProductVariant] = relationship(back_populates="stock")


class StockTransaction(IdMixin, TimestampMixin, Base):
    """Immutable stock ledger. Phase 3 writes `opening`; Phase 4 adds purchases, adjustments, returns; Phase 8 sales."""

    __tablename__ = "stock_transactions"
    __table_args__ = (
        Index("ix_stock_tx_variant_created", "variant_id", "created_at"),
        Index("ix_stock_tx_reference", "reference_type", "reference_id"),
    )

    variant_id: Mapped[int] = mapped_column(BigIntPK, ForeignKey("product_variants.id", ondelete="RESTRICT"), nullable=False)
    type: Mapped[str] = mapped_column(String(30), nullable=False, index=True)
    reason: Mapped[str | None] = mapped_column(String(30))  # for adjustments: damaged, expired, lost, found, count_correction, other
    quantity: Mapped[Decimal] = mapped_column(Qty, nullable=False)  # signed
    balance_after: Mapped[Decimal] = mapped_column(Qty, nullable=False)
    unit_cost: Mapped[Decimal | None] = mapped_column(Money)
    reference_type: Mapped[str | None] = mapped_column(String(30))
    reference_id: Mapped[str | None] = mapped_column(String(64))
    note: Mapped[str | None] = mapped_column(String(255))
    created_by: Mapped[int | None] = mapped_column(BigIntPK, ForeignKey("users.id", ondelete="SET NULL"))


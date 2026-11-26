from datetime import date, datetime

from sqlalchemy import Boolean, CheckConstraint, Date, DateTime, ForeignKey, Index, Integer, SmallInteger, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base, BigIntPK, IdMixin, TimestampMixin, utcnow


class ProductReview(IdMixin, TimestampMixin, Base):
    """One review per customer per product. Shown publicly only once approved (or straight away when
    the store doesn't moderate). `verified_purchase` is set from orders (Phase 8)."""
    __tablename__ = "product_reviews"
    __table_args__ = (
        UniqueConstraint("user_id", "product_id", name="uq_review_user_product"),
        CheckConstraint("rating BETWEEN 1 AND 5", name="ck_review_rating"),
        Index("ix_reviews_product_status", "product_id", "status", "created_at"),
        Index("ix_reviews_status_created", "status", "created_at"),
    )

    product_id: Mapped[int] = mapped_column(BigIntPK, ForeignKey("products.id", ondelete="CASCADE"), nullable=False)
    user_id: Mapped[int] = mapped_column(BigIntPK, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    rating: Mapped[int] = mapped_column(SmallInteger, nullable=False)
    title: Mapped[str | None] = mapped_column(String(120))
    body: Mapped[str | None] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(10), nullable=False, default="pending")  # pending | approved | rejected
    verified_purchase: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    moderated_by: Mapped[int | None] = mapped_column(BigIntPK, ForeignKey("users.id", ondelete="SET NULL"))
    moderated_at: Mapped[datetime | None] = mapped_column(DateTime)
    reject_reason: Mapped[str | None] = mapped_column(String(255))

    user = relationship("User", foreign_keys=[user_id], lazy="joined")
    product = relationship("Product", lazy="joined")


class WishlistItem(IdMixin, Base):
    __tablename__ = "wishlists"
    __table_args__ = (UniqueConstraint("user_id", "product_id", name="uq_wishlist_user_product"),)

    user_id: Mapped[int] = mapped_column(BigIntPK, ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    product_id: Mapped[int] = mapped_column(BigIntPK, ForeignKey("products.id", ondelete="CASCADE"), nullable=False, index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=utcnow)


class RecentlyViewed(Base):
    """Last products a signed-in customer opened (trimmed to the newest 30). Guests keep theirs in the browser."""
    __tablename__ = "recently_viewed"
    __table_args__ = (Index("ix_recent_user_time", "user_id", "viewed_at"),)

    user_id: Mapped[int] = mapped_column(BigIntPK, ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)
    product_id: Mapped[int] = mapped_column(BigIntPK, ForeignKey("products.id", ondelete="CASCADE"), primary_key=True)
    viewed_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=utcnow)


class Banner(IdMixin, TimestampMixin, Base):
    """Homepage banners. `placement` = hero (the big rotating banner) or strip (the promo row)."""
    __tablename__ = "banners"
    __table_args__ = (Index("ix_banners_live", "placement", "is_active", "sort_order"),)

    title: Mapped[str] = mapped_column(String(120), nullable=False)
    subtitle: Mapped[str | None] = mapped_column(String(255))
    image_url: Mapped[str | None] = mapped_column(String(255))
    link_url: Mapped[str | None] = mapped_column(String(255))
    cta_label: Mapped[str | None] = mapped_column(String(40))
    placement: Mapped[str] = mapped_column(String(10), nullable=False, default="hero")
    theme: Mapped[str] = mapped_column(String(12), nullable=False, default="light")  # light | dark text over the image
    sort_order: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    starts_on: Mapped[date | None] = mapped_column(Date)
    ends_on: Mapped[date | None] = mapped_column(Date)


class ContentPage(IdMixin, TimestampMixin, Base):
    """About / Contact / Privacy / Terms / Returns. Body is plain text with light Markdown (# headings,
    - lists, **bold**, [links](/path)); the website renders it without ever injecting HTML."""
    __tablename__ = "content_pages"

    slug: Mapped[str] = mapped_column(String(40), nullable=False, unique=True)
    title: Mapped[str] = mapped_column(String(120), nullable=False)
    body: Mapped[str] = mapped_column(Text, nullable=False, default="")
    is_published: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    updated_by: Mapped[int | None] = mapped_column(BigIntPK, ForeignKey("users.id", ondelete="SET NULL"))

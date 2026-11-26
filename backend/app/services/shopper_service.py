"""Wishlist and recently viewed products for signed-in shoppers."""
from sqlalchemy import delete, select
from sqlalchemy.dialects.mysql import insert
from sqlalchemy.orm import Session

from app.core.exceptions import FieldErrors
from app.models.base import utcnow
from app.models.storefront import RecentlyViewed, WishlistItem
from app.models.user import User
from app.services.storefront_service import Viewer, cards_for, get_visible

RECENT_KEEP = 30
WISHLIST_MAX = 200


def wishlist(db: Session, user: User) -> list[dict]:
    ids = list(db.execute(select(WishlistItem.product_id).where(WishlistItem.user_id == user.id)
                          .order_by(WishlistItem.created_at.desc(), WishlistItem.id.desc())).scalars())
    return cards_for(db, ids, Viewer(db, user))


def add_to_wishlist(db: Session, user: User, slug: str) -> dict:
    p = get_visible(db, slug)
    count = db.execute(select(WishlistItem.id).where(WishlistItem.user_id == user.id)).all()
    if len(count) >= WISHLIST_MAX:
        raise FieldErrors({"product": f"Your wishlist can hold up to {WISHLIST_MAX} products"})
    db.execute(insert(WishlistItem).values(user_id=user.id, product_id=p.id, created_at=utcnow()).prefix_with("IGNORE"))
    db.commit()
    return {"product_id": p.id, "in_wishlist": True}


def remove_from_wishlist(db: Session, user: User, product_id: int) -> dict:
    db.execute(delete(WishlistItem).where(WishlistItem.user_id == user.id, WishlistItem.product_id == product_id))
    db.commit()
    return {"product_id": product_id, "in_wishlist": False}


def record_view(db: Session, user: User, slug: str) -> None:
    p = get_visible(db, slug)
    now = utcnow()
    db.execute(insert(RecentlyViewed).values(user_id=user.id, product_id=p.id, viewed_at=now).on_duplicate_key_update(viewed_at=now))
    keep = select(RecentlyViewed.product_id).where(RecentlyViewed.user_id == user.id) \
        .order_by(RecentlyViewed.viewed_at.desc(), RecentlyViewed.product_id.desc()).limit(RECENT_KEEP)
    keep_ids = list(db.execute(keep).scalars())
    db.execute(delete(RecentlyViewed).where(RecentlyViewed.user_id == user.id, RecentlyViewed.product_id.not_in(keep_ids)))
    db.commit()


def recently_viewed(db: Session, user: User, limit: int = 12) -> list[dict]:
    ids = list(db.execute(select(RecentlyViewed.product_id).where(RecentlyViewed.user_id == user.id)
                          .order_by(RecentlyViewed.viewed_at.desc(), RecentlyViewed.product_id.desc()).limit(limit)).scalars())
    return cards_for(db, ids, Viewer(db, user))


def clear_recent(db: Session, user: User) -> None:
    db.execute(delete(RecentlyViewed).where(RecentlyViewed.user_id == user.id))
    db.commit()

"""Product reviews: customers write (one per product), staff moderate, ratings stay in sync on the product."""
from decimal import Decimal

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.core.deps import ClientInfo
from app.core.exceptions import Conflict, Forbidden, NotFound
from app.models.base import utcnow
from app.models.catalog import Product
from app.models.storefront import ProductReview
from app.models.user import User
from app.schemas.common import PageParams, like_term, paginate
from app.services import audit_service, customer_stats
from app.services.settings_service import get_setting
from app.services.storefront_service import get_visible


def _initial(name: str | None) -> str:
    """Public name: first name + last initial ("Asha R."), never the full name or email."""
    parts = (name or "Customer").split()
    return parts[0] if len(parts) == 1 else f"{parts[0]} {parts[-1][0]}."


def review_out(r: ProductReview, public: bool = True) -> dict:
    d = {"id": r.id, "rating": r.rating, "title": r.title, "body": r.body, "verified_purchase": r.verified_purchase,
         "author": _initial(r.user.full_name if r.user else None), "created_at": r.created_at.isoformat(),
         "updated_at": r.updated_at.isoformat() if r.updated_at else None, "status": r.status}
    if not public:
        d.update({"customer": {"id": r.user.id, "name": r.user.full_name, "email": r.user.email} if r.user else None,
                  "product": {"id": r.product.id, "name": r.product.name, "slug": r.product.slug},
                  "reject_reason": r.reject_reason, "moderated_at": r.moderated_at.isoformat() if r.moderated_at else None})
    return d


def refresh_rating(db: Session, product_id: int) -> None:
    avg, count = db.execute(select(func.avg(ProductReview.rating), func.count()).where(
        ProductReview.product_id == product_id, ProductReview.status == "approved")).one()
    p = db.get(Product, product_id)
    p.rating_count = count
    p.rating_avg = Decimal(avg or 0).quantize(Decimal("0.01"))


# ------------------------------------------------------------------ public / customer
def public_reviews(db: Session, slug: str, params: PageParams, user: User | None) -> dict:
    p = get_visible(db, slug)
    stmt = select(ProductReview).where(ProductReview.product_id == p.id, ProductReview.status == "approved") \
        .order_by(ProductReview.created_at.desc(), ProductReview.id.desc())
    page = paginate(db, stmt, params)
    page["items"] = [review_out(r) for r in page["items"]]
    mine = None
    if user is not None:
        r = db.execute(select(ProductReview).where(ProductReview.product_id == p.id, ProductReview.user_id == user.id)).unique().scalar_one_or_none()
        mine = review_out(r) if r else None
        if r and r.status == "rejected":
            mine["reject_reason"] = r.reject_reason
    page["mine"] = mine
    page["can_review"] = bool(get_setting(db, "storefront", "reviews_enabled")) and (user is None or user.role_code == "customer")
    return page


def save_review(db: Session, slug: str, user: User, rating: int, title: str | None, body: str | None) -> dict:
    if not get_setting(db, "storefront", "reviews_enabled"):
        raise Forbidden("Reviews are turned off")
    p = get_visible(db, slug)
    r = db.execute(select(ProductReview).where(ProductReview.product_id == p.id, ProductReview.user_id == user.id)
                   .with_for_update()).unique().scalar_one_or_none()
    if r is None:
        r = ProductReview(product_id=p.id, user_id=user.id)
        db.add(r)
    r.rating, r.title, r.body = rating, title, body
    r.verified_purchase = customer_stats.has_purchased(db, user.id, p.id)
    r.status = "pending" if get_setting(db, "storefront", "reviews_require_approval") else "approved"
    r.moderated_by = r.moderated_at = r.reject_reason = None
    db.flush()
    refresh_rating(db, p.id)
    db.commit()
    db.refresh(r)
    return review_out(r)


def delete_own(db: Session, slug: str, user: User) -> None:
    p = get_visible(db, slug)
    r = db.execute(select(ProductReview).where(ProductReview.product_id == p.id, ProductReview.user_id == user.id)).unique().scalar_one_or_none()
    if r is None:
        raise NotFound("You haven't reviewed this product")
    db.delete(r)
    db.flush()
    refresh_rating(db, p.id)
    db.commit()


# ------------------------------------------------------------------ moderation
def admin_list(db: Session, params: PageParams, status: str | None, q: str | None, rating: int | None) -> dict:
    stmt = select(ProductReview).join(Product, Product.id == ProductReview.product_id).join(User, User.id == ProductReview.user_id)
    if status:
        stmt = stmt.where(ProductReview.status == status)
    if rating:
        stmt = stmt.where(ProductReview.rating == rating)
    if q:
        t = like_term(q)
        stmt = stmt.where(or_(Product.name.like(t), User.full_name.like(t), User.email.like(t), ProductReview.title.like(t), ProductReview.body.like(t)))
    page = paginate(db, stmt.order_by(ProductReview.created_at.desc(), ProductReview.id.desc()), params)
    page["items"] = [review_out(r, public=False) for r in page["items"]]
    page["pending"] = db.execute(select(func.count()).select_from(ProductReview).where(ProductReview.status == "pending")).scalar_one()
    return page


def moderate(db: Session, review_id: int, action: str, reason: str | None, actor: User, client: ClientInfo) -> dict:
    r = db.get(ProductReview, review_id)
    if r is None:
        raise NotFound("Review not found")
    old = r.status
    if action == "delete":
        pid = r.product_id
        audit_service.record(db, "review.deleted", user_id=actor.id, entity_type="product_review", entity_id=r.id,
                             old_values={"status": old, "rating": r.rating, "product_id": pid}, client=client)
        db.delete(r)
        db.flush()
        refresh_rating(db, pid)
        db.commit()
        return {"deleted": True}
    new = "approved" if action == "approve" else "rejected"
    if new == "rejected" and not (reason or "").strip():
        raise Conflict("Give a reason so the customer knows what to change", code="reason_required")
    r.status, r.moderated_by, r.moderated_at = new, actor.id, utcnow()
    r.reject_reason = (reason or "").strip() or None if new == "rejected" else None
    audit_service.record(db, f"review.{new}", user_id=actor.id, entity_type="product_review", entity_id=r.id,
                         old_values={"status": old}, new_values={"status": new, "reason": r.reject_reason}, client=client)
    db.flush()
    refresh_rating(db, r.product_id)
    db.commit()
    db.refresh(r)
    return review_out(r, public=False)

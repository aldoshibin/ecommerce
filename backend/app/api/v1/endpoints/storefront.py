"""Storefront (public), shopper lists (wishlist, recently viewed) and storefront content admin."""
from decimal import Decimal
from typing import Literal

from fastapi import APIRouter, Depends, File, Query, Request, UploadFile, status
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.deps import ClientInfo, get_client_info, optional_user, require_customer, require_permissions
from app.core.exceptions import FieldErrors
from app.core.rate_limit import limiter
from app.models.user import User
from app.schemas.common import PageParams
from app.schemas.storefront import BannerIn, ModerateIn, PageIn, ReviewIn
from app.services import content_service, review_service, shopper_service
from app.services import storefront_service as sf

store = APIRouter(prefix="/store", tags=["Storefront"])


def _ids(raw: str | None, limit: int) -> list[int]:
    if not raw:
        return []
    try:
        ids = [int(x) for x in raw.split(",") if x.strip()]
    except ValueError:
        raise FieldErrors({"ids": "Comma-separated product ids"}) from None
    return list(dict.fromkeys(ids))[:limit]


def _done(db: Session, result):
    db.commit()  # membership expiry may have been applied while working out prices
    return result


@store.get("/home")
def home(user: User | None = Depends(optional_user), db: Session = Depends(get_db)):
    return _done(db, content_service.home(db, user))


@store.get("/categories")
def categories(db: Session = Depends(get_db)):
    return sf.categories_tree(db)


@store.get("/products")
@limiter.limit("240/minute")
def products(request: Request, q: str | None = Query(None, max_length=100), category: str | None = Query(None, max_length=140),
             brand: str | None = Query(None, max_length=500, description="Comma-separated brand slugs"),
             min_price: Decimal | None = Query(None, ge=0, le=10_000_000), max_price: Decimal | None = Query(None, ge=0, le=10_000_000),
             in_stock: bool = False, rating: int | None = Query(None, ge=1, le=5), featured: bool = False,
             sort: Literal["relevance", "popular", "newest", "price_asc", "price_desc", "discount", "rating", "name"] | None = None,
             page: int = Query(1, ge=1, le=1000), page_size: int | None = Query(None, ge=1, le=48),
             user: User | None = Depends(optional_user), db: Session = Depends(get_db)):
    """Search and browse. Every price is worked out on the server for the current shopper."""
    brands = [b.strip() for b in (brand or "").split(",") if b.strip()][:30]
    return _done(db, sf.list_products(db, sf.Viewer(db, user), q=q, category=category, brands=brands, min_price=min_price,
                                      max_price=max_price, in_stock=in_stock, min_rating=rating, featured=featured, sort=sort,
                                      page=page, page_size=page_size))


@store.get("/search/suggest")
@limiter.limit("240/minute")
def suggest(request: Request, q: str = Query("", max_length=60), db: Session = Depends(get_db)):
    return sf.suggest(db, q)


@store.get("/cards")
def cards(ids: str = Query(..., max_length=400), user: User | None = Depends(optional_user), db: Session = Depends(get_db)):
    """Product cards by id, in the order given (guests' recently viewed list lives in their browser)."""
    return _done(db, sf.cards_for(db, _ids(ids, 30), sf.Viewer(db, user)))


@store.get("/compare")
def compare(ids: str = Query(..., max_length=100), user: User | None = Depends(optional_user), db: Session = Depends(get_db)):
    return _done(db, sf.compare(db, _ids(ids, 4), sf.Viewer(db, user)))


@store.get("/products/{slug}")
def product(slug: str, user: User | None = Depends(optional_user), db: Session = Depends(get_db)):
    return _done(db, sf.product_detail(db, slug, sf.Viewer(db, user)))


@store.get("/products/{slug}/reviews")
def reviews(slug: str, params: PageParams = Depends(), user: User | None = Depends(optional_user), db: Session = Depends(get_db)):
    return review_service.public_reviews(db, slug, params, user)


@store.put("/products/{slug}/reviews")
@limiter.limit("20/minute")
def save_review(request: Request, slug: str, data: ReviewIn, user: User = Depends(require_customer), db: Session = Depends(get_db)):
    return review_service.save_review(db, slug, user, data.rating, data.title, data.body)


@store.delete("/products/{slug}/reviews", status_code=status.HTTP_204_NO_CONTENT)
def delete_review(slug: str, user: User = Depends(require_customer), db: Session = Depends(get_db)):
    review_service.delete_own(db, slug, user)


@store.get("/pages/{slug}")
def page(slug: str, db: Session = Depends(get_db)):
    return content_service.get_page(db, slug)


# ------------------------------------------------------------------ shopper lists
account = APIRouter(prefix="/account", tags=["Account · Wishlist & history"])


@account.get("/wishlist")
def wishlist(user: User = Depends(require_customer), db: Session = Depends(get_db)):
    return _done(db, shopper_service.wishlist(db, user))


@account.put("/wishlist/{slug}")
def add_wishlist(slug: str, user: User = Depends(require_customer), db: Session = Depends(get_db)):
    return shopper_service.add_to_wishlist(db, user, slug)


@account.delete("/wishlist/{product_id}")
def remove_wishlist(product_id: int, user: User = Depends(require_customer), db: Session = Depends(get_db)):
    return shopper_service.remove_from_wishlist(db, user, product_id)


@account.get("/recently-viewed")
def recent(user: User = Depends(require_customer), db: Session = Depends(get_db)):
    return _done(db, shopper_service.recently_viewed(db, user))


@account.post("/recently-viewed/{slug}", status_code=status.HTTP_204_NO_CONTENT)
def record_view(slug: str, user: User = Depends(require_customer), db: Session = Depends(get_db)):
    shopper_service.record_view(db, user, slug)


@account.delete("/recently-viewed", status_code=status.HTTP_204_NO_CONTENT)
def clear_recent(user: User = Depends(require_customer), db: Session = Depends(get_db)):
    shopper_service.clear_recent(db, user)


# ------------------------------------------------------------------ content admin
admin = APIRouter(prefix="/admin", tags=["Admin · Storefront"])
guard = require_permissions("content.manage")


@admin.get("/banners")
def list_banners(_: User = Depends(guard), db: Session = Depends(get_db)):
    return content_service.list_banners(db)


@admin.post("/banners", status_code=status.HTTP_201_CREATED)
def create_banner(data: BannerIn, actor: User = Depends(guard), client: ClientInfo = Depends(get_client_info), db: Session = Depends(get_db)):
    return content_service.save_banner(db, data, actor, client)


@admin.put("/banners/{banner_id}")
def update_banner(banner_id: int, data: BannerIn, actor: User = Depends(guard), client: ClientInfo = Depends(get_client_info),
                  db: Session = Depends(get_db)):
    return content_service.save_banner(db, data, actor, client, banner_id)


@admin.post("/banners/{banner_id}/image")
async def banner_image(banner_id: int, file: UploadFile = File(...), actor: User = Depends(guard),
                       client: ClientInfo = Depends(get_client_info), db: Session = Depends(get_db)):
    return await content_service.set_banner_image(db, banner_id, file, actor, client)


@admin.delete("/banners/{banner_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_banner(banner_id: int, actor: User = Depends(guard), client: ClientInfo = Depends(get_client_info), db: Session = Depends(get_db)):
    content_service.delete_banner(db, banner_id, actor, client)


@admin.get("/pages")
def list_pages(_: User = Depends(guard), db: Session = Depends(get_db)):
    return content_service.list_pages(db)


@admin.get("/pages/{slug}")
def get_page(slug: str, _: User = Depends(guard), db: Session = Depends(get_db)):
    return content_service.get_page(db, slug, public=False)


@admin.put("/pages/{slug}")
def update_page(slug: str, data: PageIn, actor: User = Depends(guard), client: ClientInfo = Depends(get_client_info), db: Session = Depends(get_db)):
    return content_service.update_page(db, slug, data, actor, client)


@admin.get("/reviews")
def list_reviews(params: PageParams = Depends(), status_: Literal["pending", "approved", "rejected"] | None = Query(None, alias="status"),
                 q: str | None = Query(None, max_length=100), rating: int | None = Query(None, ge=1, le=5),
                 _: User = Depends(guard), db: Session = Depends(get_db)):
    return review_service.admin_list(db, params, status_, q, rating)


@admin.post("/reviews/{review_id}/moderate")
def moderate(review_id: int, data: ModerateIn, actor: User = Depends(guard), client: ClientInfo = Depends(get_client_info),
             db: Session = Depends(get_db)):
    return review_service.moderate(db, review_id, data.action, data.reason, actor, client)

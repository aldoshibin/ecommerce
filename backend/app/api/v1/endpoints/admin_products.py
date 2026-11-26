from datetime import date
from typing import Literal

from fastapi import APIRouter, Depends, File, Query, UploadFile, status
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.deps import ClientInfo, get_client_info, require_permissions
from app.models.user import User
from app.schemas.catalog import (
    ImageOrder,
    ImageUpdate,
    PricePreviewIn,
    ProductCreate,
    ProductUpdate,
    StatusUpdate,
    VariantCreate,
    VariantUpdate,
)
from app.schemas.common import PageParams
from app.services import image_service, product_service as ps

router = APIRouter(prefix="/admin/products", tags=["Admin · Products"])
guard = require_permissions("products.manage")


def _detail(db: Session, product_id: int, user: User) -> dict:
    db.expire_all()  # make sure stock, prices and images reflect what was just committed
    return ps.product_out(ps.get_product(db, product_id), ps.can_view_cost(user))


@router.get("")
def list_products(
    page: int = Query(1, ge=1), page_size: int = Query(20, ge=1, le=100),
    q: str | None = Query(None, max_length=100), category_id: int | None = None, brand_id: int | None = None,
    status_: Literal["draft", "active", "inactive"] | None = Query(None, alias="status"),
    featured: bool | None = None, stock: Literal["in", "low", "out"] | None = None, updated_from: date | None = None,
    sort: str = "-updated", user: User = Depends(guard), db: Session = Depends(get_db),
):
    return ps.list_products(db, PageParams(page, page_size), q=q, category_id=category_id, brand_id=brand_id,
                            status=status_, featured=featured, stock=stock, updated_from=updated_from, sort=sort,
                            show_cost=ps.can_view_cost(user))


@router.post("/price-preview")
def price_preview(data: PricePreviewIn, user: User = Depends(guard), db: Session = Depends(get_db)):
    """Server-side price breakdown for the product form (the UI never calculates money itself)."""
    return ps.price_preview(db, data, ps.can_view_cost(user))


@router.post("", status_code=status.HTTP_201_CREATED)
def create_product(data: ProductCreate, user: User = Depends(guard), db: Session = Depends(get_db),
                   client: ClientInfo = Depends(get_client_info)):
    p = ps.create_product(db, data, user, client)
    db.commit()
    return _detail(db, p.id, user)


@router.get("/{product_id}")
def get_product(product_id: int, user: User = Depends(guard), db: Session = Depends(get_db)):
    return ps.product_out(ps.get_product(db, product_id), ps.can_view_cost(user))


@router.patch("/{product_id}")
def update_product(product_id: int, data: ProductUpdate, user: User = Depends(guard), db: Session = Depends(get_db),
                   client: ClientInfo = Depends(get_client_info)):
    ps.update_product(db, product_id, data, user, client)
    db.commit()
    return _detail(db, product_id, user)


@router.patch("/{product_id}/status")
def set_status(product_id: int, data: StatusUpdate, user: User = Depends(guard), db: Session = Depends(get_db),
               client: ClientInfo = Depends(get_client_info)):
    ps.update_product(db, product_id, ProductUpdate(**data.model_dump(exclude_unset=True)), user, client)
    db.commit()
    return _detail(db, product_id, user)


@router.delete("/{product_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_product(product_id: int, user: User = Depends(guard), db: Session = Depends(get_db),
                   client: ClientInfo = Depends(get_client_info)):
    ps.delete_product(db, product_id, user, client)
    db.commit()


# ------------------------------------------------------------------ variants & prices
@router.post("/{product_id}/variants", status_code=status.HTTP_201_CREATED)
def add_variant(product_id: int, data: VariantCreate, user: User = Depends(guard), db: Session = Depends(get_db),
                client: ClientInfo = Depends(get_client_info)):
    ps.add_variant(db, product_id, data, user, client)
    db.commit()
    return _detail(db, product_id, user)


@router.patch("/{product_id}/variants/{variant_id}")
def update_variant(product_id: int, variant_id: int, data: VariantUpdate, user: User = Depends(guard),
                   db: Session = Depends(get_db), client: ClientInfo = Depends(get_client_info)):
    ps.update_variant(db, product_id, variant_id, data, user, client)
    db.commit()
    return _detail(db, product_id, user)


@router.delete("/{product_id}/variants/{variant_id}")
def delete_variant(product_id: int, variant_id: int, user: User = Depends(guard), db: Session = Depends(get_db),
                   client: ClientInfo = Depends(get_client_info)):
    ps.delete_variant(db, product_id, variant_id, user, client)
    db.commit()
    return _detail(db, product_id, user)


@router.get("/{product_id}/price-history")
def price_history(product_id: int, user: User = Depends(guard), db: Session = Depends(get_db)):
    return ps.price_history(db, product_id, ps.can_view_cost(user))


# ------------------------------------------------------------------ images
@router.post("/{product_id}/images", status_code=status.HTTP_201_CREATED)
async def upload_images(product_id: int, files: list[UploadFile] = File(...), user: User = Depends(guard),
                        db: Session = Depends(get_db), client: ClientInfo = Depends(get_client_info)):
    created = await ps.upload_images(db, product_id, files, user, client)
    try:
        db.commit()
    except Exception:
        for img in created:
            image_service.delete_image(img.url, img.thumb_url)
        raise
    return _detail(db, product_id, user)


@router.patch("/{product_id}/images/{image_id}")
def update_image(product_id: int, image_id: int, data: ImageUpdate, user: User = Depends(guard), db: Session = Depends(get_db)):
    ps.update_image(db, product_id, image_id, data)
    db.commit()
    return _detail(db, product_id, user)


@router.put("/{product_id}/images/order")
def reorder_images(product_id: int, data: ImageOrder, user: User = Depends(guard), db: Session = Depends(get_db)):
    ps.reorder_images(db, product_id, data.image_ids)
    db.commit()
    return _detail(db, product_id, user)


@router.delete("/{product_id}/images/{image_id}")
def delete_image(product_id: int, image_id: int, user: User = Depends(guard), db: Session = Depends(get_db),
                 client: ClientInfo = Depends(get_client_info)):
    url, thumb = ps.delete_image(db, product_id, image_id, user, client)
    db.commit()
    image_service.delete_image(url, thumb)  # files removed only after the DB change is committed
    return _detail(db, product_id, user)

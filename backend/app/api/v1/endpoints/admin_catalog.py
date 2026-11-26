from typing import Literal

from fastapi import APIRouter, Depends, File, Query, UploadFile, status
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.deps import ClientInfo, get_client_info, require_permissions, require_staff
from app.core.exceptions import Forbidden
from app.core.permissions import RoleCode
from app.models.user import User
from app.schemas.catalog import BrandIn, BrandOut, BrandUpdate, CategoryIn, CategoryOut, CategoryUpdate
from app.schemas.common import Page, PageParams
from app.services import audit_service, catalog_service, image_service
from app.services.settings_service import get_setting

router = APIRouter(prefix="/admin", tags=["Admin · Categories & brands"])
cat_guard = require_permissions("categories.manage")


def _any_catalog(user: User = Depends(require_staff)) -> User:
    """Reading categories/brands is allowed to anyone who manages either categories or products."""
    if user.role_code == RoleCode.SUPER_ADMIN or {"categories.manage", "products.manage"} & user.permission_codes:
        return user
    raise Forbidden()


# ------------------------------------------------------------------ categories
@router.get("/categories", response_model=list[CategoryOut])
def category_tree(q: str | None = Query(None, max_length=100), active_only: bool = False,
                  _: User = Depends(_any_catalog), db: Session = Depends(get_db)):
    """Top-level categories with their subcategories nested, plus product counts."""
    return catalog_service.category_tree(db, q, active_only)


@router.post("/categories", response_model=CategoryOut, status_code=status.HTTP_201_CREATED)
def create_category(data: CategoryIn, actor: User = Depends(cat_guard), db: Session = Depends(get_db),
                    client: ClientInfo = Depends(get_client_info)):
    c = catalog_service.create_category(db, data, actor, client)
    db.commit()
    return catalog_service._cat_out(c, {})


@router.patch("/categories/{category_id}", response_model=CategoryOut)
def update_category(category_id: int, data: CategoryUpdate, actor: User = Depends(cat_guard), db: Session = Depends(get_db),
                    client: ClientInfo = Depends(get_client_info)):
    c = catalog_service.update_category(db, category_id, data, actor, client)
    db.commit()
    return catalog_service._cat_out(c, catalog_service._product_counts(db))


@router.delete("/categories/{category_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_category(category_id: int, actor: User = Depends(cat_guard), db: Session = Depends(get_db),
                    client: ClientInfo = Depends(get_client_info)):
    catalog_service.delete_category(db, category_id, actor, client)
    db.commit()


@router.post("/categories/{category_id}/image")
async def category_image(category_id: int, file: UploadFile = File(...), actor: User = Depends(cat_guard),
                         db: Session = Depends(get_db), client: ClientInfo = Depends(get_client_info)):
    c = catalog_service.get_category(db, category_id)
    stored = await image_service.store_image(file, "categories", max_side=800, thumb_side=200)
    old = c.image_url
    c.image_url = stored.url
    audit_service.record(db, "category.image_updated", user_id=actor.id, entity_type="category", entity_id=c.id, client=client)
    db.commit()
    image_service.delete_image(stored.thumb_url, old, (old or "").replace(".webp", "_thumb.webp") if old else None)
    return {"image_url": c.image_url}


# ------------------------------------------------------------------ brands
@router.get("/brands/options")
def brand_options(_: User = Depends(_any_catalog), db: Session = Depends(get_db)):
    """Every brand (id, name, active) for dropdowns — not paginated, so none is ever missing from a picker."""
    return catalog_service.brand_options(db)


@router.get("/brands", response_model=Page[BrandOut])
def list_brands(params: PageParams = Depends(), q: str | None = Query(None, max_length=100),
                status_: Literal["active", "inactive"] | None = Query(None, alias="status"), sort: str = "name",
                _: User = Depends(_any_catalog), db: Session = Depends(get_db)):
    return catalog_service.list_brands(db, params, q, status_, sort)


@router.post("/brands", response_model=BrandOut, status_code=status.HTTP_201_CREATED)
def create_brand(data: BrandIn, actor: User = Depends(cat_guard), db: Session = Depends(get_db),
                 client: ClientInfo = Depends(get_client_info)):
    b = catalog_service.create_brand(db, data, actor, client)
    db.commit()
    return catalog_service.brand_out(db, b)


@router.patch("/brands/{brand_id}", response_model=BrandOut)
def update_brand(brand_id: int, data: BrandUpdate, actor: User = Depends(cat_guard), db: Session = Depends(get_db),
                 client: ClientInfo = Depends(get_client_info)):
    b = catalog_service.update_brand(db, brand_id, data, actor, client)
    db.commit()
    return catalog_service.brand_out(db, b)


@router.delete("/brands/{brand_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_brand(brand_id: int, actor: User = Depends(cat_guard), db: Session = Depends(get_db),
                 client: ClientInfo = Depends(get_client_info)):
    catalog_service.delete_brand(db, brand_id, actor, client)
    db.commit()


@router.post("/brands/{brand_id}/logo")
async def brand_logo(brand_id: int, file: UploadFile = File(...), actor: User = Depends(cat_guard),
                     db: Session = Depends(get_db), client: ClientInfo = Depends(get_client_info)):
    b = catalog_service.get_brand(db, brand_id)
    stored = await image_service.store_image(file, "brands", max_side=600, thumb_side=200)
    old = b.logo_url
    b.logo_url = stored.url
    audit_service.record(db, "brand.logo_updated", user_id=actor.id, entity_type="brand", entity_id=b.id, client=client)
    db.commit()
    image_service.delete_image(stored.thumb_url, old, (old or "").replace(".webp", "_thumb.webp") if old else None)
    return {"logo_url": b.logo_url}


# ------------------------------------------------------------------ form options
@router.get("/catalog/options")
def catalog_options(_: User = Depends(_any_catalog), db: Session = Depends(get_db)):
    """Choices for the product form, all from settings (nothing hardcoded in the UI)."""
    return {
        "gst_rates": [str(r) for r in catalog_service.allowed_gst_rates(db)],
        "units": get_setting(db, "catalog", "units"),
        "default_price_includes_gst": bool(get_setting(db, "tax", "default_price_includes_gst", True)),
        "enforce_mrp_ceiling": bool(get_setting(db, "tax", "enforce_mrp_ceiling", True)),
        "low_stock_default": get_setting(db, "catalog", "low_stock_default", 5),
        "max_images_per_product": get_setting(db, "catalog", "max_images_per_product", 10),
    }

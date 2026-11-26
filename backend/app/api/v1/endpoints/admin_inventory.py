from datetime import date
from typing import Literal

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.deps import ClientInfo, get_client_info, require_permissions, require_staff
from app.core.exceptions import Forbidden
from app.core.permissions import RoleCode
from app.models.user import User
from app.schemas.common import PageParams
from app.schemas.purchasing import AdjustmentIn
from app.services import inventory_service as inv

router = APIRouter(prefix="/admin/inventory", tags=["Admin · Inventory"])
guard = require_permissions("inventory.manage")


def _stock_reader(user: User = Depends(require_staff)) -> User:
    """Stock levels are useful to inventory, purchasing and product staff."""
    if user.role_code == RoleCode.SUPER_ADMIN or {"inventory.manage", "purchases.manage", "products.manage"} & user.permission_codes:
        return user
    raise Forbidden()


@router.get("")
def list_stock(params: PageParams = Depends(), q: str | None = Query(None, max_length=100), category_id: int | None = None,
               stock: Literal["in", "low", "out", "alerts"] | None = None, sort: str = "name",
               user: User = Depends(_stock_reader), db: Session = Depends(get_db)):
    return inv.list_stock(db, params, user, q, category_id, stock, sort)


@router.get("/summary")
def summary(user: User = Depends(_stock_reader), db: Session = Depends(get_db)):
    """Counts for alerts; stock value only for staff who may see costs."""
    return inv.summary(db, user)


def _picker(user: User = Depends(require_staff)) -> User:
    """The product picker is also used when setting member prices and voucher products."""
    if user.role_code == RoleCode.SUPER_ADMIN or {"inventory.manage", "purchases.manage", "products.manage", "memberships.manage",
                                                   "coupons.manage"} & user.permission_codes:
        return user
    raise Forbidden()


@router.get("/variants/search")
def search_variants(q: str = Query("", max_length=100), active_only: bool = False, user: User = Depends(_picker),
                    db: Session = Depends(get_db)):
    return inv.search_variants(db, q, user, active_only=active_only)


@router.post("/adjustments", status_code=status.HTTP_201_CREATED)
def adjust(data: AdjustmentIn, user: User = Depends(guard), db: Session = Depends(get_db), client: ClientInfo = Depends(get_client_info)):
    tx = inv.adjust(db, data, user, client)
    db.commit()
    return {"transaction_id": tx.id, "balance_after": str(tx.balance_after)}


@router.get("/ledger")
def ledger(params: PageParams = Depends(), variant_id: int | None = None, product_id: int | None = None,
           q: str | None = Query(None, max_length=100),
           type: Literal["opening", "purchase_receipt", "purchase_return", "adjustment", "adjustment_in", "adjustment_out",
                         "sale", "sale_return", "cancellation"] | None = None,
           date_from: date | None = None, date_to: date | None = None,
           user: User = Depends(_stock_reader), db: Session = Depends(get_db)):
    return inv.ledger(db, params, user, variant_id, product_id, q, type, date_from, date_to)

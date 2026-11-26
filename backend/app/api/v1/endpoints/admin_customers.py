from datetime import date
from typing import Literal

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.deps import ClientInfo, get_client_info, require_permissions
from app.core.exceptions import AppError
from app.models.user import User
from app.schemas.common import Page, PageParams
from app.schemas.user_admin import CustomerDetail, CustomerOut, CustomerStatusUpdate
from app.services import customer_service

router = APIRouter(prefix="/admin/customers", tags=["Admin · Customers"])
guard = require_permissions("customers.manage")


@router.get("", response_model=Page[CustomerOut])
def list_customers(
    params: PageParams = Depends(),
    q: str | None = Query(None, max_length=100),
    status_: Literal["active", "inactive"] | None = Query(None, alias="status"),
    joined_from: date | None = None,
    joined_to: date | None = None,
    sort: str = "-created",
    _: User = Depends(guard),
    db: Session = Depends(get_db),
):
    if joined_from and joined_to and joined_from > joined_to:
        raise AppError("'Joined from' must be on or before 'joined to'", "invalid_range", 422)
    return customer_service.list_customers(db, params, q, status_, joined_from, joined_to, sort)


@router.get("/{user_id}", response_model=CustomerDetail)
def get_customer(user_id: int, _: User = Depends(guard), db: Session = Depends(get_db)):
    return customer_service.customer_detail(db, user_id)


@router.patch("/{user_id}/status", response_model=CustomerDetail)
def set_status(user_id: int, data: CustomerStatusUpdate, actor: User = Depends(guard), db: Session = Depends(get_db),
               client: ClientInfo = Depends(get_client_info)):
    customer_service.set_status(db, user_id, data.is_active, data.reason, actor, client)
    db.commit()
    return customer_service.customer_detail(db, user_id)

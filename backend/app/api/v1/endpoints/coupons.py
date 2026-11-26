"""Vouchers (admin) and the price quote endpoints used by the cart, checkout and the staff calculator."""

from typing import Literal

from fastapi import APIRouter, Depends, Query, Request, status
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.deps import ClientInfo, get_client_info, optional_user, require_any_permission, require_customer, require_permissions
from app.core.exceptions import FieldErrors, NotFound
from app.core.permissions import RoleCode
from app.core.rate_limit import limiter
from app.models.user import User
from app.schemas.common import PageParams
from app.schemas.coupon import AdminQuoteIn, CouponIn, CouponUpdate, QuoteIn
from app.services import coupon_service as cs
from app.services import membership_service, pricing_service

admin = APIRouter(prefix="/admin/coupons", tags=["Admin · Vouchers"])
guard = require_permissions("coupons.manage")


@admin.get("")
def list_coupons(params: PageParams = Depends(), q: str | None = Query(None, max_length=100),
                 status_: Literal["active", "scheduled", "expired", "used_up", "inactive"] | None = Query(None, alias="status"),
                 _: User = Depends(guard), db: Session = Depends(get_db)):
    return cs.list_coupons(db, params, q, status_)


@admin.post("", status_code=status.HTTP_201_CREATED)
def create_coupon(data: CouponIn, actor: User = Depends(guard), client: ClientInfo = Depends(get_client_info), db: Session = Depends(get_db)):
    return cs.coupon_detail(db, cs.create_coupon(db, data, actor, client))


@admin.get("/{coupon_id}")
def get_coupon(coupon_id: int, _: User = Depends(guard), db: Session = Depends(get_db)):
    return cs.coupon_detail(db, cs.get_coupon(db, coupon_id))


@admin.put("/{coupon_id}")
def update_coupon(coupon_id: int, data: CouponUpdate, actor: User = Depends(guard), client: ClientInfo = Depends(get_client_info),
                  db: Session = Depends(get_db)):
    return cs.coupon_detail(db, cs.update_coupon(db, coupon_id, data, actor, client))


@admin.delete("/{coupon_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_coupon(coupon_id: int, actor: User = Depends(guard), client: ClientInfo = Depends(get_client_info), db: Session = Depends(get_db)):
    cs.delete_coupon(db, coupon_id, actor, client)


# ------------------------------------------------------------------ staff price calculator
staff_pricing = APIRouter(prefix="/admin/pricing", tags=["Admin · Pricing"])


@staff_pricing.post("/quote")
def admin_quote(data: AdminQuoteIn, _: User = Depends(require_any_permission("products.manage", "coupons.manage")),
                db: Session = Depends(get_db)):
    """Price a basket exactly as checkout will, optionally as a given customer (their membership and
    voucher history). Saves nothing."""
    customer = None
    if data.customer_id is not None:
        customer = db.get(User, data.customer_id)
        if customer is None or customer.deleted_at is not None or customer.role_code != RoleCode.CUSTOMER:
            raise NotFound("Customer not found")
    if data.address_id is not None and customer is None:
        raise FieldErrors({"address_id": "Choose the customer the address belongs to"})
    result = pricing_service.quote(db, customer, data.items, data.coupon_code, data.address_id, data.state_code)
    db.commit()  # membership expiry may have been applied
    return result


# ------------------------------------------------------------------ customer side
public = APIRouter(tags=["Pricing & vouchers"])


@public.post("/pricing/quote")
@limiter.limit("120/minute")
def quote(request: Request, data: QuoteIn, user: User | None = Depends(optional_user), db: Session = Depends(get_db)):
    """Price a basket for the current shopper (signed out = no membership, no vouchers).
    The cart and checkout display exactly this; the browser never calculates money."""
    if user is not None and user.role_code != RoleCode.CUSTOMER:
        user = None  # staff browsing the shop price as a guest
    result = pricing_service.quote(db, user, data.items, data.coupon_code, data.address_id)
    db.commit()
    return result


@public.get("/coupons/mine")
def my_coupons(user: User = Depends(require_customer), db: Session = Depends(get_db)):
    """Vouchers the store lists for customers, and whether this customer can use each right now."""
    membership_service.expire_due(db, user.id)
    data = cs.customer_coupons(db, user, membership_service.current_membership(db, user.id))
    db.commit()
    return data

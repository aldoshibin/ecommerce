"""Membership endpoints: admin management and the customer-facing side."""

from typing import Literal

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.deps import ClientInfo, get_client_info, get_current_user, optional_user, require_customer, require_permissions
from app.models.user import User
from app.schemas.common import PageParams
from app.schemas.membership import ActivateIn, CancelIn, CategoryRuleIn, GrantIn, PlanIn, PlanUpdate, ProductRuleIn, PurchaseIn
from app.services import membership_service as ms

admin = APIRouter(prefix="/admin/memberships", tags=["Admin · Memberships"])
guard = require_permissions("memberships.manage")


def _plan(db: Session, plan_id: int) -> dict:
    db.expire_all()
    p = ms.get_plan(db, plan_id)
    return ms.plan_out(p, ms._plan_stats(db, [p.id]).get(p.id), detail=True, db=db)


@admin.get("/plans")
def list_plans(_: User = Depends(guard), db: Session = Depends(get_db)):
    return ms.list_plans(db)


@admin.post("/plans", status_code=status.HTTP_201_CREATED)
def create_plan(data: PlanIn, actor: User = Depends(guard), db: Session = Depends(get_db), client: ClientInfo = Depends(get_client_info)):
    p = ms.create_plan(db, data, actor, client)
    db.commit()
    return _plan(db, p.id)


@admin.get("/plans/{plan_id}")
def get_plan(plan_id: int, _: User = Depends(guard), db: Session = Depends(get_db)):
    return _plan(db, plan_id)


@admin.patch("/plans/{plan_id}")
def update_plan(plan_id: int, data: PlanUpdate, actor: User = Depends(guard), db: Session = Depends(get_db),
                client: ClientInfo = Depends(get_client_info)):
    ms.update_plan(db, plan_id, data, actor, client)
    db.commit()
    return _plan(db, plan_id)


@admin.delete("/plans/{plan_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_plan(plan_id: int, actor: User = Depends(guard), db: Session = Depends(get_db), client: ClientInfo = Depends(get_client_info)):
    ms.delete_plan(db, plan_id, actor, client)
    db.commit()


@admin.put("/plans/{plan_id}/category-rules")
def set_category_rule(plan_id: int, data: CategoryRuleIn, actor: User = Depends(guard), db: Session = Depends(get_db),
                      client: ClientInfo = Depends(get_client_info)):
    ms.upsert_category_rule(db, plan_id, data, actor, client)
    db.commit()
    return _plan(db, plan_id)


@admin.put("/plans/{plan_id}/product-rules")
def set_product_rule(plan_id: int, data: ProductRuleIn, actor: User = Depends(guard), db: Session = Depends(get_db),
                     client: ClientInfo = Depends(get_client_info)):
    ms.upsert_product_rule(db, plan_id, data, actor, client)
    db.commit()
    return _plan(db, plan_id)


@admin.delete("/plans/{plan_id}/{kind}-rules/{rule_id}")
def delete_rule(plan_id: int, kind: Literal["category", "product"], rule_id: int, actor: User = Depends(guard),
                db: Session = Depends(get_db), client: ClientInfo = Depends(get_client_info)):
    ms.delete_rule(db, plan_id, kind, rule_id, actor, client)
    db.commit()
    return _plan(db, plan_id)


@admin.get("/product-prices/{product_id}")
def product_member_prices(product_id: int, include_inactive: bool = False,
                          _: User = Depends(require_permissions("products.manage")), db: Session = Depends(get_db)):
    """Member price of every variant under each active plan (or every plan), server-calculated, GST included."""
    return ms.product_member_prices(db, product_id, include_inactive_plans=include_inactive)


@admin.get("/members")
def list_members(params: PageParams = Depends(), q: str | None = Query(None, max_length=100),
                 status_: Literal["pending", "current", "scheduled", "active", "expired", "cancelled", "upgraded"] | None = Query(None, alias="status"),
                 plan_id: int | None = None, _: User = Depends(guard), db: Session = Depends(get_db)):
    data = ms.list_memberships(db, params, q, status_, plan_id)
    db.commit()  # persist any expiries found while reading
    return data


@admin.get("/members/{membership_id}")
def member_detail(membership_id: int, _: User = Depends(guard), db: Session = Depends(get_db)):
    return ms.membership_detail(db, membership_id)


@admin.post("/members/{membership_id}/activate")
def activate(membership_id: int, data: ActivateIn, actor: User = Depends(guard), db: Session = Depends(get_db),
             client: ClientInfo = Depends(get_client_info)):
    """Record a payment taken in store (cash/UPI/card…) and start the membership."""
    ms.activate(db, membership_id, data, actor, client)
    db.commit()
    return ms.membership_detail(db, membership_id)


@admin.post("/members/{membership_id}/cancel")
def cancel(membership_id: int, data: CancelIn, actor: User = Depends(guard), db: Session = Depends(get_db),
           client: ClientInfo = Depends(get_client_info)):
    ms.cancel(db, membership_id, data, actor, client)
    db.commit()
    return ms.membership_detail(db, membership_id)


@admin.post("/members/grant", status_code=status.HTTP_201_CREATED)
def grant(data: GrantIn, actor: User = Depends(guard), db: Session = Depends(get_db), client: ClientInfo = Depends(get_client_info)):
    m = ms.grant(db, data, actor, client)
    db.commit()
    return ms.membership_detail(db, m.id)


# ------------------------------------------------------------------ customer side
public = APIRouter(prefix="/memberships", tags=["Memberships"])


@public.get("/plans")
def plans(user: User | None = Depends(optional_user), db: Session = Depends(get_db)):
    """Active plans. Signed-in customers also get what each plan would cost them (join / renew / upgrade)."""
    data = ms.plans_for_customer(db, user if user and user.role_code == "customer" else None)
    db.commit()
    return data


@public.get("/me")
def my_membership(user: User = Depends(require_customer), db: Session = Depends(get_db)):
    data = ms.my_membership(db, user)
    db.commit()
    return data


@public.get("/popup")
def popup(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    """What the post-login membership popup should show (promo, member details or expiry reminder)."""
    data = ms.popup(db, user)
    db.commit()
    return data


@public.post("/purchase", status_code=status.HTTP_201_CREATED)
def purchase(data: PurchaseIn, user: User = Depends(require_customer), db: Session = Depends(get_db),
             client: ClientInfo = Depends(get_client_info)):
    m = ms.purchase(db, user, data.plan_id, client)
    db.commit()
    return ms.membership_out(db.get(type(m), m.id))


@public.post("/me/{membership_id}/cancel")
def cancel_request(membership_id: int, user: User = Depends(require_customer), db: Session = Depends(get_db),
                   client: ClientInfo = Depends(get_client_info)):
    ms.cancel_pending_by_customer(db, user, membership_id, client)
    db.commit()
    return ms.my_membership(db, user)

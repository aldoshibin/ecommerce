"""Customer notifications and preferences; staff templates, offers (campaigns) and the delivery log."""
from typing import Literal

from fastapi import APIRouter, Depends, Query, Request
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.deps import require_customer, require_permissions
from app.core.rate_limit import limiter
from app.models.user import User
from app.schemas.common import PageParams
from app.schemas.notification import CampaignIn, PreferencesIn, TemplateIn
from app.services import notification_service as ns

account = APIRouter(prefix="/account", tags=["Customer · Notifications"])


@account.get("/notifications")
def my_notifications(params: PageParams = Depends(), unread: bool = False, user: User = Depends(require_customer), db: Session = Depends(get_db)):
    return ns.my_notifications(db, user, params, unread)


@account.get("/notifications/unread-count")
def unread_count(user: User = Depends(require_customer), db: Session = Depends(get_db)):
    return {"unread": ns.unread_count(db, user)}


@account.post("/notifications/{notification_id}/read")
def read_one(notification_id: int, user: User = Depends(require_customer), db: Session = Depends(get_db)):
    return ns.mark_read(db, user, notification_id)


@account.post("/notifications/read-all")
def read_all(user: User = Depends(require_customer), db: Session = Depends(get_db)):
    return ns.mark_read(db, user, None)


@account.get("/preferences")
def get_preferences(user: User = Depends(require_customer)):
    return ns.preferences(user)


@account.put("/preferences")
def set_preferences(data: PreferencesIn, user: User = Depends(require_customer), db: Session = Depends(get_db)):
    return ns.set_preferences(db, user, data)


admin = APIRouter(prefix="/admin/notifications", tags=["Admin · Notifications"])
guard = require_permissions("notifications.manage")


@admin.get("/templates")
def templates(_: User = Depends(guard), db: Session = Depends(get_db)):
    return ns.list_templates(db)


@admin.put("/templates/{template_id}")
def update_template(template_id: int, data: TemplateIn, actor: User = Depends(guard), db: Session = Depends(get_db)):
    return ns.update_template(db, template_id, data, actor)


@admin.post("/templates/{template_id}/test")
@limiter.limit("10/minute")
def test_template(request: Request, template_id: int, actor: User = Depends(guard), db: Session = Depends(get_db)):
    return ns.send_test(db, template_id, actor)


@admin.get("/outbox")
def outbox(params: PageParams = Depends(), status: Literal["queued", "sent", "failed", "skipped"] | None = None,
           channel: Literal["email", "sms"] | None = None, q: str | None = Query(None, max_length=100),
           _: User = Depends(guard), db: Session = Depends(get_db)):
    return ns.list_outbox(db, params, status=status, channel=channel, q=q)


@admin.post("/outbox/{outbox_id}/retry")
def retry(outbox_id: int, actor: User = Depends(guard), db: Session = Depends(get_db)):
    return ns.retry(db, outbox_id, actor)


@admin.post("/dispatch")
@limiter.limit("10/minute")
def dispatch_now(request: Request, _: User = Depends(guard), db: Session = Depends(get_db)):
    """Send queued messages now (normally the scheduled job does this every minute)."""
    return ns.dispatch(db)


@admin.get("/campaigns")
def campaigns(params: PageParams = Depends(), _: User = Depends(guard), db: Session = Depends(get_db)):
    return ns.list_campaigns(db, params)


@admin.get("/campaigns/audience")
def audience(audience: Literal["all", "members", "non_members", "plan"] = "all", plan_id: int | None = Query(None, gt=0),
             _: User = Depends(guard), db: Session = Depends(get_db)):
    return ns.audience_preview(db, audience, plan_id)


@admin.post("/campaigns", status_code=201)
@limiter.limit("5/minute")
def send_campaign(request: Request, data: CampaignIn, actor: User = Depends(guard), db: Session = Depends(get_db)):
    return ns.send_campaign(db, data, actor)

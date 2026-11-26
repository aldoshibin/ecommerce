"""Customer notifications: in-app messages, email and SMS from editable templates, promotional campaigns,
membership reminders and the delivery queue.

`notify()` is called inside the business transaction; it only writes rows (an in-app notification and
outbox entries), so a rolled-back order never sends anything. `dispatch()` delivers the outbox; it runs
from `python -m app.jobs.notifications` (every minute) and from the staff "Send now" button.
"""
import html as htmlmod
import logging
import re
from datetime import timedelta

from sqlalchemy import case, and_, exists, func, or_, select, update
from sqlalchemy.orm import Session, aliased

from app.core.config import settings
from app.core.exceptions import AppError, FieldErrors, NotFound
from app.core.permissions import RoleCode
from app.models.base import utcnow
from app.models.membership import CustomerMembership, MembershipPlan
from app.models.notification import Campaign, Notification, NotificationOutbox, NotificationTemplate
from app.models.user import Role, User
from app.notifications.defaults import EVENTS, defaults
from app.notifications.providers import DeliveryError, Message, get_provider
from app.schemas.common import PageParams, like_term, paginate
from app.services import audit_service
from app.services.settings_service import get_setting

log = logging.getLogger("notifications")
PH = re.compile(r"\{(\w+)\}")
URL = re.compile(r"(https?://[^\s<]+)")
BACKOFF_MINUTES = (1, 5, 15, 60, 180)


# ------------------------------------------------------------------ rendering
def render(text: str | None, ctx: dict, *, html: bool = False) -> str:
    if not text:
        return ""

    def sub(m):
        v = ctx.get(m.group(1))
        if v is None:
            return m.group(0)
        v = str(v)
        return htmlmod.escape(v) if html else v
    return PH.sub(sub, text)


def store_name(db: Session) -> str:
    return get_setting(db, "company", "trade_name") or get_setting(db, "company", "name") or "Our store"


def site_url(path: str | None) -> str | None:
    if not path:
        return None
    return path if path.startswith("http") else settings.PUBLIC_SITE_URL.rstrip("/") + path


def email_html(db: Session, subject: str, text: str, *, promotional: bool = False) -> str:
    """A simple, mail-client-safe layout around the plain-text message (everything escaped; links made clickable)."""
    store = htmlmod.escape(store_name(db))
    paras = []
    for block in text.split("\n\n"):
        safe = htmlmod.escape(block).replace("\n", "<br>")
        paras.append("<p style=\"margin:0 0 14px\">" + URL.sub(r'<a href="\1" style="color:#1f6b4a">\1</a>', safe) + "</p>")
    address = ", ".join(x for x in (get_setting(db, "company", "address"), get_setting(db, "company", "city")) if x)
    footer = htmlmod.escape(address)
    if promotional:
        pref = htmlmod.escape(site_url("/account/notifications"))
        footer += f'<br>You get offers because you said yes to them. <a href="{pref}" style="color:#5f6b64">Stop offer emails</a>.'
    return (f'<!doctype html><html><body style="margin:0;background:#f5f6f4;font-family:Arial,Helvetica,sans-serif;color:#1f2a24">'
            f'<table role="presentation" width="100%" cellpadding="0" cellspacing="0"><tr><td align="center" style="padding:24px">'
            f'<table role="presentation" width="560" cellpadding="0" cellspacing="0" style="max-width:560px;background:#fff;border-radius:12px">'
            f'<tr><td style="padding:20px 28px;border-bottom:3px solid #1f6b4a;font-size:18px;font-weight:bold;color:#1f6b4a">{store}</td></tr>'
            f'<tr><td style="padding:24px 28px;font-size:15px;line-height:1.55"><h1 style="font-size:19px;margin:0 0 16px">{htmlmod.escape(subject)}</h1>'
            f'{"".join(paras)}</td></tr><tr><td style="padding:16px 28px;font-size:12px;color:#5f6b64">{footer}</td></tr></table>'
            f'</td></tr></table></body></html>')


# ------------------------------------------------------------------ templates
def sync_templates(db: Session) -> int:
    """Create any missing templates with their starter text; never overwrite staff edits."""
    have = {(t.event, t.channel) for t in db.execute(select(NotificationTemplate)).scalars()}
    n = 0
    for row in defaults():
        if (row["event"], row["channel"]) not in have:
            db.add(NotificationTemplate(**row))
            n += 1
    db.flush()
    return n


def template_out(t: NotificationTemplate) -> dict:
    spec = EVENTS[t.event]
    return {"id": t.id, "event": t.event, "event_label": spec["label"], "channel": t.channel, "subject": t.subject, "body": t.body,
            "is_active": t.is_active, "provider_template_id": t.provider_template_id, "placeholders": list(spec["placeholders"])}


def list_templates(db: Session) -> list[dict]:
    order = {e: i for i, e in enumerate(EVENTS)}
    rows = db.execute(select(NotificationTemplate)).scalars().all()
    chan = {"in_app": 0, "email": 1, "sms": 2}
    return [template_out(t) for t in sorted((r for r in rows if r.event in EVENTS), key=lambda t: (order[t.event], chan[t.channel]))]


def update_template(db: Session, template_id: int, data, actor: User) -> dict:
    t = db.get(NotificationTemplate, template_id)
    if t is None or t.event not in EVENTS:
        raise NotFound("Template not found")
    allowed = set(EVENTS[t.event]["placeholders"])
    errors = {}
    for field, text in (("subject", data.subject), ("body", data.body)):
        unknown = sorted(set(PH.findall(text or "")) - allowed)
        if unknown:
            errors[field] = "Unknown placeholder" + ("s" if len(unknown) > 1 else "") + ": " + ", ".join("{" + u + "}" for u in unknown)
    if t.channel != "sms" and not (data.subject or "").strip():
        errors["subject"] = "Required"
    if t.channel == "sms" and len(data.body) > 480:
        errors["body"] = "Keep SMS under 480 characters (3 messages)"
    if errors:
        raise FieldErrors(errors)
    old = template_out(t)
    t.subject = (data.subject or "").strip() or None if t.channel != "sms" else None
    t.body, t.is_active, t.updated_by = data.body.strip(), data.is_active, actor.id
    t.provider_template_id = (data.provider_template_id or "").strip() or None
    audit_service.record(db, "notification.template_updated", user_id=actor.id, entity_type="notification_template", entity_id=t.id,
                         old_values={k: old[k] for k in ("subject", "body", "is_active")},
                         new_values={"subject": t.subject, "body": t.body, "is_active": t.is_active})
    db.commit()
    return template_out(t)


def sample_context(db: Session, event: str, user: User) -> dict:
    sample = {"name": user.full_name.split()[0], "store": store_name(db), "link": site_url("/account"), "plan": "Gold", "number": "MEM/2026-27/00042",
              "ends_on": "31 Dec 2026", "days": 7, "order_number": "ORD/2026-27/00123", "total": "₹1,170.00", "payment": "Paid online",
              "items": 3, "amount": "₹1,170.00", "method": "UPI", "reference": "pay_ABC123", "partner": "Blue Dart", "tracking": "81234567890",
              "tracking_url": "https://www.bluedart.com/tracking?awb=81234567890", "reason": "Requested by customer"}
    return {k: sample.get(k, "…") for k in EVENTS[event]["placeholders"]}


def send_test(db: Session, template_id: int, actor: User) -> dict:
    """Send this template, filled with sample values, to the staff member's own email / phone."""
    t = db.get(NotificationTemplate, template_id)
    if t is None:
        raise NotFound("Template not found")
    if t.channel == "in_app":
        raise AppError("In-app messages appear in the customer's account; there's nothing to send", "not_sendable", 409)
    to = actor.email if t.channel == "email" else actor.phone
    if not to:
        raise AppError("Add a mobile number to your staff profile to receive test SMS", "no_recipient", 409)
    ctx = sample_context(db, t.event, actor)
    subject, body = "[Test] " + render(t.subject, ctx), render(t.body, ctx)
    row = NotificationOutbox(channel=t.channel, event=t.event, user_id=actor.id, recipient=to, subject=subject if t.channel == "email" else None,
                             body=body, html=email_html(db, subject, body) if t.channel == "email" else None,
                             provider_template_id=t.provider_template_id, variables=ctx)
    db.add(row)
    db.commit()
    _deliver(db, row.id, force=True)
    db.refresh(row)
    return outbox_out(row)


# ------------------------------------------------------------------ creating notifications
def _active_templates(db: Session, event: str) -> dict[str, NotificationTemplate]:
    return {t.channel: t for t in db.execute(select(NotificationTemplate).where(NotificationTemplate.event == event,
                                                                                   NotificationTemplate.is_active.is_(True))).scalars()}


def notify(db: Session, event: str, user: User | None, ctx: dict | None = None, link: str | None = None) -> None:
    """Queue `event` for a customer on every channel switched on for it. Writes rows only (no sending)."""
    if user is None or event not in EVENTS:
        return
    tpls = _active_templates(db, event)
    if not tpls:
        return
    full = {"name": (user.full_name or "").split()[0] if user.full_name else "there", "store": store_name(db), "link": site_url(link),
            **{k: v for k, v in (ctx or {}).items() if v is not None}}
    if "in_app" in tpls:
        t = tpls["in_app"]
        db.add(Notification(user_id=user.id, event=event, title=render(t.subject, full)[:200], body=render(t.body, full)[:1000], link=link))
    if "email" in tpls and user.email and get_setting(db, "notifications", "email_enabled"):
        t = tpls["email"]
        subject, body = render(t.subject, full)[:200], render(t.body, full)
        db.add(NotificationOutbox(channel="email", event=event, user_id=user.id, recipient=user.email, subject=subject, body=body,
                                  html=email_html(db, subject, body)))
    if "sms" in tpls and user.phone and get_setting(db, "notifications", "sms_enabled"):
        t = tpls["sms"]
        db.add(NotificationOutbox(channel="sms", event=event, user_id=user.id, recipient=user.phone, body=render(t.body, full),
                                  provider_template_id=t.provider_template_id, variables={k: str(v) for k, v in full.items()}))


# ------------------------------------------------------------------ delivering
def _deliver(db: Session, outbox_id: int, force: bool = False) -> str:
    row = db.execute(select(NotificationOutbox).where(NotificationOutbox.id == outbox_id).with_for_update(skip_locked=True)).scalar_one_or_none()
    if row is None or (row.status != "queued" and not force):
        db.rollback()
        return "busy"
    switch = "email_enabled" if row.channel == "email" else "sms_enabled"
    if not get_setting(db, "notifications", switch) and not force:
        row.status, row.last_error = "skipped", f"{'Email' if row.channel == 'email' else 'SMS'} is switched off in Settings"
        db.commit()
        return "skipped"
    provider = get_provider(row.channel)
    msg = Message(channel=row.channel, to=row.recipient, body=row.body, subject=row.subject, html=row.html,
                  sender_name=get_setting(db, "notifications", "sender_name") or store_name(db),
                  reply_to=get_setting(db, "notifications", "reply_to") or None, template_id=row.provider_template_id,
                  variables=row.variables or {})
    row.attempts += 1
    row.provider = getattr(provider, "name", None)
    try:
        ref = provider.send(msg)
    except DeliveryError as e:
        row.last_error = str(e)[:500]
        if e.permanent or row.attempts >= settings.NOTIFY_MAX_ATTEMPTS:
            row.status = "failed"
        else:
            row.status = "queued"
            row.next_attempt_at = utcnow() + timedelta(minutes=BACKOFF_MINUTES[min(row.attempts - 1, len(BACKOFF_MINUTES) - 1)])
        db.commit()
        return "failed" if row.status == "failed" else "retry"
    except Exception as e:  # noqa: BLE001 - a broken provider must not stop the queue
        log.exception("notification provider crashed")
        row.last_error, row.status = f"Unexpected error: {e}"[:500], "queued"
        row.next_attempt_at = utcnow() + timedelta(minutes=5)
        db.commit()
        return "retry"
    row.status, row.sent_at, row.provider_ref, row.last_error = "sent", utcnow(), (ref or "")[:120], None
    db.commit()
    return "sent"


def dispatch(db: Session, limit: int = 200) -> dict:
    """Deliver queued messages that are due. Safe to run from several workers (rows are claimed with SKIP LOCKED)."""
    db.commit()  # start from a fresh snapshot so messages queued by other requests are visible
    ids = list(db.execute(select(NotificationOutbox.id).where(NotificationOutbox.status == "queued", NotificationOutbox.next_attempt_at <= utcnow())
                          .order_by(NotificationOutbox.id).limit(limit)).scalars())
    db.rollback()
    counts = {"sent": 0, "retry": 0, "failed": 0, "skipped": 0, "busy": 0}
    for i in ids:
        counts[_deliver(db, i)] += 1
    return counts


# ------------------------------------------------------------------ membership reminders
def membership_reminders(db: Session) -> dict:
    from app.services import membership_service  # noqa: PLC0415

    membership_service.expire_due(db)
    now = utcnow()
    days = int(get_setting(db, "notifications", "expiry_reminder_days") or 0)
    other = aliased(CustomerMembership)
    later = exists().where(other.user_id == CustomerMembership.user_id, other.id != CustomerMembership.id,
                           other.status == "active", other.ends_at > CustomerMembership.ends_at)
    sent = {"expiring": 0, "expired": 0}
    if days > 0:
        rows = db.execute(select(CustomerMembership).where(CustomerMembership.status == "active", CustomerMembership.ends_at > now,
                                                           CustomerMembership.ends_at <= now + timedelta(days=days),
                                                           CustomerMembership.expiry_reminded_at.is_(None), ~later)
                          .limit(500)).scalars().all()
        for m in rows:
            left = max((m.ends_at - now).days, 0) or 1
            notify(db, "membership_expiring", db.get(User, m.user_id),
                   {"plan": (m.plan_snapshot or {}).get("name") or m.plan.name, "ends_on": _date(m.ends_at), "days": left}, "/membership")
            m.expiry_reminded_at = now
            sent["expiring"] += 1
    rows = db.execute(select(CustomerMembership).where(CustomerMembership.status == "expired", CustomerMembership.expired_notified_at.is_(None),
                                                       CustomerMembership.ends_at > now - timedelta(days=30), ~later).limit(500)).scalars().all()
    for m in rows:
        notify(db, "membership_expired", db.get(User, m.user_id), {"plan": (m.plan_snapshot or {}).get("name") or m.plan.name}, "/membership")
        m.expired_notified_at = now
        sent["expired"] += 1
    db.commit()
    return sent


def _date(dt) -> str:
    return (dt + timedelta(hours=5, minutes=30)).strftime("%d %b %Y")


# ------------------------------------------------------------------ customer side
def notification_out(n: Notification) -> dict:
    return {"id": n.id, "event": n.event, "title": n.title, "body": n.body, "link": n.link, "read": n.read_at is not None,
            "created_at": n.created_at.isoformat()}


def unread_count(db: Session, user: User) -> int:
    return db.execute(select(func.count()).select_from(Notification).where(Notification.user_id == user.id, Notification.read_at.is_(None))).scalar_one()


def my_notifications(db: Session, user: User, params: PageParams, unread_only: bool) -> dict:
    stmt = select(Notification).where(Notification.user_id == user.id)
    if unread_only:
        stmt = stmt.where(Notification.read_at.is_(None))
    page = paginate(db, stmt.order_by(Notification.id.desc()), params, notification_out)
    page["unread"] = unread_count(db, user)
    return page


def mark_read(db: Session, user: User, notification_id: int | None) -> dict:
    q = update(Notification).where(Notification.user_id == user.id, Notification.read_at.is_(None))
    if notification_id is not None:
        q = q.where(Notification.id == notification_id)
    db.execute(q.values(read_at=utcnow()))
    db.commit()
    return {"unread": unread_count(db, user)}


def preferences(user: User) -> dict:
    return {"marketing_email": user.marketing_email, "marketing_sms": user.marketing_sms, "email": user.email, "phone": user.phone}


def set_preferences(db: Session, user: User, data) -> dict:
    user.marketing_email, user.marketing_sms = data.marketing_email, data.marketing_sms
    audit_service.record(db, "account.preferences", user_id=user.id, entity_type="user", entity_id=user.id,
                         new_values={"marketing_email": data.marketing_email, "marketing_sms": data.marketing_sms})
    db.commit()
    return preferences(user)


# ------------------------------------------------------------------ campaigns (promotional offers)
def _audience(db: Session, audience: str, plan_id: int | None):
    now = utcnow()
    member = exists().where(CustomerMembership.user_id == User.id, CustomerMembership.status == "active",
                            CustomerMembership.starts_at <= now, CustomerMembership.ends_at > now,
                            *([CustomerMembership.plan_id == plan_id] if audience == "plan" else []))
    stmt = select(User).join(Role, Role.id == User.role_id).where(Role.code == RoleCode.CUSTOMER, User.is_active.is_(True),
                                                                   User.deleted_at.is_(None))
    if audience in ("members", "plan"):
        stmt = stmt.where(member)
    elif audience == "non_members":
        stmt = stmt.where(~member)
    return stmt


def audience_preview(db: Session, audience: str, plan_id: int | None) -> dict:
    if audience == "plan" and (plan_id is None or db.get(MembershipPlan, plan_id) is None):
        raise FieldErrors({"plan_id": "Choose a plan"})
    sub = _audience(db, audience, plan_id).with_only_columns(User.id, User.marketing_email, User.marketing_sms, User.phone).subquery()
    # SUM over a Boolean column would come back typed as Boolean (6 → True → 1), so count with CASE
    total, em, sm = db.execute(select(func.count(), func.coalesce(func.sum(case((sub.c.marketing_email.is_(True), 1), else_=0)), 0),
                                      func.coalesce(func.sum(case((and_(sub.c.marketing_sms.is_(True), sub.c.phone.isnot(None)), 1), else_=0)), 0))).one()
    return {"customers": total, "email_opt_in": int(em), "sms_opt_in": int(sm),
            "email_enabled": bool(get_setting(db, "notifications", "email_enabled")),
            "sms_enabled": bool(get_setting(db, "notifications", "sms_enabled"))}


def send_campaign(db: Session, data, actor: User) -> dict:
    if data.audience == "plan" and (data.plan_id is None or db.get(MembershipPlan, data.plan_id) is None):
        raise FieldErrors({"plan_id": "Choose a plan"})
    c = Campaign(title=data.title.strip(), body=data.body.strip(), link=data.link, audience=data.audience,
                 plan_id=data.plan_id if data.audience == "plan" else None, channels=sorted(set(data.channels)), created_by=actor.id)
    db.add(c)
    db.flush()
    email_on = "email" in c.channels and get_setting(db, "notifications", "email_enabled")
    sms_on = "sms" in c.channels and get_setting(db, "notifications", "sms_enabled")
    url = site_url(c.link)
    text = c.body + (f"\n\n{url}" if url else "")
    html = email_html(db, c.title, text, promotional=True) if email_on else None
    counts = {"in_app": 0, "email": 0, "sms": 0}
    for u in db.execute(_audience(db, c.audience, c.plan_id)).scalars():
        if "in_app" in c.channels:
            db.add(Notification(user_id=u.id, event="promotion", title=c.title, body=c.body, link=c.link, campaign_id=c.id))
            counts["in_app"] += 1
        if email_on and u.marketing_email and u.email:
            db.add(NotificationOutbox(channel="email", event="promotion", user_id=u.id, campaign_id=c.id, recipient=u.email,
                                      subject=c.title, body=text + "\n\nTo stop offer emails, visit " + site_url("/account/notifications"),
                                      html=html))
            counts["email"] += 1
        if sms_on and u.marketing_sms and u.phone:
            db.add(NotificationOutbox(channel="sms", event="promotion", user_id=u.id, campaign_id=c.id, recipient=u.phone,
                                      body=f"{store_name(db)}: {c.title}. {c.body}"[:300] + (f" {url}" if url else "") + " Reply STOP to opt out",
                                      provider_template_id=data.sms_template_id, variables={"title": c.title, "link": url or ""}))
            counts["sms"] += 1
    c.counts, c.sent_at = counts, utcnow()
    audit_service.record(db, "campaign.sent", user_id=actor.id, entity_type="campaign", entity_id=c.id, new_values={"title": c.title, **counts})
    db.commit()
    return campaign_out(db, c)


def campaign_out(db: Session, c: Campaign) -> dict:
    plan = db.get(MembershipPlan, c.plan_id) if c.plan_id else None
    status = dict(db.execute(select(NotificationOutbox.status, func.count()).where(NotificationOutbox.campaign_id == c.id)
                             .group_by(NotificationOutbox.status)).all())
    read = db.execute(select(func.count()).select_from(Notification).where(Notification.campaign_id == c.id, Notification.read_at.isnot(None))).scalar_one()
    return {"id": c.id, "title": c.title, "body": c.body, "link": c.link, "audience": c.audience, "plan": plan.name if plan else None,
            "channels": c.channels, "counts": c.counts, "delivery": status, "read": read, "sent_at": c.sent_at.isoformat() if c.sent_at else None}


def list_campaigns(db: Session, params: PageParams) -> dict:
    return paginate(db, select(Campaign).order_by(Campaign.id.desc()), params, lambda c: campaign_out(db, c))


# ------------------------------------------------------------------ delivery log
def outbox_out(o: NotificationOutbox) -> dict:
    return {"id": o.id, "channel": o.channel, "event": o.event, "event_label": EVENTS[o.event]["label"] if o.event in EVENTS else "Offer",
            "recipient": o.recipient, "subject": o.subject, "body": o.body, "status": o.status, "attempts": o.attempts,
            "last_error": o.last_error, "provider": o.provider, "created_at": o.created_at.isoformat(),
            "sent_at": o.sent_at.isoformat() if o.sent_at else None, "next_attempt_at": o.next_attempt_at.isoformat() if o.status == "queued" else None}


def list_outbox(db: Session, params: PageParams, *, status=None, channel=None, q=None) -> dict:
    stmt = select(NotificationOutbox)
    if status:
        stmt = stmt.where(NotificationOutbox.status == status)
    if channel:
        stmt = stmt.where(NotificationOutbox.channel == channel)
    if q:
        t = like_term(q)
        stmt = stmt.where(or_(NotificationOutbox.recipient.like(t), NotificationOutbox.subject.like(t), NotificationOutbox.event.like(t)))
    page = paginate(db, stmt.order_by(NotificationOutbox.id.desc()), params, outbox_out)
    page["summary"] = dict(db.execute(select(NotificationOutbox.status, func.count()).group_by(NotificationOutbox.status)).all())
    return page


def retry(db: Session, outbox_id: int, actor: User) -> dict:
    o = db.get(NotificationOutbox, outbox_id)
    if o is None:
        raise NotFound("Message not found")
    if o.status not in ("failed", "skipped"):
        raise AppError("Only failed or skipped messages can be retried", "not_retryable", 409)
    o.status, o.attempts, o.next_attempt_at, o.last_error = "queued", 0, utcnow(), None
    audit_service.record(db, "notification.retry", user_id=actor.id, entity_type="notification_outbox", entity_id=o.id)
    db.commit()
    _deliver(db, o.id)
    db.refresh(o)
    return outbox_out(o)


# ------------------------------------------------------------------ helpers used by the business services
def money(v) -> str:
    from app.services.invoice_pdf import inr  # noqa: PLC0415
    return inr(v)


def order_event(db: Session, event: str, order, **ctx) -> None:
    notify(db, event, db.get(User, order.user_id), {"order_number": order.order_number, **ctx}, f"/account/orders/{order.id}")

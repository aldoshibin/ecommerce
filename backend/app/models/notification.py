"""Notifications: in-app messages, the email/SMS outbox, editable templates and promotional campaigns.

Business code never talks to an email or SMS provider directly: it records an in-app notification and
queues outbox rows in the same transaction as the event (so nothing is sent for work that rolls back).
`python -m app.jobs.notifications` delivers the queue with retries.
"""
from datetime import datetime

from sqlalchemy import JSON, Boolean, DateTime, ForeignKey, Index, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, BigIntPK, IdMixin, TimestampMixin, utcnow

CHANNELS = ("in_app", "email", "sms")
OUTBOX_STATUSES = ("queued", "sent", "failed", "skipped")


class NotificationTemplate(IdMixin, TimestampMixin, Base):
    """What is sent for an event on a channel. Switching a template off switches that channel off for the event."""
    __tablename__ = "notification_templates"
    __table_args__ = (UniqueConstraint("event", "channel", name="uq_template_event_channel"),)
    event: Mapped[str] = mapped_column(String(40), nullable=False)
    channel: Mapped[str] = mapped_column(String(10), nullable=False)
    subject: Mapped[str | None] = mapped_column(String(200))           # email subject / in-app title
    body: Mapped[str] = mapped_column(Text, nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    provider_template_id: Mapped[str | None] = mapped_column(String(60))  # SMS: DLT / provider template id
    updated_by: Mapped[int | None] = mapped_column(BigIntPK, ForeignKey("users.id", ondelete="SET NULL"))


class Notification(IdMixin, Base):
    """An in-app notification for one customer."""
    __tablename__ = "notifications"
    __table_args__ = (Index("ix_notifications_user_read", "user_id", "read_at", "id"),)
    user_id: Mapped[int] = mapped_column(BigIntPK, ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    event: Mapped[str] = mapped_column(String(40), nullable=False)
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    body: Mapped[str] = mapped_column(String(1000), nullable=False)
    link: Mapped[str | None] = mapped_column(String(255))
    campaign_id: Mapped[int | None] = mapped_column(BigIntPK, ForeignKey("campaigns.id", ondelete="SET NULL"))
    read_at: Mapped[datetime | None] = mapped_column(DateTime)
    created_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=utcnow)


class NotificationOutbox(IdMixin, Base):
    """One email or SMS to deliver (or already delivered)."""
    __tablename__ = "notification_outbox"
    __table_args__ = (Index("ix_outbox_status_next", "status", "next_attempt_at"), Index("ix_outbox_user", "user_id", "id"),
                      Index("ix_outbox_created", "created_at"))
    channel: Mapped[str] = mapped_column(String(10), nullable=False)
    event: Mapped[str] = mapped_column(String(40), nullable=False)
    user_id: Mapped[int | None] = mapped_column(BigIntPK, ForeignKey("users.id", ondelete="SET NULL"))
    campaign_id: Mapped[int | None] = mapped_column(BigIntPK, ForeignKey("campaigns.id", ondelete="SET NULL"))
    recipient: Mapped[str] = mapped_column(String(255), nullable=False)
    subject: Mapped[str | None] = mapped_column(String(200))
    body: Mapped[str] = mapped_column(Text, nullable=False)
    html: Mapped[str | None] = mapped_column(Text)
    provider_template_id: Mapped[str | None] = mapped_column(String(60))
    variables: Mapped[dict | None] = mapped_column(JSON)           # for template-based SMS providers
    status: Mapped[str] = mapped_column(String(10), nullable=False, default="queued")
    attempts: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    last_error: Mapped[str | None] = mapped_column(String(500))
    next_attempt_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=utcnow)
    provider: Mapped[str | None] = mapped_column(String(20))
    provider_ref: Mapped[str | None] = mapped_column(String(120))
    sent_at: Mapped[datetime | None] = mapped_column(DateTime)
    created_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=utcnow)


class Campaign(IdMixin, TimestampMixin, Base):
    """A promotional message sent by staff. Email/SMS only reach customers who opted in to offers."""
    __tablename__ = "campaigns"
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    body: Mapped[str] = mapped_column(String(1000), nullable=False)
    link: Mapped[str | None] = mapped_column(String(255))
    audience: Mapped[str] = mapped_column(String(20), nullable=False)        # all | members | non_members | plan
    plan_id: Mapped[int | None] = mapped_column(BigIntPK, ForeignKey("membership_plans.id", ondelete="SET NULL"))
    channels: Mapped[list] = mapped_column(JSON, nullable=False)
    counts: Mapped[dict | None] = mapped_column(JSON)                         # {"in_app": n, "email": n, "sms": n}
    sent_at: Mapped[datetime | None] = mapped_column(DateTime)
    created_by: Mapped[int | None] = mapped_column(BigIntPK, ForeignKey("users.id", ondelete="SET NULL"))

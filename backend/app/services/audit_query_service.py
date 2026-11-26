from datetime import date, datetime, time, timedelta

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.models.system import AuditLog
from app.models.user import User
from app.schemas.common import PageParams, like_term
from app.schemas.user_admin import AuditLogOut


def list_audit_logs(db: Session, params: PageParams, action: str | None, entity_type: str | None,
                    entity_id: str | None, actor_id: int | None, q: str | None,
                    date_from: date | None, date_to: date | None) -> dict:
    stmt = select(AuditLog, User).outerjoin(User, User.id == AuditLog.user_id)
    if action:
        # "staff." matches a whole module, "staff.created" an exact action
        stmt = stmt.where(AuditLog.action.like(like_term(action)[1:]) if action.endswith(".") else AuditLog.action == action)
    if entity_type:
        stmt = stmt.where(AuditLog.entity_type == entity_type)
    if entity_id:
        stmt = stmt.where(AuditLog.entity_id == entity_id)
    if actor_id:
        stmt = stmt.where(AuditLog.user_id == actor_id)
    if q:
        t = like_term(q)
        stmt = stmt.where(or_(User.email.like(t), User.full_name.like(t), AuditLog.ip_address.like(t)))
    if date_from:
        stmt = stmt.where(AuditLog.created_at >= datetime.combine(date_from, time.min))
    if date_to:
        stmt = stmt.where(AuditLog.created_at < datetime.combine(date_to + timedelta(days=1), time.min))

    total = db.execute(select(func.count()).select_from(stmt.subquery())).scalar_one()
    rows = db.execute(
        stmt.order_by(AuditLog.created_at.desc(), AuditLog.id.desc())
        .limit(params.page_size).offset((params.page - 1) * params.page_size)
    ).all()
    items = [
        AuditLogOut(id=log.id, action=log.action, entity_type=log.entity_type, entity_id=log.entity_id,
                    old_values=log.old_values, new_values=log.new_values, ip_address=log.ip_address,
                    user_agent=log.user_agent, created_at=log.created_at, actor_id=log.user_id,
                    actor_name=u.full_name if u else None, actor_email=u.email if u else None)
        for log, u in rows
    ]
    return {"items": items, "total": total, "page": params.page, "page_size": params.page_size,
            "pages": (total + params.page_size - 1) // params.page_size if total else 0}


def distinct_actions(db: Session) -> list[str]:
    return [a for (a,) in db.execute(select(AuditLog.action).distinct().order_by(AuditLog.action)).all()]

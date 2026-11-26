from datetime import date, datetime, time, timedelta

from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app.core.deps import ClientInfo
from app.core.exceptions import NotFound
from app.core.permissions import RoleCode
from app.models.user import Role, User, UserAddress
from app.schemas.common import PageParams, like_term, paginate
from app.schemas.user_admin import CustomerDetail, CustomerOut
from app.services import audit_service
from app.services.auth_service import revoke_all_sessions

SORTS = {
    "name": User.full_name.asc(),
    "-name": User.full_name.desc(),
    "created": User.created_at.asc(),
    "-created": User.created_at.desc(),
    "-last_login": User.last_login_at.desc(),
}


def _out(u: User) -> CustomerOut:
    return CustomerOut(id=u.id, full_name=u.full_name, email=u.email, phone=u.phone, is_active=u.is_active,
                       is_email_verified=u.is_email_verified, is_phone_verified=u.is_phone_verified,
                       last_login_at=u.last_login_at, created_at=u.created_at)


def _customers():
    return select(User).join(Role).where(Role.code == RoleCode.CUSTOMER, User.deleted_at.is_(None))


def list_customers(db: Session, params: PageParams, q: str | None, status: str | None,
                   joined_from: date | None, joined_to: date | None, sort: str) -> dict:
    stmt = _customers()
    if q:
        t = like_term(q)
        stmt = stmt.where(or_(User.full_name.like(t), User.email.like(t), User.phone.like(t)))
    if status in ("active", "inactive"):
        stmt = stmt.where(User.is_active.is_(status == "active"))
    if joined_from:
        stmt = stmt.where(User.created_at >= datetime.combine(joined_from, time.min))
    if joined_to:
        stmt = stmt.where(User.created_at < datetime.combine(joined_to + timedelta(days=1), time.min))
    stmt = stmt.order_by(SORTS.get(sort, SORTS["-created"]), User.id.desc())
    return paginate(db, stmt, params, _out)


def get_customer(db: Session, user_id: int) -> User:
    u = db.execute(_customers().where(User.id == user_id)).scalar_one_or_none()
    if u is None:
        raise NotFound("Customer not found")
    return u


def customer_detail(db: Session, user_id: int) -> CustomerDetail:
    u = get_customer(db, user_id)
    addresses = db.execute(
        select(UserAddress).where(UserAddress.user_id == u.id, UserAddress.deleted_at.is_(None))
        .order_by(UserAddress.is_default.desc(), UserAddress.id)
    ).scalars().all()
    return CustomerDetail(**_out(u).model_dump(), gstin=u.gstin, addresses=addresses)


def set_status(db: Session, user_id: int, is_active: bool, reason: str | None, actor: User, client: ClientInfo) -> User:
    u = get_customer(db, user_id)
    if u.is_active != is_active:
        u.is_active = is_active
        if not is_active:
            revoke_all_sessions(db, u)  # blocked customers are signed out everywhere immediately
        audit_service.record(db, "customer.activated" if is_active else "customer.deactivated", user_id=actor.id,
                             entity_type="user", entity_id=u.id, new_values={"reason": reason} if reason else None,
                             client=client)
    db.flush()
    return u

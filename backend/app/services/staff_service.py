from datetime import datetime

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.core.deps import ClientInfo
from app.core.exceptions import AppError, Conflict, FieldErrors, Forbidden, NotFound
from app.core.permissions import RoleCode
from app.core.security import hash_password
from app.models.base import utcnow
from app.models.user import Role, User
from app.schemas.common import PageParams, like_term, paginate
from app.schemas.user_admin import StaffCreate, StaffOut, StaffUpdate
from app.services import audit_service
from app.services.auth_service import revoke_all_sessions

SORTS = {
    "name": User.full_name.asc(),
    "-name": User.full_name.desc(),
    "created": User.created_at.asc(),
    "-created": User.created_at.desc(),
    "-last_login": User.last_login_at.desc(),
}


def _role(db: Session, code: str) -> Role:
    role = db.execute(select(Role).where(Role.code == code)).scalar_one_or_none()
    if role is None or role.code == RoleCode.CUSTOMER:
        raise FieldErrors({"role": "Choose one of the staff roles"})
    return role


def _staff_query():
    return select(User).join(Role).where(Role.code != RoleCode.CUSTOMER, User.deleted_at.is_(None))


def list_staff(db: Session, params: PageParams, q: str | None, role: str | None, status: str | None, sort: str) -> dict:
    stmt = _staff_query()
    if q:
        t = like_term(q)
        stmt = stmt.where(or_(User.full_name.like(t), User.email.like(t), User.phone.like(t)))
    if role and role != RoleCode.CUSTOMER:
        stmt = stmt.where(Role.code == role)
    if status in ("active", "inactive"):
        stmt = stmt.where(User.is_active.is_(status == "active"))
    stmt = stmt.order_by(SORTS.get(sort, SORTS["-created"]), User.id.desc())
    return paginate(db, stmt, params, StaffOut.of)


def get_staff(db: Session, user_id: int) -> User:
    u = db.execute(_staff_query().where(User.id == user_id)).scalar_one_or_none()
    if u is None:
        raise NotFound("Staff member not found")
    return u


def _active_super_admins(db: Session) -> int:
    return db.execute(
        select(func.count()).select_from(User).join(Role)
        .where(Role.code == RoleCode.SUPER_ADMIN, User.is_active.is_(True), User.deleted_at.is_(None))
    ).scalar_one()


def _guard_super_admin_target(actor: User, role_code: str) -> None:
    # An Admin who has been delegated admins.manage may manage Admins, never Super Admins.
    if role_code == RoleCode.SUPER_ADMIN and actor.role_code != RoleCode.SUPER_ADMIN:
        raise Forbidden("Only a Super Admin can manage Super Admin accounts")


def create_staff(db: Session, data: StaffCreate, actor: User, client: ClientInfo) -> User:
    _guard_super_admin_target(actor, data.role)
    if db.execute(select(User.id).where(User.email == data.email)).first():
        raise Conflict("An account with this email already exists", "email_taken")
    if data.phone and db.execute(select(User.id).where(User.phone == data.phone)).first():
        raise Conflict("An account with this phone number already exists", "phone_taken")
    role = _role(db, data.role)
    user = User(role_id=role.id, full_name=data.full_name, email=data.email, phone=data.phone,
                password_hash=hash_password(data.password), is_email_verified=True)
    user.role = role
    db.add(user)
    db.flush()
    audit_service.record(db, "staff.created", user_id=actor.id, entity_type="user", entity_id=user.id,
                         new_values={"email": user.email, "role": data.role}, client=client)
    return user


def update_staff(db: Session, user_id: int, data: StaffUpdate, actor: User, client: ClientInfo) -> User:
    user = get_staff(db, user_id)
    _guard_super_admin_target(actor, user.role_code)
    changes = data.model_dump(exclude_unset=True)
    if "role" in changes and changes["role"] is not None:
        _guard_super_admin_target(actor, changes["role"])

    if user.id == actor.id and (changes.get("is_active") is False or changes.get("role") not in (None, user.role_code)):
        raise AppError("You cannot deactivate or change the role of your own account", "self_lockout")

    losing_super = user.role_code == RoleCode.SUPER_ADMIN and user.is_active and (
        changes.get("is_active") is False or changes.get("role") not in (None, RoleCode.SUPER_ADMIN)
    )
    if losing_super and _active_super_admins(db) <= 1:
        raise AppError("At least one active Super Admin must remain", "last_super_admin")

    if "phone" in changes and changes["phone"] and changes["phone"] != user.phone:
        if db.execute(select(User.id).where(User.phone == changes["phone"], User.id != user.id)).first():
            raise Conflict("An account with this phone number already exists", "phone_taken")

    old = {"full_name": user.full_name, "phone": user.phone, "role": user.role_code, "is_active": user.is_active}
    if changes.get("full_name"):
        user.full_name = changes["full_name"]
    if "phone" in changes:
        user.phone = changes["phone"]
    revoke = False
    if changes.get("role") and changes["role"] != user.role_code:
        role = _role(db, changes["role"])
        user.role_id, user.role = role.id, role
        revoke = True
    if changes.get("is_active") is not None and changes["is_active"] != user.is_active:
        user.is_active = changes["is_active"]
        revoke = revoke or not user.is_active
    if revoke:
        revoke_all_sessions(db, user)  # new role/deactivation takes effect on every device now
    new = {"full_name": user.full_name, "phone": user.phone, "role": user.role_code, "is_active": user.is_active}
    diff_old = {k: v for k, v in old.items() if new[k] != v}
    if diff_old:
        audit_service.record(db, "staff.updated", user_id=actor.id, entity_type="user", entity_id=user.id,
                             old_values=diff_old, new_values={k: new[k] for k in diff_old}, client=client)
    db.flush()
    return user


def reset_password(db: Session, user_id: int, new_password: str, actor: User, client: ClientInfo) -> None:
    user = get_staff(db, user_id)
    _guard_super_admin_target(actor, user.role_code)
    user.password_hash = hash_password(new_password)
    revoke_all_sessions(db, user)
    audit_service.record(db, "staff.password_reset", user_id=actor.id, entity_type="user", entity_id=user.id, client=client)


def delete_staff(db: Session, user_id: int, actor: User, client: ClientInfo) -> None:
    user = get_staff(db, user_id)
    _guard_super_admin_target(actor, user.role_code)
    if user.id == actor.id:
        raise AppError("You cannot delete your own account", "self_lockout")
    if user.role_code == RoleCode.SUPER_ADMIN and user.is_active and _active_super_admins(db) <= 1:
        raise AppError("At least one active Super Admin must remain", "last_super_admin")
    # Soft delete; free the unique email/phone so they can be reused, keep the row for history.
    stamp = utcnow()
    audit_service.record(db, "staff.deleted", user_id=actor.id, entity_type="user", entity_id=user.id,
                         old_values={"email": user.email, "role": user.role_code}, client=client)
    user.deleted_at = stamp
    user.is_active = False
    user.email = f"deleted+{user.id}.{int(datetime.timestamp(stamp))}@invalid.local"
    user.phone = None
    revoke_all_sessions(db, user)

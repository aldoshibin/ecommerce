import re

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.deps import ClientInfo
from app.core.exceptions import AppError, Conflict, FieldErrors, NotFound
from app.core.permissions import RoleCode
from app.models.user import Permission, Role, User
from app.schemas.role import RoleCreate, RoleUpdate
from app.services import audit_service


def list_roles(db: Session) -> list[dict]:
    counts = dict(db.execute(
        select(User.role_id, func.count()).where(User.deleted_at.is_(None)).group_by(User.role_id)).all())
    return [role_out(r, counts.get(r.id, 0)) for r in db.execute(select(Role).order_by(Role.is_system.desc(), Role.id)).scalars()]


def role_out(role: Role, user_count: int | None = None) -> dict:
    return {"id": role.id, "code": role.code, "name": role.name, "description": role.description,
            "is_system": role.is_system, "permissions": role.permissions,
            "user_count": user_count if user_count is not None else 0,
            "locked": role.code in (RoleCode.SUPER_ADMIN, RoleCode.CUSTOMER)}


def staff_role_options(db: Session) -> list[dict]:
    """Roles a staff member can be given (everything except Customer)."""
    rows = db.execute(select(Role).where(Role.code != RoleCode.CUSTOMER).order_by(Role.is_system.desc(), Role.name)).scalars()
    return [{"code": r.code, "name": r.name, "is_system": r.is_system} for r in rows]


def _code_for(db: Session, name: str) -> str:
    base = re.sub(r"[^a-z0-9]+", "_", name.lower()).strip("_")[:40] or "role"
    if base in RoleCode.SYSTEM:
        base = f"{base}_role"
    code, n = base, 2
    while db.execute(select(Role.id).where(Role.code == code)).first():
        code, n = f"{base}_{n}", n + 1
    return code


def _name_taken(db: Session, name: str, exclude: int | None = None) -> bool:
    stmt = select(Role.id).where(func.lower(Role.name) == name.lower())
    if exclude:
        stmt = stmt.where(Role.id != exclude)
    return db.execute(stmt).first() is not None


def _permissions(db: Session, codes: list[str]) -> list[Permission]:
    wanted = set(codes)
    perms = list(db.execute(select(Permission).where(Permission.code.in_(wanted))).scalars()) if wanted else []
    unknown = wanted - {p.code for p in perms}
    if unknown:
        raise AppError(f"Unknown permissions: {', '.join(sorted(unknown))}", "unknown_permission", 422)
    return perms


def create_role(db: Session, data: RoleCreate, actor: User, client: ClientInfo) -> Role:
    if _name_taken(db, data.name):
        raise FieldErrors({"name": "A role with this name already exists"})
    role = Role(code=_code_for(db, data.name), name=data.name, description=data.description, is_system=False)
    role.permissions = _permissions(db, data.permission_codes)
    db.add(role)
    db.flush()
    audit_service.record(db, "roles.created", user_id=actor.id, entity_type="role", entity_id=role.id,
                         new_values={"name": role.name, "code": role.code,
                                     "permissions": sorted(p.code for p in role.permissions)}, client=client)
    return role


def _editable_custom(db: Session, role_id: int) -> Role:
    role = db.get(Role, role_id)
    if role is None:
        raise NotFound("Role not found")
    if role.is_system:
        raise AppError("Built-in roles can't be renamed or deleted", "role_locked", 400)
    return role


def update_role(db: Session, role_id: int, data: RoleUpdate, actor: User, client: ClientInfo) -> Role:
    role = _editable_custom(db, role_id)
    changes = data.model_dump(exclude_unset=True)
    if changes.get("name") and _name_taken(db, changes["name"], exclude=role.id):
        raise FieldErrors({"name": "A role with this name already exists"})
    old = {"name": role.name, "description": role.description}
    if changes.get("name"):
        role.name = changes["name"]
    if "description" in changes:
        role.description = changes["description"] or None
    new = {"name": role.name, "description": role.description}
    if old != new:
        audit_service.record(db, "roles.updated", user_id=actor.id, entity_type="role", entity_id=role.id,
                             old_values=old, new_values=new, client=client)
    db.flush()
    return role


def delete_role(db: Session, role_id: int, actor: User, client: ClientInfo) -> None:
    role = _editable_custom(db, role_id)
    active = db.execute(select(func.count()).select_from(User)
                        .where(User.role_id == role.id, User.deleted_at.is_(None))).scalar_one()
    if active:
        raise Conflict(f"{active} staff member{'s' if active != 1 else ''} still {'have' if active != 1 else 'has'} this role. "
                       "Give them another role first.", "role_in_use")
    if db.execute(select(User.id).where(User.role_id == role.id).limit(1)).first():
        raise Conflict("Staff accounts removed earlier still point to this role, so it can't be deleted. "
                       "Rename it or untick all its permissions instead.", "role_in_history")
    audit_service.record(db, "roles.deleted", user_id=actor.id, entity_type="role", entity_id=role.id,
                         old_values={"name": role.name, "code": role.code,
                                     "permissions": sorted(p.code for p in role.permissions)}, client=client)
    db.delete(role)
    db.flush()


def list_permissions(db: Session) -> list[Permission]:
    return list(db.execute(select(Permission).order_by(Permission.module, Permission.code)).scalars())


def set_role_permissions(db: Session, role_id: int, codes: list[str], actor: User, client: ClientInfo) -> Role:
    role = db.get(Role, role_id)
    if role is None:
        raise NotFound("Role not found")
    if role.code == RoleCode.SUPER_ADMIN:
        raise AppError("Super Admin permissions cannot be changed", "role_locked", 400)
    if role.code == RoleCode.CUSTOMER and codes:
        raise AppError("Customers cannot be given admin permissions", "role_locked", 400)

    wanted = set(codes)
    perms = _permissions(db, codes)

    old = sorted(p.code for p in role.permissions)
    role.permissions = perms
    audit_service.record(
        db,
        "roles.permissions_updated",
        user_id=actor.id,
        entity_type="role",
        entity_id=role.id,
        old_values={"permissions": old},
        new_values={"permissions": sorted(wanted)},
        client=client,
    )
    db.flush()
    return role

from fastapi import APIRouter, Depends, Response
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.deps import ClientInfo, get_client_info, require_any_permission, require_permissions, require_staff
from app.models.user import User
from app.schemas.role import PermissionOut, RoleCreate, RoleOption, RoleOut, RolePermissionsUpdate, RoleUpdate
from app.services import role_service

router = APIRouter(prefix="/admin", tags=["Admin · Roles & Permissions"])


@router.get("/roles", response_model=list[RoleOut])
def list_roles(_: User = Depends(require_permissions("roles.manage")), db: Session = Depends(get_db)):
    return role_service.list_roles(db)


@router.get("/roles/options", response_model=list[RoleOption])
def staff_role_options(_: User = Depends(require_any_permission("admins.manage", "roles.manage")), db: Session = Depends(get_db)):
    """Roles that staff can be given — used by the Staff screen (needs admins.manage, not roles.manage)."""
    return role_service.staff_role_options(db)


@router.post("/roles", response_model=RoleOut, status_code=201)
def create_role(data: RoleCreate, actor: User = Depends(require_permissions("roles.manage")),
                db: Session = Depends(get_db), client: ClientInfo = Depends(get_client_info)):
    role = role_service.create_role(db, data, actor, client)
    db.commit()
    db.refresh(role)
    return role_service.role_out(role, 0)


@router.patch("/roles/{role_id}", response_model=RoleOut)
def update_role(role_id: int, data: RoleUpdate, actor: User = Depends(require_permissions("roles.manage")),
                db: Session = Depends(get_db), client: ClientInfo = Depends(get_client_info)):
    role_service.update_role(db, role_id, data, actor, client)
    db.commit()
    return next(r for r in role_service.list_roles(db) if r["id"] == role_id)


@router.delete("/roles/{role_id}", status_code=204)
def delete_role(role_id: int, actor: User = Depends(require_permissions("roles.manage")),
                db: Session = Depends(get_db), client: ClientInfo = Depends(get_client_info)):
    role_service.delete_role(db, role_id, actor, client)
    db.commit()
    return Response(status_code=204)


@router.get("/permissions", response_model=list[PermissionOut])
def list_permissions(_: User = Depends(require_permissions("roles.manage")), db: Session = Depends(get_db)):
    return role_service.list_permissions(db)


@router.put("/roles/{role_id}/permissions", response_model=RoleOut)
def update_role_permissions(
    role_id: int,
    data: RolePermissionsUpdate,
    actor: User = Depends(require_permissions("roles.manage")),
    db: Session = Depends(get_db),
    client: ClientInfo = Depends(get_client_info),
):
    role_service.set_role_permissions(db, role_id, data.permission_codes, actor, client)
    db.commit()
    return next(r for r in role_service.list_roles(db) if r["id"] == role_id)


@router.get("/ping")
def admin_ping(user: User = Depends(require_staff)):
    """Lightweight check used by the admin UI to confirm staff access."""
    return {"ok": True, "role": user.role_code}

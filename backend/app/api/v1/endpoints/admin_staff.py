from typing import Literal

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.deps import ClientInfo, get_client_info, require_permissions
from app.models.user import User
from app.schemas.auth import MessageResponse
from app.schemas.common import Page, PageParams
from app.schemas.user_admin import PasswordReset, StaffCreate, StaffOut, StaffUpdate
from app.services import staff_service

router = APIRouter(prefix="/admin/staff", tags=["Admin · Staff users"])
guard = require_permissions("admins.manage")


@router.get("", response_model=Page[StaffOut])
def list_staff(
    params: PageParams = Depends(),
    q: str | None = Query(None, max_length=100),
    role: str | None = Query(None, max_length=50),
    status_: Literal["active", "inactive"] | None = Query(None, alias="status"),
    sort: str = "-created",
    _: User = Depends(guard),
    db: Session = Depends(get_db),
):
    return staff_service.list_staff(db, params, q, role, status_, sort)


@router.post("", response_model=StaffOut, status_code=status.HTTP_201_CREATED)
def create_staff(data: StaffCreate, actor: User = Depends(guard), db: Session = Depends(get_db),
                 client: ClientInfo = Depends(get_client_info)):
    user = staff_service.create_staff(db, data, actor, client)
    db.commit()
    return StaffOut.of(user)


@router.get("/{user_id}", response_model=StaffOut)
def get_staff(user_id: int, _: User = Depends(guard), db: Session = Depends(get_db)):
    return StaffOut.of(staff_service.get_staff(db, user_id))


@router.patch("/{user_id}", response_model=StaffOut)
def update_staff(user_id: int, data: StaffUpdate, actor: User = Depends(guard), db: Session = Depends(get_db),
                 client: ClientInfo = Depends(get_client_info)):
    user = staff_service.update_staff(db, user_id, data, actor, client)
    db.commit()
    return StaffOut.of(user)


@router.post("/{user_id}/reset-password", response_model=MessageResponse)
def reset_password(user_id: int, data: PasswordReset, actor: User = Depends(guard), db: Session = Depends(get_db),
                   client: ClientInfo = Depends(get_client_info)):
    staff_service.reset_password(db, user_id, data.new_password, actor, client)
    db.commit()
    return MessageResponse(message="Password reset. The user has been signed out of all devices.")


@router.delete("/{user_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_staff(user_id: int, actor: User = Depends(guard), db: Session = Depends(get_db),
                 client: ClientInfo = Depends(get_client_info)):
    staff_service.delete_staff(db, user_id, actor, client)
    db.commit()

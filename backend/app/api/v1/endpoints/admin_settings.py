from fastapi import APIRouter, Body, Depends, File, UploadFile
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.deps import ClientInfo, get_client_info, require_permissions
from app.models.user import User
from app.services import settings_service, storage_service

router = APIRouter(prefix="/admin/settings", tags=["Admin · Settings"])
guard = require_permissions("settings.manage")


@router.get("")
def list_settings(_: User = Depends(guard), db: Session = Depends(get_db)):
    """Every setting grouped, with labels, types and limits so the UI can render the forms."""
    return settings_service.admin_settings(db)


@router.put("/{group}")
def update_group(group: str, values: dict = Body(..., examples=[{"name": "My Store Pvt Ltd", "state_code": "29"}]),
                 actor: User = Depends(guard), db: Session = Depends(get_db),
                 client: ClientInfo = Depends(get_client_info)):
    settings_service.update_group(db, group, values, actor, client)
    db.commit()
    return next(g for g in settings_service.admin_settings(db) if g["group"] == group)


@router.post("/company/logo")
async def upload_logo(file: UploadFile = File(...), actor: User = Depends(guard), db: Session = Depends(get_db),
                      client: ClientInfo = Depends(get_client_info)):
    path = await storage_service.save_image(file, "branding")
    old = settings_service.get_setting(db, "company", "logo_url")
    try:
        settings_service.set_value(db, "company", "logo_url", path, actor, client, "settings.logo_updated")
        db.commit()
    except Exception:
        storage_service.delete_public_path(path)
        raise
    storage_service.delete_public_path(old)
    return {"logo_url": path}


@router.delete("/company/logo")
def remove_logo(actor: User = Depends(guard), db: Session = Depends(get_db),
                client: ClientInfo = Depends(get_client_info)):
    old = settings_service.get_setting(db, "company", "logo_url")
    settings_service.set_value(db, "company", "logo_url", "", actor, client, "settings.logo_removed")
    db.commit()
    storage_service.delete_public_path(old)
    return {"logo_url": ""}

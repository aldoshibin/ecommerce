from fastapi import APIRouter, Depends
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.services.settings_service import get_public_settings

router = APIRouter(tags=["System"])


@router.get("/health")
def health(db: Session = Depends(get_db)):
    db.execute(text("SELECT 1"))
    return {"status": "ok", "database": "ok"}


@router.get("/settings/public")
def public_settings(db: Session = Depends(get_db)):
    """Non-sensitive settings the storefront needs (company name, currency, popup flags...)."""
    return get_public_settings(db)

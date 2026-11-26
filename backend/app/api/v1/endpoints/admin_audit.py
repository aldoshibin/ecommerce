from datetime import date

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.deps import require_permissions
from app.core.exceptions import AppError
from app.models.user import User
from app.schemas.common import Page, PageParams
from app.schemas.user_admin import AuditLogOut
from app.services import audit_query_service

router = APIRouter(prefix="/admin/audit-logs", tags=["Admin · Audit log"])
guard = require_permissions("audit.view")


@router.get("", response_model=Page[AuditLogOut])
def list_logs(
    params: PageParams = Depends(),
    action: str | None = Query(None, max_length=100),
    entity_type: str | None = Query(None, max_length=50),
    entity_id: str | None = Query(None, max_length=64),
    actor_id: int | None = None,
    q: str | None = Query(None, max_length=100),
    date_from: date | None = None,
    date_to: date | None = None,
    _: User = Depends(guard),
    db: Session = Depends(get_db),
):
    if date_from and date_to and date_from > date_to:
        raise AppError("'From' date must be on or before 'to' date", "invalid_range", 422)
    return audit_query_service.list_audit_logs(db, params, action, entity_type, entity_id, actor_id, q, date_from, date_to)


@router.get("/actions", response_model=list[str])
def list_actions(_: User = Depends(guard), db: Session = Depends(get_db)):
    return audit_query_service.distinct_actions(db)

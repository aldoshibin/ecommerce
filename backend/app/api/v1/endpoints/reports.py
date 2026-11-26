"""Admin dashboard figures and business reports (on screen, CSV, Excel, PDF)."""
from datetime import date
from typing import Literal

from fastapi import APIRouter, Depends, Request
from fastapi.responses import Response
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.deps import require_permissions, require_staff
from app.core.rate_limit import limiter
from app.models.user import User
from app.services import notification_service, report_export, report_service

router = APIRouter(prefix="/admin", tags=["Admin · Reports"])


@router.get("/dashboard")
def dashboard(user: User = Depends(require_staff), db: Session = Depends(get_db)):
    """Tiles are filtered by the viewer's permissions; purchase value and profit need `reports.profit`."""
    return report_service.dashboard(db, user)


@router.get("/reports")
def catalogue(user: User = Depends(require_permissions("reports.view"))):
    return {"reports": report_service.catalogue(user), "can_view_profit": report_service.can_profit(user)}


@router.get("/reports/{key}")
def run(key: str, date_from: date | None = None, date_to: date | None = None, group: Literal["day", "month", "year"] = "day",
        user: User = Depends(require_permissions("reports.view")), db: Session = Depends(get_db)):
    return report_service.run(db, key, user, date_from, date_to, group)


@router.get("/reports/{key}/export")
@limiter.limit("30/minute")
def export(request: Request, key: str, format: Literal["csv", "xlsx", "pdf"] = "csv", date_from: date | None = None,
           date_to: date | None = None, group: Literal["day", "month", "year"] = "day",
           user: User = Depends(require_permissions("reports.view")), db: Session = Depends(get_db)):
    rep = report_service.run(db, key, user, date_from, date_to, group)
    body = report_export.export(rep, format, notification_service.store_name(db))
    return Response(body, media_type=report_export.MEDIA[format],
                    headers={"Content-Disposition": f'attachment; filename="{report_export.filename(rep, format)}"', "Cache-Control": "no-store"})

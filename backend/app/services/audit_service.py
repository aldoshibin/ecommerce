from sqlalchemy.orm import Session

from app.core.deps import ClientInfo
from app.models.system import AuditLog


def record(
    db: Session,
    action: str,
    *,
    user_id: int | None = None,
    entity_type: str | None = None,
    entity_id: int | str | None = None,
    old_values: dict | None = None,
    new_values: dict | None = None,
    client: ClientInfo | None = None,
) -> AuditLog:
    """Adds an audit row to the current transaction (committed together with the change it describes)."""
    log = AuditLog(
        user_id=user_id,
        action=action,
        entity_type=entity_type,
        entity_id=str(entity_id) if entity_id is not None else None,
        old_values=old_values,
        new_values=new_values,
        ip_address=client.ip if client else None,
        user_agent=client.user_agent if client else None,
    )
    db.add(log)
    return log

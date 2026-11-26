from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.deps import ClientInfo
from app.core.exceptions import AppError, FieldErrors
from app.core.settings_registry import GROUPS, REGISTRY, SETTINGS, cross_validate
from app.models.system import SystemSetting
from app.models.user import User
from app.services import audit_service


def get_setting(db: Session, group: str, key: str, default=None):
    row = db.execute(
        select(SystemSetting).where(SystemSetting.group == group, SystemSetting.key == key)
    ).scalar_one_or_none()
    if row is None:
        d = REGISTRY.get((group, key))
        return d.default if d is not None and default is None else default
    if row.value_type == "decimal" and row.value not in (None, ""):
        return Decimal(str(row.value))
    return row.value


def get_public_settings(db: Session) -> dict:
    public = {(s.group, s.key) for s in SETTINGS if s.public}
    out: dict[str, dict] = {}
    for r in db.execute(select(SystemSetting)).scalars():
        if (r.group, r.key) in public:
            out.setdefault(r.group, {})[r.key] = r.value
    return out


def _rows(db: Session) -> dict[tuple[str, str], SystemSetting]:
    return {(r.group, r.key): r for r in db.execute(select(SystemSetting)).scalars()}


def admin_settings(db: Session) -> list[dict]:
    """All settings grouped, with the metadata the admin UI needs to render each field."""
    rows = _rows(db)
    out = []
    for g, meta in GROUPS.items():
        items = []
        for s in (s for s in SETTINGS if s.group == g):
            row = rows.get((g, s.key))
            items.append({
                "key": s.key, "label": s.label, "description": s.description, "type": s.type,
                "value": row.value if row else s.default, "is_public": s.public, "required": s.required,
                "choices": [{"value": v, "label": lbl} for v, lbl in s.choices],
                "min": s.min, "max": s.max, "max_length": s.max_length,
            })
        out.append({"group": g, **meta, "settings": items})
    return out


def update_group(db: Session, group: str, values: dict, actor: User, client: ClientInfo) -> None:
    if group not in GROUPS:
        raise AppError("Unknown settings group", "not_found", 404)
    errors: dict[str, str] = {}
    clean: dict = {}
    for key, raw in values.items():
        d = REGISTRY.get((group, key))
        if d is None:
            errors[key] = "Unknown setting"
            continue
        if d.type == "image":
            continue  # images are set only through the upload endpoint
        try:
            clean[key] = d.validate(raw)
        except ValueError as e:
            errors[key] = str(e)

    rows = _rows(db)
    current = {k: (rows[(group, k)].value if (group, k) in rows else d.default)
               for (g, k), d in REGISTRY.items() if g == group}
    errors.update({k: v for k, v in cross_validate(group, {**current, **clean}).items() if k not in errors})
    if errors:
        raise SettingsValidationError(errors)

    old, new = {}, {}
    for key, value in clean.items():
        d = REGISTRY[(group, key)]
        row = rows.get((group, key))
        if row is None:
            row = SystemSetting(group=group, key=key, value_type=d.type, is_public=d.public, description=d.label)
            db.add(row)
        if row.value != value:
            old[key], new[key] = row.value, value
            row.value = value
    if new:
        audit_service.record(db, "settings.updated", user_id=actor.id, entity_type="settings", entity_id=group,
                             old_values=old, new_values=new, client=client)
    db.flush()


def set_value(db: Session, group: str, key: str, value, actor: User, client: ClientInfo, action: str) -> None:
    d = REGISTRY[(group, key)]
    row = db.execute(select(SystemSetting).where(SystemSetting.group == group, SystemSetting.key == key)).scalar_one_or_none()
    if row is None:
        row = SystemSetting(group=group, key=key, value_type=d.type, is_public=d.public, description=d.label)
        db.add(row)
    old = row.value
    row.value = value
    audit_service.record(db, action, user_id=actor.id, entity_type="settings", entity_id=group,
                         old_values={key: old}, new_values={key: value}, client=client)


class SettingsValidationError(FieldErrors):
    def __init__(self, errors: dict[str, str]):
        super().__init__(errors, "Some settings are invalid")

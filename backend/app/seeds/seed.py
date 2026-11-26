"""Idempotent seed: roles, permissions, default settings and the first Super Admin.

Run:  python -m app.seeds.seed            (add --demo-plans for sample Silver / Gold / Platinum plans)
Safe to run repeatedly — existing rows are updated, never duplicated, and an existing
Super Admin's password is never overwritten.
"""

import sys
from decimal import Decimal

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.database import SessionLocal
from app.core.permissions import PERMISSIONS, ROLES, RoleCode
from app.core.security import hash_password
from app.core.settings_registry import SETTINGS
from app.models.membership import MembershipPlan
from app.models.storefront import ContentPage
from app.seeds.pages import PAGES
from app.models.system import SystemSetting
from app.models.user import Permission, Role, User

def sync_roles_and_permissions(db: Session) -> None:
    perms: dict[str, Permission] = {p.code: p for p in db.execute(select(Permission)).scalars()}
    for code, (module, desc) in PERMISSIONS.items():
        p = perms.get(code)
        if p is None:
            p = Permission(code=code, module=module, description=desc)
            db.add(p)
            perms[code] = p
        else:
            p.module, p.description = module, desc
    db.flush()

    for code, spec in ROLES.items():
        role = db.execute(select(Role).where(Role.code == code)).scalar_one_or_none()
        if role is None:
            role = Role(code=code, name=spec["name"], description=spec["description"], is_system=True)
            db.add(role)
            db.flush()
            role.permissions = [perms[c] for c in sorted(spec["permissions"])]
        elif code == RoleCode.SUPER_ADMIN:
            # Super admin always holds everything (new permissions included).
            role.permissions = [perms[c] for c in sorted(spec["permissions"])]
        # Admin role permissions are editable by the super admin, so don't reset them.
    db.flush()


def sync_settings(db: Session) -> None:
    """Insert any setting from the registry that doesn't exist yet. Never overwrites admin-edited values,
    but keeps type/visibility metadata in step with the registry."""
    rows = {(r.group, r.key): r for r in db.execute(select(SystemSetting)).scalars()}
    for d in SETTINGS:
        row = rows.get((d.group, d.key))
        if row is None:
            db.add(SystemSetting(group=d.group, key=d.key, value=d.default, value_type=d.type,
                                 is_public=d.public, description=d.label))
        else:
            row.value_type, row.is_public, row.description = d.type, d.public, d.label
    db.flush()


DEFAULT_SUPERADMIN_PASSWORDS = {"ChangeMe@123", "change-me", ""}


def ensure_super_admin(db: Session) -> User:
    role = db.execute(select(Role).where(Role.code == RoleCode.SUPER_ADMIN)).scalar_one()
    user = db.execute(select(User).where(User.email == settings.SUPERADMIN_EMAIL.lower())).scalar_one_or_none()
    if user is None:
        if settings.is_production and settings.SUPERADMIN_PASSWORD in DEFAULT_SUPERADMIN_PASSWORDS:
            raise RuntimeError("Set SUPERADMIN_PASSWORD to a strong value before the first production start "
                               "(it is only used to create the first super admin; change it in the app afterwards).")
        user = User(
            role_id=role.id,
            full_name=settings.SUPERADMIN_NAME,
            email=settings.SUPERADMIN_EMAIL.lower(),
            password_hash=hash_password(settings.SUPERADMIN_PASSWORD),
            is_email_verified=True,
        )
        db.add(user)
        db.flush()
    return user


def sync_pages(db: Session) -> None:
    """Create any missing information page with starter text; existing pages are left alone."""
    have = set(db.execute(select(ContentPage.slug)).scalars())
    for slug, (title, body) in PAGES.items():
        if slug not in have:
            db.add(ContentPage(slug=slug, title=title, body=body))
    db.flush()


def ensure_shipping_defaults(db: Session) -> None:
    """A store needs at least one way to deliver: create "Standard delivery" when no method exists."""
    from app.models.fulfilment import ShippingMethod  # noqa: PLC0415
    if db.execute(select(func.count()).select_from(ShippingMethod)).scalar_one() == 0:
        db.add(ShippingMethod(code="standard", name="Standard delivery", description="Delivered to your door", charge=Decimal("40.00"),
                              free_above=Decimal("499.00"), days_min=2, days_max=5, cod_allowed=True, is_active=True, is_default=True))
        db.flush()


def run(db: Session) -> None:
    sync_roles_and_permissions(db)
    sync_settings(db)
    sync_pages(db)
    ensure_shipping_defaults(db)
    from app.services.notification_service import sync_templates  # noqa: PLC0415
    sync_templates(db)
    ensure_super_admin(db)
    db.commit()


DEMO_PLANS = [
    # name, fee incl. GST, discount %, rank, benefits, colour, recommended
    ("Silver", "499", "5", 1, ["Member prices on every order"], "#8a8f98", False),
    ("Gold", "999", "10", 2, ["Member prices on every order", "Early access to sales"], "#c9a227", True),
    ("Platinum", "1999", "15", 3, ["Member prices on every order", "Early access to sales", "Priority support"], "#5b6b8c", False),
]


def seed_demo_plans(db: Session) -> int:
    """Sample plans (spec example: 5 / 10 / 15 %). Only when no plans exist yet; edit them in the admin."""
    if db.execute(select(func.count()).select_from(MembershipPlan)).scalar_one():
        return 0
    for i, (name, fee, pct, rank, benefits, colour, rec) in enumerate(DEMO_PLANS):
        db.add(MembershipPlan(code=name.upper(), name=name, fee=Decimal(fee), fee_gst_rate=Decimal("18"), duration_days=365,
                              discount_type="percentage", discount_value=Decimal(pct), rank=rank, eligibility={},
                              benefits=benefits, badge_color=colour, is_recommended=rec, sort_order=i))
    db.commit()
    return len(DEMO_PLANS)


if __name__ == "__main__":
    with SessionLocal() as session:
        run(session)
        print("Seed complete: roles, permissions, settings and super admin are in place.")
        if "--demo-plans" in sys.argv:
            n = seed_demo_plans(session)
            print(f"Demo membership plans: {n} created" if n else "Demo membership plans: skipped (plans already exist)")

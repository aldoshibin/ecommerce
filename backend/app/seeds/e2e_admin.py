"""Creates (or resets) the Admin account used by the Playwright E2E suite. Never run in production."""

from sqlalchemy import select, update

from app.core.config import settings
from app.core.database import SessionLocal
from app.core.permissions import RoleCode
from app.core.security import hash_password
from app.models.coupon import Coupon
from app.models.fulfilment import DeliveryPartner, ShippingMethod
from app.models.membership import MembershipPlan
from app.models.user import Role, User

EMAIL = "e2e.admin@example.com"
PASSWORD = "AdminPass123"


def main() -> None:
    if settings.is_production:
        raise SystemExit("Refusing to create E2E accounts in production")
    with SessionLocal() as db:
        role = db.execute(select(Role).where(Role.code == RoleCode.ADMIN)).scalar_one()
        user = db.execute(select(User).where(User.email == EMAIL)).scalar_one_or_none()
        if user is None:
            user = User(role_id=role.id, full_name="Priya Admin", email=EMAIL, is_email_verified=True, password_hash="")
            db.add(user)
        user.password_hash = hash_password(PASSWORD)
        user.is_active, user.token_version = True, user.token_version or 0
        # Plans left active by an interrupted membership E2E run would pop up for every new customer
        # in the other specs; the membership spec creates its own plans (codes start with E2E_).
        db.execute(update(MembershipPlan).where(MembershipPlan.code.like("E2E\\_%")).values(status="inactive"))
        db.execute(update(Coupon).where(Coupon.code.like("E2E%")).values(is_active=False))  # vouchers from earlier E2E runs
        # delivery options from earlier runs would change what checkout offers in the other specs
        db.execute(update(ShippingMethod).where(ShippingMethod.name.like("E2E%")).values(is_active=False, is_default=False))
        db.execute(update(DeliveryPartner).where(DeliveryPartner.name.like("E2E%")).values(is_active=False))
        db.commit()
    print(f"E2E admin ready: {EMAIL}")


if __name__ == "__main__":
    main()

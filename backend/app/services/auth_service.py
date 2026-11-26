import math
import uuid
from dataclasses import dataclass
from datetime import datetime, timedelta

from sqlalchemy import func, or_, select, update
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.deps import ClientInfo
from app.core.exceptions import AppError, Conflict, Unauthorized
from app.core.permissions import RoleCode
from app.core.security import (
    REFRESH,
    TokenError,
    create_access_token,
    create_refresh_token,
    decode_token,
    dummy_verify,
    hash_password,
    new_jti,
    sha256,
    verify_password,
)
from app.models.base import utcnow
from app.models.system import AuditLog
from app.models.user import RefreshToken, Role, User
from app.schemas.auth import RegisterRequest
from app.services import audit_service
from app.services.settings_service import get_setting


@dataclass
class IssuedTokens:
    access_token: str
    expires_in: int
    refresh_token: str
    refresh_expires_at: datetime


# ---------------------------------------------------------------- registration
def register_customer(db: Session, data: RegisterRequest, client: ClientInfo) -> User:
    if not get_setting(db, "registration", "enabled", True):
        raise AppError("New registrations are currently disabled", "registration_disabled", 403)

    if get_setting(db, "registration", "require_phone", False) and not data.phone:
        raise AppError("A mobile number is required to register", "phone_required", 422)

    conds = [User.email == data.email]
    if data.phone:
        conds.append(User.phone == data.phone)
    existing = db.execute(select(User).where(or_(*conds))).scalars().all()
    for u in existing:
        if u.email == data.email:
            raise Conflict("An account with this email already exists", "email_taken")
        if data.phone and u.phone == data.phone:
            raise Conflict("An account with this phone number already exists", "phone_taken")

    role = db.execute(select(Role).where(Role.code == RoleCode.CUSTOMER)).scalar_one()
    user = User(
        role_id=role.id,
        full_name=data.full_name,
        email=data.email,
        phone=data.phone,
        password_hash=hash_password(data.password),
        marketing_email=data.marketing_opt_in,
        marketing_sms=data.marketing_opt_in and bool(data.phone),
    )
    user.role = role
    db.add(user)
    db.flush()
    from app.services import notification_service  # noqa: PLC0415
    notification_service.notify(db, "welcome", user, link="/shop")
    audit_service.record(db, "auth.register", user_id=user.id, entity_type="user", entity_id=user.id, client=client)
    return user


# ---------------------------------------------------------------- login
def _check_lockout(db: Session, user: User) -> None:
    """Per-account brute-force guard (on top of the per-IP rate limit): after LOGIN_MAX_FAILURES wrong passwords
    within LOGIN_LOCK_MINUTES — counted since the last successful sign-in — further attempts are refused until the
    window has passed, even with the right password, so guessing from many addresses doesn't help."""
    since = utcnow() - timedelta(minutes=settings.LOGIN_LOCK_MINUTES)
    # count only failures after the last successful sign-in (audit ids are ordered; timestamps are whole seconds)
    last_ok = db.execute(select(func.max(AuditLog.id)).where(AuditLog.user_id == user.id, AuditLog.action == "auth.login")).scalar() or 0
    rows = db.execute(select(AuditLog.created_at).where(AuditLog.user_id == user.id, AuditLog.action == "auth.login_failed",
                                                        AuditLog.created_at >= since, AuditLog.id > last_ok)
                      .order_by(AuditLog.id.desc()).limit(settings.LOGIN_MAX_FAILURES)).scalars().all()
    if len(rows) >= settings.LOGIN_MAX_FAILURES:
        seconds = (rows[0] + timedelta(minutes=settings.LOGIN_LOCK_MINUTES) - utcnow()).total_seconds()
        wait = max(1, math.ceil(seconds / 60))
        raise AppError(f"Too many wrong passwords for this account. Please try again in {wait} minute{'s' if wait != 1 else ''}.",
                       "account_locked", 429)


def authenticate(db: Session, email: str, password: str, client: ClientInfo) -> User:
    user = db.execute(select(User).where(User.email == email, User.deleted_at.is_(None))).scalar_one_or_none()
    if user is None:
        dummy_verify()  # equalise timing so emails can't be enumerated
        raise Unauthorized("Invalid email or password", "invalid_credentials")
    _check_lockout(db, user)
    if not verify_password(password, user.password_hash):
        audit_service.record(db, "auth.login_failed", user_id=user.id, entity_type="user", entity_id=user.id, client=client)
        db.commit()
        raise Unauthorized("Invalid email or password", "invalid_credentials")
    if not user.is_active:
        raise Unauthorized("This account has been deactivated", "account_inactive")

    user.last_login_at = utcnow()
    audit_service.record(db, "auth.login", user_id=user.id, entity_type="user", entity_id=user.id, client=client)
    return user


def issue_tokens(db: Session, user: User, client: ClientInfo, family_id: str | None = None) -> IssuedTokens:
    access, expires_in = create_access_token(user.id, user.role_code, user.token_version)
    jti = new_jti()
    family_id = family_id or uuid.uuid4().hex
    refresh, refresh_exp = create_refresh_token(user.id, jti, family_id)
    db.add(
        RefreshToken(
            user_id=user.id,
            jti=jti,
            family_id=family_id,
            token_hash=sha256(refresh),
            expires_at=refresh_exp,
            user_agent=client.user_agent,
            ip_address=client.ip,
        )
    )
    return IssuedTokens(access, expires_in, refresh, refresh_exp)


# ---------------------------------------------------------------- refresh (rotation + reuse detection)
def _revoke_family(db: Session, family_id: str) -> None:
    db.execute(
        update(RefreshToken)
        .where(RefreshToken.family_id == family_id, RefreshToken.revoked_at.is_(None))
        .values(revoked_at=utcnow())
    )


def rotate_refresh_token(db: Session, token: str | None, client: ClientInfo) -> tuple[User, IssuedTokens]:
    if not token:
        raise Unauthorized("Refresh token missing", "refresh_missing")
    try:
        payload = decode_token(token, REFRESH)
    except TokenError as e:
        raise Unauthorized(str(e), "refresh_invalid") from e

    row = db.execute(
        select(RefreshToken).where(RefreshToken.jti == payload["jti"]).with_for_update()
    ).scalar_one_or_none()
    if row is None or row.token_hash != sha256(token):
        raise Unauthorized("Invalid refresh token", "refresh_invalid")

    if row.revoked_at is not None:
        # A token that was already rotated/revoked is being replayed: assume theft,
        # kill the whole session family.
        _revoke_family(db, row.family_id)
        audit_service.record(
            db, "auth.refresh_reuse_detected", user_id=row.user_id, entity_type="refresh_token", entity_id=row.jti, client=client
        )
        db.commit()
        raise Unauthorized("Session has been revoked, please log in again", "refresh_reused")

    if row.expires_at <= utcnow():
        raise Unauthorized("Refresh token expired", "refresh_expired")

    user = db.get(User, row.user_id)
    if user is None or not user.is_active or user.deleted_at is not None:
        raise Unauthorized("Account is not active", "account_inactive")

    tokens = issue_tokens(db, user, client, family_id=row.family_id)
    row.revoked_at = utcnow()
    row.replaced_by_jti = decode_token(tokens.refresh_token, REFRESH)["jti"]
    return user, tokens


# ---------------------------------------------------------------- logout
def logout(db: Session, token: str | None) -> None:
    if not token:
        return
    try:
        payload = decode_token(token, REFRESH)
    except TokenError:
        return
    row = db.execute(select(RefreshToken).where(RefreshToken.jti == payload["jti"])).scalar_one_or_none()
    if row is not None:
        _revoke_family(db, row.family_id)


def revoke_all_sessions(db: Session, user: User) -> None:
    user.token_version += 1
    db.execute(
        update(RefreshToken)
        .where(RefreshToken.user_id == user.id, RefreshToken.revoked_at.is_(None))
        .values(revoked_at=utcnow())
    )


def change_password(db: Session, user: User, current: str, new: str, client: ClientInfo) -> IssuedTokens:
    if not verify_password(current, user.password_hash):
        raise AppError("Current password is incorrect", "invalid_password", 400)
    if verify_password(new, user.password_hash):
        raise AppError("New password must be different from the current password", "password_reused", 400)
    user.password_hash = hash_password(new)
    revoke_all_sessions(db, user)
    audit_service.record(db, "auth.password_changed", user_id=user.id, entity_type="user", entity_id=user.id, client=client)
    db.flush()
    return issue_tokens(db, user, client)

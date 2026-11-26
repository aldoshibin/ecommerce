from collections.abc import Callable
from dataclasses import dataclass

from fastapi import Depends, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.exceptions import AppError, Forbidden, Unauthorized
from app.core.permissions import RoleCode, is_staff
from app.core.security import ACCESS, TokenError, decode_token
from app.models.user import User

bearer_scheme = HTTPBearer(auto_error=False)


@dataclass
class ClientInfo:
    ip: str | None
    user_agent: str | None


def get_client_info(request: Request) -> ClientInfo:
    ua = request.headers.get("user-agent")
    return ClientInfo(ip=request.client.host if request.client else None, user_agent=ua[:255] if ua else None)


def get_current_user(
    creds: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
    db: Session = Depends(get_db),
) -> User:
    if creds is None or creds.scheme.lower() != "bearer":
        raise Unauthorized()
    try:
        payload = decode_token(creds.credentials, ACCESS)
    except TokenError as e:
        raise Unauthorized(str(e), "token_invalid") from e

    user = db.get(User, int(payload["sub"]))
    if user is None or user.deleted_at is not None or not user.is_active:
        raise Unauthorized("Account is not active", "account_inactive")
    if payload.get("tv") != user.token_version:
        raise Unauthorized("Session has been revoked", "token_revoked")
    return user


def require_roles(*roles: str) -> Callable[..., User]:
    allowed = set(roles)

    def dependency(user: User = Depends(get_current_user)) -> User:
        if user.role_code not in allowed:
            raise Forbidden()
        return user

    return dependency


def require_staff(user: User = Depends(get_current_user)) -> User:
    if not is_staff(user.role_code):
        raise Forbidden()
    return user


def require_permissions(*codes: str) -> Callable[..., User]:
    """Staff-only guard. Super Admin passes every check; Admin needs every listed code."""
    needed = set(codes)

    def dependency(user: User = Depends(require_staff)) -> User:
        if user.role_code == RoleCode.SUPER_ADMIN:
            return user
        if not needed.issubset(user.permission_codes):
            raise Forbidden()
        return user

    return dependency


def require_any_permission(*codes: str) -> Callable[..., User]:
    """Staff-only guard that passes with at least one of the listed codes."""
    allowed = set(codes)

    def dependency(user: User = Depends(require_staff)) -> User:
        if user.role_code == RoleCode.SUPER_ADMIN or allowed & user.permission_codes:
            return user
        raise Forbidden()

    return dependency


def require_customer(user: User = Depends(get_current_user)) -> User:
    if user.role_code != RoleCode.CUSTOMER:
        raise Forbidden("This action is only available to customer accounts")
    return user


def optional_user(creds: HTTPAuthorizationCredentials | None = Depends(bearer_scheme), db: Session = Depends(get_db)) -> User | None:
    """The signed-in user, or None for anonymous visitors (an invalid or expired token counts as signed out)."""
    if creds is None:
        return None
    try:
        return get_current_user(creds, db)
    except AppError:
        return None

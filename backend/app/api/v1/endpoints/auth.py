from fastapi import APIRouter, Body, Depends, Request, Response, status
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.database import get_db
from app.core.deps import ClientInfo, get_client_info, get_current_user
from app.core.rate_limit import limiter
from app.models.user import User
from app.schemas.auth import (
    ChangePasswordRequest,
    LoginRequest,
    MessageResponse,
    RefreshRequest,
    RegisterRequest,
    TokenResponse,
    UserOut,
)
from app.services import audit_service, auth_service

router = APIRouter(prefix="/auth", tags=["Authentication"])

COOKIE_PATH = f"{settings.API_V1_PREFIX}/auth"


def _set_refresh_cookie(response: Response, tokens: auth_service.IssuedTokens) -> None:
    response.set_cookie(
        key=settings.REFRESH_COOKIE_NAME,
        value=tokens.refresh_token,
        max_age=settings.REFRESH_TOKEN_EXPIRE_DAYS * 86400,
        httponly=True,
        secure=settings.COOKIE_SECURE,
        samesite=settings.COOKIE_SAMESITE,
        domain=settings.COOKIE_DOMAIN,
        path=COOKIE_PATH,
    )


def _clear_refresh_cookie(response: Response) -> None:
    response.delete_cookie(
        key=settings.REFRESH_COOKIE_NAME, path=COOKIE_PATH, domain=settings.COOKIE_DOMAIN
    )


def _token_response(response: Response, user: User, tokens: auth_service.IssuedTokens) -> TokenResponse:
    _set_refresh_cookie(response, tokens)
    response.headers["Cache-Control"] = "no-store"
    return TokenResponse(access_token=tokens.access_token, expires_in=tokens.expires_in, user=UserOut.from_user(user))


@router.post("/register", response_model=TokenResponse, status_code=status.HTTP_201_CREATED)
@limiter.limit(settings.AUTH_RATE_LIMIT)
def register(
    request: Request,
    response: Response,
    data: RegisterRequest,
    db: Session = Depends(get_db),
    client: ClientInfo = Depends(get_client_info),
):
    """Customer self-registration. Admin accounts are created by a Super Admin, never here."""
    user = auth_service.register_customer(db, data, client)
    tokens = auth_service.issue_tokens(db, user, client)
    db.commit()
    return _token_response(response, user, tokens)


@router.post("/login", response_model=TokenResponse)
@limiter.limit(settings.AUTH_RATE_LIMIT)
def login(
    request: Request,
    response: Response,
    data: LoginRequest,
    db: Session = Depends(get_db),
    client: ClientInfo = Depends(get_client_info),
):
    user = auth_service.authenticate(db, data.email, data.password, client)
    tokens = auth_service.issue_tokens(db, user, client)
    db.commit()
    return _token_response(response, user, tokens)


@router.post("/refresh", response_model=TokenResponse)
@limiter.limit("30/minute")
def refresh(
    request: Request,
    response: Response,
    body: RefreshRequest | None = Body(default=None),
    db: Session = Depends(get_db),
    client: ClientInfo = Depends(get_client_info),
):
    """Rotates the refresh token (cookie, or body for native clients) and returns a new access token."""
    token = request.cookies.get(settings.REFRESH_COOKIE_NAME) or (body.refresh_token if body else None)
    user, tokens = auth_service.rotate_refresh_token(db, token, client)
    db.commit()
    return _token_response(response, user, tokens)


@router.post("/logout", response_model=MessageResponse)
def logout(
    request: Request,
    response: Response,
    body: RefreshRequest | None = Body(default=None),
    db: Session = Depends(get_db),
):
    token = request.cookies.get(settings.REFRESH_COOKIE_NAME) or (body.refresh_token if body else None)
    auth_service.logout(db, token)
    db.commit()
    _clear_refresh_cookie(response)
    return MessageResponse(message="Logged out")


@router.post("/logout-all", response_model=MessageResponse)
def logout_all(
    response: Response,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
    client: ClientInfo = Depends(get_client_info),
):
    auth_service.revoke_all_sessions(db, user)
    audit_service.record(db, "auth.logout_all", user_id=user.id, entity_type="user", entity_id=user.id, client=client)
    db.commit()
    _clear_refresh_cookie(response)
    return MessageResponse(message="Logged out from all devices")


@router.get("/me", response_model=UserOut)
def me(user: User = Depends(get_current_user)):
    return UserOut.from_user(user)


@router.post("/change-password", response_model=TokenResponse)
def change_password(
    response: Response,
    data: ChangePasswordRequest,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
    client: ClientInfo = Depends(get_client_info),
):
    """Changes the password, signs out every other session and returns fresh tokens for this one."""
    tokens = auth_service.change_password(db, user, data.current_password, data.new_password, client)
    db.commit()
    return _token_response(response, user, tokens)

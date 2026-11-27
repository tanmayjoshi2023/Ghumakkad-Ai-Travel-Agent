import hmac
from collections.abc import Generator

from fastapi import Depends, HTTPException, Request, status
from sqlalchemy.orm import Session

from backend.auth import AuthConfigurationError, AuthService
from backend.models import User, UserSession
from backend.models.base import utc_now
from backend.settings import Settings

SESSION_COOKIE = "travel_session"
CSRF_COOKIE = "csrf_token"
CSRF_HEADER = "x-csrf-token"


def database_session(request: Request) -> Generator[Session, None, None]:
    factory = request.app.state.session_factory
    if factory is None:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Database persistence is not configured.",
        )
    session = factory()
    try:
        yield session
    finally:
        session.close()


def optional_database_session(request: Request) -> Generator[Session | None, None, None]:
    factory = request.app.state.session_factory
    if factory is None:
        yield None
        return
    session = factory()
    try:
        yield session
    finally:
        session.close()


def get_auth_service(request: Request) -> AuthService:
    service: AuthService = request.app.state.auth_service
    try:
        service.require_secret()
    except AuthConfigurationError as error:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Authentication is not configured.",
        ) from error
    return service


def resolve_authenticated_user(
    request: Request,
    db: Session,
    auth: AuthService,
) -> User:
    token = request.cookies.get(SESSION_COOKIE)
    if not token:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Not authenticated.")
    token_hash = auth.digest(token, "session")
    user_session = (
        db.query(UserSession)
        .filter(
            UserSession.token_hash == token_hash,
            UserSession.revoked_at.is_(None),
            UserSession.expires_at > utc_now(),
        )
        .first()
    )
    if (
        user_session is None
        or not user_session.user.is_active
        or user_session.user.email_verified_at is None
    ):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Not authenticated.")
    request.state.user_session_id = user_session.id
    return user_session.user


def get_current_user(
    request: Request,
    db: Session = Depends(database_session),
    auth: AuthService = Depends(get_auth_service),
) -> User:
    return resolve_authenticated_user(request, db, auth)


def require_same_origin(request: Request) -> None:
    origin = request.headers.get("origin")
    settings: Settings = request.app.state.settings
    if origin is None or origin.rstrip("/") not in settings.allowed_origins:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN, detail="Request origin is not allowed."
        )


def require_csrf(request: Request) -> None:
    require_same_origin(request)
    cookie_token = request.cookies.get(CSRF_COOKIE)
    header_token = request.headers.get(CSRF_HEADER)
    if not cookie_token or not header_token or not hmac.compare_digest(cookie_token, header_token):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="CSRF validation failed.")

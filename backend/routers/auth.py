import secrets
from datetime import timedelta

from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from backend.auth import (
    OTP_RESEND_COOLDOWN,
    AuthService,
    EmailDeliveryError,
    InvalidVerificationCode,
    consume_rate_limit,
    normalize_email,
    utc_now,
)
from backend.auth_schemas import (
    AuthUserResponse,
    EmailCodeRequest,
    EmailRequest,
    LoginRequest,
    LoginResponse,
    MessageResponse,
    PasswordResetRequest,
    RegisterRequest,
)
from backend.dependencies import (
    CSRF_COOKIE,
    SESSION_COOKIE,
    database_session,
    get_auth_service,
    get_current_user,
    require_csrf,
    require_same_origin,
)
from backend.models import EmailVerificationRecord, User, UserProfile, UserSession
from backend.settings import Settings

GENERIC_ACCEPTED = "If the address can receive the requested message, instructions will be sent."
GENERIC_INVALID_CODE = "The code is invalid or expired."
SESSION_COOKIE_MAX_AGE = 12 * 60 * 60


def build_auth_router(api_prefix: str) -> APIRouter:
    router = APIRouter(prefix=f"{api_prefix}/auth", tags=["authentication"])

    @router.post(
        "/register",
        response_model=MessageResponse,
        status_code=status.HTTP_202_ACCEPTED,
        dependencies=[Depends(require_same_origin)],
    )
    def register(
        body: RegisterRequest,
        request: Request,
        db: Session = Depends(database_session),
        auth: AuthService = Depends(get_auth_service),
    ) -> MessageResponse:
        email = normalize_email(body.email)
        enforce_rate_limits(db, auth, request, "register", email, 5, timedelta(hours=1))
        existing = db.query(User).filter_by(email=email).first()
        if existing is None:
            user = User(
                full_name=body.full_name,
                email=email,
                password_hash=auth.hash_password(body.password),
                profile=UserProfile(),
            )
            db.add(user)
            try:
                db.flush()
            except IntegrityError:
                db.rollback()
                return MessageResponse(message=GENERIC_ACCEPTED)
            try:
                auth.issue_code(db, user, "verify_email")
            except EmailDeliveryError:
                raise HTTPException(
                    status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                    detail="Verification email could not be sent. Please try again later.",
                ) from None
        return MessageResponse(message=GENERIC_ACCEPTED)

    @router.post(
        "/verify-email",
        response_model=MessageResponse,
        dependencies=[Depends(require_same_origin)],
    )
    def verify_email(
        body: EmailCodeRequest,
        request: Request,
        db: Session = Depends(database_session),
        auth: AuthService = Depends(get_auth_service),
    ) -> MessageResponse:
        email = normalize_email(body.email)
        enforce_rate_limits(db, auth, request, "verify-email", email, 10, timedelta(minutes=15))
        user = db.query(User).filter_by(email=email).first()
        if user is None:
            raise HTTPException(status_code=400, detail=GENERIC_INVALID_CODE)
        try:
            auth.verify_code(db, user, "verify_email", body.code)
        except InvalidVerificationCode:
            raise HTTPException(status_code=400, detail=GENERIC_INVALID_CODE) from None
        user.is_active = True
        user.email_verified_at = utc_now()
        db.commit()
        return MessageResponse(message="Email address verified.")

    @router.post(
        "/resend-verification",
        response_model=MessageResponse,
        status_code=status.HTTP_202_ACCEPTED,
        dependencies=[Depends(require_same_origin)],
    )
    def resend_verification(
        body: EmailRequest,
        request: Request,
        db: Session = Depends(database_session),
        auth: AuthService = Depends(get_auth_service),
    ) -> MessageResponse:
        email = normalize_email(body.email)
        enforce_rate_limits(db, auth, request, "resend-verification", email, 5, timedelta(hours=1))
        user = db.query(User).filter_by(email=email).first()
        if user is not None and not user.is_active:
            previous = (
                db.query(EmailVerificationRecord)
                .filter_by(user_id=user.id, purpose="verify_email")
                .order_by(EmailVerificationRecord.created_at.desc())
                .first()
            )
            now = utc_now()
            if (
                previous is None
                or previous.last_sent_at is None
                or now - previous.last_sent_at >= OTP_RESEND_COOLDOWN
            ):
                try:
                    auth.issue_code(
                        db,
                        user,
                        "verify_email",
                        resend_count=0 if previous is None else previous.resend_count + 1,
                    )
                except EmailDeliveryError:
                    raise HTTPException(
                        status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                        detail="Verification email could not be sent. Please try again later.",
                    ) from None
        return MessageResponse(message=GENERIC_ACCEPTED)

    @router.post(
        "/login",
        response_model=LoginResponse,
        dependencies=[Depends(require_same_origin)],
    )
    def login(
        body: LoginRequest,
        request: Request,
        response: Response,
        db: Session = Depends(database_session),
        auth: AuthService = Depends(get_auth_service),
    ) -> LoginResponse:
        email = normalize_email(body.email)
        enforce_rate_limits(db, auth, request, "login", email, 10, timedelta(minutes=15))
        user = db.query(User).filter_by(email=email).first()
        password_valid = auth.verify_password(
            None if user is None else user.password_hash,
            body.password,
        )
        if (
            user is None
            or not password_valid
            or not user.is_active
            or user.email_verified_at is None
        ):
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Invalid email or password.",
            )
        token, user_session = auth.create_session(db, user)
        db.commit()
        csrf_token = secrets.token_urlsafe(32)
        secure = request.app.state.settings.app_env == "production"
        response.set_cookie(
            SESSION_COOKIE,
            token,
            max_age=SESSION_COOKIE_MAX_AGE,
            httponly=True,
            secure=secure,
            samesite="lax",
            path="/",
        )
        response.set_cookie(
            CSRF_COOKIE,
            csrf_token,
            max_age=SESSION_COOKIE_MAX_AGE,
            httponly=False,
            secure=secure,
            samesite="lax",
            path="/",
        )
        return LoginResponse(
            user=AuthUserResponse.model_validate(user),
            expires_at=user_session.expires_at,
        )

    @router.post(
        "/logout",
        response_model=MessageResponse,
        dependencies=[Depends(require_csrf)],
    )
    def logout(
        request: Request,
        response: Response,
        db: Session = Depends(database_session),
        user: User = Depends(get_current_user),
    ) -> MessageResponse:
        session_id = request.state.user_session_id
        user_session = db.get(UserSession, session_id)
        if user_session is not None and user_session.user_id == user.id:
            user_session.revoked_at = utc_now()
            db.commit()
        clear_auth_cookies(response, request.app.state.settings)
        return MessageResponse(message="Logged out.")

    @router.get("/me", response_model=AuthUserResponse)
    def current_user(user: User = Depends(get_current_user)) -> AuthUserResponse:
        return AuthUserResponse.model_validate(user)

    @router.post(
        "/password-reset/request",
        response_model=MessageResponse,
        status_code=status.HTTP_202_ACCEPTED,
        dependencies=[Depends(require_same_origin)],
    )
    def request_password_reset(
        body: EmailRequest,
        request: Request,
        db: Session = Depends(database_session),
        auth: AuthService = Depends(get_auth_service),
    ) -> MessageResponse:
        email = normalize_email(body.email)
        enforce_rate_limits(
            db, auth, request, "password-reset-request", email, 5, timedelta(hours=1)
        )
        user = db.query(User).filter_by(email=email, is_active=True).first()
        if user is not None and user.email_verified_at is not None:
            previous = (
                db.query(EmailVerificationRecord)
                .filter_by(user_id=user.id, purpose="password_reset")
                .order_by(EmailVerificationRecord.created_at.desc())
                .first()
            )
            now = utc_now()
            if (
                previous is None
                or previous.last_sent_at is None
                or now - previous.last_sent_at >= OTP_RESEND_COOLDOWN
            ):
                try:
                    auth.issue_code(
                        db,
                        user,
                        "password_reset",
                        resend_count=0 if previous is None else previous.resend_count + 1,
                    )
                except EmailDeliveryError:
                    raise HTTPException(
                        status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                        detail="Password reset email could not be sent. Please try again later.",
                    ) from None
        return MessageResponse(message=GENERIC_ACCEPTED)

    @router.post(
        "/password-reset/confirm",
        response_model=MessageResponse,
        dependencies=[Depends(require_same_origin)],
    )
    def confirm_password_reset(
        body: PasswordResetRequest,
        request: Request,
        db: Session = Depends(database_session),
        auth: AuthService = Depends(get_auth_service),
    ) -> MessageResponse:
        email = normalize_email(body.email)
        enforce_rate_limits(
            db, auth, request, "password-reset-confirm", email, 10, timedelta(minutes=15)
        )
        user = db.query(User).filter_by(email=email, is_active=True).first()
        if user is None or user.email_verified_at is None:
            raise HTTPException(status_code=400, detail=GENERIC_INVALID_CODE)
        try:
            auth.verify_code(db, user, "password_reset", body.code)
        except InvalidVerificationCode:
            raise HTTPException(status_code=400, detail=GENERIC_INVALID_CODE) from None
        now = utc_now()
        user.password_hash = auth.hash_password(body.new_password)
        db.query(UserSession).filter(
            UserSession.user_id == user.id,
            UserSession.revoked_at.is_(None),
        ).update({"revoked_at": now})
        db.commit()
        return MessageResponse(message="Password reset successfully.")

    return router


def enforce_rate_limits(
    db: Session,
    auth: AuthService,
    request: Request,
    scope: str,
    email: str,
    maximum: int,
    window: timedelta,
) -> None:
    client_ip = "unknown" if request.client is None else request.client.host
    for identifier in (f"{scope}:ip:{client_ip}", f"{scope}:email:{email}"):
        if not consume_rate_limit(db, auth, identifier, maximum, window):
            raise HTTPException(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                detail="Too many requests. Please try again later.",
            )


def clear_auth_cookies(response: Response, settings: Settings) -> None:
    secure = settings.app_env == "production"
    response.delete_cookie(
        SESSION_COOKIE,
        httponly=True,
        secure=secure,
        samesite="lax",
        path="/",
    )
    response.delete_cookie(
        CSRF_COOKIE,
        httponly=False,
        secure=secure,
        samesite="lax",
        path="/",
    )

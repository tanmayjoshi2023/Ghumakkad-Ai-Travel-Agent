import hashlib
import hmac
import secrets
import time
from datetime import datetime, timedelta, timezone
from typing import Protocol
from uuid import uuid4

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError, VerifyMismatchError
from sendgrid import SendGridAPIClient
from sendgrid.helpers.mail import Mail
from sqlalchemy import case, delete
from sqlalchemy.dialects.postgresql import insert as postgresql_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.orm import Session

from agents.email_validation import is_valid_email_address
from agents.observability import record_api_call
from backend.models import EmailVerificationRecord, RateLimitBucket, User, UserSession
from backend.settings import Settings

OTP_TTL = timedelta(minutes=5)
OTP_RESEND_COOLDOWN = timedelta(seconds=60)
OTP_MAX_ATTEMPTS = 5
SESSION_TTL = timedelta(hours=12)


class AuthConfigurationError(RuntimeError):
    pass


class EmailDeliveryError(RuntimeError):
    pass


class InvalidVerificationCode(ValueError):
    pass


class EmailSender(Protocol):
    def send_verification_code(self, email: str, code: str, purpose: str) -> None: ...


class SendGridEmailService:
    def __init__(self, settings: Settings) -> None:
        self.settings = settings

    def send_verification_code(self, email: str, code: str, purpose: str) -> None:
        api_key = self.settings.sendgrid_api_key_value
        sender = (self.settings.sendgrid_from_email or "").strip()
        if (
            not api_key
            or not sender
            or not is_valid_email_address(sender)
            or not is_valid_email_address(email)
        ):
            raise EmailDeliveryError("Email delivery is not configured.")

        purpose_label = "email verification" if purpose == "verify_email" else "password reset"
        message = Mail(
            from_email=sender,
            to_emails=email,
            subject="Your AI Travel Companion security code",
            plain_text_content=(
                f"Your {purpose_label} code is {code}. "
                "It expires in five minutes. If you did not request it, ignore this email."
            ),
        )
        started_at = time.monotonic()
        try:
            client = SendGridAPIClient(api_key=api_key)
            client.client.timeout = 10
            response = client.send(message)
        except Exception:
            record_api_call(
                "sendgrid",
                success=False,
                duration_seconds=time.monotonic() - started_at,
            )
            raise EmailDeliveryError("Email delivery failed.") from None
        success = 200 <= response.status_code < 300
        record_api_call(
            "sendgrid",
            success=success,
            duration_seconds=time.monotonic() - started_at,
            status_code=response.status_code,
        )
        if not success:
            raise EmailDeliveryError("Email delivery failed.")


class AuthService:
    def __init__(
        self,
        settings: Settings,
        email_sender: EmailSender,
        password_hasher: PasswordHasher | None = None,
    ) -> None:
        self.settings = settings
        self.email_sender = email_sender
        self.password_hasher = password_hasher or PasswordHasher(
            time_cost=2,
            memory_cost=19_456,
            parallelism=1,
        )
        self._dummy_hash = self.password_hasher.hash(secrets.token_urlsafe(32))

    def require_secret(self) -> bytes:
        secret = self.settings.auth_secret_key_value
        if secret is None or len(secret.encode("utf-8")) < 32:
            raise AuthConfigurationError("AUTH_SECRET_KEY must contain at least 32 characters.")
        return secret.encode("utf-8")

    def digest(self, value: str, purpose: str) -> str:
        return hmac.new(
            self.require_secret(),
            f"{purpose}:{value}".encode("utf-8"),
            hashlib.sha256,
        ).hexdigest()

    def verify_password(self, stored_hash: str | None, password: str) -> bool:
        try:
            self.password_hasher.verify(stored_hash or self._dummy_hash, password)
        except (VerifyMismatchError, InvalidHashError, VerificationError):
            return False
        return stored_hash is not None

    def hash_password(self, password: str) -> str:
        return self.password_hasher.hash(password)

    def create_session(self, db: Session, user: User) -> tuple[str, UserSession]:
        token = secrets.token_urlsafe(32)
        now = datetime.now(timezone.utc)
        user_session = UserSession(
            user_id=user.id,
            token_hash=self.digest(token, "session"),
            expires_at=now + SESSION_TTL,
        )
        db.add(user_session)
        db.flush()
        return token, user_session

    def create_verification(
        self,
        db: Session,
        user: User,
        purpose: str,
        resend_count: int = 0,
    ) -> tuple[EmailVerificationRecord, str]:
        now = datetime.now(timezone.utc)
        code = f"{secrets.randbelow(1_000_000):06d}"
        record = EmailVerificationRecord(
            id=uuid4(),
            user_id=user.id,
            purpose=purpose,
            secret_hash="pending",
            expires_at=now + OTP_TTL,
            last_sent_at=now,
            resend_count=resend_count,
        )
        record.secret_hash = self.digest(f"{record.id}:{code}", purpose)
        db.add(record)
        db.flush()
        return record, code

    def verify_code(
        self,
        db: Session,
        user: User,
        purpose: str,
        code: str,
    ) -> EmailVerificationRecord:
        now = datetime.now(timezone.utc)
        record = (
            db.query(EmailVerificationRecord)
            .filter_by(user_id=user.id, purpose=purpose, consumed_at=None)
            .order_by(EmailVerificationRecord.created_at.desc())
            .first()
        )
        if record is None:
            raise InvalidVerificationCode
        if record.expires_at <= now or record.attempt_count >= OTP_MAX_ATTEMPTS:
            record.consumed_at = now
            db.commit()
            raise InvalidVerificationCode

        record.attempt_count += 1
        expected = self.digest(f"{record.id}:{code}", purpose)
        if not hmac.compare_digest(record.secret_hash, expected):
            if record.attempt_count >= OTP_MAX_ATTEMPTS:
                record.consumed_at = now
            db.commit()
            raise InvalidVerificationCode

        record.consumed_at = now
        return record

    def issue_code(
        self,
        db: Session,
        user: User,
        purpose: str,
        resend_count: int = 0,
    ) -> None:
        db.query(EmailVerificationRecord).filter_by(
            user_id=user.id,
            purpose=purpose,
            consumed_at=None,
        ).update({"consumed_at": datetime.now(timezone.utc)})
        _, code = self.create_verification(db, user, purpose, resend_count)
        db.commit()
        try:
            self.email_sender.send_verification_code(user.email, code, purpose)
        except EmailDeliveryError:
            raise
        except Exception:
            raise EmailDeliveryError("Email delivery failed.") from None


def consume_rate_limit(
    db: Session,
    auth: AuthService,
    key: str,
    maximum: int,
    window: timedelta,
) -> bool:
    now = datetime.now(timezone.utc)
    key_hash = auth.digest(key, "rate-limit")
    table = RateLimitBucket.__table__
    db.execute(delete(RateLimitBucket).where(RateLimitBucket.expires_at <= now))

    values = {
        "key_hash": key_hash,
        "attempt_count": 1,
        "expires_at": now + window,
    }
    if db.bind is None:
        raise RuntimeError("Database session has no bound engine.")
    dialect = db.bind.dialect.name
    if dialect == "sqlite":
        insert = sqlite_insert(RateLimitBucket).values(**values)
    elif dialect == "postgresql":
        insert = postgresql_insert(RateLimitBucket).values(**values)
    else:
        raise RuntimeError("Rate limiting requires PostgreSQL or SQLite.")

    expired = table.c.expires_at <= now
    statement = insert.on_conflict_do_update(
        index_elements=[table.c.key_hash],
        set_={
            "attempt_count": case(
                (expired, 1),
                else_=table.c.attempt_count + 1,
            ),
            "expires_at": case(
                (expired, now + window),
                else_=table.c.expires_at,
            ),
        },
    ).returning(table.c.attempt_count)
    count = db.execute(statement).scalar_one()
    db.commit()
    return count <= maximum


def normalize_email(email: str) -> str:
    normalized = email.strip().lower()
    if not is_valid_email_address(normalized):
        raise ValueError("Enter a valid email address.")
    return normalized


def utc_now() -> datetime:
    return datetime.now(timezone.utc)

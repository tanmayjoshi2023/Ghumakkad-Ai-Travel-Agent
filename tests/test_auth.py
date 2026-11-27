import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

from fastapi.testclient import TestClient
from pydantic import SecretStr
from sqlalchemy import select

from backend.auth import EmailDeliveryError
from backend.main import create_app
from backend.models import Base, EmailVerificationRecord, User, UserSession
from backend.settings import Settings

ORIGIN = {"Origin": "http://localhost:3000"}
PASSWORD = "correct-horse-battery-staple"


class FakeEmailSender:
    def __init__(self):
        self.messages: list[tuple[str, str, str]] = []
        self.fail = False

    def send_verification_code(self, email: str, code: str, purpose: str) -> None:
        if self.fail:
            raise EmailDeliveryError("provider detail must not be exposed")
        self.messages.append((email, code, purpose))


class AuthenticationApiTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        db_path = Path(self.temp_dir.name) / "auth.sqlite3"
        database_url = f"sqlite+pysqlite:///{db_path.as_posix()}"
        self.settings = Settings(
            _env_file=None,
            app_env="test",
            database_url=database_url,
            auth_secret_key=SecretStr("test-auth-secret-key-that-is-at-least-32"),
        )
        self.email_sender = FakeEmailSender()
        self.app = create_app(self.settings, email_sender=self.email_sender)
        Base.metadata.create_all(self.app.state.database_engine)
        self.client = TestClient(self.app)
        self.client.__enter__()
        self.addCleanup(self.cleanup)

    def cleanup(self):
        self.client.__exit__(None, None, None)
        self.temp_dir.cleanup()

    def register(self, email="traveler@example.test"):
        response = self.client.post(
            "/api/v1/auth/register",
            headers=ORIGIN,
            json={
                "full_name": "Test Traveler",
                "email": email,
                "password": PASSWORD,
            },
        )
        return response

    def sent_code(self, purpose="verify_email"):
        return next(
            message[1] for message in reversed(self.email_sender.messages) if message[2] == purpose
        )

    def user_by_email(self, email):
        with self.app.state.session_factory() as db:
            return db.execute(select(User).where(User.email == email)).scalar_one()

    def test_registration_verification_login_session_and_csrf_logout(self):
        self.assertEqual(self.client.get("/api/v1/auth/me").status_code, 401)
        self.assertEqual(self.register().status_code, 202)
        code = self.sent_code()
        stored_user = self.user_by_email("traveler@example.test")
        self.assertNotEqual(stored_user.password_hash, PASSWORD)
        self.assertTrue(stored_user.password_hash.startswith("$argon2id$"))
        with self.app.state.session_factory() as db:
            verification = db.query(EmailVerificationRecord).one()
            self.assertNotEqual(verification.secret_hash, code)
            self.assertEqual(len(verification.secret_hash), 64)
        self.assertEqual(
            self.client.post(
                "/api/v1/auth/login",
                headers=ORIGIN,
                json={"email": "traveler@example.test", "password": PASSWORD},
            ).status_code,
            401,
        )

        verified = self.client.post(
            "/api/v1/auth/verify-email",
            headers=ORIGIN,
            json={"email": "traveler@example.test", "code": code},
        )
        self.assertEqual(verified.status_code, 200)
        self.assertTrue(self.user_by_email("traveler@example.test").is_active)
        reused = self.client.post(
            "/api/v1/auth/verify-email",
            headers=ORIGIN,
            json={"email": "traveler@example.test", "code": code},
        )
        self.assertEqual(reused.status_code, 400)

        login = self.client.post(
            "/api/v1/auth/login",
            headers=ORIGIN,
            json={"email": "traveler@example.test", "password": PASSWORD},
        )
        self.assertEqual(login.status_code, 200)
        session_cookie = self.client.cookies.get("travel_session")
        csrf_cookie = self.client.cookies.get("csrf_token")
        self.assertTrue(session_cookie)
        self.assertTrue(csrf_cookie)
        set_cookies = login.headers.get_list("set-cookie")
        self.assertTrue(
            any("travel_session=" in value and "HttpOnly" in value for value in set_cookies)
        )
        self.assertTrue(
            any("csrf_token=" in value and "SameSite=lax" in value for value in set_cookies)
        )
        self.assertEqual(self.client.get("/api/v1/auth/me").status_code, 200)

        with self.app.state.session_factory() as db:
            stored_session = db.query(UserSession).one()
            self.assertNotEqual(stored_session.token_hash, session_cookie)
            self.assertEqual(stored_session.user_id, self.user_by_email("traveler@example.test").id)

        self.assertEqual(
            self.client.post("/api/v1/auth/logout", headers=ORIGIN).status_code,
            403,
        )
        logged_out = self.client.post(
            "/api/v1/auth/logout",
            headers={**ORIGIN, "X-CSRF-Token": csrf_cookie},
        )
        self.assertEqual(logged_out.status_code, 200)
        self.assertEqual(self.client.get("/api/v1/auth/me").status_code, 401)

    def test_expired_code_and_brute_force_attempts_are_rejected(self):
        self.register("expired@example.test")
        with self.app.state.session_factory() as db:
            record = db.query(EmailVerificationRecord).one()
            record.expires_at = datetime.now(timezone.utc) - timedelta(seconds=1)
            db.commit()
        expired = self.client.post(
            "/api/v1/auth/verify-email",
            headers=ORIGIN,
            json={"email": "expired@example.test", "code": self.sent_code()},
        )
        self.assertEqual(expired.status_code, 400)

        self.register("brute@example.test")
        actual_code = self.sent_code()
        wrong_code = "000000" if actual_code != "000000" else "111111"
        for _ in range(5):
            wrong = self.client.post(
                "/api/v1/auth/verify-email",
                headers=ORIGIN,
                json={"email": "brute@example.test", "code": wrong_code},
            )
            self.assertEqual(wrong.status_code, 400)
        locked = self.client.post(
            "/api/v1/auth/verify-email",
            headers=ORIGIN,
            json={"email": "brute@example.test", "code": actual_code},
        )
        self.assertEqual(locked.status_code, 400)

    def test_registration_resend_and_password_reset_responses_are_generic(self):
        first = self.register()
        sent_count = len(self.email_sender.messages)
        duplicate = self.register()
        self.assertEqual(first.status_code, duplicate.status_code)
        self.assertEqual(first.json(), duplicate.json())
        self.assertEqual(len(self.email_sender.messages), sent_count)

        resend = self.client.post(
            "/api/v1/auth/resend-verification",
            headers=ORIGIN,
            json={"email": "traveler@example.test"},
        )
        self.assertEqual(resend.status_code, 202)
        self.assertEqual(len(self.email_sender.messages), sent_count)

        with self.app.state.session_factory() as db:
            verification = db.query(EmailVerificationRecord).filter_by(purpose="verify_email").one()
            verification.last_sent_at = datetime.now(timezone.utc) - timedelta(seconds=61)
            db.commit()
        resent = self.client.post(
            "/api/v1/auth/resend-verification",
            headers=ORIGIN,
            json={"email": "traveler@example.test"},
        )
        self.assertEqual(resent.status_code, 202)
        self.assertEqual(len(self.email_sender.messages), sent_count + 1)
        self.assertEqual(
            self.client.post(
                "/api/v1/auth/verify-email",
                headers=ORIGIN,
                json={"email": "traveler@example.test", "code": self.email_sender.messages[0][1]},
            ).status_code,
            400,
        )
        self.assertEqual(
            self.client.post(
                "/api/v1/auth/verify-email",
                headers=ORIGIN,
                json={"email": "traveler@example.test", "code": self.sent_code()},
            ).status_code,
            200,
        )

        missing_reset = self.client.post(
            "/api/v1/auth/password-reset/request",
            headers=ORIGIN,
            json={"email": "unknown@example.test"},
        )
        known_reset = self.client.post(
            "/api/v1/auth/password-reset/request",
            headers=ORIGIN,
            json={"email": "traveler@example.test"},
        )
        self.assertEqual(missing_reset.status_code, known_reset.status_code)
        self.assertEqual(missing_reset.json(), known_reset.json())

    def test_password_reset_revokes_sessions_and_allows_new_password(self):
        self.register()
        self.client.post(
            "/api/v1/auth/verify-email",
            headers=ORIGIN,
            json={"email": "traveler@example.test", "code": self.sent_code()},
        )
        self.client.post(
            "/api/v1/auth/login",
            headers=ORIGIN,
            json={"email": "traveler@example.test", "password": PASSWORD},
        )

        requested = self.client.post(
            "/api/v1/auth/password-reset/request",
            headers=ORIGIN,
            json={"email": "traveler@example.test"},
        )
        self.assertEqual(requested.status_code, 202)
        code = self.sent_code("password_reset")
        reset = self.client.post(
            "/api/v1/auth/password-reset/confirm",
            headers=ORIGIN,
            json={
                "email": "traveler@example.test",
                "code": code,
                "new_password": "another-correct-passphrase",
            },
        )
        self.assertEqual(reset.status_code, 200)
        self.assertEqual(self.client.get("/api/v1/auth/me").status_code, 401)
        new_login = self.client.post(
            "/api/v1/auth/login",
            headers=ORIGIN,
            json={
                "email": "traveler@example.test",
                "password": "another-correct-passphrase",
            },
        )
        self.assertEqual(new_login.status_code, 200)

    def test_expired_session_is_unauthorized(self):
        self.register()
        self.client.post(
            "/api/v1/auth/verify-email",
            headers=ORIGIN,
            json={"email": "traveler@example.test", "code": self.sent_code()},
        )
        self.client.post(
            "/api/v1/auth/login",
            headers=ORIGIN,
            json={"email": "traveler@example.test", "password": PASSWORD},
        )
        with self.app.state.session_factory() as db:
            user_session = db.query(UserSession).one()
            user_session.expires_at = datetime.now(timezone.utc) - timedelta(seconds=1)
            db.commit()
        self.assertEqual(self.client.get("/api/v1/auth/me").status_code, 401)

    def test_registration_rate_limit_is_enforced(self):
        for attempt in range(5):
            response = self.register("limited@example.test")
            self.assertEqual(response.status_code, 202, msg=f"attempt {attempt + 1}")
        limited = self.register("limited@example.test")
        self.assertEqual(limited.status_code, 429)

    def test_email_delivery_failure_is_explicit(self):
        self.email_sender.fail = True
        failed_delivery = self.register("delivery@example.test")
        self.assertEqual(failed_delivery.status_code, 503)
        self.assertNotIn("provider detail", failed_delivery.text)

    def test_state_changing_auth_requires_allowed_origin(self):
        response = self.client.post(
            "/api/v1/auth/register",
            json={
                "full_name": "Test Traveler",
                "email": "origin@example.test",
                "password": PASSWORD,
            },
        )
        self.assertEqual(response.status_code, 403)


if __name__ == "__main__":
    unittest.main()

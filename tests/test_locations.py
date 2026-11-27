import tempfile
import unittest
from datetime import timedelta
from decimal import Decimal
from pathlib import Path
from unittest.mock import Mock

from fastapi.testclient import TestClient
from pydantic import SecretStr
from sqlalchemy import select

from backend.auth import utc_now
from backend.geocoding import GeocodingProviderError
from backend.location_schemas import LocationSuggestion
from backend.main import create_app
from backend.models import Base, GeocodingCache, RateLimitBucket
from backend.settings import Settings

ORIGIN = {"Origin": "http://localhost:3000"}
PASSWORD = "correct-horse-battery-staple"


class FakeEmailSender:
    def __init__(self):
        self.messages: list[tuple[str, str, str]] = []

    def send_verification_code(self, email: str, code: str, purpose: str) -> None:
        self.messages.append((email, code, purpose))


class FakeGeocoder:
    def __init__(self):
        self.search = Mock(
            return_value=[
                LocationSuggestion(
                    id="geo-1",
                    label="San Francisco, California, United States",
                    country="United States",
                    country_code="US",
                    state="California",
                    city="San Francisco",
                    latitude=Decimal("37.774900"),
                    longitude=Decimal("-122.419400"),
                )
            ]
        )


class ProfileAndLocationApiTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        db_path = Path(self.temp_dir.name) / "locations.sqlite3"
        settings = Settings(
            _env_file=None,
            app_env="test",
            database_url=f"sqlite+pysqlite:///{db_path.as_posix()}",
            auth_secret_key=SecretStr("test-auth-secret-key-that-is-at-least-32"),
        )
        self.email_sender = FakeEmailSender()
        self.geocoder = FakeGeocoder()
        self.app = create_app(
            settings,
            email_sender=self.email_sender,
            geocoder=self.geocoder,
        )
        Base.metadata.create_all(self.app.state.database_engine)
        self.client = TestClient(self.app)
        self.client.__enter__()
        self.csrf = self.authenticate(self.client, "traveler@example.test")
        self.addCleanup(self.cleanup)

    def cleanup(self):
        self.client.__exit__(None, None, None)
        self.temp_dir.cleanup()

    def authenticate(self, client: TestClient, email: str) -> str:
        registered = client.post(
            "/api/v1/auth/register",
            headers=ORIGIN,
            json={
                "full_name": "Location Tester",
                "email": email,
                "password": PASSWORD,
            },
        )
        if registered.status_code != 202:
            raise AssertionError(registered.text)
        code = next(
            message[1]
            for message in reversed(self.email_sender.messages)
            if message[0] == email and message[2] == "verify_email"
        )
        verified = client.post(
            "/api/v1/auth/verify-email",
            headers=ORIGIN,
            json={"email": email, "code": code},
        )
        if verified.status_code != 200:
            raise AssertionError(verified.text)
        login = client.post(
            "/api/v1/auth/login",
            headers=ORIGIN,
            json={"email": email, "password": PASSWORD},
        )
        if login.status_code != 200:
            raise AssertionError(login.text)
        return client.cookies.get("csrf_token")

    def mutate_headers(self, client: TestClient | None = None):
        active_client = client or self.client
        csrf = active_client.cookies.get("csrf_token")
        return {**ORIGIN, "X-CSRF-Token": csrf}

    def test_profile_and_location_crud_default_and_coordinate_consent(self):
        profile = self.client.get("/api/v1/users/me/profile")
        self.assertEqual(profile.status_code, 200)
        self.assertIsNone(profile.json()["default_location"])

        updated_profile = self.client.patch(
            "/api/v1/users/me/profile",
            headers=self.mutate_headers(),
            json={
                "full_name": "Updated Traveler",
                "preferred_currency": "eur",
                "locale": "en-GB",
                "timezone_name": "Europe/London",
            },
        )
        self.assertEqual(updated_profile.status_code, 200)
        self.assertEqual(updated_profile.json()["full_name"], "Updated Traveler")
        self.assertEqual(updated_profile.json()["preferred_currency"], "EUR")

        without_consent = self.client.post(
            "/api/v1/users/me/locations",
            headers=self.mutate_headers(),
            json={
                "country": "United States",
                "country_code": "us",
                "city": "San Francisco",
                "latitude": 37.7749,
                "longitude": -122.4194,
            },
        )
        self.assertEqual(without_consent.status_code, 422)

        created = self.client.post(
            "/api/v1/users/me/locations",
            headers=self.mutate_headers(),
            json={
                "label": "Home",
                "country": "United States",
                "country_code": "us",
                "city": "San Francisco",
                "latitude": 37.7749,
                "longitude": -122.4194,
                "source": "browser_geolocation",
                "coordinates_storage_consent": True,
            },
        )
        self.assertEqual(created.status_code, 201)
        location = created.json()
        self.assertEqual(location["country_code"], "US")
        self.assertIsNotNone(location["coordinates_consented_at"])

        default = self.client.put(
            f"/api/v1/users/me/locations/{location['id']}/default",
            headers=self.mutate_headers(),
        )
        self.assertEqual(default.status_code, 200)
        self.assertEqual(
            self.client.get("/api/v1/users/me/profile").json()["default_location"]["id"],
            location["id"],
        )

        updated_location = self.client.patch(
            f"/api/v1/users/me/locations/{location['id']}",
            headers=self.mutate_headers(),
            json={"city": "Oakland"},
        )
        self.assertEqual(updated_location.status_code, 200)
        self.assertEqual(updated_location.json()["city"], "Oakland")
        self.assertEqual(len(self.client.get("/api/v1/users/me/locations").json()), 1)

        deleted = self.client.delete(
            f"/api/v1/users/me/locations/{location['id']}",
            headers=self.mutate_headers(),
        )
        self.assertEqual(deleted.status_code, 204)
        self.assertIsNone(self.client.get("/api/v1/users/me/profile").json()["default_location"])
        self.assertEqual(self.client.get("/api/v1/users/me/locations").json(), [])

    def test_location_autocomplete_uses_cache_and_returns_attribution(self):
        url = "/api/v1/locations/search"
        first = self.client.post(
            url,
            headers=self.mutate_headers(),
            json={"query": "San Francisco", "limit": 5},
        )
        second = self.client.post(
            url,
            headers=self.mutate_headers(),
            json={"query": "San Francisco", "limit": 5},
        )
        self.assertEqual(first.status_code, 200)
        self.assertEqual(second.status_code, 200)
        self.assertEqual(first.json()["results"][0]["city"], "San Francisco")
        self.assertEqual(first.json()["attribution"], "Geoapify")
        self.geocoder.search.assert_called_once_with("San Francisco", 5)

        with self.app.state.session_factory() as db:
            cached = db.execute(select(GeocodingCache)).scalar_one()
            self.assertNotIn("San Francisco", cached.cache_key)

    def test_other_users_cannot_read_or_change_a_saved_location(self):
        user_a_location = self.client.post(
            "/api/v1/users/me/locations",
            headers=self.mutate_headers(),
            json={
                "country": "Canada",
                "country_code": "ca",
                "city": "Toronto",
            },
        ).json()

        other_client = TestClient(self.app)
        other_client.__enter__()
        self.addCleanup(lambda: other_client.__exit__(None, None, None))
        other_csrf = self.authenticate(other_client, "another@example.test")
        self.assertEqual(other_client.get("/api/v1/users/me/locations").json(), [])
        path = f"/api/v1/users/me/locations/{user_a_location['id']}"
        csrf_headers = {**ORIGIN, "X-CSRF-Token": other_csrf}
        self.assertEqual(
            other_client.patch(path, headers=csrf_headers, json={"city": "Changed"}).status_code,
            404,
        )
        self.assertEqual(other_client.delete(path, headers=csrf_headers).status_code, 404)
        self.assertEqual(other_client.put(f"{path}/default", headers=csrf_headers).status_code, 404)

    def test_geocoding_provider_failure_and_shared_rate_limit_are_explicit(self):
        self.geocoder.search.side_effect = GeocodingProviderError("private provider response")
        failure = self.client.post(
            "/api/v1/locations/search",
            headers=self.mutate_headers(),
            json={"query": "Portland"},
        )
        self.assertEqual(failure.status_code, 502)
        self.assertNotIn("private provider response", failure.text)

        auth = self.app.state.auth_service
        key_hash = auth.digest("geoapify:global", "rate-limit")
        with self.app.state.session_factory() as db:
            bucket = db.get(RateLimitBucket, key_hash)
            if bucket is None:
                bucket = RateLimitBucket(key_hash=key_hash, attempt_count=1)
                db.add(bucket)
            bucket.expires_at = utc_now() + timedelta(seconds=1)
            db.commit()
        limited = self.client.post(
            "/api/v1/locations/search",
            headers=self.mutate_headers(),
            json={"query": "Vancouver"},
        )
        self.assertEqual(limited.status_code, 429)

    def test_browser_geolocation_requires_explicit_permission(self):
        missing_consent = self.client.post(
            "/api/v1/users/me/locations",
            headers=self.mutate_headers(),
            json={
                "country": "India",
                "country_code": "in",
                "latitude": 30.9,
                "longitude": 75.8,
                "source": "browser_geolocation",
            },
        )
        self.assertEqual(missing_consent.status_code, 422)

    def test_profile_and_location_mutations_require_csrf(self):
        response = self.client.patch(
            "/api/v1/users/me/profile",
            headers=ORIGIN,
            json={"full_name": "No CSRF"},
        )
        self.assertEqual(response.status_code, 403)


if __name__ == "__main__":
    unittest.main()

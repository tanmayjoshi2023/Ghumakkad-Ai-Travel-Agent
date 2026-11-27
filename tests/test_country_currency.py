import tempfile
import unittest
from datetime import date, timedelta
from decimal import Decimal
from pathlib import Path
from unittest.mock import Mock

from fastapi.testclient import TestClient
from pydantic import SecretStr

from backend.country_currency import (
    currency_for_country,
    resolve_user_currency,
)
from backend.currency import CurrencyConversionService, ExchangeRateUnavailable
from backend.location_schemas import LocationSuggestion
from backend.main import create_app
from backend.models import Base
from backend.schemas import TripPlanningRequest
from backend.service import build_agent_prompt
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
                    id="geo-in",
                    label="Ludhiana, Punjab, India",
                    country="India",
                    country_code="IN",
                    state="Punjab",
                    city="Ludhiana",
                    latitude=Decimal("30.900965"),
                    longitude=Decimal("75.857276"),
                )
            ]
        )


class UnavailableRateProvider:
    def get_rate(self, base_currency: str, quote_currency: str):
        raise ExchangeRateUnavailable("FX offline")


class CountryCurrencyTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        db_path = Path(self.temp_dir.name) / "currency.sqlite3"
        settings = Settings(
            _env_file=None,
            app_env="test",
            database_url=f"sqlite+pysqlite:///{db_path.as_posix()}",
            auth_secret_key=SecretStr("test-auth-secret-key-that-is-at-least-32"),
        )
        self.email_sender = FakeEmailSender()
        self.app = create_app(
            settings,
            email_sender=self.email_sender,
            geocoder=FakeGeocoder(),
        )
        Base.metadata.create_all(self.app.state.database_engine)
        self.client = TestClient(self.app)
        self.client.__enter__()
        self.addCleanup(self.cleanup)

    def cleanup(self):
        self.client.__exit__(None, None, None)
        self.temp_dir.cleanup()

    def _register_and_login(self, email: str) -> None:
        reg = self.client.post(
            "/api/v1/auth/register",
            headers=ORIGIN,
            json={"full_name": "Aarav Sharma", "email": email, "password": PASSWORD},
        )
        self.assertEqual(reg.status_code, 202)
        code = next(
            msg[1]
            for msg in reversed(self.email_sender.messages)
            if msg[0] == email and msg[2] == "verify_email"
        )
        ver = self.client.post(
            "/api/v1/auth/verify-email",
            headers=ORIGIN,
            json={"email": email, "code": code},
        )
        self.assertEqual(ver.status_code, 200)
        login = self.client.post(
            "/api/v1/auth/login",
            headers=ORIGIN,
            json={"email": email, "password": PASSWORD},
        )
        self.assertEqual(login.status_code, 200)

    def _headers(self) -> dict[str, str]:
        return {**ORIGIN, "X-CSRF-Token": self.client.cookies.get("csrf_token", "")}

    def test_country_mapping_and_priority_resolution(self):
        self.assertEqual(currency_for_country("IN"), "INR")
        self.assertEqual(currency_for_country("us"), "USD")
        self.assertEqual(currency_for_country("GB"), "GBP")
        self.assertEqual(currency_for_country("DE"), "EUR")
        self.assertEqual(currency_for_country("JP"), "JPY")

        # 1. Explicit wins over profile/country
        res_explicit = resolve_user_currency(
            explicit_currency="eur",
            saved_profile_currency="INR",
            currency_overridden=True,
            country_code="IN",
            locale_tag="en-IN",
        )
        self.assertEqual(res_explicit.currency, "EUR")
        self.assertEqual(res_explicit.source, "explicit")

        # 2. Country resolves INR for Indian user even if saved column had legacy USD default
        res_country = resolve_user_currency(
            explicit_currency=None,
            saved_profile_currency="USD",
            currency_overridden=False,
            country_code="IN",
        )
        self.assertEqual(res_country.currency, "INR")
        self.assertEqual(res_country.source, "country")

        # 3. No region/override flags unresolved instead of silently assuming USD
        res_unresolved = resolve_user_currency(
            explicit_currency=None,
            saved_profile_currency="USD",
            currency_overridden=False,
            country_code=None,
            locale_tag="en-US",
        )
        self.assertIsNone(res_unresolved.currency)
        self.assertTrue(res_unresolved.selection_required)

    def test_indian_user_defaults_to_inr_and_preserves_saved_trip_currency(self):
        self._register_and_login("aarav@example.in")

        # Set Home Location in India without overriding currency
        loc_res = self.client.post(
            "/api/v1/users/me/locations",
            headers=self._headers(),
            json={
                "label": "Home",
                "country": "India",
                "country_code": "IN",
                "state": "Punjab",
                "city": "Ludhiana",
                "source": "manual",
                "coordinates_storage_consent": False,
            },
        )
        self.assertEqual(loc_res.status_code, 201)
        loc_id = loc_res.json()["id"]

        default_res = self.client.put(
            f"/api/v1/users/me/locations/{loc_id}/default",
            headers=self._headers(),
        )
        self.assertEqual(default_res.status_code, 200)

        profile = self.client.get("/api/v1/users/me/profile")
        self.assertEqual(profile.status_code, 200)
        body = profile.json()
        self.assertEqual(body["country_code"], "IN")
        self.assertEqual(body["preferred_currency"], "INR")
        self.assertEqual(body["resolved_currency"], "INR")
        self.assertEqual(body["locale"], "en-IN")
        self.assertFalse(body["currency_selection_required"])

        # Saving a trip without passing budget_currency uses INR automatically
        dep = (date.today() + timedelta(days=15)).isoformat()
        ret = (date.today() + timedelta(days=18)).isoformat()
        trip_res = self.client.post(
            "/api/v1/trips",
            headers=self._headers(),
            json={
                "origin": "Ludhiana",
                "destination": "Shimla",
                "departure_date": dep,
                "return_date": ret,
                "trip_type": "round_trip",
                "adults": 2,
                "children": 0,
                "rooms": 1,
                "budget_amount": 10000,
            },
        )
        self.assertEqual(trip_res.status_code, 201)
        trip_id = trip_res.json()["id"]
        self.assertEqual(trip_res.json()["budget_currency"], "INR")

        # Manual override to GBP updates profile, does NOT overwrite existing INR trip
        override = self.client.patch(
            "/api/v1/users/me/profile",
            headers=self._headers(),
            json={"preferred_currency": "GBP"},
        )
        self.assertEqual(override.status_code, 200)
        self.assertEqual(override.json()["preferred_currency"], "GBP")
        self.assertTrue(override.json()["currency_overridden"])

        saved_trip = self.client.get(f"/api/v1/trips/{trip_id}")
        self.assertEqual(saved_trip.status_code, 200)
        self.assertEqual(saved_trip.json()["trip"]["budget_currency"], "INR")

    def test_ai_prompt_preserves_inr_budget_without_usd_conversion(self):
        req = TripPlanningRequest(
            origin="New Delhi",
            destination="Goa",
            departure_date=date.today() + timedelta(days=10),
            return_date=date.today() + timedelta(days=13),
            budget_amount=Decimal("10000"),
            budget_currency="INR",
        )
        prompt = build_agent_prompt(req)
        self.assertIn("10000 INR (Indian Rupee)", prompt)
        self.assertIn("NEVER treat it as USD", prompt)

    def test_fx_unavailable_never_fabricates_rates(self):
        service = CurrencyConversionService(provider=UnavailableRateProvider())
        self.assertIsNone(service.convert(Decimal("10000"), "INR", "USD"))
        resp = self.client.get(
            "/api/v1/currency/convert",
            params={"amount": "10000", "source": "INR", "target": "GBP"},
        )
        self.assertIn(resp.status_code, (200,))

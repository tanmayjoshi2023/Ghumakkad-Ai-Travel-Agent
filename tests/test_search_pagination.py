import tempfile
import unittest
from datetime import date, timedelta
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient
from pydantic import SecretStr

from backend.geocoding import GeocodingProviderError
from backend.main import create_app
from backend.models import Base
from backend.result_normalization import normalize_provider_results
from backend.services.location_airport import LocationAirportService
from backend.settings import Settings

ORIGIN = {"Origin": "http://localhost:3000"}
PASSWORD = "correct-horse-battery-staple"


class FailingGeocoder:
    def search(self, query: str, limit: int):
        raise GeocodingProviderError("offline", status_code=503)


class FakeEmailSender:
    def __init__(self):
        self.messages: list[tuple[str, str, str]] = []

    def send_verification_code(self, email: str, code: str, purpose: str) -> None:
        self.messages.append((email, code, purpose))


class SearchPaginationApiTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        db_path = Path(self.temp_dir.name) / "pagination.sqlite3"
        settings = Settings(
            _env_file=None,
            app_env="test",
            database_url=f"sqlite+pysqlite:///{db_path.as_posix()}",
            auth_secret_key=SecretStr("test-auth-secret-key-that-is-at-least-32"),
            gemini_api_key=SecretStr("test-key"),
        )
        self.email_sender = FakeEmailSender()
        self.app = create_app(
            settings,
            email_sender=self.email_sender,
            geocoder=FailingGeocoder(),
        )
        Base.metadata.create_all(self.app.state.database_engine)
        # LIFO cleanup order: register temp_dir BEFORE engine.dispose so engine closes first
        self.addCleanup(self.temp_dir.cleanup)
        self.addCleanup(self.app.state.database_engine.dispose)

    def _auth_client(self, email: str) -> TestClient:
        client = TestClient(self.app)
        client.__enter__()
        self.addCleanup(lambda: client.__exit__(None, None, None))
        client.post(
            "/api/v1/auth/register",
            headers=ORIGIN,
            json={"full_name": "Tester", "email": email, "password": PASSWORD},
        )
        code = self.email_sender.messages[-1][1]
        client.post(
            "/api/v1/auth/verify-email",
            headers=ORIGIN,
            json={"email": email, "code": code},
        )
        client.post(
            "/api/v1/auth/login",
            headers=ORIGIN,
            json={"email": email, "password": PASSWORD},
        )
        return client

    def _csrf(self, c: TestClient) -> dict[str, str]:
        return {**ORIGIN, "X-CSRF-Token": c.cookies.get("csrf_token", "")}

    def test_three_letter_city_resolves_airport_and_currency_strings_parse(self):
        loc = LocationAirportService(geocoder=FailingGeocoder())
        res = loc.resolve_airport_for_query("Goa")
        self.assertIsNotNone(res.selected_airport)
        self.assertEqual(res.selected_airport.iata, "GOI")
        self.assertNotEqual(res.selected_airport.iata, "GOA")

        flights = normalize_provider_results(
            "flights",
            [
                {
                    "price": "4,599",
                    "airline_logo": "https://www.gstatic.com/flights/airline_logos/70px/6E.png",
                    "total_duration": 135,
                    "flights": [
                        {
                            "airline": "IndiGo",
                            "flight_number": "6E 501",
                            "departure_airport": {"id": "DEL", "name": "Delhi", "time": "08:00"},
                            "arrival_airport": {"id": "GOI", "name": "Goa", "time": "10:15"},
                            "duration": 135,
                        }
                    ],
                }
            ],
            "serpapi",
            None,
            {"currency": "INR"},
        )
        self.assertEqual(len(flights), 1)
        self.assertEqual(str(flights[0].fare), "4599")
        self.assertEqual(flights[0].currency, "INR")
        self.assertTrue(flights[0].airline_logo.endswith("/6E.png"))

        hotels = normalize_provider_results(
            "hotels",
            [
                {
                    "title": "Radisson Resort Goa Baga",
                    "neighborhood": "Baga, Goa",
                    "overall_rating": 4.4,
                    "reviews": 812,
                }
            ],
            "serpapi",
            None,
            {"currency": "INR"},
        )
        self.assertEqual(len(hotels), 1)
        self.assertEqual(hotels[0].name, "Radisson Resort Goa Baga")
        self.assertEqual(hotels[0].address, "Baga, Goa")

    def test_orchestrated_initial_limits_cursor_pagination_and_ownership(self):
        user1 = self._auth_client("owner@example.in")
        user2 = self._auth_client("other@example.in")
        dep = (date.today() + timedelta(days=14)).isoformat()
        ret = (date.today() + timedelta(days=17)).isoformat()

        flight_calls = 0
        hotel_calls = 0

        def fake_serpapi(params):
            nonlocal flight_calls, hotel_calls
            if params["engine"] == "google_flights":
                flight_calls += 1
                return {
                    "best_flights": [
                        {
                            "price": 4200 + i * 150,
                            "total_duration": 120 + i,
                            "flights": [
                                {
                                    "airline": f"Airline {i}",
                                    "flight_number": f"AI {100 + i}",
                                    "departure_airport": {"id": "DEL", "time": f"{dep} 0{i % 9 + 1}:00"},
                                    "arrival_airport": {"id": "BOM", "time": f"{dep} 1{i % 9}:00"},
                                    "duration": 120 + i,
                                }
                            ],
                        }
                        for i in range(9)
                    ]
                }
            hotel_calls += 1
            if params.get("next_page_token") == "page-2-token":
                return {
                    "properties": [
                        {
                            "name": f"Continuation Hotel {i}",
                            "address": "Goa",
                            "overall_rating": 4.3,
                            "reviews": 110 + i,
                            "rate_per_night": {"extracted_lowest": 3500 + i * 100},
                        }
                        for i in range(4)
                    ]
                }
            return {
                "serpapi_pagination": {"next_page_token": "page-2-token"},
                "properties": [
                    {
                        "name": f"Radisson Stay {i}",
                        "address": "Goa",
                        "overall_rating": 4.5,
                        "reviews": 200 + i,
                        "rate_per_night": {"extracted_lowest": 4000 + i * 100},
                    }
                    for i in range(10)
                ],
            }

        with patch("backend.services.flight_service.search_serpapi", side_effect=fake_serpapi), patch(
            "backend.services.hotel_service.search_serpapi", side_effect=fake_serpapi
        ):
            init_resp = user1.post(
                "/api/v1/orchestrated-search",
                headers=self._csrf(user1),
                json={
                    "origin": "New Delhi",
                    "destination": "Goa",
                    "departure_date": dep,
                    "return_date": ret,
                    "trip_type": "round_trip",
                    "adults": 1,
                    "children": 0,
                    "rooms": 1,
                    "travel_class": "economy",
                    "currency": "INR",
                    "modes": ["flights", "hotels"],
                },
            )
            self.assertEqual(init_resp.status_code, 200)
            payload = init_resp.json()
            exec_id = payload["execution_id"]
            self.assertIsNotNone(exec_id)

            # Initial batch must return at most 5 flights and 8 hotels
            self.assertEqual(len(payload["flights"]["normalized_results"]), 5)
            self.assertEqual(payload["flights_pagination"]["total_available"], 9)
            self.assertTrue(payload["flights_pagination"]["has_more"])
            self.assertEqual(len(payload["hotels"]["normalized_results"]), 8)
            self.assertEqual(payload["hotels_pagination"]["total_available"], 10)
            self.assertTrue(payload["hotels_pagination"]["has_more"])
            self.assertTrue(payload["hotels_pagination"]["provider_has_more"])

            # Cross-user ownership enforcement -> 404
            forbidden = user2.get(
                f"/api/v1/orchestrated-search/{exec_id}/results",
                params={"category": "flights", "cursor": 5, "limit": 5},
            )
            self.assertEqual(forbidden.status_code, 404)

            # Next flight page served from cached search without re-calling Google Flights
            page2_flights = user1.get(
                f"/api/v1/orchestrated-search/{exec_id}/results",
                params={"category": "flights", "cursor": 5, "limit": 5},
            )
            self.assertEqual(page2_flights.status_code, 200)
            fp2 = page2_flights.json()
            self.assertEqual(len(fp2["items"]), 4)
            self.assertFalse(fp2["pagination"]["has_more"])
            self.assertEqual(flight_calls, 1)

            # Hotel page 2 combines cached items 8..10 + fetches next_page_token for 10..14 without repeating initial search
            page2_hotels = user1.get(
                f"/api/v1/orchestrated-search/{exec_id}/results",
                params={"category": "hotels", "cursor": 8, "limit": 8},
            )
            self.assertEqual(page2_hotels.status_code, 200)
            hp2 = page2_hotels.json()
            self.assertEqual(len(hp2["items"]), 6)
            self.assertEqual(hp2["items"][0]["name"], "Radisson Stay 8")
            self.assertEqual(hp2["items"][2]["name"], "Continuation Hotel 0")
            self.assertFalse(hp2["pagination"]["has_more"])
            self.assertEqual(hotel_calls, 2)

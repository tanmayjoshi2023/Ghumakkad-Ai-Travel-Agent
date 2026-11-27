import tempfile
import unittest
from datetime import date, timedelta
from decimal import Decimal
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient
from pydantic import SecretStr

from backend.bus_search import (
    BusSearchResult,
    BusSearchService,
    LicensedHttpBusProvider,
)
from backend.currency import CurrencyConversionService, ExchangeRate
from backend.geocoding import GeocodingProviderError
from backend.main import create_app
from backend.models import Base
from backend.places import PlaceResult, PlacesProviderError
from backend.services.bus_service import BusService
from backend.services.comparison_service import TravelComparisonService
from backend.services.flight_service import FlightSearchService
from backend.services.hotel_service import HotelDiscoveryService
from backend.services.live_discovery import LiveDiscoveryService, build_google_maps_url
from backend.services.location_airport import LocationAirportService
from backend.services.orchestration import OrchestratedSearchRequest, TravelSearchOrchestrator
from backend.services.recommendations import RecommendationService
from backend.settings import Settings

ORIGIN = {"Origin": "http://localhost:3000"}
PASSWORD = "correct-horse-battery-staple"


class FailingGeocoder:
    def search(self, query: str, limit: int):
        raise GeocodingProviderError("Provider rejected key", status_code=401)


class FakeBusProvider:
    name = "mock-bus-partner"

    def search(self, origin, destination, departure_date, return_date, adults, children):
        return [
            BusSearchResult(
                operator="IndoExpress Volvo",
                bus_type="AC Sleeper",
                air_conditioned=True,
                sleeper=True,
                departure_time="22:00",
                arrival_time="05:30",
                duration_minutes=450,
                boarding_location="Ludhiana ISBT",
                dropping_location="Delhi Kashmiri Gate",
                fare=Decimal("850"),
                currency="INR",
                seats_available=14,
                booking_url="https://example.com/bus/1",
                provider=self.name,
            )
        ]


class FakeRateProvider:
    def get_rate(self, base_currency: str, quote_currency: str) -> ExchangeRate:
        from datetime import datetime, timezone

        return ExchangeRate(
            base_currency=base_currency,
            quote_currency=quote_currency,
            rate=Decimal("85.00"),
            provider="test-ecb",
            rate_date=date.today(),
            fetched_at=datetime.now(timezone.utc),
        )


class FakeEmailSender:
    def __init__(self):
        self.messages: list[tuple[str, str, str]] = []

    def send_verification_code(self, email: str, code: str, purpose: str) -> None:
        self.messages.append((email, code, purpose))


class ModularServicesTests(unittest.TestCase):
    def test_ludhiana_smart_airport_ranking_prefers_operational_hub_over_limited_airfield(self):
        service = LocationAirportService(geocoder=FailingGeocoder())
        resolution = service.resolve_airport_for_query("Ludhiana, Punjab, India")
        self.assertEqual(resolution.location.resolution_source, "verified_directory")
        self.assertIsNotNone(resolution.selected_airport)
        # Chandigarh (IXC) or Delhi (DEL) must outrank limited Sahnewal (LUH)
        self.assertIn(resolution.selected_airport.iata, {"IXC", "DEL", "ATQ"})
        self.assertNotEqual(resolution.selected_airport.iata, "LUH")
        alt_codes = {a.iata for a in resolution.alternatives}
        self.assertIn("DEL", alt_codes | {resolution.selected_airport.iata})

        override = service.resolve_airport_for_query(
            "Ludhiana, Punjab, India",
            explicit_iata="DEL",
        )
        self.assertEqual(override.selected_airport.iata, "DEL")
        self.assertEqual(override.selection_mode, "manual_override")

    def test_orchestrator_runs_parallel_and_handles_partial_success_and_comparison(self):
        dep = date.today() + timedelta(days=14)
        ret = date.today() + timedelta(days=17)

        def fake_serpapi(params):
            if params["engine"] == "google_flights":
                return {
                    "best_flights": [
                        {
                            "price": 120,
                            "total_duration": 70,
                            "flights": [
                                {
                                    "airline": "IndiGo",
                                    "flight_number": "6E 202",
                                    "departure_airport": {"id": "IXC", "time": f"{dep} 09:00"},
                                    "arrival_airport": {"id": "DEL", "time": f"{dep} 10:10"},
                                    "duration": 70,
                                }
                            ],
                        }
                    ]
                }
            return {
                "properties": [
                    {
                        "name": "The Connaught",
                        "address": "New Delhi",
                        "overall_rating": 4.6,
                        "reviews": 320,
                        "thumbnail": "https://example.com/hotel.jpg",
                        "link": "https://hotel.example.com/connaught",
                        "rate_per_night": {"extracted_lowest": 95},
                        "total_rate": {"extracted_lowest": 285},
                    }
                ]
            }

        loc = LocationAirportService(geocoder=FailingGeocoder())
        conv = CurrencyConversionService(provider=FakeRateProvider())
        orch = TravelSearchOrchestrator(
            location_service=loc,
            flight_service=FlightSearchService(),
            bus_service=BusService(provider=FakeBusProvider()),
            hotel_service=HotelDiscoveryService(),
            comparison_service=TravelComparisonService(conv),
            conversion_service=conv,
        )

        with patch("backend.services.flight_service.search_serpapi", side_effect=fake_serpapi), patch(
            "backend.services.hotel_service.search_serpapi", side_effect=fake_serpapi
        ):
            res = orch.execute(
                OrchestratedSearchRequest(
                    origin="Ludhiana, Punjab, India",
                    destination="Delhi",
                    departure_date=dep,
                    return_date=ret,
                    currency="INR",
                    modes=["flights", "buses", "hotels"],
                )
            )

        self.assertEqual(res.overall_status, "COMPLETED")
        self.assertEqual(res.flights.status, "success")
        self.assertEqual(res.buses.status, "available")
        self.assertEqual(res.hotels.status, "success")
        self.assertEqual(res.hotels.normalized_results[0].booking_url_kind, "direct_hotel")
        self.assertEqual(res.comparison.flight_count, 1)
        self.assertEqual(res.comparison.bus_count, 1)
        insight_cats = {i.category for i in res.comparison.insights}
        self.assertEqual(insight_cats, {"cheapest", "fastest", "best_value", "most_convenient"})

    def test_recommendations_adapt_dynamically_to_search_context_and_geography(self):
        class FakeSerpLocal:
            def search_query(self, *, kind, location_query, limit=12, query_override=None):
                if "shimla" in location_query.casefold() or "himachal" in (query_override or "").casefold():
                    return [
                        PlaceResult(
                            kind="attraction",
                            provider="serpapi_local",
                            name="Kufri Himalayan Nature Park",
                            address="Kufri, Himachal Pradesh, India",
                            latitude=Decimal("31.0979"),
                            longitude=Decimal("77.2678"),
                            rating=Decimal("4.5"),
                            review_count=1240,
                            website="https://example.test/kufri",
                        )
                    ]
                return [
                    PlaceResult(
                        kind="attraction",
                        provider="serpapi_local",
                        name="Chapora Fort",
                        address="Chapora, Goa, India",
                        latitude=Decimal("15.6050"),
                        longitude=Decimal("73.7376"),
                        rating=Decimal("4.4"),
                        review_count=3100,
                    )
                ]

        loc = LocationAirportService(geocoder=FailingGeocoder())
        rec = RecommendationService(
            geocoder=FailingGeocoder(),
            serpapi_local=FakeSerpLocal(),
            location_airport_service=loc,
        )
        shimla_feed = rec.discover(search_destinations=["Shimla"], limit=4)
        self.assertEqual(shimla_feed.status, "personalized")
        self.assertIn("Kufri Himalayan Nature Park", shimla_feed.recommendations[0].name)
        self.assertEqual(shimla_feed.recommendations[0].booking_url, None)

        goa_feed = rec.discover(explicit_query="Goa", limit=4)
        self.assertEqual(goa_feed.status, "query_based")
        self.assertEqual(goa_feed.recommendations[0].name, "Chapora Fort")

        empty_feed = rec.discover()
        self.assertEqual(empty_feed.status, "needs_context")
        self.assertEqual(empty_feed.recommendations, [])

    def test_live_discovery_provider_isolation_and_maps_url(self):
        class FailingSerp:
            def search_query(self, **kwargs):
                raise PlacesProviderError("SerpApi down")

        class WorkingGeo:
            def search(self, kind, latitude, longitude, radius_meters, limit):
                return [
                    PlaceResult(
                        kind=kind,
                        provider="geoapify",
                        name="Lakkar Bazaar Cafe",
                        address="The Mall, Shimla",
                        latitude=Decimal("31.1050"),
                        longitude=Decimal("77.1750"),
                        rating=None,
                        website="https://lakkar.example.test",
                    )
                ]

        class OkGeocoder:
            def search(self, query, limit):
                from backend.location_schemas import LocationSuggestion

                return [
                    LocationSuggestion(
                        id="1",
                        label="Shimla, Himachal Pradesh, India",
                        country="India",
                        country_code="IN",
                        latitude=Decimal("31.1048"),
                        longitude=Decimal("77.1734"),
                    )
                ]

        live = LiveDiscoveryService(
            geocoder=OkGeocoder(),
            geoapify_places=WorkingGeo(),
            serpapi_local=FailingSerp(),
        )
        res = live.search(query="Shimla", kind="restaurant")
        self.assertEqual(res.overall_status, "partial")
        self.assertEqual(len(res.places), 1)
        self.assertIsNone(res.places[0].rating)
        self.assertEqual(
            res.places[0].maps_url,
            "https://www.google.com/maps/search/?api=1&query=31.1050,77.1750",
        )
        self.assertEqual(
            build_google_maps_url(name="Test Venue", address="Shimla, HP"),
            "https://www.google.com/maps/search/?api=1&query=Test+Venue%2C+Shimla%2C+HP",
        )
        self.assertIsNone(build_google_maps_url())

    def test_bus_http_adapter_freshness_caching_and_errors(self):
        import io
        from urllib.error import HTTPError

        provider = LicensedHttpBusProvider(
            provider_name="seatseller",
            api_base_url="https://bus-partner.example.test/api",
            api_key="partner-secret",
            affiliate_base_url="https://partner-book.example.test/go",
            affiliate_id="AFF123",
        )
        service = BusSearchService(provider, cache_ttl_seconds=300)
        dep = date.today() + timedelta(days=5)

        class FakeHttpResp:
            def __enter__(self):
                return self

            def __exit__(self, *args):
                return False

            def read(self, n=-1):
                return b'{"results":[{"operator":"HRTC Himsuta","bus_type":"AC Volvo","fare":"920","currency":"INR","seats_available":11,"departure_time":"21:30","arrival_time":"06:00","duration_minutes":510}]}'

        with patch("backend.bus_search.urlopen", return_value=FakeHttpResp()) as mock_open:
            first = service.search("Delhi", "Shimla", dep, None, 1, 0)
            second = service.search("Delhi", "Shimla", dep, None, 1, 0)

        self.assertEqual(mock_open.call_count, 1)
        self.assertEqual(first.freshness_status, "live")
        self.assertEqual(second.freshness_status, "last_observed")
        self.assertEqual(first.results[0].booking_link_kind, "affiliate_search")
        self.assertIn("affiliate_id=AFF123", first.results[0].booking_url or "")

        service_err = BusSearchService(provider, cache_ttl_seconds=300)
        auth_err = HTTPError("https://bus-partner.example.test", 401, "Unauthorized", {}, io.BytesIO(b""))
        with patch("backend.bus_search.urlopen", side_effect=auth_err):
            failed = service_err.search("Delhi", "Shimla", dep, None, 1, 0)
        self.assertEqual(failed.status, "error")
        self.assertIn("credentials", failed.message.lower())


class PlatformApiRoutesTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        db_path = Path(self.temp_dir.name) / "platform.sqlite3"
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
        self.client = TestClient(self.app)
        self.client.__enter__()
        self.addCleanup(self.cleanup)

    def cleanup(self):
        self.client.__exit__(None, None, None)
        self.temp_dir.cleanup()

    def _auth_client(self, email: str) -> TestClient:
        c = TestClient(self.app)
        c.__enter__()
        self.addCleanup(lambda: c.__exit__(None, None, None))
        c.post("/api/v1/auth/register", headers=ORIGIN, json={"full_name": "User", "email": email, "password": PASSWORD})
        code = self.email_sender.messages[-1][1]
        c.post("/api/v1/auth/verify-email", headers=ORIGIN, json={"email": email, "code": code})
        c.post("/api/v1/auth/login", headers=ORIGIN, json={"email": email, "password": PASSWORD})
        return c

    def _csrf(self, c: TestClient) -> dict[str, str]:
        return {**ORIGIN, "X-CSRF-Token": c.cookies.get("csrf_token", "")}

    def test_traveller_ownership_preferences_and_airports_routes(self):
        u1 = self._auth_client("u1@example.test")
        u2 = self._auth_client("u2@example.test")

        # Create traveller for u1
        created = u1.post(
            "/api/v1/users/me/travellers",
            headers=self._csrf(u1),
            json={"full_name": "Aarav Singh", "age": 32, "gender": "male", "relationship_label": "Self"},
        )
        self.assertEqual(created.status_code, 201)
        t_id = created.json()["id"]

        # u2 cannot access or delete u1's traveller
        self.assertEqual(len(u2.get("/api/v1/users/me/travellers").json()), 0)
        self.assertEqual(
            u2.delete(f"/api/v1/users/me/travellers/{t_id}", headers=self._csrf(u2)).status_code,
            404,
        )

        # Preferences & repeated filter learning
        pref = u1.patch(
            "/api/v1/users/me/preferences",
            headers=self._csrf(u1),
            json={"travel_interests": ["mountains", "hill_stations"]},
        )
        self.assertEqual(pref.status_code, 200)
        self.assertEqual(pref.json()["travel_interests"], ["mountains", "hill_stations"])

        # First filter use does NOT promote saved_filters
        u1.post(
            "/api/v1/users/me/preferences/record-filter-usage",
            headers=self._csrf(u1),
            json={"max_stops": 0, "min_hotel_rating": 4.0},
        )
        self.assertEqual(u1.get("/api/v1/users/me/preferences").json()["saved_filters"], {})

        # Second repeated use promotes saved_filters for opt-in prompt
        second = u1.post(
            "/api/v1/users/me/preferences/record-filter-usage",
            headers=self._csrf(u1),
            json={"max_stops": 0, "min_hotel_rating": 4.0},
        )
        self.assertEqual(second.json()["saved_filters"]["max_stops"], 0)

        # Airport resolution endpoint
        airport_res = u1.post(
            "/api/v1/airports/resolve",
            json={"query": "Ludhiana, Punjab, India"},
        )
        self.assertEqual(airport_res.status_code, 200)
        self.assertIn(airport_res.json()["selected_airport"]["iata"], {"IXC", "DEL", "ATQ"})

        # Personalized recommendations endpoint returns honest context-driven shape
        recs = u1.get("/api/v1/recommendations")
        self.assertEqual(recs.status_code, 200)
        self.assertEqual(recs.json()["status"], "needs_context")
        self.assertEqual(recs.json()["recommendations"], [])

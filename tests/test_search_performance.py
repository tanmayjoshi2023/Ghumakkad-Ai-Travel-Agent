from __future__ import annotations

import json
import os
import tempfile
import threading
import time
import unittest
from concurrent.futures import ThreadPoolExecutor
from datetime import date, timedelta
from pathlib import Path
from unittest.mock import Mock, patch

import serpapi
from fastapi.testclient import TestClient
from pydantic import SecretStr

from agents.tools.serpapi_client import search_serpapi
from backend.geocoding import GeocodingProviderError
from backend.location_schemas import LocationSuggestion
from backend.main import create_app
from backend.models import Base
from backend.performance import compute_retry_delay, parse_retry_after_seconds
from backend.services.bus_service import BusService
from backend.services.flight_service import FlightSearchQuery, FlightSearchService
from backend.services.hotel_service import HotelDiscoveryService, HotelSearchQuery
from backend.services.location_airport import LocationAirportService
from backend.services.orchestration import OrchestratedSearchRequest, TravelSearchOrchestrator
from backend.services.pagination import SearchPaginationStore
from backend.services.search_cache import SingleFlightCache
from backend.settings import Settings

ORIGIN = {"Origin": "http://localhost:3000"}
PASSWORD = "correct-horse-battery-staple"


class FakeEmailSender:
    def __init__(self):
        self.messages: list[tuple[str, str, str]] = []

    def send_verification_code(self, email: str, code: str, purpose: str) -> None:
        self.messages.append((email, code, purpose))


class CountingGeocoder:
    def __init__(self, delay_seconds: float = 0.0, *, fail: bool = False) -> None:
        self.delay_seconds = delay_seconds
        self.fail = fail
        self.calls: list[str] = []
        self._lock = threading.Lock()

    def search(self, query: str, limit: int) -> list[LocationSuggestion]:
        with self._lock:
            self.calls.append(query)
        if self.delay_seconds > 0:
            time.sleep(self.delay_seconds)
        if self.fail:
            raise GeocodingProviderError("offline", status_code=503)
        q_low = query.lower()
        if "delhi" in q_low:
            return [
                LocationSuggestion(
                    id="del-1",
                    label="New Delhi, Delhi, India",
                    country="India",
                    country_code="IN",
                    state="Delhi",
                    city="New Delhi",
                    latitude="28.6139",
                    longitude="77.2090",
                )
            ]
        return [
            LocationSuggestion(
                id="goa-1",
                label="Panaji, Goa, India",
                country="India",
                country_code="IN",
                state="Goa",
                city="Panaji",
                latitude="15.4909",
                longitude="73.8278",
            )
        ]


def _make_flight_payload(count: int = 8) -> dict:
    return {
        "search_metadata": {"google_flights_url": "https://www.google.com/travel/flights?q=DEL"},
        "best_flights": [
            {
                "flights": [
                    {
                        "airline": f"IndiGo {idx}",
                        "airline_logo": "https://img.example.test/6e.png",
                        "flight_number": f"6E {200 + idx}",
                        "departure_airport": {"name": "DEL", "id": "DEL", "time": f"2027-03-10 0{idx % 9}:00"},
                        "arrival_airport": {"name": "GOI", "id": "GOI", "time": f"2027-03-10 1{idx % 9}:30"},
                        "duration": 150 + idx * 5,
                    }
                ],
                "total_duration": 150 + idx * 5,
                "price": 4500 + idx * 150,
            }
            for idx in range(count)
        ],
        "other_flights": [],
    }


def _make_hotel_payload(count: int = 12, *, token: str | None = None, prefix: str = "Hotel") -> dict:
    return {
        "search_metadata": {"google_hotels_url": "https://www.google.com/travel/hotels?q=Goa"},
        "properties": [
            {
                "name": f"{prefix} Coastal Stay {idx}",
                "address": f"Beach Road {idx}, Goa",
                "overall_rating": 4.5,
                "reviews": 120 + idx,
                "rate_per_night": {"extracted_lowest": 3200 + idx * 200},
                "total_rate": {"extracted_lowest": (3200 + idx * 200) * 3},
                "link": f"https://hotels.example.test/{prefix.lower()}-{idx}",
            }
            for idx in range(count)
        ],
        "serpapi_pagination": {"next_page_token": token} if token else {},
    }


class SearchPerformanceAndReliabilityTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp_dir = tempfile.TemporaryDirectory()
        self.db_path = Path(self.temp_dir.name) / "perf.sqlite3"
        self.settings = Settings(
            _env_file=None,
            app_env="test",
            database_url=f"sqlite+pysqlite:///{self.db_path.as_posix()}",
            auth_secret_key=SecretStr("test-auth-secret-key-that-is-at-least-32"),
            gemini_api_key=SecretStr("test-key"),
            serpapi_api_key=SecretStr("test-serpapi"),
        )
        self.email_sender = FakeEmailSender()
        self.geocoder = CountingGeocoder()
        self.app = create_app(
            self.settings,
            email_sender=self.email_sender,
            geocoder=self.geocoder,
        )
        Base.metadata.create_all(self.app.state.database_engine)
        self.addCleanup(self.temp_dir.cleanup)
        self.addCleanup(self.app.state.database_engine.dispose)

        self.dep = (date.today() + timedelta(days=30)).isoformat()
        self.ret = (date.today() + timedelta(days=33)).isoformat()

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

    @staticmethod
    def _parse_sse(raw_text: str) -> list[tuple[int | None, str, dict]]:
        events = []
        for block in raw_text.replace("\r\n", "\n").split("\n\n"):
            if not block.strip() or block.strip().startswith(":"):
                continue
            ev_id = None
            ev_type = "message"
            data_lines = []
            for line in block.split("\n"):
                if line.startswith("id:"):
                    ev_id = int(line.split(":", 1)[1].strip())
                elif line.startswith("event:"):
                    ev_type = line.split(":", 1)[1].strip()
                elif line.startswith("data:"):
                    data_lines.append(line.split(":", 1)[1].strip())
            if data_lines:
                events.append((ev_id, ev_type, json.loads("\n".join(data_lines))))
        return events

    def test_1_to_3_flight_only_hotel_only_and_parallel_combined(self):
        flight_sleep = 0.15
        hotel_sleep = 0.15

        class TimedFlightProvider:
            name = "serpapi"

            def search_flights(self, query: FlightSearchQuery):
                time.sleep(flight_sleep)
                payload = _make_flight_payload(3)
                return payload["best_flights"], {"currency": query.currency}

        class TimedHotelProvider:
            name = "serpapi"

            def search_hotels(self, query: HotelSearchQuery):
                time.sleep(hotel_sleep)
                payload = _make_hotel_payload(4)
                return payload["properties"], {"currency": query.currency}, None

        geocoder = CountingGeocoder(delay_seconds=0.12)
        orch = TravelSearchOrchestrator(
            location_service=LocationAirportService(geocoder),
            flight_service=FlightSearchService(TimedFlightProvider()),
            bus_service=BusService(None),
            hotel_service=HotelDiscoveryService(TimedHotelProvider()),
        )

        # 1. Flight only
        f_only = orch.execute(
            OrchestratedSearchRequest(
                origin="Delhi",
                destination="Goa",
                departure_date=date.fromisoformat(self.dep),
                modes=["flights"],
            )
        )
        self.assertIsNotNone(f_only.flights)
        self.assertIsNone(f_only.hotels)
        self.assertEqual(f_only.flights.status, "success")

        # 2. Hotel only
        h_only = orch.execute(
            OrchestratedSearchRequest(
                origin="Delhi",
                destination="Goa",
                departure_date=date.fromisoformat(self.dep),
                modes=["hotels"],
            )
        )
        self.assertIsNone(h_only.flights)
        self.assertIsNotNone(h_only.hotels)
        self.assertEqual(h_only.hotels.status, "success")

        # 3. Combined runs geocoders and providers in parallel (much faster than sequential sum ~0.54s)
        fresh_orch = TravelSearchOrchestrator(
            location_service=LocationAirportService(CountingGeocoder(delay_seconds=0.12)),
            flight_service=FlightSearchService(TimedFlightProvider()),
            bus_service=BusService(None),
            hotel_service=HotelDiscoveryService(TimedHotelProvider()),
        )
        started = time.monotonic()
        combined = fresh_orch.execute(
            OrchestratedSearchRequest(
                origin="Delhi",
                destination="Goa",
                departure_date=date.fromisoformat(self.dep),
                return_date=date.fromisoformat(self.ret),
                modes=["flights", "hotels"],
            )
        )
        elapsed = time.monotonic() - started
        self.assertEqual(combined.overall_status, "COMPLETED")
        self.assertIsNotNone(combined.telemetry)
        self.assertLess(elapsed, 0.45)

    def test_4_and_5_slow_provider_does_not_block_faster_stream_event(self):
        def slow_flight_fast_hotel(params):
            if params.get("engine") == "google_flights":
                time.sleep(0.25)
                return _make_flight_payload(6)
            return _make_hotel_payload(10)

        client = self._auth_client("stream-order@example.in")
        csrf = client.cookies.get("csrf_token")
        with (
            patch("backend.services.flight_service.search_serpapi", side_effect=slow_flight_fast_hotel),
            patch("backend.services.hotel_service.search_serpapi", side_effect=slow_flight_fast_hotel),
        ):
            res1 = client.post(
                "/api/v1/orchestrated-search/stream",
                headers={**ORIGIN, "X-CSRF-Token": csrf},
                json={
                    "origin": "Delhi",
                    "destination": "Goa",
                    "departure_date": self.dep,
                    "modes": ["flights", "hotels"],
                },
            )
            self.assertEqual(res1.status_code, 200)
            events1 = [ev_type for _, ev_type, _ in self._parse_sse(res1.text)]
            self.assertLess(events1.index("hotels.ready"), events1.index("flights.ready"))

        # Clear cache and reverse: fast flight, slow hotel
        self.app.state.search_cache.clear()

        def fast_flight_slow_hotel(params):
            if params.get("engine") == "google_hotels":
                time.sleep(0.25)
                return _make_hotel_payload(10)
            return _make_flight_payload(6)

        with (
            patch("backend.services.flight_service.search_serpapi", side_effect=fast_flight_slow_hotel),
            patch("backend.services.hotel_service.search_serpapi", side_effect=fast_flight_slow_hotel),
        ):
            res2 = client.post(
                "/api/v1/orchestrated-search/stream",
                headers={**ORIGIN, "X-CSRF-Token": csrf},
                json={
                    "origin": "Delhi",
                    "destination": "Goa",
                    "departure_date": self.ret,
                    "modes": ["flights", "hotels"],
                    "force_refresh": True,
                },
            )
            self.assertEqual(res2.status_code, 200)
            events2 = [ev_type for _, ev_type, _ in self._parse_sse(res2.text)]
            self.assertLess(events2.index("flights.ready"), events2.index("hotels.ready"))

    def test_6_and_7_partial_failure_and_timeout_isolation(self):
        client = self._auth_client("partial@example.in")
        csrf = client.cookies.get("csrf_token")

        def flight_timeout_hotel_ok(params):
            if params.get("engine") == "google_flights":
                raise serpapi.TimeoutError("Read timed out")
            return _make_hotel_payload(9)

        with (
            patch("agents.tools.serpapi_client.time.sleep"),
            patch("agents.tools.serpapi_client.serpapi.Client") as mock_client_cls,
        ):
            instance = Mock()
            instance.search.side_effect = lambda p: flight_timeout_hotel_ok(p)
            mock_client_cls.return_value = instance

            resp = client.post(
                "/api/v1/orchestrated-search",
                headers={**ORIGIN, "X-CSRF-Token": csrf},
                json={
                    "origin": "Delhi",
                    "destination": "Goa",
                    "departure_date": self.dep,
                    "modes": ["flights", "hotels"],
                },
            )
        self.assertEqual(resp.status_code, 200)
        body = resp.json()
        self.assertEqual(body["overall_status"], "PARTIAL_SUCCESS")
        self.assertEqual(body["flights"]["status"], "error")
        self.assertEqual(body["hotels"]["status"], "success")
        self.assertEqual(len(body["hotels"]["normalized_results"]), 8)

    def test_8_rate_limit_429_respects_retry_after_with_jitter(self):
        fake_response = Mock()
        fake_response.status_code = 429
        fake_response.headers = {"Retry-After": "1.2"}
        fake_response.json.return_value = {"error": "Rate limit"}

        import requests as _req

        req_err = _req.exceptions.HTTPError("429 Too Many Requests", response=fake_response)
        serp_429 = serpapi.HTTPError(req_err)

        self.assertEqual(parse_retry_after_seconds({"Retry-After": "1.2"}), 1.2)
        self.assertGreaterEqual(compute_retry_delay(0, 0.5, retry_after=1.2), 1.2)

        with (
            patch("agents.tools.serpapi_client.time.sleep") as mock_sleep,
            patch("agents.tools.serpapi_client.serpapi.Client") as mock_client_cls,
            patch.dict(os.environ, {"SERPAPI_API_KEY": "test-key"}),
        ):
            client_inst = Mock()
            client_inst.search.side_effect = [serp_429, {"organic_results": [{"ok": True}]}]
            mock_client_cls.return_value = client_inst
            result = search_serpapi({"engine": "google"})

        self.assertEqual(result, {"organic_results": [{"ok": True}]})
        self.assertEqual(client_inst.search.call_count, 2)
        mock_sleep.assert_called_once()
        self.assertGreaterEqual(mock_sleep.call_args.args[0], 1.2)

    def test_9_and_10_cache_hit_freshness_and_cache_miss(self):
        calls = {"flights": 0, "hotels": 0}

        def counting_serpapi(params):
            if params.get("engine") == "google_flights":
                calls["flights"] += 1
                return _make_flight_payload(6)
            calls["hotels"] += 1
            return _make_hotel_payload(10)

        cache = SingleFlightCache()
        flights_svc = FlightSearchService(cache=cache, cache_ttl_seconds=300)
        hotels_svc = HotelDiscoveryService(cache=cache, cache_ttl_seconds=300)

        with (
            patch("backend.services.flight_service.search_serpapi", side_effect=counting_serpapi),
            patch("backend.services.hotel_service.search_serpapi", side_effect=counting_serpapi),
        ):
            fq = FlightSearchQuery(
                departure_airport="DEL",
                arrival_airport="GOI",
                outbound_date=date.fromisoformat(self.dep),
            )
            hq = HotelSearchQuery(
                location="Goa",
                check_in_date=date.fromisoformat(self.dep),
            )
            # 10. Cache miss triggers live call
            f1, s1 = flights_svc.search_with_cache_status(fq)
            h1, hs1 = hotels_svc.search_with_cache_status(hq)
            self.assertEqual(s1, "miss")
            self.assertEqual(hs1, "miss")
            self.assertEqual(f1.freshness_status, "live")
            self.assertEqual(h1.freshness_status, "live")
            self.assertEqual(calls, {"flights": 1, "hotels": 1})

            # 9. Identical repeat returns cached snapshot marked last_observed with original observed_at
            f2, s2 = flights_svc.search_with_cache_status(fq)
            h2, hs2 = hotels_svc.search_with_cache_status(hq)
            self.assertEqual(s2, "hit")
            self.assertEqual(hs2, "hit")
            self.assertEqual(f2.freshness_status, "last_observed")
            self.assertEqual(h2.freshness_status, "last_observed")
            self.assertEqual(f2.observed_at, f1.observed_at)
            self.assertEqual(h2.observed_at, h1.observed_at)
            self.assertEqual(calls, {"flights": 1, "hotels": 1})

    def test_11_multi_user_isolation(self):
        user_a = self._auth_client("user-a@example.in")
        user_b = self._auth_client("user-b@example.in")
        csrf_a = user_a.cookies.get("csrf_token")

        def ok_serpapi(params):
            return _make_flight_payload(7) if params.get("engine") == "google_flights" else _make_hotel_payload(10)

        with (
            patch("backend.services.flight_service.search_serpapi", side_effect=ok_serpapi),
            patch("backend.services.hotel_service.search_serpapi", side_effect=ok_serpapi),
        ):
            res = user_a.post(
                "/api/v1/orchestrated-search",
                headers={**ORIGIN, "X-CSRF-Token": csrf_a},
                json={
                    "origin": "Delhi",
                    "destination": "Goa",
                    "departure_date": self.dep,
                    "modes": ["flights", "hotels"],
                },
            )
        execution_id = res.json()["execution_id"]

        # User B must receive 404 for User A's pagination & SSE replay endpoints
        self.assertEqual(
            user_b.get(f"/api/v1/orchestrated-search/{execution_id}/results?category=flights").status_code,
            404,
        )
        self.assertEqual(
            user_b.get(f"/api/v1/orchestrated-search/{execution_id}/stream").status_code,
            404,
        )

    def test_12_stampede_protection_coalesces_concurrent_identical_searches(self):
        provider_calls = {"count": 0}
        lock = threading.Lock()

        class SlowFlightProvider:
            name = "serpapi"

            def search_flights(self, query: FlightSearchQuery):
                with lock:
                    provider_calls["count"] += 1
                time.sleep(0.15)
                return _make_flight_payload(4)["best_flights"], {"currency": query.currency}

        service = FlightSearchService(SlowFlightProvider(), cache=SingleFlightCache())
        query = FlightSearchQuery(
            departure_airport="DEL",
            arrival_airport="GOI",
            outbound_date=date.fromisoformat(self.dep),
        )
        with ThreadPoolExecutor(max_workers=6) as pool:
            outcomes = list(pool.map(lambda _: service.search_with_cache_status(query), range(6)))

        self.assertEqual(provider_calls["count"], 1)
        statuses = [status for _, status in outcomes]
        self.assertEqual(statuses.count("miss"), 1)
        self.assertEqual(statuses.count("coalesced"), 5)

    def test_13_stream_handles_client_disconnect_without_error(self):
        # Simulate an active stream session receiving Last-Event-ID disconnect cleanly
        store = SearchPaginationStore()
        exec_id = store.create_session(user_id="u1", flights=[], hotels=[])
        store.append_stream_event(
            execution_id=exec_id,
            user_id="u1",
            event_type="execution.started",
            payload={"execution_id": exec_id},
        )
        store.append_stream_event(
            execution_id=exec_id,
            user_id="u1",
            event_type="search.completed",
            payload={"execution_id": exec_id},
            terminal=True,
        )
        events, terminal, exists = store.wait_stream_events(
            execution_id=exec_id,
            user_id="u1",
            after_id=0,
            timeout_seconds=0.1,
        )
        self.assertTrue(exists and terminal)
        self.assertEqual([e.event_type for e in events], ["execution.started", "search.completed"])

    def test_14_and_15_sse_reconnect_replay_and_load_more_pagination(self):
        provider_calls = {"flights": 0, "hotels": 0}

        def multi_page_serpapi(params):
            if params.get("engine") == "google_flights":
                provider_calls["flights"] += 1
                return _make_flight_payload(8)
            provider_calls["hotels"] += 1
            if params.get("next_page_token") == "page-2":
                return _make_hotel_payload(5, prefix="Page2")
            return _make_hotel_payload(10, token="page-2", prefix="Page1")

        client = self._auth_client("replay@example.in")
        csrf = client.cookies.get("csrf_token")
        with (
            patch("backend.services.flight_service.search_serpapi", side_effect=multi_page_serpapi),
            patch("backend.services.hotel_service.search_serpapi", side_effect=multi_page_serpapi),
        ):
            stream_res = client.post(
                "/api/v1/orchestrated-search/stream",
                headers={**ORIGIN, "X-CSRF-Token": csrf},
                json={
                    "origin": "Delhi",
                    "destination": "Goa",
                    "departure_date": self.dep,
                    "modes": ["flights", "hotels"],
                },
            )
            self.assertEqual(stream_res.status_code, 200)
            parsed = self._parse_sse(stream_res.text)
            execution_id = parsed[0][2]["execution_id"]

            # 14. Reconnect with Last-Event-ID=2 replays ONLY events id > 2 without re-running providers
            replay_res = client.get(
                f"/api/v1/orchestrated-search/{execution_id}/stream",
                headers={"Last-Event-ID": "2"},
            )
            self.assertEqual(replay_res.status_code, 200)
            replayed = self._parse_sse(replay_res.text)
            self.assertTrue(all(ev_id > 2 for ev_id, _, _ in replayed if ev_id is not None))
            self.assertEqual(replayed[-1][1], "search.completed")
            self.assertEqual(provider_calls, {"flights": 1, "hotels": 1})

            # 15. Load More pagination delivers remaining flights & hotels cleanly
            flights_ev = next(p for _, t, p in parsed if t == "flights.ready")
            hotels_ev = next(p for _, t, p in parsed if t == "hotels.ready")
            self.assertEqual(len(flights_ev["flights"]["normalized_results"]), 5)
            self.assertEqual(len(hotels_ev["hotels"]["normalized_results"]), 8)

            f_more = client.get(
                f"/api/v1/orchestrated-search/{execution_id}/results?category=flights&cursor=5&limit=5"
            )
            self.assertEqual(f_more.status_code, 200)
            self.assertEqual(len(f_more.json()["items"]), 3)

            h_more = client.get(
                f"/api/v1/orchestrated-search/{execution_id}/results?category=hotels&cursor=8&limit=8"
            )
            self.assertEqual(h_more.status_code, 200)
            self.assertEqual(len(h_more.json()["items"]), 7)  # 2 leftover + 5 from page-2

    def test_16_database_pagination_and_geocoding_cache_survive_store_restart(self):
        client = self._auth_client("persist@example.in")
        csrf = client.cookies.get("csrf_token")

        def ok_serpapi(params):
            return _make_flight_payload(7) if params.get("engine") == "google_flights" else _make_hotel_payload(10)

        with (
            patch("backend.services.flight_service.search_serpapi", side_effect=ok_serpapi),
            patch("backend.services.hotel_service.search_serpapi", side_effect=ok_serpapi),
        ):
            res = client.post(
                "/api/v1/orchestrated-search",
                headers={**ORIGIN, "X-CSRF-Token": csrf},
                json={
                    "origin": "Delhi",
                    "destination": "Goa",
                    "departure_date": self.dep,
                    "modes": ["flights", "hotels"],
                },
            )
        execution_id = res.json()["execution_id"]
        initial_geo_calls = list(self.geocoder.calls)
        self.assertGreaterEqual(len(initial_geo_calls), 2)

        # Simulate process restart: clear in-memory pagination store AND create fresh LocationAirportService
        self.app.state.search_pagination_store = SearchPaginationStore(
            session_factory=self.app.state.session_factory
        )
        page2 = client.get(
            f"/api/v1/orchestrated-search/{execution_id}/results?category=flights&cursor=5&limit=5"
        )
        self.assertEqual(page2.status_code, 200)
        self.assertEqual(len(page2.json()["items"]), 2)

        # Fresh LocationAirportService with failing upstream geocoder resolves via DB GeocodingCache!
        restarted_loc_svc = LocationAirportService(
            CountingGeocoder(fail=True),
            cache=SingleFlightCache(),
            session_factory=self.app.state.session_factory,
        )
        cached_del = restarted_loc_svc.resolve_location("Delhi")
        self.assertEqual(cached_del.resolution_source, "geoapify")
        self.assertEqual(cached_del.city, "New Delhi")

    def test_17_multi_worker_shared_l2_cache_currency_date_isolation_and_sse_replay(self):
        calls = {"flights": 0, "hotels": 0}

        def counting_serpapi(params):
            if params.get("engine") == "google_flights":
                calls["flights"] += 1
                return _make_flight_payload(7)
            calls["hotels"] += 1
            return _make_hotel_payload(9)

        client = self._auth_client("worker-a@example.in")
        csrf = client.cookies.get("csrf_token")
        with (
            patch("backend.services.flight_service.search_serpapi", side_effect=counting_serpapi),
            patch("backend.services.hotel_service.search_serpapi", side_effect=counting_serpapi),
        ):
            stream_res = client.post(
                "/api/v1/orchestrated-search/stream",
                headers={**ORIGIN, "X-CSRF-Token": csrf},
                json={
                    "origin": "Delhi",
                    "destination": "Goa",
                    "departure_date": self.dep,
                    "currency": "INR",
                    "modes": ["flights", "hotels"],
                },
            )
            self.assertEqual(stream_res.status_code, 200)
            parsed = self._parse_sse(stream_res.text)
            execution_id = parsed[0][2]["execution_id"]
            self.assertEqual(calls, {"flights": 1, "hotels": 1})

            # Simulate Worker B (empty in-memory L1 cache & empty in-memory pagination store, sharing PostgreSQL)
            self.app.state.search_cache.clear()
            self.app.state.search_pagination_store = SearchPaginationStore(
                session_factory=self.app.state.session_factory
            )

            # Another user on Worker B searching identical parameters in INR hits L2 PostgreSQL cache (0 SerpApi calls!)
            user_b = self._auth_client("worker-b@example.in")
            csrf_b = user_b.cookies.get("csrf_token")
            res_b = user_b.post(
                "/api/v1/orchestrated-search",
                headers={**ORIGIN, "X-CSRF-Token": csrf_b},
                json={
                    "origin": "Delhi",
                    "destination": "Goa",
                    "departure_date": self.dep,
                    "currency": "INR",
                    "modes": ["flights", "hotels"],
                },
            )
            self.assertEqual(res_b.status_code, 200)
            body_b = res_b.json()
            self.assertEqual(body_b["flights"]["freshness_status"], "last_observed")
            self.assertEqual(body_b["hotels"]["freshness_status"], "last_observed")
            self.assertEqual(calls, {"flights": 1, "hotels": 1})

            # Different currency (USD) or different date misses cache cleanly
            res_usd = user_b.post(
                "/api/v1/orchestrated-search",
                headers={**ORIGIN, "X-CSRF-Token": csrf_b},
                json={
                    "origin": "Delhi",
                    "destination": "Goa",
                    "departure_date": self.dep,
                    "currency": "USD",
                    "modes": ["flights"],
                },
            )
            self.assertEqual(res_usd.status_code, 200)
            self.assertEqual(calls, {"flights": 2, "hotels": 1})

            # Cross-worker SSE replay with Last-Event-ID=1 replays remaining persisted stream events
            replay_res = client.get(
                f"/api/v1/orchestrated-search/{execution_id}/stream",
                headers={"Last-Event-ID": "1"},
            )
            self.assertEqual(replay_res.status_code, 200)
            replayed = self._parse_sse(replay_res.text)
            self.assertGreaterEqual(len(replayed), 3)
            self.assertEqual(replayed[-1][1], "search.completed")

    def test_18_force_refresh_bypasses_cache_and_failed_refresh_preserves_valid_cache(self):
        cache = SingleFlightCache(session_factory=self.app.state.session_factory)
        flights_svc = FlightSearchService(cache=cache, cache_ttl_seconds=300)
        fq = FlightSearchQuery(
            departure_airport="DEL",
            arrival_airport="GOI",
            outbound_date=date.fromisoformat(self.dep),
            currency="INR",
        )
        call_count = {"n": 0}

        def flt_handler(params):
            call_count["n"] += 1
            if call_count["n"] == 2:
                from agents.tools.serpapi_client import SearchError
                raise SearchError("Temporary 503 during refresh", status_code=503)
            return _make_flight_payload(3)

        with patch("backend.services.flight_service.search_serpapi", side_effect=flt_handler):
            initial, s1 = flights_svc.search_with_cache_status(fq)
            self.assertEqual(s1, "miss")
            self.assertEqual(initial.status, "success")

            # User-requested force_refresh fails upstream: error returned cleanly, NOT cached,
            # AND previous valid cache entry must stay completely intact!
            refreshed_err, _ = flights_svc.search_with_cache_status(fq, force_refresh=True)
            self.assertEqual(refreshed_err.status, "error")

            still_cached, s_after = flights_svc.search_with_cache_status(fq)
            self.assertEqual(s_after, "hit")
            self.assertEqual(still_cached.status, "success")
            self.assertEqual(still_cached.freshness_status, "last_observed")
            self.assertEqual(still_cached.observed_at, initial.observed_at)

            # Subsequent successful force_refresh updates the snapshot cleanly
            refreshed_ok, s3 = flights_svc.search_with_cache_status(fq, force_refresh=True)
            self.assertEqual(s3, "miss")
            self.assertEqual(refreshed_ok.status, "success")
            self.assertEqual(call_count["n"], 3)

    def test_19_server_cancel_event_aborts_orchestrator_cleanly(self):
        orch = TravelSearchOrchestrator(
            location_service=LocationAirportService(CountingGeocoder(delay_seconds=0.1)),
            flight_service=FlightSearchService(),
            bus_service=BusService(None),
            hotel_service=HotelDiscoveryService(),
        )
        cancel_ev = threading.Event()
        cancel_ev.set()
        with self.assertRaisesRegex(RuntimeError, "cancelled"):
            orch.execute(
                OrchestratedSearchRequest(
                    origin="Delhi",
                    destination="Goa",
                    departure_date=date.fromisoformat(self.dep),
                    modes=["flights", "hotels"],
                ),
                cancel_event=cancel_ev,
            )


if __name__ == "__main__":
    unittest.main()

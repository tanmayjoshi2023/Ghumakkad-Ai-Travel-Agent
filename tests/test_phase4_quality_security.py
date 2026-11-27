import tempfile
import unittest
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

from fastapi.testclient import TestClient

from backend.budget import calculate_trip_budget
from backend.budget_schemas import (
    BudgetEstimateInput,
    TripBudgetAssumptions,
    TripBudgetSnapshot,
)
from backend.currency import (
    CurrencyConversionService,
    ExchangeRate,
    quantize_currency_amount,
)
from backend.itinerary import (
    ItineraryDraft,
    ItineraryDraftActivity,
    ItineraryDraftDay,
    build_itinerary_document,
)
from backend.main import create_app
from backend.models import Base
from backend.places import PlaceResult
from backend.search_schemas import NormalizedFlightResponse, NormalizedHotelResponse
from backend.services.decision_ranking import evaluate_travel_recommendations
from backend.services.recommendations import RecommendationService
from backend.settings import Settings

ORIGIN = {"Origin": "http://localhost:3000"}
PASSWORD = "correct-horse-battery-staple"


class FakeEmailSender:
    def __init__(self):
        self.messages: list[tuple[str, str, str]] = []

    def send_verification_code(self, email: str, code: str, purpose: str) -> None:
        self.messages.append((email, code, purpose))


class Phase4RecommendationQualityTests(unittest.TestCase):
    def setUp(self):
        now = datetime(2026, 11, 27, 10, tzinfo=timezone.utc)
        provider = Mock()
        provider.get_rate.side_effect = lambda src, dst: ExchangeRate(
            base_currency=src,
            quote_currency=dst,
            rate=Decimal("85.00") if (src, dst) == ("USD", "INR") else Decimal("0.0117647"),
            provider="frankfurter/ecb",
            rate_date=now.date(),
            fetched_at=now,
        )
        self.conversion = CurrencyConversionService(provider, clock=lambda: now)

    def test_distinguishes_cheapest_best_value_and_most_comfortable_packages(self):
        flights = [
            NormalizedFlightResponse(
                airline="BudgetAir",
                flight_number="BA 101",
                departure_time="2027-01-20 01:30",
                arrival_time="2027-01-20 09:45",
                duration_minutes=495,
                stops=1,
                fare=Decimal("4200"),
                currency="INR",
                currency_source="provider_result",
                baggage_information=["Below average legroom (28 in)"],
                booking_url="https://example.com/flight-cheap",
                provider="serpapi",
                source_result_index=0,
            ),
            NormalizedFlightResponse(
                airline="IndiGo",
                flight_number="6E 204",
                departure_time="2027-01-20 09:15",
                arrival_time="2027-01-20 10:35",
                duration_minutes=80,
                stops=0,
                fare=Decimal("5400"),
                currency="INR",
                currency_source="provider_result",
                baggage_information=["15 kg checked bag included"],
                booking_url="https://example.com/flight-value",
                provider="serpapi",
                source_result_index=1,
            ),
            NormalizedFlightResponse(
                airline="Vistara",
                flight_number="UK 811",
                departure_time="2027-01-20 10:00",
                arrival_time="2027-01-20 11:10",
                duration_minutes=70,
                stops=0,
                fare=Decimal("9800"),
                currency="INR",
                currency_source="provider_result",
                baggage_information=["20 kg checked bag, extra legroom seat"],
                booking_url="https://example.com/flight-comfort",
                provider="serpapi",
                source_result_index=2,
            ),
        ]
        hotels = [
            NormalizedHotelResponse(
                name="Hostel Basic",
                rating=Decimal("5.0"),
                review_count=1,  # tiny sample -> damped by Bayesian prior
                total_stay_price=Decimal("3000"),
                currency="INR",
                currency_source="provider_result",
                free_cancellation=False,
                hotel_class="2-star",
                amenities=["Wi-Fi"],
                provider="serpapi",
                source_result_index=0,
            ),
            NormalizedHotelResponse(
                name="Heritage Comfort",
                rating=Decimal("4.6"),
                review_count=900,
                total_stay_price=Decimal("6500"),
                currency="INR",
                currency_source="provider_result",
                free_cancellation=True,
                hotel_class="4-star",
                amenities=["Wi-Fi", "Breakfast", "Pool", "Airport shuttle"],
                provider="serpapi",
                source_result_index=1,
            ),
            NormalizedHotelResponse(
                name="Royal Palace Resort",
                rating=Decimal("4.9"),
                review_count=1200,
                total_stay_price=Decimal("18000"),
                currency="INR",
                currency_source="provider_result",
                free_cancellation=True,
                hotel_class="5-star",
                amenities=["Wi-Fi", "Breakfast", "Pool", "Spa", "Gym", "Airport shuttle"],
                provider="serpapi",
                source_result_index=2,
            ),
        ]

        report = evaluate_travel_recommendations(
            flights=flights,
            buses=[],
            hotels=hotels,
            nights=3,
            rooms=1,
            target_currency="INR",
            conversion_service=self.conversion,
            budget_amount=Decimal("15000"),
            budget_currency="INR",
            travel_class="business",
            freshness_status="live",
        )

        by_cat = {p.category: p for p in report.picks}
        self.assertEqual(by_cat["cheapest"].transport_index, 0)
        self.assertEqual(by_cat["cheapest"].hotel_index, 0)
        self.assertEqual(by_cat["cheapest"].total_estimated_cost, Decimal("7200.00"))
        self.assertEqual(by_cat["cheapest"].budget_fit, "within_budget")

        # Best Value and Most Comfortable must NOT collapse blindly onto the cheapest layover/2-star option.
        self.assertNotEqual(by_cat["best_value"].transport_index, 0)
        self.assertNotEqual(by_cat["best_value"].hotel_index, 0)
        self.assertEqual(by_cat["best_value"].budget_fit, "within_budget")

        self.assertEqual(by_cat["most_comfortable"].transport_index, 2)
        self.assertEqual(by_cat["most_comfortable"].hotel_index, 2)
        self.assertEqual(by_cat["most_comfortable"].budget_fit, "over_budget")

        # High-review 4.6 hotel (900 reviews) outranks 5.0 with 1 review under recommended order.
        self.assertEqual(report.recommended_hotel_order[0], 1)

    def test_discover_ranking_uses_review_confidence_and_interest_alignment(self):
        places = [
            PlaceResult(
                kind="attraction",
                provider="serpapi_local",
                name="Tiny Unverified Spot",
                rating=Decimal("5.0"),
                review_count=1,
                provider_categories=["point_of_interest"],
            ),
            PlaceResult(
                kind="attraction",
                provider="geoapify",
                provider_place_id="p_city_palace",
                name="City Heritage Palace",
                rating=Decimal("4.7"),
                review_count=1400,
                website="https://example.com/palace",
                provider_categories=["heritage", "historical monument"],
            ),
        ]
        service = RecommendationService()
        cards = service._rank_and_build_cards(
            places=places,
            anchor_query="Jaipur",
            context_source="query",
            region_name="Rajasthan",
            country_name="India",
            active_interest="historical",
            explicit_interests=["historical"],
            limit=5,
        )
        self.assertEqual(cards[0].name, "City Heritage Palace")


class Phase4BudgetCurrencyAndItineraryTests(unittest.TestCase):
    def setUp(self):
        self.departure = date.today() + timedelta(days=20)
        self.return_date = self.departure + timedelta(days=3)

    def test_quantization_respects_zero_decimal_currencies_and_missing_budget_currency_warns(self):
        self.assertEqual(quantize_currency_amount(Decimal("1234.56"), "JPY"), Decimal("1235"))
        self.assertEqual(quantize_currency_amount(Decimal("1234.567"), "USD"), Decimal("1234.57"))

        flight = NormalizedFlightResponse(
            airline="ANA",
            fare=Decimal("500"),
            currency="USD",
            currency_source="provider_result",
            provider="test",
            source_result_index=0,
        )
        provider = Mock()
        provider.get_rate.return_value = ExchangeRate(
            base_currency="USD",
            quote_currency="INR",
            rate=Decimal("85"),
            provider="frankfurter/ecb",
            rate_date=date.today(),
            fetched_at=datetime.now(timezone.utc),
        )
        conversion = CurrencyConversionService(provider)
        req = {
            "adults": 2,
            "children": 0,
            "rooms": 1,
            "departure_date": self.departure.isoformat(),
            "return_date": self.return_date.isoformat(),
            "budget_amount": 80000,
            "budget_currency": "",  # missing currency!
            "requested_categories": ["flights"],
        }
        fctx = {
            "adults": 2,
            "children": 0,
            "outbound_date": self.departure.isoformat(),
            "return_date": self.return_date.isoformat(),
        }
        snapshot = calculate_trip_budget(
            req,
            flight,
            fctx,
            None,
            {},
            TripBudgetAssumptions(
                food_per_person_per_day=BudgetEstimateInput(amount=500, currency="INR"),
                local_transport_per_person_per_day=BudgetEstimateInput(amount=200, currency="INR"),
                activities_per_person_per_trip=BudgetEstimateInput(amount=1000, currency="INR"),
            ),
            "INR",
            conversion,
        )
        self.assertTrue(any("Budget currency is missing or invalid" in w for w in snapshot.warnings))
        self.assertTrue(any("transport:" in line for line in snapshot.calculation_trace))
        self.assertEqual(snapshot.total_estimated_cost, Decimal("50100"))

    def test_itinerary_deduplicates_places_and_surfaces_opening_hours_honestly(self):
        trip = SimpleNamespace(
            departure_date=date(2027, 2, 1),
            return_date=date(2027, 2, 2),
        )
        places = [
            PlaceResult(
                kind="attraction",
                provider="geoapify",
                provider_place_id="place-amber",
                name="Amber Fort",
                address="Devisinghpura, Jaipur",
                opening_hours="Mo-Su 08:00-17:30",
            ),
            PlaceResult(
                kind="restaurant",
                provider="geoapify",
                provider_place_id="place-food",
                name="Spice Court",
                address="Civil Lines, Jaipur",
                opening_hours=None,
            ),
        ]
        # Model proposes duplicate place-amber across Day 1 and Day 2 + fabricated place_id
        draft = ItineraryDraft(
            days=[
                ItineraryDraftDay(
                    activities=[
                        ItineraryDraftActivity(
                            kind="attraction",
                            title="Amber Fort",
                            place_id="place-amber",
                            suggested_time="09:00",
                        ),
                        ItineraryDraftActivity(
                            kind="restaurant",
                            title="Spice Court",
                            place_id="place-food",
                            suggested_time="13:00",
                        ),
                    ]
                ),
                ItineraryDraftDay(
                    activities=[
                        ItineraryDraftActivity(
                            kind="attraction",
                            title="Amber Fort Duplicate",
                            place_id="place-amber",
                            suggested_time="10:00",
                        ),
                        ItineraryDraftActivity(
                            kind="restaurant",
                            title="Hallucinated Cafe",
                            place_id="fake-id-999",
                            suggested_time="14:00",
                        ),
                        ItineraryDraftActivity(
                            kind="activity",
                            title="Walk through Johari Bazaar",
                            place_id=None,
                            suggested_time="17:00",
                        ),
                    ]
                ),
            ]
        )
        budget = TripBudgetSnapshot(
            status="unavailable",
            target_currency="INR",
            line_items=[],
            traveler_count=1,
            trip_days=2,
            hotel_nights=1,
            known_subtotal=None,
            total_estimated_cost=None,
            per_person_estimated_cost=None,
            budget_amount=None,
            budget_currency="INR",
            budget_amount_in_target_currency=None,
            budget_conversion=None,
            budget_remaining=None,
            assumptions=[],
            warnings=[],
        )
        doc = build_itinerary_document(
            trip,
            draft,
            [places[1]],
            [places[0]],
            "available",
            "available",
            "https://www.geoapify.com/",
            budget,
        )
        day1_acts = doc["days"][0]["activities"]
        day2_acts = doc["days"][1]["activities"]
        self.assertEqual([a["place_id"] for a in day1_acts], ["place-amber", "place-food"])
        self.assertEqual(day1_acts[0]["opening_hours"], "Mo-Su 08:00-17:30")
        self.assertEqual(day1_acts[1]["opening_hours_note"], "Opening hours unavailable from provider")
        # Duplicate place-amber and fake-id-999 rejected cleanly; only unverified Walk stays as ai_suggestion
        self.assertEqual(len(day2_acts), 1)
        self.assertEqual(day2_acts[0]["source"], "ai_suggestion")


class Phase4SecurityAndNegativeTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.email_sender = FakeEmailSender()
        self.settings = Settings(
            app_env="test",
            database_url=f"sqlite:///{Path(self.tmp.name) / 'sec.db'}",
            auth_secret_key="test-secret-key-with-at-least-32-bytes",
            cors_origins="http://localhost:3000",
            geoapify_api_key="geo-key",
            serpapi_api_key="serp-key",
            sendgrid_api_key="SG.test-key",
            sendgrid_from_email="noreply@example.com",
            gemini_api_key="gem-key",
        )
        self.app = create_app(settings=self.settings, email_sender=self.email_sender)
        Base.metadata.create_all(self.app.state.database_engine)
        self.client_a = TestClient(self.app)
        self.client_b = TestClient(self.app)
        self._register_and_login(self.client_a, "usera@example.com")
        self._register_and_login(self.client_b, "userb@example.com")

    def tearDown(self):
        self.app.state.database_engine.dispose()
        self.tmp.cleanup()

    def _register_and_login(self, client: TestClient, email: str):
        r1 = client.post(
            "/api/v1/auth/register",
            json={"full_name": "User", "email": email, "password": PASSWORD},
            headers=ORIGIN,
        )
        self.assertEqual(r1.status_code, 202)
        code = self.email_sender.messages[-1][1]
        r2 = client.post(
            "/api/v1/auth/verify-email",
            json={"email": email, "code": code},
            headers=ORIGIN,
        )
        self.assertEqual(r2.status_code, 200)
        r3 = client.post(
            "/api/v1/auth/login",
            json={"email": email, "password": PASSWORD},
            headers=ORIGIN,
        )
        self.assertEqual(r3.status_code, 200)
        return {"Origin": "http://localhost:3000", "X-CSRF-Token": client.cookies.get("csrf_token")}

    def test_ownership_csrf_origin_unauth_and_pagination_negative_cases(self):
        csrf_a = {"Origin": "http://localhost:3000", "X-CSRF-Token": self.client_a.cookies.get("csrf_token")}
        csrf_b = {"Origin": "http://localhost:3000", "X-CSRF-Token": self.client_b.cookies.get("csrf_token")}

        # Unauthenticated request rejected cleanly
        unauth = TestClient(self.app)
        self.assertEqual(unauth.get("/api/v1/trips").status_code, 401)

        # Missing / invalid origin rejected cleanly
        self.assertEqual(
            self.client_a.post(
                "/api/v1/trips",
                json={
                    "title": "A Trip",
                    "origin": "Delhi",
                    "destination": "Jaipur",
                    "departure_date": (date.today() + timedelta(days=10)).isoformat(),
                },
                headers={"Origin": "https://evil.example.com", "X-CSRF-Token": csrf_a["X-CSRF-Token"]},
            ).status_code,
            403,
        )

        # User A creates saved trip
        dep = (date.today() + timedelta(days=10)).isoformat()
        ret = (date.today() + timedelta(days=12)).isoformat()
        created = self.client_a.post(
            "/api/v1/trips",
            json={
                "title": "User A Jaipur",
                "origin": "Delhi",
                "destination": "Jaipur",
                "destination_latitude": 26.9124,
                "destination_longitude": 75.7873,
                "departure_date": dep,
                "return_date": ret,
            },
            headers=csrf_a,
        )
        self.assertEqual(created.status_code, 201)
        trip_id = created.json()["id"]

        # User B cannot read or delete User A's trip
        self.assertEqual(self.client_b.get(f"/api/v1/trips/{trip_id}").status_code, 404)
        self.assertEqual(self.client_b.delete(f"/api/v1/trips/{trip_id}", headers=csrf_b).status_code, 404)

        # Cross-user pagination & SSE replay blocked
        store = self.app.state.search_pagination_store
        exec_id = store.create_session(user_id="user-a-id", flights=[], hotels=[], persist=False)
        store.mark_stream_terminal(execution_id=exec_id, user_id="user-a-id")
        self.assertEqual(
            self.client_b.get(f"/api/v1/orchestrated-search/{exec_id}/results?category=flights").status_code,
            404,
        )
        self.assertEqual(
            self.client_b.get(f"/api/v1/orchestrated-search/{exec_id}/stream").status_code,
            404,
        )
        self.assertEqual(
            self.client_a.get("/api/v1/orchestrated-search/not-a-valid-id/results?category=flights").status_code,
            404,
        )

        # Replayed verification OTP rejected cleanly
        res_verify = self.client_a.post(
            "/api/v1/auth/verify-email",
            json={"email": "usera@example.com", "code": self.email_sender.messages[0][1]},
            headers=ORIGIN,
        )
        self.assertEqual(res_verify.status_code, 400)


if __name__ == "__main__":
    unittest.main()

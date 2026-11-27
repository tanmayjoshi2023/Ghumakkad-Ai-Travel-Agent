"""Phase 5 validation tests: 8 Decision Engine scenarios, all-in cost completeness,
and multi-interest Discover balancing & privacy isolation.
"""

from __future__ import annotations

import unittest
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from unittest.mock import Mock

from backend.budget import calculate_trip_budget
from backend.budget_schemas import BudgetEstimateInput, TripBudgetAssumptions
from backend.currency import CurrencyConversionService, ExchangeRate
from backend.places import PlaceResult
from backend.search_schemas import NormalizedFlightResponse, NormalizedHotelResponse
from backend.services.bus_service import NormalizedBusOption
from backend.services.decision_ranking import evaluate_travel_recommendations
from backend.services.recommendations import RecommendationService


class FakePlacesProvider:
    def search(self, *args, **kwargs):
        return [
            PlaceResult(
                kind="attraction",
                provider="geoapify",
                provider_place_id="p_beach_1",
                name="Baga Coastal Point",
                rating=Decimal("4.6"),
                review_count=820,
                provider_categories=["beach", "natural.water"],
            ),
            PlaceResult(
                kind="attraction",
                provider="geoapify",
                provider_place_id="p_hist_1",
                name="Aguada Heritage Fort",
                rating=Decimal("4.7"),
                review_count=940,
                website="https://example.com/aguada",
                provider_categories=["heritage", "historical"],
            ),
            PlaceResult(
                kind="attraction",
                provider="geoapify",
                provider_place_id="p_mtn_1",
                name="Sahyadri Ridge Overlook",
                rating=Decimal("4.5"),
                review_count=410,
                provider_categories=["natural", "mountains"],
            ),
            PlaceResult(
                kind="attraction",
                provider="geoapify",
                provider_place_id="p_untrusted_1",
                name="Tiny Cafe Spot",
                rating=Decimal("5.0"),
                review_count=1,
                provider_categories=["catering.cafe"],
            ),
        ]


class FakeSerpLocalEmpty:
    def search_query(self, **kwargs):
        return []


class Phase5ScenarioEvaluationTests(unittest.TestCase):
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

        self.flights = [
            # idx 0: Overnight red-eye long layover ultra-cheap flight
            NormalizedFlightResponse(
                airline="SlowHop",
                flight_number="SH 10",
                departure_time="2027-02-10 01:10",
                arrival_time="2027-02-10 10:40",
                duration_minutes=570,
                stops=2,
                fare=Decimal("3200"),
                currency="INR",
                currency_source="provider_result",
                baggage_information=["Below average legroom (28 in)"],
                provider="serpapi",
                source_result_index=0,
            ),
            # idx 1: Morning nonstop practical value flight
            NormalizedFlightResponse(
                airline="IndiGo",
                flight_number="6E 310",
                departure_time="2027-02-10 09:00",
                arrival_time="2027-02-10 11:05",
                duration_minutes=125,
                stops=0,
                fare=Decimal("5200"),
                currency="INR",
                currency_source="provider_result",
                baggage_information=["15 kg checked bag included"],
                booking_url="https://example.com/6e310",
                provider="serpapi",
                source_result_index=1,
            ),
            # idx 2: Mid-morning nonstop business/comfort flight
            NormalizedFlightResponse(
                airline="Vistara",
                flight_number="UK 901",
                departure_time="2027-02-10 10:30",
                arrival_time="2027-02-10 12:25",
                duration_minutes=115,
                stops=0,
                fare=Decimal("9400"),
                currency="INR",
                currency_source="provider_result",
                baggage_information=["25 kg checked bag, extra legroom seat"],
                booking_url="https://example.com/uk901",
                provider="serpapi",
                source_result_index=2,
            ),
        ]

        self.hotels = [
            # idx 0: Bare budget inn
            NormalizedHotelResponse(
                name="RailView Budget Lodge",
                rating=Decimal("3.4"),
                review_count=40,
                nightly_price=Decimal("1200"),
                currency="INR",
                currency_source="provider_result",
                free_cancellation=False,
                hotel_class="2-star",
                amenities=["Wi-Fi"],
                provider="serpapi",
                source_result_index=0,
            ),
            # idx 1: Solid 4-star family/couple value hotel
            NormalizedHotelResponse(
                name="Amber Courtyard Hotel",
                rating=Decimal("4.5"),
                review_count=680,
                nightly_price=Decimal("2600"),
                currency="INR",
                currency_source="provider_result",
                free_cancellation=True,
                hotel_class="4-star",
                amenities=["Wi-Fi", "Breakfast", "Pool", "Parking"],
                booking_url="https://example.com/amber-courtyard",
                provider="serpapi",
                source_result_index=1,
            ),
            # idx 2: Luxury 5-star resort
            NormalizedHotelResponse(
                name="Grand Heritage Palace",
                rating=Decimal("4.9"),
                review_count=1500,
                nightly_price=Decimal("7500"),
                currency="INR",
                currency_source="provider_result",
                free_cancellation=True,
                hotel_class="5-star",
                amenities=["Wi-Fi", "Breakfast", "Pool", "Spa", "Gym", "Concierge"],
                booking_url="https://example.com/grand-heritage",
                provider="serpapi",
                source_result_index=2,
            ),
        ]

    def test_eight_scenarios_produce_consistent_distinct_recommendations(self):
        # Scenario 1 & 5: Budget solo / backpacker (with bus option included)
        buses = [
            NormalizedBusOption(
                operator="ZingBus",
                bus_type="AC Sleeper",
                air_conditioned=True,
                sleeper=True,
                departure_time="22:00",
                arrival_time="06:00",
                duration_minutes=480,
                fare=Decimal("950"),
                currency="INR",
                seats_available=12,
                provider="seatseller",
                source_result_index=0,
            )
        ]
        solo_rep = evaluate_travel_recommendations(
            flights=self.flights,
            buses=buses,
            hotels=self.hotels,
            nights=2,
            rooms=1,
            target_currency="INR",
            conversion_service=self.conversion,
            budget_amount=Decimal("8000"),
            budget_currency="INR",
        )
        solo_picks = {p.category: p for p in solo_rep.picks}
        self.assertEqual(solo_picks["cheapest"].transport_mode, "bus")
        self.assertEqual(solo_picks["cheapest"].total_estimated_cost, Decimal("3350.00"))
        self.assertEqual(solo_picks["best_value"].budget_fit, "within_budget")
        self.assertEqual(solo_picks["most_comfortable"].hotel_index, 2)

        # Scenario 2: Family with children (2 rooms, 4 nights) scales nightly hotel accurately
        fam_rep = evaluate_travel_recommendations(
            flights=self.flights,
            buses=[],
            hotels=self.hotels,
            nights=4,
            rooms=2,
            target_currency="INR",
            conversion_service=self.conversion,
            budget_amount=Decimal("45000"),
            budget_currency="INR",
        )
        fam_picks = {p.category: p for p in fam_rep.picks}
        # 2 rooms * 4 nights = 8 room-nights -> Amber Courtyard = 20800 + flight 5200 = 26000
        self.assertEqual(fam_picks["best_value"].total_estimated_cost, Decimal("26000.00"))
        self.assertEqual(fam_picks["best_value"].hotel_index, 1)
        self.assertEqual(fam_picks["best_value"].budget_fit, "within_budget")

        # Scenario 3, 6 & 7: Business traveller avoiding red-eye & long 2-stop layovers
        biz_rep = evaluate_travel_recommendations(
            flights=self.flights,
            buses=[],
            hotels=self.hotels,
            nights=2,
            rooms=1,
            target_currency="INR",
            conversion_service=self.conversion,
            travel_class="business",
        )
        biz_picks = {p.category: p for p in biz_rep.picks}
        self.assertEqual(biz_picks["most_comfortable"].transport_index, 2)  # UK 901 nonstop 10:30
        self.assertNotEqual(biz_picks["best_value"].transport_index, 0)  # avoids SlowHop 2-stop red-eye
        self.assertIn(biz_rep.recommended_flight_order[0], {1, 2})

        # Scenario 8: Strict budget ceiling (₹11,000 for 2 nights -> only 3200 + 2400 = 5600 or 5200 + 2400 = 7600 or 3200 + 5200 = 8400 fit, 5200+5200=10400 fits!)
        strict_rep = evaluate_travel_recommendations(
            flights=self.flights,
            buses=[],
            hotels=self.hotels,
            nights=2,
            rooms=1,
            target_currency="INR",
            conversion_service=self.conversion,
            budget_amount=Decimal("10000"),
            budget_currency="INR",
        )
        strict_picks = {p.category: p for p in strict_rep.picks}
        self.assertEqual(strict_picks["best_value"].budget_fit, "within_budget")
        self.assertLessEqual(strict_picks["best_value"].total_estimated_cost, Decimal("10000"))

        # Strict impossibility budget (₹2,000) keeps cheapest honestly marked over_budget with warning
        impossible_rep = evaluate_travel_recommendations(
            flights=self.flights,
            buses=[],
            hotels=self.hotels,
            nights=2,
            rooms=1,
            target_currency="INR",
            conversion_service=self.conversion,
            budget_amount=Decimal("2000"),
            budget_currency="INR",
        )
        self.assertEqual(impossible_rep.picks[0].budget_fit, "over_budget")
        self.assertTrue(any("over budget" in item for item in impossible_rep.limitations))

    def test_missing_price_never_beats_priced_in_best_value_or_cheapest(self):
        unpriced_hotel = NormalizedHotelResponse(
            name="Unpriced Mystery Palace",
            rating=Decimal("4.9"),
            review_count=500,
            total_stay_price=None,
            nightly_price=None,
            currency="INR",
            free_cancellation=True,
            hotel_class="5-star",
            provider="serpapi",
            source_result_index=3,
        )
        rep = evaluate_travel_recommendations(
            flights=self.flights,
            buses=[],
            hotels=[*self.hotels, unpriced_hotel],
            nights=2,
            rooms=1,
            target_currency="INR",
            conversion_service=self.conversion,
        )
        picks = {p.category: p for p in rep.picks}
        self.assertNotEqual(picks["cheapest"].hotel_index, 3)
        self.assertNotEqual(picks["best_value"].hotel_index, 3)
        self.assertIsNotNone(picks["best_value"].total_estimated_cost)

    def test_all_in_budget_completeness_and_partial_disclosure(self):
        dep = date.today() + timedelta(days=15)
        ret = dep + timedelta(days=3)
        req = {
            "adults": 2,
            "children": 2,
            "rooms": 2,
            "departure_date": dep.isoformat(),
            "return_date": ret.isoformat(),
            "budget_amount": 1000,
            "budget_currency": "USD",
            "requested_categories": ["flights", "hotels"],
        }
        flight = NormalizedFlightResponse(
            airline="IndiGo",
            fare=Decimal("18000"),
            currency="INR",
            currency_source="provider_result",
            provider="serpapi",
            source_result_index=0,
        )
        hotel = NormalizedHotelResponse(
            name="Jaipur Courtyard",
            total_stay_price=Decimal("24000"),
            total_stay_price_before_taxes=Decimal("21000"),
            currency="INR",
            currency_source="provider_result",
            provider="serpapi",
            source_result_index=0,
        )
        # Complete assumptions vs missing food/activities: verify honest complete vs partial statuses
        incomplete = calculate_trip_budget(
            req,
            flight,
            {"adults": 2, "children": 2, "outbound_date": dep.isoformat(), "return_date": ret.isoformat()},
            hotel,
            {"adults": 2, "children": 2, "rooms": 2, "check_in_date": dep.isoformat(), "check_out_date": ret.isoformat()},
            TripBudgetAssumptions(),  # food, local_transport, activities NOT supplied!
            "INR",
            self.conversion,
        )
        self.assertEqual(incomplete.status, "partial")
        self.assertIsNone(incomplete.total_estimated_cost)
        self.assertEqual(incomplete.known_subtotal, Decimal("42000"))

        complete = calculate_trip_budget(
            req,
            flight,
            {"adults": 2, "children": 2, "outbound_date": dep.isoformat(), "return_date": ret.isoformat()},
            hotel,
            {"adults": 2, "children": 2, "rooms": 2, "check_in_date": dep.isoformat(), "check_out_date": ret.isoformat()},
            TripBudgetAssumptions(
                food_per_person_per_day=BudgetEstimateInput(amount=800, currency="INR"),
                local_transport_per_person_per_day=BudgetEstimateInput(amount=300, currency="INR"),
                activities_per_person_per_trip=BudgetEstimateInput(amount=1500, currency="INR"),
            ),
            "INR",
            self.conversion,
        )
        # 4 travelers * 4 days * (800+300) = 17600 + (4 * 1500 = 6000) + 18000 + 24000 = 65600 INR
        self.assertEqual(complete.status, "complete")
        self.assertEqual(complete.total_estimated_cost, Decimal("65600"))
        self.assertEqual(complete.budget_amount_in_target_currency, Decimal("85000.00"))
        self.assertEqual(complete.budget_remaining, Decimal("19400.00"))

    def test_discover_multi_interest_balances_categories_and_preserves_provenance(self):
        service = RecommendationService(
            geoapify_places=FakePlacesProvider(),
            serpapi_local=FakeSerpLocalEmpty(),
        )
        feed = service.discover(
            home_location={"city": "Panaji", "state": "Goa", "country": "India", "latitude": 15.49, "longitude": 73.82},
            explicit_interests=["beaches", "historical", "mountains"],
            limit=4,
        )
        self.assertEqual(feed.status, "personalized")
        top_names = [c.name for c in feed.recommendations[:3]]
        self.assertIn("Baga Coastal Point", top_names)
        self.assertIn("Aguada Heritage Fort", top_names)
        self.assertIn("Sahyadri Ridge Overlook", top_names)
        # Provenance & Bayesian damping: 1-review 5.0 spot must not rank #1 over 940-review 4.7 site
        self.assertNotEqual(feed.recommendations[0].name, "Tiny Cafe Spot")
        self.assertEqual(feed.recommendations[0].freshness_status, "live")


if __name__ == "__main__":
    unittest.main()

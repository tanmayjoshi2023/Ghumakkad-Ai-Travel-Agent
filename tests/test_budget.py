import unittest
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from unittest.mock import Mock

from backend.budget import calculate_trip_budget
from backend.budget_schemas import BudgetEstimateInput, TripBudgetAssumptions
from backend.currency import (
    CurrencyConversionService,
    ExchangeRate,
)
from backend.search_schemas import NormalizedFlightResponse, NormalizedHotelResponse


class TripBudgetTests(unittest.TestCase):
    def setUp(self):
        self.departure = date.today() + timedelta(days=14)
        self.return_date = self.departure + timedelta(days=4)
        self.request = {
            "adults": 2,
            "children": 1,
            "rooms": 2,
            "departure_date": self.departure.isoformat(),
            "return_date": self.return_date.isoformat(),
            "budget_amount": 2000,
            "budget_currency": "USD",
            "requested_categories": ["flights", "hotels"],
        }
        self.flight_context = {
            "currency": "USD",
            "adults": 2,
            "children": 1,
            "outbound_date": self.departure.isoformat(),
            "return_date": self.return_date.isoformat(),
        }
        self.hotel_context = {
            "currency": "USD",
            "adults": 2,
            "children": 1,
            "rooms": 2,
            "check_in_date": self.departure.isoformat(),
            "check_out_date": self.return_date.isoformat(),
        }
        self.conversion = CurrencyConversionService(None)
        self.assumptions = TripBudgetAssumptions(
            food_per_person_per_day=BudgetEstimateInput(amount=0, currency="USD"),
            local_transport_per_person_per_day=BudgetEstimateInput(
                amount=0, currency="USD"
            ),
            activities_per_person_per_trip=BudgetEstimateInput(
                amount=0, currency="USD"
            ),
        )

    def test_group_estimates_and_flight_fare_are_not_multiplied_twice(self):
        request = {**self.request, "requested_categories": ["flights"]}
        flight = NormalizedFlightResponse(
            airline="Example Air",
            fare=Decimal("200"),
            currency="USD",
            currency_source="provider_result",
            provider="test",
            source_result_index=0,
        )
        snapshot = calculate_trip_budget(
            request,
            flight,
            self.flight_context,
            None,
            self.hotel_context,
            self.assumptions,
            "USD",
            self.conversion,
        )

        self.assertEqual(snapshot.line_items[0].amount_in_target_currency, Decimal("200"))
        self.assertEqual(snapshot.traveler_count, 3)
        self.assertEqual(snapshot.total_estimated_cost, Decimal("200"))
        self.assertEqual(snapshot.per_person_estimated_cost, Decimal("200") / 3)
        self.assertEqual(snapshot.budget_remaining, Decimal("1800"))
        self.assertEqual(snapshot.status, "complete")

    def test_nightly_hotel_price_scales_by_verified_nights_and_rooms(self):
        request = {**self.request, "requested_categories": ["hotels"]}
        hotel = NormalizedHotelResponse(
            name="Verified Hotel",
            nightly_price=Decimal("100"),
            nightly_price_before_taxes=Decimal("80"),
            currency="USD",
            currency_source="provider_result",
            provider="test",
            source_result_index=0,
        )
        snapshot = calculate_trip_budget(
            request,
            None,
            self.flight_context,
            hotel,
            self.hotel_context,
            self.assumptions,
            "USD",
            self.conversion,
        )

        self.assertEqual(snapshot.hotel_nights, 4)
        self.assertEqual(snapshot.line_items[1].amount_in_target_currency, Decimal("800"))
        self.assertEqual(snapshot.line_items[1].quantity, Decimal("8"))
        self.assertEqual(snapshot.line_items[-1].amount_in_target_currency, Decimal("160"))
        self.assertTrue(snapshot.line_items[-1].included_in_parent)
        self.assertEqual(snapshot.known_subtotal, Decimal("800"))
        self.assertEqual(snapshot.total_estimated_cost, Decimal("800"))
        self.assertEqual(snapshot.budget_remaining, Decimal("1200"))

    def test_provider_stay_total_is_not_multiplied_by_rooms_and_tax_is_not_added_twice(self):
        request = {**self.request, "requested_categories": ["hotels"]}
        hotel = NormalizedHotelResponse(
            name="Verified Hotel",
            nightly_price=Decimal("100"),
            total_stay_price=Decimal("600"),
            total_stay_price_before_taxes=Decimal("500"),
            currency="USD",
            currency_source="provider_result",
            provider="test",
            source_result_index=0,
        )
        snapshot = calculate_trip_budget(
            request,
            None,
            self.flight_context,
            hotel,
            self.hotel_context,
            self.assumptions,
            "USD",
            self.conversion,
        )

        self.assertEqual(snapshot.line_items[1].amount_in_target_currency, Decimal("600"))
        self.assertEqual(snapshot.line_items[-1].amount_in_target_currency, Decimal("100"))
        self.assertEqual(snapshot.known_subtotal, Decimal("600"))
        self.assertEqual(snapshot.total_estimated_cost, Decimal("600"))

    def test_mixed_currency_without_rate_preserves_quote_and_excludes_it_from_total(self):
        flight = NormalizedFlightResponse(
            airline="Example Air",
            fare=Decimal("200"),
            currency="EUR",
            currency_source="provider_result",
            provider="test",
            source_result_index=0,
        )
        snapshot = calculate_trip_budget(
            self.request,
            flight,
            self.flight_context,
            None,
            self.hotel_context,
            self.assumptions,
            "USD",
            self.conversion,
        )

        self.assertEqual(snapshot.line_items[0].status, "conversion_unavailable")
        self.assertEqual(snapshot.line_items[0].original_amount, Decimal("200"))
        self.assertEqual(snapshot.line_items[0].original_currency, "EUR")
        self.assertEqual(snapshot.known_subtotal, Decimal("0"))
        self.assertIsNone(snapshot.total_estimated_cost)
        self.assertIsNone(snapshot.budget_remaining)
        self.assertTrue(any("excluded from target-currency totals" in item for item in snapshot.warnings))

    def test_stale_conversion_is_marked_and_does_not_claim_a_final_total(self):
        now = datetime.now(timezone.utc)
        provider = Mock()
        provider.get_rate.return_value = ExchangeRate(
            base_currency="EUR",
            quote_currency="USD",
            rate=Decimal("1.1"),
            provider="test-rates",
            rate_date=now.date() - timedelta(days=4),
            fetched_at=now - timedelta(days=4),
        )
        service = CurrencyConversionService(provider, clock=lambda: now)
        flight = NormalizedFlightResponse(
            airline="Example Air",
            fare=Decimal("200"),
            currency="EUR",
            currency_source="provider_result",
            provider="test",
            source_result_index=0,
        )

        snapshot = calculate_trip_budget(
            self.request,
            flight,
            self.flight_context,
            None,
            self.hotel_context,
            self.assumptions,
            "USD",
            service,
        )

        self.assertEqual(snapshot.line_items[0].amount_in_target_currency, Decimal("220.0"))
        self.assertTrue(snapshot.line_items[0].conversion.is_stale)
        self.assertEqual(snapshot.status, "partial")
        self.assertIsNone(snapshot.total_estimated_cost)
        self.assertIsNone(snapshot.budget_remaining)
        self.assertTrue(any("exchange rates are stale" in item for item in snapshot.warnings))

    def test_missing_quote_fields_remain_unavailable_not_zero(self):
        flight = NormalizedFlightResponse(
            airline="Example Air",
            fare=None,
            currency=None,
            provider="test",
            source_result_index=0,
        )
        snapshot = calculate_trip_budget(
            self.request,
            flight,
            self.flight_context,
            None,
            self.hotel_context,
            TripBudgetAssumptions(),
            "USD",
            self.conversion,
        )

        self.assertEqual(snapshot.line_items[0].status, "not_calculable")
        self.assertIsNone(snapshot.line_items[0].amount_in_target_currency)
        self.assertIsNone(snapshot.total_estimated_cost)
        self.assertEqual(snapshot.status, "unavailable")


if __name__ == "__main__":
    unittest.main()

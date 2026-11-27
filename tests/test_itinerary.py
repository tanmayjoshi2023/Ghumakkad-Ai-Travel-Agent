import unittest
from datetime import date
from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import Mock, patch

from backend.budget_schemas import TripBudgetLineItem, TripBudgetSnapshot
from backend.itinerary import (
    ItineraryDraft,
    ItineraryDraftDay,
    GeminiItineraryGenerator,
    _GeminiDraft,
    _GeminiDraftActivity,
    _GeminiDraftDay,
    build_itinerary_document,
    build_itinerary_pdf,
    itinerary_dates,
)


def line(category: str, amount: str, basis: str) -> TripBudgetLineItem:
    return TripBudgetLineItem(
        category=category,
        status="estimated",
        source_kind="user_estimate",
        original_amount=Decimal(amount),
        original_currency="USD",
        unit_amount=Decimal(amount),
        quantity=Decimal("1"),
        amount_in_target_currency=Decimal(amount),
        target_currency="USD",
        price_basis=basis,
        included_in_parent=False,
        conversion=None,
        note=None,
    )


class GeminiItineraryGeneratorTests(unittest.TestCase):
    @patch("backend.itinerary.ChatGoogleGenerativeAI")
    def test_structured_response_uses_shared_gemini_invocation(self, client_factory):
        parsed = ItineraryDraft(days=[ItineraryDraftDay()])
        raw = SimpleNamespace(usage_metadata={"input_tokens": 12, "output_tokens": 8})
        model = Mock()
        model.invoke.return_value = {"raw": raw, "parsed": parsed}
        client_factory.return_value.with_structured_output.return_value = model

        generator = GeminiItineraryGenerator("test-key", "test-model")

        self.assertIs(generator.generate({"destination": "Example"}), parsed)
        model.invoke.assert_called_once()

    @patch("backend.itinerary.ChatGoogleGenerativeAI")
    def test_gemini_draft_schema_is_clamped_into_itinerary_draft(self, client_factory):
        parsed = _GeminiDraft(
            days=[
                _GeminiDraftDay(
                    activities=[
                        _GeminiDraftActivity(
                            kind="activity",
                            title="X" * 200,
                            description="Y" * 600,
                            suggested_time="09:00 AM",
                        )
                    ]
                )
            ]
        )
        raw = SimpleNamespace(usage_metadata={"input_tokens": 10, "output_tokens": 12})
        model = Mock()
        model.invoke.return_value = {"raw": raw, "parsed": parsed}
        client_factory.return_value.with_structured_output.return_value = model

        generator = GeminiItineraryGenerator("test-key", "test-model")
        result = generator.generate({"destination": "Example"})
        self.assertIsInstance(result, ItineraryDraft)
        self.assertEqual(len(result.days[0].activities[0].title), 120)
        self.assertEqual(len(result.days[0].activities[0].description), 500)


class ItineraryCostTests(unittest.TestCase):
    def test_daily_costs_are_derived_from_known_budget_lines(self):
        budget = TripBudgetSnapshot(
            status="partial",
            target_currency="USD",
            line_items=[
                line("food", "1000", "per person per day"),
                line("accommodation", "800", "per room per night"),
                line("activities", "300", "per person per trip"),
            ],
            traveler_count=2,
            trip_days=5,
            hotel_nights=4,
            known_subtotal=Decimal("2100"),
            total_estimated_cost=None,
            per_person_estimated_cost=None,
            budget_amount=None,
            budget_currency="USD",
            budget_amount_in_target_currency=None,
            budget_conversion=None,
            budget_remaining=None,
            assumptions=[],
            warnings=[],
        )
        trip = SimpleNamespace(
            departure_date=date(2027, 1, 1),
            return_date=date(2027, 1, 5),
        )

        document = build_itinerary_document(
            trip,
            ItineraryDraft(days=[ItineraryDraftDay()]),
            [],
            [],
            "unavailable",
            "unavailable",
            None,
            budget,
        )

        self.assertEqual(len(document["days"]), 5)
        self.assertEqual(Decimal(document["days"][0]["estimated_cost"]), Decimal("460"))
        self.assertEqual(document["estimated_overall_cost"], "2100")

    def test_itinerary_date_range_is_bounded_and_pdf_is_well_formed(self):
        with self.assertRaises(ValueError):
            itinerary_dates(date(2027, 1, 1), date(2027, 2, 1))

        pdf = build_itinerary_pdf(
            "Test itinerary",
            {
                "days": [
                    {
                        "date": "2027-01-01",
                        "activities": [
                            {
                                "title": "Visit a verified place",
                                "description": "Provider result",
                                "source": "provider_verified",
                            }
                        ],
                    }
                ]
            },
        )
        self.assertTrue(pdf.startswith(b"%PDF-1.4"))
        self.assertIn(b"startxref", pdf)
        self.assertTrue(pdf.endswith(b"%%EOF\n"))


if __name__ == "__main__":
    unittest.main()

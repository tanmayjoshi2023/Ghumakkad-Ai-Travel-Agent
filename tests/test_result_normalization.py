import unittest
from datetime import datetime, timezone
from decimal import Decimal

from backend.result_normalization import normalize_provider_results
from backend.search_schemas import NormalizedFlightResponse, NormalizedHotelResponse


class ProviderResultNormalizationTests(unittest.TestCase):
    def test_normalizes_flight_segments_and_preserves_provider_provenance(self):
        observed_at = datetime(2026, 7, 1, 10, tzinfo=timezone.utc)
        results = normalize_provider_results(
            "flights",
            [
                {
                    "flights": [
                        {
                            "departure_airport": {
                                "name": "Charles de Gaulle",
                                "id": "CDG",
                                "time": "2026-08-03 10:10",
                            },
                            "arrival_airport": {
                                "name": "Heathrow",
                                "id": "LHR",
                                "time": "2026-08-03 10:40",
                            },
                            "duration": 90,
                            "airline": "Example Air",
                            "flight_number": "EX 301",
                            "extensions": ["Checked baggage for a fee"],
                        },
                        {
                            "departure_airport": {
                                "name": "Heathrow",
                                "id": "LHR",
                                "time": "2026-08-03 12:10",
                            },
                            "arrival_airport": {
                                "name": "JFK",
                                "id": "JFK",
                                "time": "2026-08-03 15:10",
                            },
                            "duration": 420,
                            "airline": "Example Air",
                            "flight_number": "EX 42",
                        },
                    ],
                    "layovers": [{"name": "Heathrow", "duration": 90}],
                    "total_duration": 600,
                    "price": 520,
                    "booking_token": "not-a-booking-url",
                }
            ],
            "serpapi",
            observed_at,
        )

        self.assertEqual(len(results), 1)
        flight = results[0]
        self.assertIsInstance(flight, NormalizedFlightResponse)
        self.assertEqual(flight.airline, "Example Air")
        self.assertEqual(flight.flight_number, "EX 301 / EX 42")
        self.assertEqual(flight.departure_time, "2026-08-03 10:10")
        self.assertEqual(flight.arrival_time, "2026-08-03 15:10")
        self.assertEqual(flight.duration_minutes, 600)
        self.assertEqual(flight.stops, 1)
        self.assertEqual(flight.fare, Decimal("520"))
        self.assertIsNone(flight.currency)
        self.assertIsNone(flight.booking_url)
        self.assertEqual(flight.baggage_information, ["Checked baggage for a fee"])
        self.assertEqual(flight.provider, "serpapi")
        self.assertEqual(flight.observed_at, observed_at)
        self.assertEqual(flight.source_result_index, 0)

    def test_normalizes_hotel_prices_images_and_rejects_unsafe_urls(self):
        results = normalize_provider_results(
            "hotels",
            [
                {
                    "name": "Verified Hotel",
                    "address": "1 Example Street",
                    "overall_rating": 4.5,
                    "reviews": 120,
                    "rate_per_night": {
                        "lowest": "$80",
                        "extracted_lowest": 80,
                        "extracted_before_taxes_fees": 70,
                    },
                    "total_rate": {
                        "lowest": "$240",
                        "extracted_lowest": 240,
                        "extracted_before_taxes_fees": 210,
                    },
                    "amenities": ["Wi-Fi", "Pool"],
                    "free_cancellation": False,
                    "currency": "USD",
                    "booking_url": "javascript:alert(1)",
                    "thumbnail": "https://images.example.test/hotel.jpg",
                    "images": [
                        {"original_image": "https://images.example.test/full.jpg"},
                        {"original_image": "javascript:alert(1)"},
                    ],
                    "gps_coordinates": {"latitude": 48.8, "longitude": 2.3},
                }
            ],
            "serpapi",
            None,
        )

        self.assertEqual(len(results), 1)
        hotel = results[0]
        self.assertIsInstance(hotel, NormalizedHotelResponse)
        self.assertEqual(hotel.nightly_price, Decimal("80"))
        self.assertEqual(hotel.nightly_price_label, "$80")
        self.assertEqual(hotel.nightly_price_before_taxes, Decimal("70"))
        self.assertEqual(hotel.total_stay_price, Decimal("240"))
        self.assertEqual(hotel.total_stay_price_before_taxes, Decimal("210"))
        self.assertEqual(hotel.currency, "USD")
        self.assertEqual(
            hotel.image_urls,
            [
                "https://images.example.test/hotel.jpg",
                "https://images.example.test/full.jpg",
            ],
        )
        self.assertEqual(hotel.free_cancellation, False)
        self.assertIsNone(hotel.booking_url)
        self.assertEqual(hotel.latitude, Decimal("48.8"))
        self.assertEqual(hotel.longitude, Decimal("2.3"))

    def test_omits_unrecognized_results_without_inventing_fields(self):
        results = normalize_provider_results(
            "flights",
            [{"name": "Unrecognized result", "price": "$500", "flights": "invalid"}],
            "serpapi",
            None,
        )

        self.assertEqual(results, [])
        self.assertEqual(normalize_provider_results("buses", [], "unknown", None), [])


if __name__ == "__main__":
    unittest.main()

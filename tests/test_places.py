import json
import unittest
from datetime import date
from decimal import Decimal
from unittest.mock import MagicMock, Mock, patch

from backend.bus_search import BusSearchService
from backend.places import (
    GeoapifyPlacesProvider,
    PlacesProviderError,
    PlacesSearchService,
)


class PlaceProviderTests(unittest.TestCase):
    def test_geoapify_adapter_preserves_missing_fields_as_unavailable(self):
        payload = {
            "features": [
                {
                    "geometry": {"coordinates": [-73.9, 40.7]},
                    "properties": {
                        "place_id": "geo-place-1",
                        "name": "Verified Cafe",
                        "formatted": "Somewhere, New York",
                        "categories": ["catering.restaurant"],
                        "datasource": {
                            "raw": {
                                "cuisine": "cafe",
                                "opening_hours": "Mo-Fr 09:00-17:00",
                                "website": "https://example.test",
                            }
                        },
                    },
                }
            ]
        }
        response = MagicMock()
        response.__enter__ = Mock(return_value=response)
        response.__exit__ = Mock(return_value=False)
        response.status = 200
        response.read.return_value = json.dumps(payload).encode()

        with patch("backend.places.urlopen", return_value=response) as urlopen:
            results = GeoapifyPlacesProvider("configured-key").search(
                "restaurant",
                Decimal("40.7"),
                Decimal("-73.9"),
                5000,
                10,
            )

        self.assertEqual(len(results), 1)
        place = results[0]
        self.assertEqual(place.name, "Verified Cafe")
        self.assertEqual(place.cuisine, "cafe")
        self.assertIsNone(place.rating)
        self.assertIsNone(place.review_count)
        self.assertIsNone(place.price_category)
        self.assertEqual(place.opening_hours, "Mo-Fr 09:00-17:00")
        self.assertEqual(place.website, "https://example.test")
        self.assertIn("catering.restaurant", urlopen.call_args.args[0].full_url)

    def test_places_service_reports_configuration_and_provider_errors(self):
        unavailable = PlacesSearchService(GeoapifyPlacesProvider(None)).search(
            "attraction",
            Decimal("40"),
            Decimal("-70"),
            1000,
            3,
        )
        self.assertEqual(unavailable.status, "unavailable")
        self.assertEqual(unavailable.results, [])

        class FailingProvider:
            def search(self, *args):
                raise PlacesProviderError("safe provider error")

        failed = PlacesSearchService(FailingProvider()).search(
            "restaurant",
            Decimal("40"),
            Decimal("-70"),
            1000,
            3,
        )
        self.assertEqual(failed.status, "error")
        self.assertEqual(failed.results, [])

    def test_bus_search_without_a_configured_provider_is_explicitly_unavailable(self):
        result = BusSearchService().search(
            "Origin",
            "Destination",
            date(2026, 12, 1),
            None,
            2,
            0,
        )
        self.assertEqual(result.status, "unavailable")
        self.assertEqual(result.results, [])
        self.assertIn("licensed bus-search provider", result.message)

    def test_bus_provider_failures_are_reported_without_fake_results(self):
        class FailingBusProvider:
            name = "licensed-provider"

            def search(self, *args):
                raise RuntimeError("private provider details")

        result = BusSearchService(FailingBusProvider()).search(
            "Origin",
            "Destination",
            date(2026, 12, 1),
            None,
            2,
            0,
        )
        self.assertEqual(result.status, "error")
        self.assertEqual(result.results, [])
        self.assertNotIn("private provider details", result.message)


if __name__ == "__main__":
    unittest.main()

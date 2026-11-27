import json
import unittest
from unittest.mock import Mock, patch
from urllib.error import URLError

from backend.geocoding import (
    GEOAPIFY_AUTOCOMPLETE_URL,
    GeoapifyGeocoder,
    GeocodingConfigurationError,
    GeocodingProviderError,
)


class GeoapifyGeocoderTests(unittest.TestCase):
    def test_autocomplete_request_normalizes_provider_results(self):
        response = Mock()
        response.__enter__ = Mock(return_value=response)
        response.__exit__ = Mock(return_value=False)
        response.status = 200
        response.read.return_value = json.dumps(
            {
                "results": [
                    {
                        "place_id": "place-1",
                        "formatted": "London, United Kingdom",
                        "country": "United Kingdom",
                        "country_code": "gb",
                        "state": "England",
                        "city": "London",
                        "suburb": "Westminster",
                        "postcode": "SW1A",
                        "lat": 51.5007,
                        "lon": -0.1246,
                    }
                ]
            }
        ).encode("utf-8")
        geocoder = GeoapifyGeocoder("test-key")

        with patch("backend.geocoding.urlopen", return_value=response) as urlopen:
            results = geocoder.search("London", 3)

        request = urlopen.call_args.args[0]
        self.assertTrue(request.full_url.startswith(f"{GEOAPIFY_AUTOCOMPLETE_URL}?"))
        self.assertEqual(request.get_header("User-agent"), "AI-Travel-Agent/0.1")
        self.assertEqual(len(results), 1)
        self.assertEqual(results[0].country_code, "GB")
        self.assertEqual(results[0].city, "London")
        self.assertEqual(str(results[0].latitude), "51.5007")

    def test_search_with_status_returns_response_status_without_changing_search_contract(self):
        response = Mock()
        response.__enter__ = Mock(return_value=response)
        response.__exit__ = Mock(return_value=False)
        response.status = 200
        response.read.return_value = b'{"results":[]}'
        geocoder = GeoapifyGeocoder("test-key")

        with patch("backend.geocoding.urlopen", return_value=response):
            suggestions, status_code = geocoder.search_with_status("London", 1)

        self.assertEqual(suggestions, [])
        self.assertEqual(status_code, 200)

    def test_missing_key_and_provider_failure_are_reported(self):
        with self.assertRaises(GeocodingConfigurationError):
            GeoapifyGeocoder(None).search("London", 3)

        with patch("backend.geocoding.urlopen", side_effect=URLError("private transport detail")):
            with self.assertRaisesRegex(GeocodingProviderError, "temporarily unavailable") as error:
                GeoapifyGeocoder("secret-key").search("London", 3)
        self.assertNotIn("private transport detail", str(error.exception))

    def test_invalid_provider_entries_are_not_returned(self):
        response = Mock()
        response.__enter__ = Mock(return_value=response)
        response.__exit__ = Mock(return_value=False)
        response.status = 200
        response.read.return_value = b'{"results":[{"country":"Nowhere","country_code":"X"}]}'
        with patch("backend.geocoding.urlopen", return_value=response):
            self.assertEqual(GeoapifyGeocoder("test-key").search("Nowhere", 5), [])


if __name__ == "__main__":
    unittest.main()

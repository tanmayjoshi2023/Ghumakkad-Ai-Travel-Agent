import os
import unittest
from datetime import date, timedelta
from unittest.mock import Mock, patch

from pydantic import ValidationError

from agents.tools.flights_finder import FlightsInput, flights_finder
from agents.tools.hotels_finder import HotelsInput, hotels_finder
from agents.tools.serpapi_client import (
    SearchConfigurationError,
    SearchError,
    search_serpapi,
)


class SearchInputTests(unittest.TestCase):
    def setUp(self):
        self.outbound = (date.today() + timedelta(days=14)).isoformat()
        self.return_date = (date.today() + timedelta(days=20)).isoformat()

    def test_flight_codes_are_normalized_and_return_date_is_ordered(self):
        flight = FlightsInput(
            departure_airport=' sfo ',
            arrival_airport='jfk',
            outbound_date=self.outbound,
            return_date=self.return_date,
        )

        self.assertEqual(flight.departure_airport, 'SFO')
        self.assertEqual(flight.arrival_airport, 'JFK')

        with self.assertRaises(ValidationError):
            FlightsInput(
                departure_airport='SFO',
                arrival_airport='JFK',
                outbound_date=self.return_date,
                return_date=self.outbound,
            )

    def test_invalid_airport_and_travel_dates_are_rejected(self):
        with self.assertRaises(ValidationError):
            FlightsInput(
                departure_airport='San Francisco',
                arrival_airport='JFK',
                outbound_date=self.outbound,
            )
        with self.assertRaises(ValidationError):
            FlightsInput(
                departure_airport='SFO',
                arrival_airport='JFK',
                outbound_date='not-a-date',
            )

    def test_hotel_sort_by_is_integer_and_only_documented_values_are_valid(self):
        stay = HotelsInput(
            q='Paris',
            check_in_date=self.outbound,
            check_out_date=self.return_date,
        )

        self.assertEqual(stay.sort_by, 8)
        self.assertIsInstance(stay.sort_by, int)
        with self.assertRaises(ValidationError):
            HotelsInput(
                q='Paris',
                check_in_date=self.outbound,
                check_out_date=self.return_date,
                sort_by=2,
            )

    def test_hotel_checkout_must_follow_checkin(self):
        with self.assertRaises(ValidationError):
            HotelsInput(
                q='Paris',
                check_in_date=self.return_date,
                check_out_date=self.outbound,
            )


class SearchExecutionTests(unittest.TestCase):
    def setUp(self):
        self.outbound = (date.today() + timedelta(days=14)).isoformat()
        self.return_date = (date.today() + timedelta(days=20)).isoformat()

    @patch('agents.tools.flights_finder.search_serpapi')
    def test_flight_request_uses_serpapi_schema_and_handles_empty_results(self, search):
        search.return_value = {}
        result = flights_finder.invoke({
            'params': {
                'departure_airport': 'sfo',
                'arrival_airport': 'jfk',
                'outbound_date': self.outbound,
                'return_date': self.return_date,
            }
        })

        request = search.call_args.args[0]
        self.assertEqual(request['engine'], 'google_flights')
        self.assertEqual(request['departure_id'], 'SFO')
        self.assertEqual(request['arrival_id'], 'JFK')
        self.assertEqual(request['type'], 1)
        self.assertEqual(request["currency"], "USD")
        self.assertEqual(result["results"], [])
        self.assertEqual(result["count"], 0)
        self.assertEqual(
            result["request_context"],
            {
                "currency": "USD",
                "adults": 1,
                "children": 0,
                "infants_in_seat": 0,
                "infants_on_lap": 0,
                "outbound_date": self.outbound,
                "return_date": self.return_date,
            },
        )

    @patch('agents.tools.hotels_finder.search_serpapi')
    def test_hotel_request_sends_integer_sort_option(self, search):
        search.return_value = {'properties': [{'name': 'Verified hotel'}]}
        result = hotels_finder.invoke({
            'params': {
                'q': 'Paris',
                'check_in_date': self.outbound,
                'check_out_date': self.return_date,
                'sort_by': '8',
                'hotel_class': '4, 5',
            }
        })

        request = search.call_args.args[0]
        self.assertEqual(request['engine'], 'google_hotels')
        self.assertEqual(request['sort_by'], 8)
        self.assertIsInstance(request['sort_by'], int)
        self.assertEqual(request['hotel_class'], '4,5')
        self.assertEqual(result["results"], [{'name': 'Verified hotel'}])
        self.assertEqual(result["count"], 1)
        self.assertEqual(request["currency"], "USD")
        self.assertEqual(
            result["request_context"],
            {
                "currency": "USD",
                "adults": 1,
                "children": 0,
                "rooms": 1,
                "check_in_date": self.outbound,
                "check_out_date": self.return_date,
            },
        )

    @patch('agents.tools.hotels_finder.search_serpapi')
    def test_empty_hotel_results_are_returned_as_empty(self, search):
        search.return_value = {}

        result = hotels_finder.invoke({
            'params': {
                'q': 'Paris',
                'check_in_date': self.outbound,
                'check_out_date': self.return_date,
            }
        })

        self.assertEqual(result["results"], [])
        self.assertEqual(result["count"], 0)

    @patch('agents.tools.serpapi_client.time.sleep')
    @patch('agents.tools.serpapi_client.serpapi.Client')
    def test_search_retries_transient_connection_failure_once(self, client_factory, sleep):
        client = Mock()
        client.search.side_effect = [ConnectionError('network unavailable'), {'organic_results': []}]
        client_factory.return_value = client

        with patch.dict(os.environ, {'SERPAPI_API_KEY': 'test-key'}):
            results = search_serpapi({'engine': 'google'})

        self.assertEqual(results, {'organic_results': []})
        self.assertEqual(client.search.call_count, 2)
        client_factory.assert_called_once_with(api_key='test-key', timeout=10)
        sleep.assert_called_once()

    def test_search_requires_an_api_key(self):
        with patch.dict(os.environ, {}, clear=True):
            with self.assertRaises(SearchConfigurationError):
                search_serpapi({'engine': 'google'})

    @patch('agents.tools.serpapi_client.time.sleep')
    @patch('agents.tools.serpapi_client.serpapi.Client')
    def test_search_exhausts_retry_limit_with_clear_error(self, client_factory, sleep):
        client = Mock()
        client.search.side_effect = ConnectionError('network unavailable')
        client_factory.return_value = client

        with patch.dict(os.environ, {'SERPAPI_API_KEY': 'test-key'}):
            with self.assertRaises(SearchError):
                search_serpapi({'engine': 'google'})

        self.assertEqual(client.search.call_count, 2)
        self.assertEqual(sleep.call_count, 1)


if __name__ == '__main__':
    unittest.main()

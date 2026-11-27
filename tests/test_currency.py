import unittest
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from unittest.mock import MagicMock, Mock, patch

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from backend.currency import (
    DatabaseRateCache,
    CurrencyConversionService,
    ExchangeRate,
    ExchangeRateUnavailable,
    FrankfurterRateProvider,
)
from backend.models import Base


class CurrencyConversionTests(unittest.TestCase):
    def test_same_currency_conversion_needs_no_provider(self):
        now = datetime(2026, 11, 26, 10, tzinfo=timezone.utc)
        service = CurrencyConversionService(None, clock=lambda: now)

        conversion = service.convert(Decimal("125.50"), "usd", "USD")

        self.assertEqual(conversion.converted_amount, Decimal("125.50"))
        self.assertEqual(conversion.exchange_rate, Decimal("1"))
        self.assertEqual(conversion.provider, "identity")
        self.assertFalse(conversion.is_stale)
        self.assertFalse(conversion.is_estimated)

    def test_missing_provider_returns_no_conversion(self):
        service = CurrencyConversionService(None)

        self.assertIsNone(service.convert(Decimal("10"), "USD", "EUR"))

    def test_converts_with_provider_and_uses_ttl_cache(self):
        now = datetime(2026, 11, 26, 10, tzinfo=timezone.utc)
        monotonic = Mock(return_value=100.0)
        rate_provider = Mock()
        rate_provider.get_rate.return_value = ExchangeRate(
            base_currency="USD",
            quote_currency="EUR",
            rate=Decimal("0.92"),
            provider="frankfurter/ecb",
            rate_date=now.date(),
            fetched_at=now,
        )
        service = CurrencyConversionService(
            rate_provider,
            cache_ttl_seconds=3600,
            clock=lambda: now,
            monotonic=monotonic,
        )

        first = service.convert(Decimal("100"), "USD", "EUR")
        second = service.convert(Decimal("50"), "USD", "EUR")

        self.assertEqual(first.converted_amount, Decimal("92.00"))
        self.assertEqual(first.provider, "frankfurter/ecb")
        self.assertEqual(first.exchange_rate, Decimal("0.92"))
        self.assertTrue(first.is_estimated)
        self.assertFalse(first.is_stale)
        self.assertEqual(second.converted_amount, Decimal("46.00"))
        rate_provider.get_rate.assert_called_once_with("USD", "EUR")

    def test_expired_cache_is_used_as_stale_when_provider_is_unavailable(self):
        now = datetime(2026, 11, 26, 10, tzinfo=timezone.utc)
        monotonic = Mock(side_effect=[100.0, 100.0, 3701.0])
        rate_provider = Mock()
        rate_provider.get_rate.side_effect = [
            ExchangeRate(
                base_currency="USD",
                quote_currency="EUR",
                rate=Decimal("0.90"),
                provider="frankfurter/ecb",
                rate_date=now.date(),
                fetched_at=now,
            ),
            ExchangeRateUnavailable("unavailable"),
        ]
        service = CurrencyConversionService(
            rate_provider,
            cache_ttl_seconds=3600,
            clock=lambda: now,
            monotonic=monotonic,
        )

        service.convert(Decimal("100"), "USD", "EUR")
        stale = service.convert(Decimal("100"), "USD", "EUR")

        self.assertEqual(stale.converted_amount, Decimal("90.00"))
        self.assertTrue(stale.is_stale)
        self.assertEqual(stale.fetched_at, now)

    def test_old_provider_observation_is_marked_stale(self):
        now = datetime(2026, 11, 26, 10, tzinfo=timezone.utc)
        rate_provider = Mock()
        rate_provider.get_rate.return_value = ExchangeRate(
            base_currency="USD",
            quote_currency="EUR",
            rate=Decimal("0.90"),
            provider="frankfurter/ecb",
            rate_date=date(2026, 11, 20),
            fetched_at=now,
        )
        service = CurrencyConversionService(rate_provider, clock=lambda: now)

        conversion = service.convert(Decimal("10"), "USD", "EUR")

        self.assertTrue(conversion.is_stale)

    def test_database_cache_is_shared_by_independent_service_instances(self):
        now = datetime(2026, 11, 26, 10, tzinfo=timezone.utc)
        engine = create_engine("sqlite:///:memory:")
        Base.metadata.create_all(engine)
        factory = sessionmaker(bind=engine, expire_on_commit=False)
        provider = Mock()
        provider.get_rate.return_value = ExchangeRate(
            base_currency="USD",
            quote_currency="EUR",
            rate=Decimal("0.92"),
            provider="frankfurter/ecb",
            rate_date=now.date(),
            fetched_at=now,
        )
        shared_cache = DatabaseRateCache(factory)
        first_worker = CurrencyConversionService(
            provider,
            clock=lambda: now,
            shared_cache=shared_cache,
        )
        second_worker = CurrencyConversionService(
            provider,
            clock=lambda: now,
            shared_cache=shared_cache,
        )

        first = first_worker.convert(Decimal("100"), "USD", "EUR")
        second = second_worker.convert(Decimal("50"), "USD", "EUR")

        self.assertEqual(first.converted_amount, Decimal("92.00"))
        self.assertEqual(second.converted_amount, Decimal("46.00"))
        provider.get_rate.assert_called_once_with("USD", "EUR")
        engine.dispose()

    def test_expired_database_rate_is_used_as_stale_if_provider_is_unavailable(self):
        now = datetime(2026, 11, 26, 10, tzinfo=timezone.utc)
        engine = create_engine("sqlite:///:memory:")
        Base.metadata.create_all(engine)
        factory = sessionmaker(bind=engine, expire_on_commit=False)
        shared_cache = DatabaseRateCache(factory)
        shared_cache.set_rate(
            ExchangeRate(
                base_currency="USD",
                quote_currency="EUR",
                rate=Decimal("0.90"),
                provider="frankfurter/ecb",
                rate_date=now.date(),
                fetched_at=now,
            ),
            now - timedelta(seconds=1),
        )
        provider = Mock()
        provider.get_rate.side_effect = ExchangeRateUnavailable("unavailable")
        service = CurrencyConversionService(
            provider,
            clock=lambda: now,
            shared_cache=shared_cache,
        )

        conversion = service.convert(Decimal("100"), "USD", "EUR")

        self.assertEqual(conversion.converted_amount, Decimal("90.00"))
        self.assertTrue(conversion.is_stale)
        engine.dispose()

    def test_frankfurter_adapter_uses_ecb_route_and_validates_rate_payload(self):
        payload = b'{"date":"2026-11-25","base":"USD","quote":"EUR","rate":0.92}'
        response = MagicMock()
        response.__enter__ = Mock(return_value=response)
        response.__exit__ = Mock(return_value=False)
        response.read.return_value = payload

        with patch("backend.currency.urlopen", return_value=response) as urlopen:
            rate = FrankfurterRateProvider().get_rate("USD", "EUR")

        self.assertEqual(rate.rate, Decimal("0.92"))
        self.assertEqual(rate.provider, "frankfurter/ecb")
        self.assertIn("/v2/providers/ecb/rate/usd/eur", urlopen.call_args.args[0].full_url)


if __name__ == "__main__":
    unittest.main()

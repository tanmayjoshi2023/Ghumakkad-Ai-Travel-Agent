from __future__ import annotations

import logging
import re
import time
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from threading import Lock
from typing import Protocol
from urllib.request import urlopen

from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert as postgresql_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.orm import Session, sessionmaker

from agents.observability import record_api_call
from backend.models import ExchangeRateCache
from backend.models.base import utc_now
from backend.performance import ProviderRequestError, fetch_json_with_pool
from backend.settings import Settings

logger = logging.getLogger(__name__)
RATE_TIMEOUT_SECONDS = 5
RATE_CONNECT_TIMEOUT_SECONDS = 2.5
MAX_RATE_AGE = timedelta(days=3)
CURRENCY_CODE = re.compile(r"^[A-Z]{3}$")
_ZERO_DECIMAL_ISO_CURRENCIES = frozenset({"JPY", "KRW", "IDR", "VND"})
_STDLIB_URLOPEN = urlopen


def quantize_currency_amount(amount: Decimal, currency_code: str | None) -> Decimal:
    """Round a Decimal monetary value using ISO-4217 minor unit precision."""
    code = (currency_code or "").strip().upper()
    quantum = Decimal("1") if code in _ZERO_DECIMAL_ISO_CURRENCIES else Decimal("0.01")
    return amount.quantize(quantum, rounding=ROUND_HALF_UP)


class ExchangeRateUnavailable(Exception):
    pass


@dataclass(frozen=True)
class ExchangeRate:
    base_currency: str
    quote_currency: str
    rate: Decimal
    provider: str
    rate_date: date
    fetched_at: datetime


class RateProvider(Protocol):
    def get_rate(self, base_currency: str, quote_currency: str) -> ExchangeRate: ...


class SharedRateCache(Protocol):
    def get_rate(
        self, base_currency: str, quote_currency: str
    ) -> tuple[ExchangeRate, datetime] | None: ...

    def set_rate(
        self, rate: ExchangeRate, expires_at: datetime
    ) -> None: ...


class DatabaseRateCache:
    def __init__(self, session_factory: sessionmaker[Session]) -> None:
        self._session_factory = session_factory

    def get_rate(
        self, base_currency: str, quote_currency: str
    ) -> tuple[ExchangeRate, datetime] | None:
        with self._session_factory() as session:
            row = session.execute(
                select(ExchangeRateCache).where(
                    ExchangeRateCache.base_currency == base_currency,
                    ExchangeRateCache.quote_currency == quote_currency,
                )
            ).scalar_one_or_none()
            if row is None:
                return None
            return (
                ExchangeRate(
                    base_currency=row.base_currency,
                    quote_currency=row.quote_currency,
                    rate=row.rate,
                    provider=row.provider,
                    rate_date=row.rate_date,
                    fetched_at=row.fetched_at,
                ),
                row.expires_at,
            )

    def set_rate(self, rate: ExchangeRate, expires_at: datetime) -> None:
        values = {
            "base_currency": rate.base_currency,
            "quote_currency": rate.quote_currency,
            "rate": rate.rate,
            "provider": rate.provider,
            "rate_date": rate.rate_date,
            "fetched_at": rate.fetched_at,
            "expires_at": expires_at,
            "updated_at": utc_now(),
        }
        with self._session_factory() as session:
            dialect = session.get_bind().dialect.name
            if dialect == "postgresql":
                statement = postgresql_insert(ExchangeRateCache).values(**values)
            elif dialect == "sqlite":
                statement = sqlite_insert(ExchangeRateCache).values(**values)
            else:
                raise RuntimeError(
                    "Shared exchange-rate caching requires PostgreSQL or SQLite."
                )
            statement = statement.on_conflict_do_update(
                index_elements=[
                    ExchangeRateCache.base_currency,
                    ExchangeRateCache.quote_currency,
                ],
                set_={
                    "rate": statement.excluded.rate,
                    "provider": statement.excluded.provider,
                    "rate_date": statement.excluded.rate_date,
                    "fetched_at": statement.excluded.fetched_at,
                    "expires_at": statement.excluded.expires_at,
                    "updated_at": statement.excluded.updated_at,
                },
            )
            session.execute(statement)
            session.commit()


class FrankfurterRateProvider:
    def __init__(self, base_url: str = "https://api.frankfurter.dev") -> None:
        self._base_url = base_url.rstrip("/")

    def get_rate(self, base_currency: str, quote_currency: str) -> ExchangeRate:
        url = (
            f"{self._base_url}/v2/providers/ecb/rate/"
            f"{base_currency.lower()}/{quote_currency.lower()}"
        )
        started_at = time.monotonic()
        try:
            payload, status_code = fetch_json_with_pool(
                provider="frankfurter",
                url=url,
                headers={"Accept": "application/json"},
                connect_timeout=RATE_CONNECT_TIMEOUT_SECONDS,
                read_timeout=RATE_TIMEOUT_SECONDS,
                max_attempts=2,
                retry_backoff_seconds=0.25,
                error_message="Exchange-rate provider request failed.",
                custom_urlopen=urlopen if urlopen is not _STDLIB_URLOPEN else None,
            )
        except ProviderRequestError as error:
            raise ExchangeRateUnavailable("Exchange-rate provider request failed.") from error

        safe_status = status_code if isinstance(status_code, int) and not isinstance(status_code, bool) else None
        if not isinstance(payload, Mapping):
            record_api_call(
                "frankfurter",
                success=False,
                duration_seconds=time.monotonic() - started_at,
                status_code=safe_status,
            )
            raise ExchangeRateUnavailable("Exchange-rate provider returned invalid data.")
        try:
            base = str(payload["base"]).upper()
            quote = str(payload["quote"]).upper()
            rate = Decimal(str(payload["rate"]))
            rate_date = date.fromisoformat(str(payload["date"]))
        except (KeyError, TypeError, ValueError, InvalidOperation) as error:
            record_api_call(
                "frankfurter",
                success=False,
                duration_seconds=time.monotonic() - started_at,
                status_code=safe_status,
            )
            raise ExchangeRateUnavailable("Exchange-rate provider returned invalid data.") from error
        if (
            base != base_currency
            or quote != quote_currency
            or not rate.is_finite()
            or rate <= 0
        ):
            record_api_call(
                "frankfurter",
                success=False,
                duration_seconds=time.monotonic() - started_at,
                status_code=safe_status,
            )
            raise ExchangeRateUnavailable("Exchange-rate provider returned an unusable rate.")
        record_api_call(
            "frankfurter",
            success=True,
            duration_seconds=time.monotonic() - started_at,
            status_code=safe_status,
        )
        return ExchangeRate(
            base_currency=base,
            quote_currency=quote,
            rate=rate,
            provider="frankfurter/ecb",
            rate_date=rate_date,
            fetched_at=datetime.now(timezone.utc),
        )


class CurrencyConversion(BaseModel):
    original_amount: Decimal
    original_currency: str
    converted_amount: Decimal
    target_currency: str
    exchange_rate: Decimal
    provider: str
    rate_date: date | None
    fetched_at: datetime
    converted_at: datetime
    is_stale: bool
    is_estimated: bool


@dataclass(frozen=True)
class _CachedRate:
    rate: ExchangeRate
    cached_at: float
    expires_at: datetime | None = None


class CurrencyConversionService:
    def __init__(
        self,
        provider: RateProvider | None,
        cache_ttl_seconds: int = 3600,
        clock: Callable[[], datetime] | None = None,
        monotonic: Callable[[], float] | None = None,
        shared_cache: SharedRateCache | None = None,
    ) -> None:
        self._provider = provider
        self._cache_ttl_seconds = cache_ttl_seconds
        self._clock = clock or (lambda: datetime.now(timezone.utc))
        self._monotonic = monotonic or time.monotonic
        self._cache: dict[tuple[str, str], _CachedRate] = {}
        self._lock = Lock()
        self._shared_cache = shared_cache

    def convert(
        self,
        amount: Decimal,
        source_currency: str,
        target_currency: str,
    ) -> CurrencyConversion | None:
        source = source_currency.upper()
        target = target_currency.upper()
        if not CURRENCY_CODE.fullmatch(source) or not CURRENCY_CODE.fullmatch(target):
            raise ValueError("Currency codes must be three-letter ISO codes.")
        if not amount.is_finite() or amount < 0:
            raise ValueError("Conversion amounts must be finite and non-negative.")
        converted_at = self._clock()
        if source == target:
            return CurrencyConversion(
                original_amount=amount,
                original_currency=source,
                converted_amount=amount,
                target_currency=target,
                exchange_rate=Decimal("1"),
                provider="identity",
                rate_date=converted_at.date(),
                fetched_at=converted_at,
                converted_at=converted_at,
                is_stale=False,
                is_estimated=False,
            )
        if self._provider is None:
            return None

        cache_key = (source, target)
        cached: _CachedRate | None = None
        if self._shared_cache is not None:
            shared = self._shared_cache.get_rate(source, target)
            if shared is not None:
                shared_rate, expires_at = shared
                cached = _CachedRate(shared_rate, 0.0, expires_at)
                if converted_at < expires_at:
                    return self._build_conversion(
                        amount,
                        source,
                        target,
                        shared_rate,
                        converted_at,
                        self._rate_is_stale(shared_rate, converted_at),
                    )
        else:
            with self._lock:
                cached = self._cache.get(cache_key)
                now_monotonic = self._monotonic()
                if (
                    cached is not None
                    and now_monotonic - cached.cached_at <= self._cache_ttl_seconds
                ):
                    return self._build_conversion(
                        amount,
                        source,
                        target,
                        cached.rate,
                        converted_at,
                        self._rate_is_stale(cached.rate, converted_at),
                    )

        try:
            rate = self._provider.get_rate(source, target)
        except ExchangeRateUnavailable as error:
            logger.warning(
                "Exchange-rate lookup unavailable (provider=%s, error_type=%s).",
                type(self._provider).__name__,
                type(error).__name__,
            )
            if cached is None or self._rate_is_stale(cached.rate, converted_at):
                return None
            return self._build_conversion(
                amount,
                source,
                target,
                cached.rate,
                converted_at,
                True,
            )

        stale = self._rate_is_stale(rate, converted_at)
        if self._shared_cache is not None:
            self._shared_cache.set_rate(
                rate,
                converted_at + timedelta(seconds=self._cache_ttl_seconds),
            )
        else:
            with self._lock:
                self._cache[cache_key] = _CachedRate(rate, self._monotonic())
        return self._build_conversion(
            amount,
            source,
            target,
            rate,
            converted_at,
            stale,
        )

    @staticmethod
    def _rate_is_stale(rate: ExchangeRate, now: datetime) -> bool:
        return now.date() - rate.rate_date > MAX_RATE_AGE

    @staticmethod
    def _build_conversion(
        amount: Decimal,
        source: str,
        target: str,
        rate: ExchangeRate,
        converted_at: datetime,
        stale: bool,
    ) -> CurrencyConversion:
        return CurrencyConversion(
            original_amount=amount,
            original_currency=source,
            converted_amount=amount * rate.rate,
            target_currency=target,
            exchange_rate=rate.rate,
            provider=rate.provider,
            rate_date=rate.rate_date,
            fetched_at=rate.fetched_at,
            converted_at=converted_at,
            is_stale=stale,
            is_estimated=True,
        )


def build_currency_conversion_service(
    settings: Settings,
    shared_cache: SharedRateCache | None = None,
) -> CurrencyConversionService:
    provider: RateProvider | None = None
    if settings.exchange_rate_provider == "frankfurter":
        provider = FrankfurterRateProvider(settings.exchange_rate_api_url)
    return CurrencyConversionService(
        provider=provider,
        cache_ttl_seconds=settings.exchange_rate_cache_ttl_seconds,
        shared_cache=shared_cache,
    )

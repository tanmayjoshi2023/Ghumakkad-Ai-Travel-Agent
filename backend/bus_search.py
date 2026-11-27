from __future__ import annotations

from datetime import date, datetime, timezone
from decimal import Decimal, InvalidOperation
import json
import logging
import time
from typing import Any, Literal, Protocol
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode, urlsplit
from urllib.request import Request, urlopen

from pydantic import BaseModel

logger = logging.getLogger(__name__)

FreshnessStatus = Literal["live", "last_observed", "unverified", "unavailable"]
BookingLinkKind = Literal["direct_booking", "affiliate_search", "unavailable"]

VOLATILITY_WARNING = (
    "Current fare and availability may differ, especially during peak or festive travel. "
    "Confirm with the provider."
)


class BusConfigurationError(RuntimeError):
    pass


class BusProviderError(RuntimeError):
    def __init__(self, message: str, *, status_code: int | None = None) -> None:
        super().__init__(message)
        self.status_code = status_code


class BusSearchResult(BaseModel):
    operator: str | None = None
    bus_type: str | None = None
    air_conditioned: bool | None = None
    sleeper: bool | None = None
    departure_time: str | None = None
    arrival_time: str | None = None
    duration_minutes: int | None = None
    boarding_location: str | None = None
    dropping_location: str | None = None
    fare: Decimal | None = None
    currency: str | None = None
    seats_available: int | None = None
    booking_url: str | None = None
    booking_link_kind: BookingLinkKind = "unavailable"
    affiliate_disclosure: str | None = None
    observed_at: str | None = None
    freshness_status: FreshnessStatus = "unavailable"
    provider: str


class BusSearchResponse(BaseModel):
    status: Literal["available", "unavailable", "error"]
    provider: str | None
    results: list[BusSearchResult]
    message: str
    freshness_status: FreshnessStatus = "unavailable"
    observed_at: str | None = None
    freshness_warning: str | None = None


class BusSearchProvider(Protocol):
    name: str

    def search(
        self,
        origin: str,
        destination: str,
        departure_date: date,
        return_date: date | None,
        adults: int,
        children: int,
    ) -> list[BusSearchResult]: ...


def _safe_https_url(value: object) -> str | None:
    if not isinstance(value, str) or not value.strip():
        return None
    text = value.strip()
    try:
        parsed = urlsplit(text)
    except ValueError:
        return None
    if parsed.scheme not in {"http", "https"} or not parsed.hostname:
        return None
    if parsed.username or parsed.password:
        return None
    return text


def _decimal(value: object) -> Decimal | None:
    if isinstance(value, bool) or not isinstance(value, (str, int, float, Decimal)):
        return None
    try:
        dec = Decimal(str(value).replace(",", "").strip())
    except (InvalidOperation, ValueError):
        return None
    return dec if dec.is_finite() and dec >= 0 else None


def _build_affiliate_redirect(
    *,
    affiliate_base_url: str | None,
    affiliate_id: str | None,
    origin: str,
    destination: str,
    departure_date: date,
) -> str | None:
    if not affiliate_base_url or not affiliate_id:
        return None
    base = _safe_https_url(affiliate_base_url)
    if base is None:
        return None
    params = urlencode(
        {
            "affiliate_id": affiliate_id.strip(),
            "origin": origin.strip(),
            "destination": destination.strip(),
            "date": departure_date.isoformat(),
        }
    )
    separator = "&" if "?" in base else "?"
    return f"{base}{separator}{params}"


class LicensedHttpBusProvider:
    """Adapter for licensed B2B/OTA Indian intercity bus APIs (SeatSeller, Bitla, AbhiBus, Travelyaari)."""

    def __init__(
        self,
        *,
        provider_name: str,
        api_base_url: str,
        api_key: str,
        timeout_seconds: int = 8,
        affiliate_base_url: str | None = None,
        affiliate_id: str | None = None,
    ) -> None:
        parsed = urlsplit(api_base_url.strip())
        if parsed.scheme != "https" or not parsed.hostname:
            raise BusConfigurationError("BUS_API_BASE_URL must be an HTTPS endpoint.")
        if not api_key.strip():
            raise BusConfigurationError("BUS_API_KEY is required.")
        self.name = provider_name.strip().lower()
        self._base_url = api_base_url.strip().rstrip("/")
        self._api_key = api_key.strip()
        self._timeout = timeout_seconds
        self._affiliate_base_url = affiliate_base_url
        self._affiliate_id = affiliate_id

    def search(
        self,
        origin: str,
        destination: str,
        departure_date: date,
        return_date: date | None,
        adults: int,
        children: int,
    ) -> list[BusSearchResult]:
        params = {
            "origin": origin.strip(),
            "destination": destination.strip(),
            "departure_date": departure_date.isoformat(),
            "passengers": str(adults + children),
        }
        if return_date is not None:
            params["return_date"] = return_date.isoformat()
        url = f"{self._base_url}/search?{urlencode(params)}"
        req = Request(
            url,
            headers={
                "Accept": "application/json",
                "Authorization": f"Bearer {self._api_key}",
                "X-API-Key": self._api_key,
                "User-Agent": "Ghumakkad-Travel-Studio/1.0",
            },
        )
        try:
            with urlopen(req, timeout=self._timeout) as resp:
                raw_payload = json.loads(resp.read(2_000_000))
        except HTTPError as error:
            if error.code in (401, 403):
                raise BusProviderError(
                    "Invalid or unauthorized bus provider credentials.",
                    status_code=error.code,
                ) from None
            raise BusProviderError(
                f"Bus provider HTTP error ({error.code}).",
                status_code=error.code,
            ) from None
        except (URLError, TimeoutError, OSError, ValueError) as error:
            raise BusProviderError(
                f"Bus provider request failed ({type(error).__name__})."
            ) from None

        items = (
            raw_payload.get("results")
            if isinstance(raw_payload, dict)
            else raw_payload
            if isinstance(raw_payload, list)
            else None
        )
        if not isinstance(items, list):
            raise BusProviderError("Bus provider returned an unexpected response shape.")

        observed_at = datetime.now(timezone.utc).isoformat()
        affiliate_url = _build_affiliate_redirect(
            affiliate_base_url=self._affiliate_base_url,
            affiliate_id=self._affiliate_id,
            origin=origin,
            destination=destination,
            departure_date=departure_date,
        )
        normalized: list[BusSearchResult] = []
        for item in items:
            if not isinstance(item, dict):
                continue
            direct_url = _safe_https_url(item.get("booking_url"))
            if direct_url:
                booking_url = direct_url
                booking_kind: BookingLinkKind = "direct_booking"
                disclosure = None
            elif affiliate_url:
                booking_url = affiliate_url
                booking_kind = "affiliate_search"
                disclosure = (
                    "External partner booking redirect (affiliate disclosure). "
                    "Final seat selection and payment occur on the partner site."
                )
            else:
                booking_url = None
                booking_kind = "unavailable"
                disclosure = None

            fare = _decimal(item.get("fare"))
            currency = (
                str(item.get("currency")).upper()
                if isinstance(item.get("currency"), str) and len(str(item.get("currency")).strip()) == 3
                else None
            )
            normalized.append(
                BusSearchResult(
                    operator=str(item["operator"]).strip() if item.get("operator") else None,
                    bus_type=str(item["bus_type"]).strip() if item.get("bus_type") else None,
                    air_conditioned=(
                        item.get("air_conditioned")
                        if isinstance(item.get("air_conditioned"), bool)
                        else None
                    ),
                    sleeper=(
                        item.get("sleeper") if isinstance(item.get("sleeper"), bool) else None
                    ),
                    departure_time=str(item["departure_time"]).strip()
                    if item.get("departure_time")
                    else None,
                    arrival_time=str(item["arrival_time"]).strip()
                    if item.get("arrival_time")
                    else None,
                    duration_minutes=(
                        int(item["duration_minutes"])
                        if isinstance(item.get("duration_minutes"), int)
                        and item["duration_minutes"] >= 0
                        else None
                    ),
                    boarding_location=str(item["boarding_location"]).strip()
                    if item.get("boarding_location")
                    else None,
                    dropping_location=str(item["dropping_location"]).strip()
                    if item.get("dropping_location")
                    else None,
                    fare=fare,
                    currency=currency if fare is not None else None,
                    seats_available=(
                        int(item["seats_available"])
                        if isinstance(item.get("seats_available"), int)
                        and item["seats_available"] >= 0
                        else None
                    ),
                    booking_url=booking_url,
                    booking_link_kind=booking_kind,
                    affiliate_disclosure=disclosure,
                    observed_at=observed_at,
                    freshness_status="live" if fare is not None else "unverified",
                    provider=self.name,
                )
            )
        return normalized


def build_bus_provider_from_settings(settings: Any) -> BusSearchProvider | None:
    provider_name = (getattr(settings, "bus_provider", None) or "").strip()
    base_url = (getattr(settings, "bus_api_base_url", None) or "").strip()
    api_key = getattr(settings, "bus_api_key_value", None)
    if not (provider_name and base_url and api_key):
        return None
    return LicensedHttpBusProvider(
        provider_name=provider_name,
        api_base_url=base_url,
        api_key=api_key,
        timeout_seconds=getattr(settings, "bus_api_timeout_seconds", 8),
        affiliate_base_url=getattr(settings, "bus_affiliate_base_url", None),
        affiliate_id=getattr(settings, "bus_affiliate_id", None),
    )


class BusSearchService:
    """Bus search service with provider-aware TTL cache and explicit fare freshness labeling."""

    def __init__(
        self,
        provider: BusSearchProvider | None = None,
        *,
        cache_ttl_seconds: int = 300,
    ) -> None:
        self._provider = provider
        self._cache_ttl = max(30, cache_ttl_seconds)
        self._cache: dict[tuple[Any, ...], tuple[float, str, list[BusSearchResult]]] = {}

    def search(
        self,
        origin: str,
        destination: str,
        departure_date: date,
        return_date: date | None,
        adults: int,
        children: int,
    ) -> BusSearchResponse:
        if self._provider is None:
            return BusSearchResponse(
                status="unavailable",
                provider=None,
                results=[],
                freshness_status="unavailable",
                message=(
                    "Live bus inventory is unavailable because no licensed bus-search "
                    "provider is configured."
                ),
            )

        cache_key = (
            self._provider.name,
            origin.strip().casefold(),
            destination.strip().casefold(),
            departure_date.isoformat(),
            return_date.isoformat() if return_date else None,
            adults,
            children,
        )
        now_monotonic = time.monotonic()
        cached = self._cache.get(cache_key)
        if cached is not None:
            stored_at, observed_at, cached_results = cached
            if (now_monotonic - stored_at) <= self._cache_ttl:
                labeled = [
                    item.model_copy(
                        update={
                            "freshness_status": "last_observed",
                            "observed_at": observed_at,
                        }
                    )
                    for item in cached_results
                ]
                return BusSearchResponse(
                    status="available",
                    provider=self._provider.name,
                    results=labeled,
                    freshness_status="last_observed",
                    observed_at=observed_at,
                    freshness_warning=VOLATILITY_WARNING,
                    message="Showing last observed bus schedule within cache TTL. Confirm live fare with provider.",
                )

        try:
            results = self._provider.search(
                origin,
                destination,
                departure_date,
                return_date,
                adults,
                children,
            )
        except BusProviderError as error:
            logger.warning(
                "Bus provider search failed (provider=%s, status=%s): %s",
                self._provider.name,
                error.status_code,
                error,
            )
            return BusSearchResponse(
                status="error",
                provider=self._provider.name,
                results=[],
                freshness_status="unavailable",
                message=str(error),
            )
        except Exception as error:
            logger.warning(
                "Bus provider search failed (provider=%s, error_type=%s).",
                self._provider.name,
                type(error).__name__,
            )
            return BusSearchResponse(
                status="error",
                provider=self._provider.name,
                results=[],
                freshness_status="unavailable",
                message="The configured bus provider could not complete this search.",
            )

        observed_at = datetime.now(timezone.utc).isoformat()
        stamped = [
            item.model_copy(
                update={
                    "observed_at": item.observed_at or observed_at,
                    "freshness_status": (
                        "live" if item.fare is not None else "unverified"
                    ),
                }
            )
            for item in results
        ]
        self._cache[cache_key] = (now_monotonic, observed_at, stamped)
        return BusSearchResponse(
            status="available",
            provider=self._provider.name,
            results=stamped,
            freshness_status="live" if stamped else "unavailable",
            observed_at=observed_at,
            freshness_warning=VOLATILITY_WARNING if stamped else None,
            message=(
                f"Returned {len(stamped)} verified bus option(s) via {self._provider.name}."
                if stamped
                else f"No bus services found via {self._provider.name} for this route and date."
            ),
        )

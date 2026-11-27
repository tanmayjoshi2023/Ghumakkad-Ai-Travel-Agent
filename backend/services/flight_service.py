from __future__ import annotations

import logging
from datetime import date, datetime, timezone
from typing import Any, Literal, Protocol
from urllib.parse import urlencode

from pydantic import BaseModel, Field

from agents.tools.flights_finder import FlightsInput
from agents.tools.serpapi_client import SearchConfigurationError, SearchError, search_serpapi
from backend.result_normalization import normalize_provider_results
from backend.search_schemas import NormalizedFlightResponse
from backend.services.search_cache import (
    CacheOutcome,
    SingleFlightCache,
    build_canonical_cache_key,
)

logger = logging.getLogger(__name__)


class FlightSearchQuery(BaseModel):
    departure_airport: str
    arrival_airport: str
    outbound_date: date
    return_date: date | None = None
    adults: int = Field(default=1, ge=1, le=9)
    children: int = Field(default=0, ge=0, le=8)
    travel_class: Literal["economy", "premium_economy", "business", "first"] = "economy"
    currency: str = "USD"


class FlightServiceResponse(BaseModel):
    status: Literal["success", "no_results", "error", "unavailable"]
    provider: str = "serpapi"
    results: list[dict[str, Any]] = Field(default_factory=list)
    normalized_results: list[NormalizedFlightResponse] = Field(default_factory=list)
    request_context: dict[str, Any] = Field(default_factory=dict)
    observed_at: str | None = None
    freshness_status: Literal["live", "last_observed", "unverified", "unavailable"] = "unavailable"
    freshness_warning: str | None = None
    message: str
    error_code: str | None = None


class FlightProvider(Protocol):
    name: str

    def search_flights(self, query: FlightSearchQuery) -> tuple[list[dict[str, Any]], dict[str, Any]]: ...


class SerpApiFlightProvider:
    name = "serpapi"
    _CLASS_MAP = {
        "economy": 1,
        "premium_economy": 2,
        "business": 3,
        "first": 4,
    }

    def search_flights(self, query: FlightSearchQuery) -> tuple[list[dict[str, Any]], dict[str, Any]]:
        validated = FlightsInput(
            departure_airport=query.departure_airport,
            arrival_airport=query.arrival_airport,
            outbound_date=query.outbound_date.isoformat(),
            return_date=query.return_date.isoformat() if query.return_date else None,
            adults=query.adults,
            children=query.children,
            currency=query.currency,
        )
        search_params: dict[str, Any] = {
            "engine": "google_flights",
            "hl": "en",
            "gl": "us",
            "departure_id": validated.departure_airport,
            "arrival_id": validated.arrival_airport,
            "outbound_date": validated.outbound_date,
            "type": 1 if validated.return_date else 2,
            "travel_class": self._CLASS_MAP[query.travel_class],
            "currency": validated.currency,
            "adults": validated.adults,
            "children": validated.children,
        }
        if validated.return_date:
            search_params["return_date"] = validated.return_date

        payload = search_serpapi(search_params)
        raw_results = [
            item
            for item in [*(payload.get("best_flights") or []), *(payload.get("other_flights") or [])]
            if isinstance(item, dict)
        ]
        google_flights_url = (
            payload.get("search_metadata", {}).get("google_flights_url")
            if isinstance(payload.get("search_metadata"), dict)
            else None
        )
        enriched: list[dict[str, Any]] = []
        for item in raw_results:
            copy_item = dict(item)
            if google_flights_url and not copy_item.get("booking_url"):
                copy_item["booking_url"] = google_flights_url
            enriched.append(copy_item)

        context = {
            "currency": validated.currency,
            "adults": validated.adults,
            "children": validated.children,
            "outbound_date": validated.outbound_date,
            "return_date": validated.return_date,
            "departure_airport": validated.departure_airport,
            "arrival_airport": validated.arrival_airport,
            "travel_class": query.travel_class,
        }
        return enriched, context


class FlightSearchService:
    """Independent flight search service with normalization, deduplication, and caching."""

    def __init__(
        self,
        provider: FlightProvider | None = None,
        *,
        cache: SingleFlightCache | None = None,
        cache_ttl_seconds: int = 300,
    ) -> None:
        self._provider = provider or SerpApiFlightProvider()
        self._cache = cache
        self._cache_ttl_seconds = cache_ttl_seconds

    def search(
        self, query: FlightSearchQuery, *, force_refresh: bool = False
    ) -> FlightServiceResponse:
        response, _ = self.search_with_cache_status(query, force_refresh=force_refresh)
        return response

    def search_with_cache_status(
        self,
        query: FlightSearchQuery,
        *,
        force_refresh: bool = False,
    ) -> tuple[FlightServiceResponse, CacheOutcome]:
        if self._cache is None or self._cache_ttl_seconds <= 0:
            return self._execute_uncached(query), "miss"

        cache_key = build_canonical_cache_key(
            "flights",
            {
                "provider": self._provider.name,
                "departure_airport": query.departure_airport.upper(),
                "arrival_airport": query.arrival_airport.upper(),
                "outbound_date": query.outbound_date.isoformat(),
                "return_date": query.return_date.isoformat() if query.return_date else None,
                "adults": query.adults,
                "children": query.children,
                "travel_class": query.travel_class,
                "currency": query.currency.upper(),
            },
        )
        result, outcome = self._cache.get_or_compute(
            cache_key,
            ttl_seconds=self._cache_ttl_seconds,
            compute=lambda: self._execute_uncached(query),
            cache_if=lambda resp: resp.status in {"success", "no_results"},
            force_refresh=force_refresh,
            encode=lambda resp: resp.model_copy(
                update={"results": []}
            ).model_dump(mode="json"),
            decode=FlightServiceResponse.model_validate,
        )
        if outcome == "hit":
            cached_warning = (
                "Cached snapshot from recent verified search — final fare may differ. "
                "Confirm with the provider."
            )
            return (
                result.model_copy(
                    update={
                        "freshness_status": "last_observed",
                        "freshness_warning": cached_warning,
                    }
                ),
                outcome,
            )
        return result, outcome

    def _execute_uncached(self, query: FlightSearchQuery) -> FlightServiceResponse:
        try:
            raw_results, context = self._provider.search_flights(query)
        except SearchConfigurationError as error:
            return FlightServiceResponse(
                status="unavailable",
                provider=self._provider.name,
                message=str(error),
                error_code="configuration_missing",
            )
        except (SearchError, ValueError, TimeoutError, RuntimeError) as error:
            logger.warning("Flight search failed (%s): %s", type(error).__name__, error)
            return FlightServiceResponse(
                status="error",
                provider=self._provider.name,
                message="Flight provider could not complete the search.",
                error_code="provider_error",
            )

        observed_at = datetime.now(timezone.utc)
        normalized = [
            item
            for item in normalize_provider_results(
                "flights", raw_results, self._provider.name, observed_at, context
            )
            if isinstance(item, NormalizedFlightResponse)
        ]
        deduped_raw, deduped_norm = self._deduplicate(raw_results, normalized)
        if not deduped_norm:
            return FlightServiceResponse(
                status="no_results",
                provider=self._provider.name,
                request_context=context,
                observed_at=observed_at.isoformat(),
                freshness_status="live",
                message=(
                    f"No scheduled flights returned by provider between "
                    f"{query.departure_airport} and {query.arrival_airport}."
                ),
            )
        return FlightServiceResponse(
            status="success",
            provider=self._provider.name,
            results=deduped_raw,
            normalized_results=deduped_norm,
            request_context=context,
            observed_at=observed_at.isoformat(),
            freshness_status="live",
            freshness_warning="Last observed fare — final price may differ. Confirm with the provider.",
            message=f"Found {len(deduped_norm)} verified flight option(s).",
        )

    @staticmethod
    def _deduplicate(
        raw: list[dict[str, Any]],
        normalized: list[NormalizedFlightResponse],
    ) -> tuple[list[dict[str, Any]], list[NormalizedFlightResponse]]:
        seen: set[tuple[Any, ...]] = set()
        out_raw: list[dict[str, Any]] = []
        out_norm: list[NormalizedFlightResponse] = []
        for item in normalized:
            key = (
                item.airline,
                item.flight_number,
                item.departure_time,
                item.arrival_time,
                str(item.fare),
            )
            if key in seen:
                continue
            seen.add(key)
            idx = len(out_norm)
            out_norm.append(item.model_copy(update={"source_result_index": idx}))
            if item.source_result_index < len(raw):
                out_raw.append(raw[item.source_result_index])
        return out_raw, out_norm

    @staticmethod
    def _google_flights_search_url(query: FlightSearchQuery) -> str:
        params = urlencode(
            {
                "q": f"Flights from {query.departure_airport} to {query.arrival_airport} on {query.outbound_date.isoformat()}"
            }
        )
        return f"https://www.google.com/travel/flights?{params}"

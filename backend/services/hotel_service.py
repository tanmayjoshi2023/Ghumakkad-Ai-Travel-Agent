from __future__ import annotations

import logging
from datetime import date, datetime, timedelta, timezone
from typing import Any, Literal, Protocol

from pydantic import BaseModel, Field

from agents.tools.hotels_finder import HotelsInput
from agents.tools.serpapi_client import SearchConfigurationError, SearchError, search_serpapi
from backend.result_normalization import normalize_provider_results
from backend.search_schemas import NormalizedHotelResponse
from backend.services.search_cache import (
    CacheOutcome,
    SingleFlightCache,
    build_canonical_cache_key,
)

logger = logging.getLogger(__name__)


class HotelSearchQuery(BaseModel):
    location: str
    check_in_date: date
    check_out_date: date | None = None
    adults: int = Field(default=1, ge=1, le=9)
    children: int = Field(default=0, ge=0, le=8)
    rooms: int = Field(default=1, ge=1, le=8)
    currency: str = "USD"
    sort_by: Literal[3, 8, 13] = 8
    hotel_class: str | None = None
    next_page_token: str | None = None


class HotelServiceResponse(BaseModel):
    status: Literal["success", "no_results", "error", "unavailable"]
    provider: str = "serpapi"
    results: list[dict[str, Any]] = Field(default_factory=list)
    normalized_results: list[NormalizedHotelResponse] = Field(default_factory=list)
    request_context: dict[str, Any] = Field(default_factory=dict)
    provider_search_url: str | None = None
    next_page_token: str | None = None
    observed_at: str | None = None
    freshness_status: Literal["live", "last_observed", "unverified", "unavailable"] = "unavailable"
    freshness_warning: str | None = None
    message: str
    error_code: str | None = None


class HotelProvider(Protocol):
    name: str

    def search_hotels(self, query: HotelSearchQuery) -> tuple[list[dict[str, Any]], dict[str, Any], str | None]: ...


class SerpApiHotelProvider:
    name = "serpapi"

    def search_hotels(self, query: HotelSearchQuery) -> tuple[list[dict[str, Any]], dict[str, Any], str | None]:
        check_out = query.check_out_date or (query.check_in_date + timedelta(days=1))
        if check_out <= query.check_in_date:
            check_out = query.check_in_date + timedelta(days=1)

        validated = HotelsInput(
            q=query.location,
            check_in_date=query.check_in_date.isoformat(),
            check_out_date=check_out.isoformat(),
            adults=query.adults,
            children=query.children,
            rooms=query.rooms,
            currency=query.currency,
            sort_by=query.sort_by,
            hotel_class=query.hotel_class,
        )
        search_params: dict[str, Any] = {
            "engine": "google_hotels",
            "hl": "en",
            "gl": "us",
            "q": validated.q,
            "check_in_date": validated.check_in_date,
            "check_out_date": validated.check_out_date,
            "currency": validated.currency,
            "adults": validated.adults,
            "children": validated.children,
            "rooms": validated.rooms,
            "sort_by": validated.sort_by,
        }
        if validated.hotel_class:
            search_params["hotel_class"] = validated.hotel_class
        if query.next_page_token:
            search_params["next_page_token"] = query.next_page_token

        payload = search_serpapi(search_params)
        raw_results = [item for item in (payload.get("properties") or []) if isinstance(item, dict)]
        provider_search_url = (
            payload.get("search_metadata", {}).get("google_hotels_url")
            if isinstance(payload.get("search_metadata"), dict)
            else None
        )
        next_page_token = (
            payload.get("serpapi_pagination", {}).get("next_page_token")
            if isinstance(payload.get("serpapi_pagination"), dict)
            else None
        )
        context = {
            "currency": validated.currency,
            "adults": validated.adults,
            "children": validated.children,
            "rooms": validated.rooms,
            "check_in_date": validated.check_in_date,
            "check_out_date": validated.check_out_date,
            "q": validated.q,
            "next_page_token": next_page_token,
        }
        return raw_results, context, provider_search_url


class HotelDiscoveryService:
    """Independent hotel discovery service preserving images, details, verified links, and caching."""

    def __init__(
        self,
        provider: HotelProvider | None = None,
        *,
        cache: SingleFlightCache | None = None,
        cache_ttl_seconds: int = 300,
    ) -> None:
        self._provider = provider or SerpApiHotelProvider()
        self._cache = cache
        self._cache_ttl_seconds = cache_ttl_seconds

    def search(
        self, query: HotelSearchQuery, *, force_refresh: bool = False
    ) -> HotelServiceResponse:
        response, _ = self.search_with_cache_status(query, force_refresh=force_refresh)
        return response

    def search_with_cache_status(
        self,
        query: HotelSearchQuery,
        *,
        force_refresh: bool = False,
    ) -> tuple[HotelServiceResponse, CacheOutcome]:
        if self._cache is None or self._cache_ttl_seconds <= 0:
            return self._execute_uncached(query), "miss"

        cache_key = build_canonical_cache_key(
            "hotels",
            {
                "provider": self._provider.name,
                "location": " ".join(query.location.strip().lower().split()),
                "check_in_date": query.check_in_date.isoformat(),
                "check_out_date": query.check_out_date.isoformat() if query.check_out_date else None,
                "adults": query.adults,
                "children": query.children,
                "rooms": query.rooms,
                "currency": query.currency.upper(),
                "sort_by": query.sort_by,
                "hotel_class": query.hotel_class,
                "next_page_token": query.next_page_token,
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
            decode=HotelServiceResponse.model_validate,
        )
        if outcome == "hit":
            cached_warning = (
                "Cached snapshot from recent verified hotel search — confirm final rate on the provider."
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

    def _execute_uncached(self, query: HotelSearchQuery) -> HotelServiceResponse:
        try:
            raw_results, context, provider_search_url = self._provider.search_hotels(query)
        except SearchConfigurationError as error:
            return HotelServiceResponse(
                status="unavailable",
                provider=self._provider.name,
                message=str(error),
                error_code="configuration_missing",
            )
        except (SearchError, ValueError, TimeoutError, RuntimeError) as error:
            logger.warning("Hotel discovery failed (%s): %s", type(error).__name__, error)
            return HotelServiceResponse(
                status="error",
                provider=self._provider.name,
                message="Hotel discovery provider could not complete the search.",
                error_code="provider_error",
            )

        observed_at = datetime.now(timezone.utc)
        normalized = [
            item
            for item in normalize_provider_results(
                "hotels", raw_results, self._provider.name, observed_at, context
            )
            if isinstance(item, NormalizedHotelResponse)
        ]
        deduped_raw, deduped_norm = self._deduplicate(raw_results, normalized)
        if not deduped_norm:
            return HotelServiceResponse(
                status="no_results",
                provider=self._provider.name,
                request_context=context,
                provider_search_url=provider_search_url,
                observed_at=observed_at.isoformat(),
                freshness_status="live",
                message=f"No hotel properties returned for {query.location}.",
            )
        return HotelServiceResponse(
            status="success",
            provider=self._provider.name,
            results=deduped_raw,
            normalized_results=deduped_norm,
            request_context=context,
            provider_search_url=provider_search_url,
            next_page_token=(
                str(context["next_page_token"])
                if isinstance(context, dict) and context.get("next_page_token")
                else None
            ),
            observed_at=observed_at.isoformat(),
            freshness_status="live",
            freshness_warning="Last observed fare — final price may differ. Confirm with the provider.",
            message=f"Found {len(deduped_norm)} verified hotel option(s).",
        )

    @staticmethod
    def _deduplicate(
        raw: list[dict[str, Any]],
        normalized: list[NormalizedHotelResponse],
    ) -> tuple[list[dict[str, Any]], list[NormalizedHotelResponse]]:
        seen: set[tuple[str, str | None]] = set()
        out_raw: list[dict[str, Any]] = []
        out_norm: list[NormalizedHotelResponse] = []
        for item in normalized:
            key = (item.name.casefold(), item.address.casefold() if item.address else None)
            if key in seen:
                continue
            seen.add(key)
            idx = len(out_norm)
            out_norm.append(item.model_copy(update={"source_result_index": idx}))
            if item.source_result_index < len(raw):
                out_raw.append(raw[item.source_result_index])
        return out_raw, out_norm

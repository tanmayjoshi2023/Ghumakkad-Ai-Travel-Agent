from __future__ import annotations

import logging
from datetime import date
from decimal import Decimal
from typing import Any, Literal, Protocol

from pydantic import BaseModel, Field

from backend.bus_search import (
    BookingLinkKind,
    BusSearchProvider,
    BusSearchResult,
    BusSearchService,
    FreshnessStatus,
)

logger = logging.getLogger(__name__)


class NormalizedBusOption(BaseModel):
    kind: Literal["bus"] = "bus"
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
    amenities: list[str] = Field(default_factory=list)
    cancellation_policy: str | None = None
    booking_url: str | None = None
    booking_link_kind: BookingLinkKind = "unavailable"
    affiliate_disclosure: str | None = None
    observed_at: str | None = None
    freshness_status: FreshnessStatus = "unavailable"
    provider: str
    source_result_index: int = 0


class BusServiceResponse(BaseModel):
    status: Literal["available", "unavailable", "no_results", "error"]
    provider: str | None = None
    results: list[NormalizedBusOption] = Field(default_factory=list)
    message: str
    freshness_status: FreshnessStatus = "unavailable"
    observed_at: str | None = None
    freshness_warning: str | None = None
    limitations: list[str] = Field(default_factory=list)


class FutureTransportAdapter(Protocol):
    """Extensible adapter contract for future transport services (train, car rental, taxi)."""

    mode: Literal["train", "car_rental", "taxi"]
    provider_name: str

    def search(self, request: dict[str, Any]) -> dict[str, Any]: ...


class BusService:
    """Independent modular Bus Search Service connecting via licensed provider adapters."""

    def __init__(
        self,
        provider: BusSearchProvider | None = None,
        *,
        search_service: BusSearchService | None = None,
        cache_ttl_seconds: int = 300,
    ) -> None:
        self._inner = search_service or BusSearchService(
            provider,
            cache_ttl_seconds=cache_ttl_seconds,
        )

    def search(
        self,
        origin: str,
        destination: str,
        departure_date: date,
        return_date: date | None = None,
        adults: int = 1,
        children: int = 0,
    ) -> BusServiceResponse:
        raw = self._inner.search(
            origin=origin,
            destination=destination,
            departure_date=departure_date,
            return_date=return_date,
            adults=adults,
            children=children,
        )
        if raw.status == "unavailable":
            return BusServiceResponse(
                status="unavailable",
                provider=None,
                results=[],
                freshness_status="unavailable",
                message="Bus search requires an approved licensed B2B/OTA provider configuration.",
                limitations=[
                    "Major Indian intercity bus networks (redBus/SeatSeller, Bitla/TicketSimply, AbhiBus, Travelyaari) require partner API credentials.",
                    "Connecting a partner API requires setting BUS_PROVIDER, BUS_API_BASE_URL, and BUS_API_KEY in server configuration.",
                ],
            )
        if raw.status == "error":
            return BusServiceResponse(
                status="error",
                provider=raw.provider,
                results=[],
                freshness_status="unavailable",
                message=raw.message,
                limitations=["Bus provider error did not affect flight or hotel results."],
            )

        deduped = self._deduplicate_and_normalize(raw.results)
        if not deduped:
            return BusServiceResponse(
                status="no_results",
                provider=raw.provider,
                results=[],
                freshness_status="unavailable",
                observed_at=raw.observed_at,
                message=f"No bus schedules returned by {raw.provider} for {origin} to {destination}.",
            )
        return BusServiceResponse(
            status="available",
            provider=raw.provider,
            results=deduped,
            freshness_status=raw.freshness_status,
            observed_at=raw.observed_at,
            freshness_warning=raw.freshness_warning,
            message=raw.message,
        )

    @staticmethod
    def _deduplicate_and_normalize(results: list[BusSearchResult]) -> list[NormalizedBusOption]:
        seen: set[tuple[Any, ...]] = set()
        normalized: list[NormalizedBusOption] = []
        for idx, item in enumerate(results):
            key = (
                (item.operator or "").strip().lower(),
                (item.bus_type or "").strip().lower(),
                item.departure_time,
                item.arrival_time,
                str(item.fare),
                item.currency,
            )
            if key in seen:
                continue
            seen.add(key)
            amenities: list[str] = []
            if item.air_conditioned is True:
                amenities.append("AC")
            elif item.air_conditioned is False:
                amenities.append("Non-AC")
            if item.sleeper is True:
                amenities.append("Sleeper")
            normalized.append(
                NormalizedBusOption(
                    operator=item.operator,
                    bus_type=item.bus_type,
                    air_conditioned=item.air_conditioned,
                    sleeper=item.sleeper,
                    departure_time=item.departure_time,
                    arrival_time=item.arrival_time,
                    duration_minutes=item.duration_minutes,
                    boarding_location=item.boarding_location,
                    dropping_location=item.dropping_location,
                    fare=item.fare,
                    currency=item.currency,
                    seats_available=item.seats_available,
                    amenities=amenities,
                    booking_url=item.booking_url,
                    booking_link_kind=item.booking_link_kind,
                    affiliate_disclosure=item.affiliate_disclosure,
                    observed_at=item.observed_at,
                    freshness_status=item.freshness_status,
                    provider=item.provider,
                    source_result_index=idx,
                )
            )
        return normalized

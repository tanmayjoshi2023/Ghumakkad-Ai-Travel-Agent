from __future__ import annotations

import threading
import time
from collections.abc import Callable
from concurrent.futures import FIRST_COMPLETED, Future, ThreadPoolExecutor, wait
from datetime import date
from decimal import Decimal
from typing import Any, Literal

from pydantic import BaseModel, Field

from backend.currency import CurrencyConversionService
from backend.performance import SearchLatencyTracker
from backend.services.bus_service import BusService, BusServiceResponse
from backend.services.comparison_service import TravelComparisonReport, TravelComparisonService
from backend.services.decision_ranking import (
    TravelRecommendationReport,
    evaluate_travel_recommendations,
)
from backend.services.flight_service import FlightSearchQuery, FlightSearchService, FlightServiceResponse
from backend.services.hotel_service import HotelDiscoveryService, HotelSearchQuery, HotelServiceResponse
from backend.services.location_airport import AirportResolutionResult, LocationAirportService
from backend.services.pagination import CategoryPagination


class OrchestratedSearchRequest(BaseModel):
    origin: str = Field(min_length=2, max_length=160)
    destination: str = Field(min_length=2, max_length=160)
    departure_date: date
    return_date: date | None = None
    trip_type: Literal["one_way", "round_trip"] = "round_trip"
    adults: int = Field(default=1, ge=1, le=9)
    children: int = Field(default=0, ge=0, le=8)
    rooms: int = Field(default=1, ge=1, le=8)
    travel_class: Literal["economy", "premium_economy", "business", "first"] = "economy"
    currency: str = Field(default="USD", min_length=3, max_length=3)
    budget_amount: Decimal | None = Field(default=None, ge=0)
    modes: list[Literal["flights", "buses", "hotels"]] = Field(
        default_factory=lambda: ["flights", "buses", "hotels"]
    )
    departure_airport_override: str | None = None
    destination_airport_override: str | None = None
    hotel_class: str | None = None
    force_refresh: bool = False


class ProviderStatusSummary(BaseModel):
    service: str
    status: str
    provider: str | None = None
    result_count: int = 0
    message: str


class OrchestratedSearchResponse(BaseModel):
    execution_id: str | None = None
    overall_status: Literal["COMPLETED", "PARTIAL_SUCCESS", "FAILED"]
    origin_resolution: AirportResolutionResult
    destination_resolution: AirportResolutionResult
    flights: FlightServiceResponse | None = None
    buses: BusServiceResponse | None = None
    hotels: HotelServiceResponse | None = None
    flights_pagination: CategoryPagination | None = None
    hotels_pagination: CategoryPagination | None = None
    comparison: TravelComparisonReport | None = None
    trip_recommendations: TravelRecommendationReport | None = None
    provider_statuses: list[ProviderStatusSummary] = Field(default_factory=list)
    telemetry: dict[str, Any] | None = None


class TravelSearchOrchestrator:
    """Common Travel Search Orchestration Layer coordinating independent travel services."""

    def __init__(
        self,
        *,
        location_service: LocationAirportService,
        flight_service: FlightSearchService,
        bus_service: BusService,
        hotel_service: HotelDiscoveryService,
        comparison_service: TravelComparisonService | None = None,
        conversion_service: CurrencyConversionService | None = None,
    ) -> None:
        self._locations = location_service
        self._flights = flight_service
        self._buses = bus_service
        self._hotels = hotel_service
        self._conversion = conversion_service
        self._comparison = comparison_service or TravelComparisonService(conversion_service)

    def execute(
        self,
        request: OrchestratedSearchRequest,
        *,
        saved_origin_location: dict[str, Any] | None = None,
        saved_preferred_airport: str | None = None,
        execution_id: str | None = None,
        on_stage_result: Callable[[str, Any], None] | None = None,
        cancel_event: threading.Event | None = None,
    ) -> OrchestratedSearchResponse:
        tracker = SearchLatencyTracker(execution_id=execution_id)
        modes = set(request.modes)
        flight_res: FlightServiceResponse | None = None
        bus_res: BusServiceResponse | None = None
        hotel_res: HotelServiceResponse | None = None

        def _is_cancelled() -> bool:
            return cancel_event is not None and cancel_event.is_set()

        def _emit(stage: str, payload: Any) -> None:
            if on_stage_result is not None and not _is_cancelled():
                on_stage_result(stage, payload)

        def _resolve_origin() -> AirportResolutionResult:
            with tracker.stage("origin_resolution_ms"):
                return self._locations.resolve_airport_for_query(
                    request.origin,
                    explicit_iata=request.departure_airport_override,
                    saved_preferred_iata=saved_preferred_airport,
                    latitude=saved_origin_location.get("latitude") if saved_origin_location else None,
                    longitude=saved_origin_location.get("longitude") if saved_origin_location else None,
                    country=saved_origin_location.get("country") if saved_origin_location else None,
                    country_code=saved_origin_location.get("country_code") if saved_origin_location else None,
                    city=saved_origin_location.get("city") if saved_origin_location else None,
                    state=saved_origin_location.get("state") if saved_origin_location else None,
                )

        def _resolve_dest() -> AirportResolutionResult:
            with tracker.stage("destination_resolution_ms"):
                return self._locations.resolve_airport_for_query(
                    request.destination,
                    explicit_iata=request.destination_airport_override,
                )

        def _run_flights(
            origin_airport_iata: str, dest_airport_iata: str
        ) -> FlightServiceResponse:
            started = time.monotonic()
            query = FlightSearchQuery(
                departure_airport=origin_airport_iata,
                arrival_airport=dest_airport_iata,
                outbound_date=request.departure_date,
                return_date=request.return_date if request.trip_type == "round_trip" else None,
                adults=request.adults,
                children=request.children,
                travel_class=request.travel_class,
                currency=request.currency.upper(),
            )
            if hasattr(self._flights, "search_with_cache_status"):
                try:
                    res, cache_status = self._flights.search_with_cache_status(
                        query, force_refresh=request.force_refresh
                    )
                except TypeError:
                    res, cache_status = self._flights.search_with_cache_status(query)
                tracker.set_cache_status("flights", cache_status)
            else:
                res = self._flights.search(query)
            tracker.record_duration("flights_provider_ms", (time.monotonic() - started) * 1000.0)
            return res

        def _run_buses(origin_city: str, dest_city: str) -> BusServiceResponse:
            with tracker.stage("buses_provider_ms"):
                return self._buses.search(
                    origin_city,
                    dest_city,
                    request.departure_date,
                    request.return_date if request.trip_type == "round_trip" else None,
                    request.adults,
                    request.children,
                )

        def _run_hotels(hotel_city: str) -> HotelServiceResponse:
            started = time.monotonic()
            query = HotelSearchQuery(
                location=hotel_city,
                check_in_date=request.departure_date,
                check_out_date=request.return_date if request.trip_type == "round_trip" else None,
                adults=request.adults,
                children=request.children,
                rooms=request.rooms,
                currency=request.currency.upper(),
                hotel_class=request.hotel_class,
            )
            if hasattr(self._hotels, "search_with_cache_status"):
                try:
                    res, cache_status = self._hotels.search_with_cache_status(
                        query, force_refresh=request.force_refresh
                    )
                except TypeError:
                    res, cache_status = self._hotels.search_with_cache_status(query)
                tracker.set_cache_status("hotels", cache_status)
            else:
                res = self._hotels.search(query)
            tracker.record_duration("hotels_provider_ms", (time.monotonic() - started) * 1000.0)
            return res

        origin_res: AirportResolutionResult | None = None
        dest_res: AirportResolutionResult | None = None

        with ThreadPoolExecutor(max_workers=5, thread_name_prefix="travel-orchestrator") as pool:
            origin_future: Future[AirportResolutionResult] = pool.submit(_resolve_origin)
            dest_future: Future[AirportResolutionResult] = pool.submit(_resolve_dest)

            pending_resolutions: set[Future[AirportResolutionResult]] = {origin_future, dest_future}
            provider_futures: dict[Future[Any], Literal["flights", "buses", "hotels"]] = {}

            # Dispatch hotels as soon as destination resolves (without blocking on origin_res),
            # and dispatch flights/buses once both endpoints resolve.
            while pending_resolutions:
                done, pending_resolutions = wait(
                    pending_resolutions, timeout=0.25, return_when=FIRST_COMPLETED
                )
                for future in done:
                    if future is dest_future:
                        dest_res = future.result()
                        if "hotels" in modes and not _is_cancelled():
                            h_fut = pool.submit(
                                _run_hotels,
                                dest_res.location.city or request.destination,
                            )
                            provider_futures[h_fut] = "hotels"
                    elif future is origin_future:
                        origin_res = future.result()
                if _is_cancelled():
                    for pending in pending_resolutions:
                        pending.cancel()
                    break

            if not _is_cancelled() and origin_res is not None and dest_res is not None:
                _emit(
                    "airports",
                    {
                        "origin_resolution": origin_res,
                        "destination_resolution": dest_res,
                    },
                )

                if "flights" in modes:
                    if origin_res.selected_airport and dest_res.selected_airport:
                        f_fut = pool.submit(
                            _run_flights,
                            origin_res.selected_airport.iata,
                            dest_res.selected_airport.iata,
                        )
                        provider_futures[f_fut] = "flights"
                    else:
                        flight_res = FlightServiceResponse(
                            status="error",
                            message=(
                                "Could not automatically resolve departure or destination airport. "
                                "Select airport codes manually to search flights."
                            ),
                            error_code="airport_unresolved",
                        )
                        _emit("flights", flight_res)

                if "buses" in modes:
                    b_fut = pool.submit(
                        _run_buses,
                        origin_res.location.city or request.origin,
                        dest_res.location.city or request.destination,
                    )
                    provider_futures[b_fut] = "buses"

            pending_providers: set[Future[Any]] = set(provider_futures.keys())
            while pending_providers:
                if _is_cancelled():
                    for p_fut in pending_providers:
                        p_fut.cancel()
                    break
                done_providers, pending_providers = wait(
                    pending_providers, timeout=0.25, return_when=FIRST_COMPLETED
                )
                for p_fut in done_providers:
                    kind = provider_futures[p_fut]
                    result = p_fut.result()
                    if kind == "flights":
                        flight_res = result
                        tracker.mark_initial_ready()
                        _emit("flights", result)
                    elif kind == "hotels":
                        hotel_res = result
                        tracker.mark_initial_ready()
                        _emit("hotels", result)
                    elif kind == "buses":
                        bus_res = result
                        _emit("buses", result)

        if _is_cancelled():
            tracker.emit_log(event="search.cancelled", overall_status="FAILED")
            raise RuntimeError("Search execution cancelled by client.")

        assert origin_res is not None and dest_res is not None

        statuses: list[ProviderStatusSummary] = []
        if flight_res is not None:
            statuses.append(
                ProviderStatusSummary(
                    service="flights",
                    status=flight_res.status,
                    provider=flight_res.provider,
                    result_count=len(flight_res.normalized_results),
                    message=flight_res.message,
                )
            )
        if bus_res is not None:
            statuses.append(
                ProviderStatusSummary(
                    service="buses",
                    status=bus_res.status,
                    provider=bus_res.provider,
                    result_count=len(bus_res.results),
                    message=bus_res.message,
                )
            )
        if hotel_res is not None:
            statuses.append(
                ProviderStatusSummary(
                    service="hotels",
                    status=hotel_res.status,
                    provider=hotel_res.provider,
                    result_count=len(hotel_res.normalized_results),
                    message=hotel_res.message,
                )
            )

        with tracker.stage("comparison_ms"):
            comparison = self._comparison.compare(
                origin=origin_res.location.label,
                destination=dest_res.location.label,
                flights=flight_res.normalized_results if flight_res else [],
                buses=bus_res.results if bus_res else [],
                target_currency=request.currency.upper(),
                departure_airport_distance_km=(
                    origin_res.selected_airport.distance_km
                    if origin_res.selected_airport
                    else None
                ),
            )
            nights = (
                max(1, (request.return_date - request.departure_date).days)
                if request.trip_type == "round_trip" and request.return_date and request.return_date > request.departure_date
                else 1
            )
            freshness = (
                "last_observed"
                if any(
                    getattr(res, "freshness_status", None) == "last_observed"
                    for res in (flight_res, bus_res, hotel_res)
                    if res is not None
                )
                else "live"
            )
            trip_recommendations = evaluate_travel_recommendations(
                flights=flight_res.normalized_results if flight_res else [],
                buses=bus_res.results if bus_res else [],
                hotels=hotel_res.normalized_results if hotel_res else [],
                nights=nights,
                rooms=request.rooms,
                target_currency=request.currency.upper(),
                conversion_service=self._conversion,
                budget_amount=request.budget_amount,
                budget_currency=request.currency.upper() if request.budget_amount is not None else None,
                travel_class=request.travel_class,
                freshness_status=freshness,
            )
        _emit("comparison", comparison)

        ok_states = {"success", "available", "no_results"}
        succeeded = sum(1 for item in statuses if item.status in ok_states)
        if statuses and succeeded == len(statuses):
            overall: Literal["COMPLETED", "PARTIAL_SUCCESS", "FAILED"] = "COMPLETED"
        elif succeeded > 0:
            overall = "PARTIAL_SUCCESS"
        else:
            overall = "FAILED"

        telemetry = tracker.emit_log(overall_status=overall)

        return OrchestratedSearchResponse(
            overall_status=overall,
            origin_resolution=origin_res,
            destination_resolution=dest_res,
            flights=flight_res,
            buses=bus_res,
            hotels=hotel_res,
            comparison=comparison,
            trip_recommendations=trip_recommendations,
            provider_statuses=statuses,
            telemetry=telemetry,
        )

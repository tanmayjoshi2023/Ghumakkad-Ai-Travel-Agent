from __future__ import annotations

import asyncio
import json
import threading
from collections.abc import AsyncIterator
from datetime import datetime, timezone
from decimal import Decimal
from typing import Annotated, Any, Literal
from uuid import uuid4

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Request
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session
from sqlalchemy.orm.attributes import flag_modified

from backend.auth import AuthService
from backend.country_currency import resolve_user_request_currency
from backend.currency import CurrencyConversion, CurrencyConversionService
from backend.dependencies import (
    get_auth_service,
    get_current_user,
    optional_database_session,
    require_csrf,
    resolve_authenticated_user,
)
from backend.models import (
    SavedTrip,
    TravelPreference,
    TravelSearchHistory,
    TripSearchExecution,
    User,
    UserSession,
)
from backend.models.base import utc_now
from backend.places import PlaceKind
from backend.search_schemas import NormalizedFlightResponse
from backend.services.bus_service import NormalizedBusOption
from backend.services.comparison_service import TravelComparisonReport, TravelComparisonService
from backend.services.hotel_service import HotelDiscoveryService, HotelSearchQuery
from backend.services.live_discovery import LiveDiscoveryResponse, LiveDiscoveryService
from backend.services.orchestration import (
    OrchestratedSearchRequest,
    OrchestratedSearchResponse,
    TravelSearchOrchestrator,
)
from backend.services.pagination import (
    CategoryPagination,
    DEFAULT_FLIGHT_PAGE_SIZE,
    DEFAULT_HOTEL_PAGE_SIZE,
    PaginatedSearchResultsResponse,
    PaginationContinuationError,
    SearchPaginationStore,
)
from backend.services.recommendations import (
    ALL_INTERESTS,
    DiscoverFeedResponse,
    RecommendationService,
)


class ComparisonAnalyzeRequest(BaseModel):
    origin: str = Field(min_length=2, max_length=160)
    destination: str = Field(min_length=2, max_length=160)
    target_currency: str = Field(default="USD", min_length=3, max_length=3)
    flights: list[NormalizedFlightResponse] = Field(default_factory=list)
    buses: list[NormalizedBusOption] = Field(default_factory=list)
    departure_airport_distance_km: float | None = Field(default=None, ge=0)


class CurrencyConvertResponse(BaseModel):
    available: bool
    amount: Decimal
    source_currency: str
    target_currency: str
    conversion: CurrencyConversion | None = None
    message: str


def _optional_user(
    request: Request,
    db: Session | None,
    auth: AuthService,
) -> User | None:
    if db is None:
        return None
    token = request.cookies.get("travel_session")
    if not token:
        return None
    try:
        token_hash = auth.digest(token, "session")
    except Exception:
        return None
    user_session = (
        db.query(UserSession)
        .filter(
            UserSession.token_hash == token_hash,
            UserSession.revoked_at.is_(None),
            UserSession.expires_at > utc_now(),
        )
        .first()
    )
    if (
        user_session is None
        or not user_session.user.is_active
        or user_session.user.email_verified_at is None
    ):
        return None
    return user_session.user


def _record_recent_destination(db: Session, user: User, destination: str) -> None:
    cleaned = destination.strip()
    if len(cleaned) < 2:
        return
    pref = db.query(TravelPreference).filter_by(user_id=user.id).one_or_none()
    if pref is None:
        pref = TravelPreference(
            user_id=user.id,
            travel_styles=[],
            dietary_preferences=[],
            accessibility_needs=[],
            travel_interests=[],
            inferred_interests=[],
            saved_filters={},
            filter_prompt_enabled=True,
            additional_preferences={"recent_destinations": [cleaned]},
        )
        db.add(pref)
    else:
        extra = dict(pref.additional_preferences or {})
        existing = [
            item
            for item in extra.get("recent_destinations", [])
            if isinstance(item, str) and item.strip().casefold() != cleaned.casefold()
        ]
        extra["recent_destinations"] = [cleaned, *existing][:8]
        pref.additional_preferences = extra
        flag_modified(pref, "additional_preferences")


def _resolve_orchestrated_inputs(
    body: OrchestratedSearchRequest,
    request: Request,
    user: User,
) -> tuple[OrchestratedSearchRequest, dict[str, Any] | None, str | None]:
    saved_location: dict[str, Any] | None = None
    preferred_airport: str | None = None
    if user.profile is not None:
        preferred_airport = user.profile.preferred_departure_airport
        loc = user.profile.default_location
        if loc is not None and body.origin.strip().casefold() in {
            loc.label.casefold(),
            (loc.city or "").casefold(),
            f"{loc.city or ''}, {loc.state or ''}, {loc.country}".strip(", ").casefold(),
        }:
            saved_location = {
                "latitude": float(loc.latitude) if loc.latitude is not None else None,
                "longitude": float(loc.longitude) if loc.longitude is not None else None,
                "country": loc.country,
                "country_code": loc.country_code,
                "city": loc.city,
                "state": loc.state,
            }

    resolved_currency = resolve_user_request_currency(
        explicit_currency=body.currency if "currency" in body.model_fields_set else None,
        user=user,
        accept_language=request.headers.get("accept-language"),
    )
    return body.model_copy(update={"currency": resolved_currency}), saved_location, preferred_airport


def _build_hotel_page_query(
    effective_body: OrchestratedSearchRequest,
    destination_city: str | None,
) -> HotelSearchQuery | None:
    if "hotels" not in effective_body.modes:
        return None
    return HotelSearchQuery(
        location=destination_city or effective_body.destination,
        check_in_date=effective_body.departure_date,
        check_out_date=(
            effective_body.return_date
            if effective_body.trip_type == "round_trip"
            else None
        ),
        adults=effective_body.adults,
        children=effective_body.children,
        rooms=effective_body.rooms,
        currency=effective_body.currency.upper(),
        hotel_class=effective_body.hotel_class,
    )


def _slice_flights_page(flight_res: Any) -> tuple[Any, CategoryPagination | None]:
    if flight_res is None:
        return None, None
    all_flights = list(flight_res.normalized_results)
    initial_flights = all_flights[:DEFAULT_FLIGHT_PAGE_SIZE]
    has_more = len(all_flights) > len(initial_flights)
    pagination = CategoryPagination(
        total_available=len(all_flights),
        returned=len(initial_flights),
        has_more=has_more,
        next_cursor=len(initial_flights) if has_more else None,
        provider_has_more=False,
    )
    sliced = flight_res.model_copy(
        update={
            "normalized_results": initial_flights,
            "results": list(flight_res.results[:DEFAULT_FLIGHT_PAGE_SIZE]),
        }
    )
    return sliced, pagination


def _slice_hotels_page(hotel_res: Any) -> tuple[Any, CategoryPagination | None]:
    if hotel_res is None:
        return None, None
    all_hotels = list(hotel_res.normalized_results)
    initial_hotels = all_hotels[:DEFAULT_HOTEL_PAGE_SIZE]
    next_token = hotel_res.next_page_token
    has_more = len(all_hotels) > len(initial_hotels) or bool(next_token)
    pagination = CategoryPagination(
        total_available=len(all_hotels),
        returned=len(initial_hotels),
        has_more=has_more,
        next_cursor=len(initial_hotels) if has_more else None,
        provider_has_more=bool(next_token),
    )
    sliced = hotel_res.model_copy(
        update={
            "normalized_results": initial_hotels,
            "results": list(hotel_res.results[:DEFAULT_HOTEL_PAGE_SIZE]),
        }
    )
    return sliced, pagination


def _record_orchestrated_history(
    db: Session,
    *,
    user_id: Any,
    destination: str,
    fingerprint: str,
    provider_statuses: list[Any],
) -> None:
    user_row = db.get(User, user_id)
    if user_row is not None:
        _record_recent_destination(db, user_row, destination)
    for status_item in provider_statuses:
        if status_item.service in {"flights", "hotels", "buses"}:
            db.add(
                TravelSearchHistory(
                    user_id=user_id,
                    provider=status_item.provider or "unconfigured",
                    category=status_item.service,
                    request_fingerprint=fingerprint,
                    status=(
                        "success"
                        if status_item.status in {"success", "available"}
                        else status_item.status
                    ),
                    result_count=status_item.result_count,
                    error_code=(
                        None
                        if status_item.status in {"success", "available", "no_results"}
                        else status_item.status
                    ),
                )
            )
    db.commit()


async def _stream_orchestrated_events(
    *,
    request: Request,
    store: SearchPaginationStore,
    execution_id: str,
    user_id: str,
    last_event_id: int,
    cancel_event: threading.Event | None = None,
) -> AsyncIterator[str]:
    cursor = max(0, last_event_id)
    yield "retry: 3000\n\n"
    try:
        while not await request.is_disconnected():
            events, terminal, exists = await asyncio.to_thread(
                store.wait_stream_events,
                execution_id=execution_id,
                user_id=user_id,
                after_id=cursor,
                timeout_seconds=15.0,
            )
            if not exists:
                return
            for record in events:
                cursor = record.id
                payload = json.dumps(record.payload, ensure_ascii=False, separators=(",", ":"))
                yield f"id: {record.id}\nevent: {record.event_type}\ndata: {payload}\n\n"
            if terminal and not events:
                return
            if not events:
                yield ": keep-alive\n\n"
        if cancel_event is not None:
            cancel_event.set()
    except asyncio.CancelledError:
        if cancel_event is not None:
            cancel_event.set()
        raise


def build_discover_router(api_prefix: str) -> APIRouter:
    router = APIRouter(prefix=api_prefix, tags=["discovery and comparison"])

    @router.post(
        "/orchestrated-search",
        response_model=OrchestratedSearchResponse,
        dependencies=[Depends(require_csrf)],
    )
    def orchestrated_search(
        body: OrchestratedSearchRequest,
        request: Request,
        auth: AuthService = Depends(get_auth_service),
    ) -> OrchestratedSearchResponse:
        orchestrator: TravelSearchOrchestrator = request.app.state.travel_orchestrator
        session_factory = getattr(request.app.state, "session_factory", None)
        override_user_fn = request.app.dependency_overrides.get(get_current_user)
        if override_user_fn is not None:
            user = override_user_fn()
            effective_body, saved_location, preferred_airport = _resolve_orchestrated_inputs(
                body, request, user
            )
            user_id = user.id
        else:
            if session_factory is None:
                raise HTTPException(
                    status_code=503,
                    detail="Database persistence is not configured.",
                )
            with session_factory() as auth_db:
                user = resolve_authenticated_user(request, auth_db, auth)
                effective_body, saved_location, preferred_airport = _resolve_orchestrated_inputs(
                    body, request, user
                )
                user_id = user.id

        user_id_str = str(user_id)
        fingerprint = auth.digest(
            body.model_dump_json(),
            "orchestrated-search",
        )

        raw_exec_id = str(uuid4())
        response = orchestrator.execute(
            effective_body,
            saved_origin_location=saved_location,
            saved_preferred_airport=preferred_airport,
            execution_id=raw_exec_id,
        )

        # Store full deduplicated results server-side bound to authenticated user & slice initial page (5 flights, 8 hotels)
        store: SearchPaginationStore | None = getattr(
            request.app.state, "search_pagination_store", None
        )
        all_flights = (
            list(response.flights.normalized_results)
            if response.flights is not None
            else []
        )
        all_hotels = (
            list(response.hotels.normalized_results)
            if response.hotels is not None
            else []
        )
        hotel_next_token = (
            response.hotels.next_page_token if response.hotels is not None else None
        )
        hotel_query = _build_hotel_page_query(
            effective_body, response.destination_resolution.location.city
        )
        execution_id = (
            store.create_session(
                execution_id=raw_exec_id,
                user_id=user_id_str,
                flights=all_flights,
                hotels=all_hotels,
                hotel_query=hotel_query,
                hotel_next_page_token=hotel_next_token,
                hotel_provider_search_url=(
                    response.hotels.provider_search_url
                    if response.hotels is not None
                    else None
                ),
            )
            if store is not None
            else None
        )

        sliced_flights, flights_pagination = _slice_flights_page(response.flights)
        sliced_hotels, hotels_pagination = _slice_hotels_page(response.hotels)
        response = response.model_copy(
            update={
                "execution_id": execution_id,
                "flights": sliced_flights,
                "hotels": sliced_hotels,
                "flights_pagination": flights_pagination,
                "hotels_pagination": hotels_pagination,
            }
        )

        if session_factory is not None:
            with session_factory() as write_db:
                _record_orchestrated_history(
                    write_db,
                    user_id=user_id,
                    destination=body.destination,
                    fingerprint=fingerprint,
                    provider_statuses=response.provider_statuses,
                )
        return response

    @router.post(
        "/orchestrated-search/stream",
        dependencies=[Depends(require_csrf)],
    )
    async def stream_orchestrated_search(
        body: OrchestratedSearchRequest,
        request: Request,
        user: User = Depends(get_current_user),
    ) -> StreamingResponse:
        orchestrator: TravelSearchOrchestrator = request.app.state.travel_orchestrator
        store: SearchPaginationStore = getattr(
            request.app.state, "search_pagination_store", None
        ) or SearchPaginationStore()
        effective_body, saved_location, preferred_airport = _resolve_orchestrated_inputs(
            body, request, user
        )
        user_id_str = str(user.id)
        user_uuid = user.id
        session_factory = getattr(request.app.state, "session_factory", None)
        fingerprint = request.app.state.auth_service.digest(
            body.model_dump_json(),
            "orchestrated-search",
        )
        execution_id = store.create_session(
            user_id=user_id_str,
            flights=[],
            hotels=[],
            hotel_query=_build_hotel_page_query(effective_body, effective_body.destination),
            persist=False,
        )
        store.append_stream_event(
            execution_id=execution_id,
            user_id=user_id_str,
            event_type="execution.started",
            payload={
                "execution_id": execution_id,
                "currency": effective_body.currency,
                "modes": list(effective_body.modes),
            },
        )

        cancel_event = threading.Event()

        def _worker() -> None:
            hotel_city_resolved: str | None = None

            def _on_stage(stage: str, payload: Any) -> None:
                nonlocal hotel_city_resolved
                if stage == "airports":
                    origin_res = payload["origin_resolution"]
                    dest_res = payload["destination_resolution"]
                    hotel_city_resolved = dest_res.location.city
                    store.append_stream_event(
                        execution_id=execution_id,
                        user_id=user_id_str,
                        event_type="airports.ready",
                        payload={
                            "execution_id": execution_id,
                            "origin_resolution": origin_res.model_dump(mode="json"),
                            "destination_resolution": dest_res.model_dump(mode="json"),
                        },
                    )
                elif stage == "flights":
                    all_flights = list(payload.normalized_results)
                    store.update_session(
                        execution_id=execution_id,
                        user_id=user_id_str,
                        flights=all_flights,
                    )
                    sliced_flights, flights_pagination = _slice_flights_page(payload)
                    store.append_stream_event(
                        execution_id=execution_id,
                        user_id=user_id_str,
                        event_type="flights.ready",
                        payload={
                            "execution_id": execution_id,
                            "flights": sliced_flights.model_dump(mode="json"),
                            "flights_pagination": (
                                flights_pagination.model_dump(mode="json")
                                if flights_pagination
                                else None
                            ),
                        },
                    )
                elif stage == "hotels":
                    all_hotels = list(payload.normalized_results)
                    store.update_session(
                        execution_id=execution_id,
                        user_id=user_id_str,
                        hotels=all_hotels,
                        hotel_query=_build_hotel_page_query(
                            effective_body, hotel_city_resolved
                        ),
                        hotel_next_page_token=payload.next_page_token,
                        hotel_provider_search_url=payload.provider_search_url,
                    )
                    sliced_hotels, hotels_pagination = _slice_hotels_page(payload)
                    store.append_stream_event(
                        execution_id=execution_id,
                        user_id=user_id_str,
                        event_type="hotels.ready",
                        payload={
                            "execution_id": execution_id,
                            "hotels": sliced_hotels.model_dump(mode="json"),
                            "hotels_pagination": (
                                hotels_pagination.model_dump(mode="json")
                                if hotels_pagination
                                else None
                            ),
                        },
                    )
                elif stage == "buses":
                    store.append_stream_event(
                        execution_id=execution_id,
                        user_id=user_id_str,
                        event_type="buses.ready",
                        payload={
                            "execution_id": execution_id,
                            "buses": payload.model_dump(mode="json"),
                        },
                    )

            try:
                response = orchestrator.execute(
                    effective_body,
                    saved_origin_location=saved_location,
                    saved_preferred_airport=preferred_airport,
                    execution_id=execution_id,
                    on_stage_result=_on_stage,
                    cancel_event=cancel_event,
                )
                if session_factory is not None:
                    with session_factory() as db_session:
                        _record_orchestrated_history(
                            db_session,
                            user_id=user_uuid,
                            destination=body.destination,
                            fingerprint=fingerprint,
                            provider_statuses=response.provider_statuses,
                        )
                store.update_session(
                    execution_id=execution_id,
                    user_id=user_id_str,
                    hotel_query=_build_hotel_page_query(
                        effective_body, response.destination_resolution.location.city
                    ),
                )
                store.append_stream_event(
                    execution_id=execution_id,
                    user_id=user_id_str,
                    event_type="search.completed",
                    payload={
                        "execution_id": execution_id,
                        "overall_status": response.overall_status,
                        "comparison": (
                            response.comparison.model_dump(mode="json")
                            if response.comparison
                            else None
                        ),
                        "trip_recommendations": (
                            response.trip_recommendations.model_dump(mode="json")
                            if response.trip_recommendations
                            else None
                        ),
                        "provider_statuses": [
                            item.model_dump(mode="json") for item in response.provider_statuses
                        ],
                        "telemetry": response.telemetry,
                    },
                    terminal=False,
                    notify=False,
                )
                store.update_session(
                    execution_id=execution_id,
                    user_id=user_id_str,
                    persist=True,
                )
                store.mark_stream_terminal(
                    execution_id=execution_id,
                    user_id=user_id_str,
                )
            except Exception as error:
                store.append_stream_event(
                    execution_id=execution_id,
                    user_id=user_id_str,
                    event_type="search.failed",
                    payload={
                        "execution_id": execution_id,
                        "message": f"Search stream interrupted ({type(error).__name__}).",
                    },
                    terminal=False,
                    notify=False,
                )
                store.update_session(
                    execution_id=execution_id,
                    user_id=user_id_str,
                    persist=True,
                )
                store.mark_stream_terminal(
                    execution_id=execution_id,
                    user_id=user_id_str,
                )

        threading.Thread(
            target=_worker,
            name=f"search-stream-{execution_id[:8]}",
            daemon=True,
        ).start()

        return StreamingResponse(
            _stream_orchestrated_events(
                request=request,
                store=store,
                execution_id=execution_id,
                user_id=user_id_str,
                last_event_id=0,
                cancel_event=cancel_event,
            ),
            media_type="text/event-stream",
            headers={
                "Cache-Control": "no-cache, no-transform",
                "X-Accel-Buffering": "no",
                "X-Search-Execution-Id": execution_id,
            },
        )

    @router.get("/orchestrated-search/{execution_id}/stream")
    async def replay_orchestrated_search_stream(
        execution_id: str,
        request: Request,
        last_event_id_header: Annotated[int, Header(alias="Last-Event-ID", ge=0)] = 0,
        last_event_id_query: Annotated[int, Query(alias="last_event_id", ge=0)] = 0,
        user: User = Depends(get_current_user),
    ) -> StreamingResponse:
        store: SearchPaginationStore | None = getattr(
            request.app.state, "search_pagination_store", None
        )
        if store is None:
            raise HTTPException(
                status_code=503,
                detail="Search stream replay store is unavailable.",
            )
        resume_from = max(last_event_id_header, last_event_id_query)
        _, _, exists = store.wait_stream_events(
            execution_id=execution_id,
            user_id=str(user.id),
            after_id=resume_from,
            timeout_seconds=0.0,
        )
        if not exists:
            raise HTTPException(
                status_code=404,
                detail="Search stream not found or expired.",
            )
        return StreamingResponse(
            _stream_orchestrated_events(
                request=request,
                store=store,
                execution_id=execution_id,
                user_id=str(user.id),
                last_event_id=resume_from,
            ),
            media_type="text/event-stream",
            headers={
                "Cache-Control": "no-cache, no-transform",
                "X-Accel-Buffering": "no",
            },
        )

    @router.get(
        "/orchestrated-search/{execution_id}/results",
        response_model=PaginatedSearchResultsResponse,
    )
    def get_orchestrated_search_page(
        execution_id: str,
        request: Request,
        category: Literal["flights", "hotels"] = Query(...),
        cursor: int = Query(default=0, ge=0),
        limit: int | None = Query(default=None, ge=1, le=20),
        user: User = Depends(get_current_user),
    ) -> PaginatedSearchResultsResponse:
        store: SearchPaginationStore | None = getattr(
            request.app.state, "search_pagination_store", None
        )
        if store is None:
            raise HTTPException(
                status_code=503,
                detail="Search pagination store is unavailable.",
            )
        page_limit = limit or (
            DEFAULT_FLIGHT_PAGE_SIZE if category == "flights" else DEFAULT_HOTEL_PAGE_SIZE
        )
        hotel_service: HotelDiscoveryService | None = getattr(
            request.app.state, "hotel_discovery_service", None
        )
        try:
            page = store.get_page(
                execution_id=execution_id,
                user_id=str(user.id),
                category=category,
                cursor=cursor,
                limit=page_limit,
                hotel_service=hotel_service,
            )
        except PaginationContinuationError as error:
            raise HTTPException(
                status_code=502,
                detail=f"Could not load additional {category}: {error}",
            ) from None
        if page is None:
            raise HTTPException(
                status_code=404,
                detail="Search execution not found or expired.",
            )
        return page

    @router.post("/comparison/analyze", response_model=TravelComparisonReport)
    def analyze_comparison(
        body: ComparisonAnalyzeRequest,
        request: Request,
    ) -> TravelComparisonReport:
        comparison_service: TravelComparisonService = request.app.state.travel_comparison_service
        return comparison_service.compare(
            origin=body.origin,
            destination=body.destination,
            flights=body.flights,
            buses=body.buses,
            target_currency=body.target_currency,
            departure_airport_distance_km=body.departure_airport_distance_km,
        )

    @router.get("/discovery/live", response_model=LiveDiscoveryResponse)
    def live_discovery(
        request: Request,
        query: str = Query(min_length=2, max_length=160),
        kind: PlaceKind = Query(default="restaurant"),
        latitude: float | None = Query(default=None, ge=-90, le=90),
        longitude: float | None = Query(default=None, ge=-180, le=180),
        limit: int = Query(default=12, ge=1, le=24),
    ) -> LiveDiscoveryResponse:
        service: LiveDiscoveryService = request.app.state.live_discovery_service
        return service.search(
            query=query,
            kind=kind,
            latitude=latitude,
            longitude=longitude,
            limit=limit,
        )

    @router.get("/recommendations", response_model=DiscoverFeedResponse)
    def get_recommendations(
        request: Request,
        q: str | None = Query(default=None, max_length=160),
        interest: str | None = Query(default=None),
        limit: int = Query(default=8, ge=1, le=20),
        db: Session | None = Depends(optional_database_session),
        auth: AuthService = Depends(get_auth_service),
    ) -> DiscoverFeedResponse:
        service: RecommendationService = request.app.state.recommendation_service
        if interest and interest.strip().lower() not in ALL_INTERESTS:
            raise HTTPException(status_code=422, detail="Unsupported travel interest category.")

        explicit: list[str] = []
        inferred: list[str] = []
        search_destinations: list[str] = []
        home_location: dict[str, Any] | None = None
        personalization_enabled = True

        user = _optional_user(request, db, auth)
        if user is not None and db is not None:
            pref = db.query(TravelPreference).filter_by(user_id=user.id).one_or_none()
            if pref is not None:
                explicit = list(pref.travel_interests or [])
                inferred = list(pref.inferred_interests or [])
                extra = pref.additional_preferences or {}
                if isinstance(extra.get("personalization_enabled"), bool):
                    personalization_enabled = extra["personalization_enabled"]
                for dest in extra.get("recent_destinations", []):
                    if isinstance(dest, str) and dest.strip():
                        search_destinations.append(dest.strip())

            recent_execs = (
                db.query(TripSearchExecution)
                .filter_by(user_id=user.id)
                .order_by(TripSearchExecution.created_at.desc())
                .limit(10)
                .all()
            )
            for ex in recent_execs:
                dest = (ex.request_data or {}).get("destination")
                if isinstance(dest, str) and dest.strip():
                    if dest.strip() not in search_destinations:
                        search_destinations.append(dest.strip())

            recent_trips = (
                db.query(SavedTrip)
                .filter_by(user_id=user.id)
                .order_by(SavedTrip.updated_at.desc())
                .limit(5)
                .all()
            )
            for trip in recent_trips:
                if trip.destination and trip.destination.strip() not in search_destinations:
                    search_destinations.append(trip.destination.strip())

            if user.profile is not None and user.profile.default_location is not None:
                loc = user.profile.default_location
                home_location = {
                    "city": loc.city,
                    "state": loc.state,
                    "country": loc.country,
                    "latitude": float(loc.latitude) if loc.latitude is not None else None,
                    "longitude": float(loc.longitude) if loc.longitude is not None else None,
                }

        return service.discover(
            search_destinations=search_destinations,
            home_location=home_location,
            explicit_interests=explicit,
            inferred_interests=inferred,
            category_filter=interest,
            explicit_query=q,
            personalization_enabled=personalization_enabled,
            limit=limit,
        )

    @router.get("/currency/convert", response_model=CurrencyConvertResponse)
    def convert_currency(
        request: Request,
        amount: Decimal = Query(ge=0),
        source: str = Query(min_length=3, max_length=3),
        target: str = Query(min_length=3, max_length=3),
    ) -> CurrencyConvertResponse:
        conversion_service: CurrencyConversionService = request.app.state.currency_conversion_service
        try:
            conversion = conversion_service.convert(amount, source.upper(), target.upper())
        except ValueError as error:
            raise HTTPException(status_code=422, detail=str(error)) from error
        if conversion is None:
            return CurrencyConvertResponse(
                available=False,
                amount=amount,
                source_currency=source.upper(),
                target_currency=target.upper(),
                conversion=None,
                message=f"Exchange rate from {source.upper()} to {target.upper()} is unavailable; original price preserved.",
            )
        return CurrencyConvertResponse(
            available=True,
            amount=amount,
            source_currency=source.upper(),
            target_currency=target.upper(),
            conversion=conversion,
            message=f"Converted using {conversion.provider} ({conversion.rate_date or datetime.now(timezone.utc).date()}).",
        )

    return router

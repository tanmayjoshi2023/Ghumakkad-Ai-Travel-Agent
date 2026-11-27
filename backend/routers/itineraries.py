import asyncio
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
import json
import threading
from collections.abc import AsyncIterator
from typing import Annotated, Any
from uuid import UUID

from fastapi import APIRouter, Depends, Header, HTTPException, Path, Query, Request, Response, status
from fastapi.responses import StreamingResponse
from pydantic import ValidationError
from sqlalchemy import update
from sqlalchemy.orm import Session

from backend.budget import calculate_trip_budget
from backend.budget_schemas import TripBudgetAssumptions, TripBudgetSnapshot
from backend.dependencies import database_session, get_current_user, require_csrf
from backend.itinerary import (
    ITINERARY_PROMPT_VERSION,
    ItineraryActivity,
    ItineraryDay,
    ItineraryDraft,
    ItineraryDraftDay,
    ItineraryEditRequest,
    ItineraryGenerateRequest,
    ItineraryGenerationError,
    MAX_ITINERARY_DAYS,
    RegenerateItineraryDayRequest,
    SavedItineraryResponse,
    build_compact_itinerary_context,
    build_itinerary_document,
    build_itinerary_pdf,
    build_verified_places_draft,
    itinerary_dates,
    recalculate_day_estimates,
)
from backend.models import (
    SavedItinerary,
    SavedTrip,
    SavedTripComparison,
    TravelPreference,
    User,
)
from backend.models.base import utc_now
from backend.places import PlaceResult
from backend.services.search_cache import SingleFlightCache, build_canonical_cache_key


def build_itinerary_router(api_prefix: str) -> APIRouter:
    router = APIRouter(prefix=f"{api_prefix}/trips", tags=["itineraries"])

    @router.get(
        "/{trip_id}/itineraries",
        response_model=list[SavedItineraryResponse],
    )
    def list_itineraries(
        trip_id: UUID,
        db: Session = Depends(database_session),
        user: User = Depends(get_current_user),
    ) -> list[SavedItineraryResponse]:
        _owned_trip(db, trip_id, user.id)
        records = (
            db.query(SavedItinerary)
            .filter_by(trip_id=trip_id, user_id=user.id)
            .order_by(SavedItinerary.updated_at.desc())
            .all()
        )
        return [_itinerary_response(record) for record in records]

    @router.post(
        "/{trip_id}/itineraries",
        response_model=SavedItineraryResponse,
        status_code=status.HTTP_201_CREATED,
        dependencies=[Depends(require_csrf)],
    )
    def generate_itinerary(
        trip_id: UUID,
        body: ItineraryGenerateRequest,
        request: Request,
        db: Session = Depends(database_session),
        user: User = Depends(get_current_user),
    ) -> SavedItineraryResponse:
        trip = _owned_trip(db, trip_id, user.id)
        if trip.destination_latitude is None or trip.destination_longitude is None:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail="Select a destination with coordinates before generating an itinerary.",
            )
        generator = request.app.state.itinerary_generator
        if body.mode == "ai" and generator is None:
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="AI itinerary generation is not configured.",
            )
        try:
            dates = itinerary_dates(trip.departure_date, trip.return_date)
        except ValueError as error:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail=str(error),
            ) from error

        prepared = _prepare_itinerary_inputs(
            request=request,
            db=db,
            trip=trip,
            user_id=user.id,
            dates=dates,
            radius_meters=body.radius_meters,
            place_limit=body.place_limit,
        )
        if body.mode == "verified_places":
            draft = build_verified_places_draft(
                dates, prepared["restaurants"], prepared["attractions"]
            )
        else:
            try:
                draft, _ = _generate_draft_cached(
                    request=request,
                    generator=generator,
                    prepared=prepared,
                    force_refresh=body.force_refresh,
                )
            except ItineraryGenerationError as error:
                raise HTTPException(
                    status_code=status.HTTP_502_BAD_GATEWAY,
                    detail=str(error),
                ) from error

        record = _persist_generated_itinerary(
            db=db,
            trip=trip,
            user_id=user.id,
            mode=body.mode,
            prepared=prepared,
            draft=draft,
        )
        return _itinerary_response(record)

    @router.post(
        "/{trip_id}/itineraries/stream",
        dependencies=[Depends(require_csrf)],
    )
    async def stream_generate_itinerary(
        trip_id: UUID,
        body: ItineraryGenerateRequest,
        request: Request,
        db: Session = Depends(database_session),
        user: User = Depends(get_current_user),
    ) -> StreamingResponse:
        trip = _owned_trip(db, trip_id, user.id)
        if trip.destination_latitude is None or trip.destination_longitude is None:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail="Select a destination with coordinates before generating an itinerary.",
            )
        generator = request.app.state.itinerary_generator
        if body.mode == "ai" and generator is None:
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="AI itinerary generation is not configured.",
            )
        try:
            dates = itinerary_dates(trip.departure_date, trip.return_date)
        except ValueError as error:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail=str(error),
            ) from error

        store = getattr(request.app.state, "search_pagination_store", None)
        if store is None:
            raise HTTPException(status_code=503, detail="Itinerary streaming store unavailable.")
        session_factory = getattr(request.app.state, "session_factory", None)
        if session_factory is None:
            raise HTTPException(status_code=503, detail="Database persistence unavailable.")

        search_cache: SingleFlightCache | None = getattr(request.app.state, "search_cache", None)
        settings = request.app.state.settings
        places_service = request.app.state.places_search_service
        conversion_service = request.app.state.currency_conversion_service
        user_id_str = f"itin:{user.id}:{trip.id}"
        job_id = store.create_session(
            user_id=user_id_str,
            flights=[],
            hotels=[],
            persist=False,
        )
        store.append_stream_event(
            execution_id=job_id,
            user_id=user_id_str,
            event_type="generation.started",
            payload={"job_id": job_id, "trip_id": str(trip.id), "mode": body.mode},
        )

        cancel_event = threading.Event()
        trip_snapshot_id = trip.id
        user_uuid = user.id

        def _worker() -> None:
            try:
                with session_factory() as work_db:
                    owned = _owned_trip(work_db, trip_snapshot_id, user_uuid)
                    prepared = _prepare_itinerary_inputs_direct(
                        places_service=places_service,
                        conversion_service=conversion_service,
                        db=work_db,
                        trip=owned,
                        user_id=user_uuid,
                        dates=dates,
                        radius_meters=body.radius_meters,
                        place_limit=body.place_limit,
                    )
                if cancel_event.is_set():
                    store.mark_stream_terminal(execution_id=job_id, user_id=user_id_str)
                    return

                store.append_stream_event(
                    execution_id=job_id,
                    user_id=user_id_str,
                    event_type="discovery.ready",
                    payload={
                        "job_id": job_id,
                        "restaurants": len(prepared["restaurants"]),
                        "attractions": len(prepared["attractions"]),
                    },
                )
                store.append_stream_event(
                    execution_id=job_id,
                    user_id=user_id_str,
                    event_type="ai.generating",
                    payload={
                        "job_id": job_id,
                        "verified_candidates": len(prepared["restaurants"])
                        + len(prepared["attractions"]),
                    },
                )

                if cancel_event.is_set():
                    store.mark_stream_terminal(execution_id=job_id, user_id=user_id_str)
                    return

                if body.mode == "verified_places":
                    draft = build_verified_places_draft(
                        dates, prepared["restaurants"], prepared["attractions"]
                    )
                else:
                    draft, _ = _generate_draft_cached_direct(
                        search_cache=search_cache,
                        ttl_seconds=settings.itinerary_cache_ttl_seconds,
                        generator=generator,
                        prepared=prepared,
                        force_refresh=body.force_refresh,
                    )

                with session_factory() as save_db:
                    owned_save = _owned_trip(save_db, trip_snapshot_id, user_uuid)
                    saved_rec = _persist_generated_itinerary(
                        db=save_db,
                        trip=owned_save,
                        user_id=user_uuid,
                        mode=body.mode,
                        prepared=prepared,
                        draft=draft,
                    )
                    serialized = _itinerary_response(saved_rec).model_dump(mode="json")

                store.append_stream_event(
                    execution_id=job_id,
                    user_id=user_id_str,
                    event_type="itinerary.completed",
                    payload={"job_id": job_id, "itinerary": serialized},
                    terminal=True,
                )
            except Exception as error:
                message = (
                    str(error)
                    if isinstance(error, ItineraryGenerationError)
                    else f"Itinerary generation failed ({type(error).__name__})."
                )
                store.append_stream_event(
                    execution_id=job_id,
                    user_id=user_id_str,
                    event_type="itinerary.failed",
                    payload={"job_id": job_id, "message": message},
                    terminal=True,
                )

        threading.Thread(
            target=_worker,
            name=f"itin-stream-{job_id[:8]}",
            daemon=True,
        ).start()

        return StreamingResponse(
            _stream_itinerary_events(
                request=request,
                store=store,
                job_id=job_id,
                user_key=user_id_str,
                last_event_id=0,
                cancel_event=cancel_event,
            ),
            media_type="text/event-stream",
            headers={
                "Cache-Control": "no-cache, no-transform",
                "X-Accel-Buffering": "no",
                "X-Itinerary-Job-Id": job_id,
            },
        )

    @router.get("/{trip_id}/itineraries/stream/{job_id}")
    async def replay_itinerary_stream(
        trip_id: UUID,
        job_id: str,
        request: Request,
        last_event_id_header: Annotated[int, Header(alias="Last-Event-ID", ge=0)] = 0,
        last_event_id_query: Annotated[int, Query(alias="last_event_id", ge=0)] = 0,
        db: Session = Depends(database_session),
        user: User = Depends(get_current_user),
    ) -> StreamingResponse:
        _owned_trip(db, trip_id, user.id)
        store = getattr(request.app.state, "search_pagination_store", None)
        if store is None:
            raise HTTPException(status_code=503, detail="Itinerary streaming store unavailable.")
        user_key = f"itin:{user.id}:{trip_id}"
        resume_from = max(last_event_id_header, last_event_id_query)
        _, _, exists = store.wait_stream_events(
            execution_id=job_id,
            user_id=user_key,
            after_id=resume_from,
            timeout_seconds=0.0,
        )
        if not exists:
            raise HTTPException(status_code=404, detail="Itinerary job not found or expired.")
        return StreamingResponse(
            _stream_itinerary_events(
                request=request,
                store=store,
                job_id=job_id,
                user_key=user_key,
                last_event_id=resume_from,
            ),
            media_type="text/event-stream",
            headers={
                "Cache-Control": "no-cache, no-transform",
                "X-Accel-Buffering": "no",
            },
        )

    @router.get(
        "/{trip_id}/itineraries/{itinerary_id}",
        response_model=SavedItineraryResponse,
    )
    def get_itinerary(
        trip_id: UUID,
        itinerary_id: UUID,
        db: Session = Depends(database_session),
        user: User = Depends(get_current_user),
    ) -> SavedItineraryResponse:
        _owned_trip(db, trip_id, user.id)
        return _itinerary_response(_owned_itinerary(db, trip_id, itinerary_id, user.id))

    @router.put(
        "/{trip_id}/itineraries/{itinerary_id}",
        response_model=SavedItineraryResponse,
        dependencies=[Depends(require_csrf)],
    )
    def update_itinerary(
        trip_id: UUID,
        itinerary_id: UUID,
        body: ItineraryEditRequest,
        db: Session = Depends(database_session),
        user: User = Depends(get_current_user),
    ) -> SavedItineraryResponse:
        trip = _owned_trip(db, trip_id, user.id)
        record = _owned_itinerary(db, trip_id, itinerary_id, user.id)
        _require_version(record, body.expected_version)
        expected_dates = itinerary_dates(trip.departure_date, trip.return_date)
        if [day.date for day in body.days] != expected_dates:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail="Edited itinerary days must retain the saved trip dates and order.",
            )
        itinerary_data = deepcopy(record.itinerary_data)
        place_map = _verified_place_map(itinerary_data)
        normalized_days: list[ItineraryDay] = []
        for day in body.days:
            items: list[ItineraryActivity] = []
            for item in day.activities:
                if item.source == "provider_verified":
                    place = place_map.get(item.place_id or "")
                    if place is None or place.get("kind") != item.kind:
                        raise HTTPException(
                            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                            detail="Provider-verified activities must reference a discovered place.",
                        )
                    item = item.model_copy(update={"title": str(place["name"])})
                elif item.place_id is not None:
                    raise HTTPException(
                        status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                        detail="Suggested and user-added activities cannot claim provider place IDs.",
                    )
                items.append(item)
            positioned = [
                item.model_copy(update={"position": index})
                for index, item in enumerate(items)
            ]
            normalized_days.append(day.model_copy(update={"activities": positioned}))
        budget = TripBudgetSnapshot.model_validate(itinerary_data["budget"])
        itinerary_data["days"] = recalculate_day_estimates(normalized_days, budget)
        changed = db.execute(
            update(SavedItinerary)
            .where(
                SavedItinerary.id == record.id,
                SavedItinerary.user_id == user.id,
                SavedItinerary.trip_id == trip.id,
                SavedItinerary.version == body.expected_version,
            )
            .values(
                itinerary_data=itinerary_data,
                status="edited",
                version=SavedItinerary.version + 1,
                updated_at=utc_now(),
            )
        )
        if changed.rowcount != 1:
            db.rollback()
            raise _version_conflict()
        db.commit()
        return _itinerary_response(_owned_itinerary(db, trip_id, itinerary_id, user.id))

    @router.post(
        "/{trip_id}/itineraries/{itinerary_id}/days/{day_index}/regenerate",
        response_model=SavedItineraryResponse,
        dependencies=[Depends(require_csrf)],
    )
    def regenerate_itinerary_day(
        trip_id: UUID,
        itinerary_id: UUID,
        body: RegenerateItineraryDayRequest,
        request: Request,
        day_index: int = Path(ge=0, le=MAX_ITINERARY_DAYS - 1),
        db: Session = Depends(database_session),
        user: User = Depends(get_current_user),
    ) -> SavedItineraryResponse:
        trip = _owned_trip(db, trip_id, user.id)
        record = _owned_itinerary(db, trip_id, itinerary_id, user.id)
        _require_version(record, body.expected_version)
        generator = request.app.state.itinerary_generator
        if generator is None:
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="AI itinerary generation is not configured.",
            )
        itinerary_data = deepcopy(record.itinerary_data)
        days = itinerary_data.get("days")
        if not isinstance(days, list) or day_index >= len(days):
            raise HTTPException(status_code=404, detail="Itinerary day not found.")
        discovery = itinerary_data.get("discovery", {})
        restaurants = _places_from_data(discovery.get("restaurants", []))
        attractions = _places_from_data(discovery.get("attractions", []))
        excluded_place_ids = {
            str(act["place_id"])
            for idx, existing_day in enumerate(days)
            if idx != day_index and isinstance(existing_day, dict)
            for act in existing_day.get("activities", [])
            if isinstance(act, dict) and act.get("place_id")
        }
        day_restaurants = [
            p for p in restaurants if (p.provider_place_id or "") not in excluded_place_ids
        ]
        day_attractions = [
            p for p in attractions if (p.provider_place_id or "") not in excluded_place_ids
        ]
        budget = TripBudgetSnapshot.model_validate(itinerary_data["budget"])
        dates = itinerary_dates(trip.departure_date, trip.return_date)
        preferences = db.query(TravelPreference).filter_by(user_id=user.id).one_or_none()
        context = build_compact_itinerary_context(
            trip=trip,
            dates=dates,
            preferences=preferences,
            selected_options=itinerary_data.get("selected_options", {}),
            budget=budget,
            restaurants=day_restaurants,
            attractions=day_attractions,
            requested_day=dates[day_index],
            exclude_place_ids=excluded_place_ids,
        )
        try:
            draft = generator.generate(context)
        except ItineraryGenerationError as error:
            raise HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY,
                detail=str(error),
            ) from error
        full_draft = ItineraryDraft(
            days=[
                draft.days[0] if index == day_index and draft.days else ItineraryDraftDay()
                for index in range(len(dates))
            ]
        )
        refreshed = build_itinerary_document(
            trip,
            full_draft,
            day_restaurants,
            day_attractions,
            str(discovery.get("restaurant_status", "unavailable")),
            str(discovery.get("attraction_status", "unavailable")),
            discovery.get("attribution_url"),
            budget,
        )
        itinerary_data["days"][day_index] = refreshed["days"][day_index]
        changed = db.execute(
            update(SavedItinerary)
            .where(
                SavedItinerary.id == record.id,
                SavedItinerary.user_id == user.id,
                SavedItinerary.trip_id == trip.id,
                SavedItinerary.version == body.expected_version,
            )
            .values(
                itinerary_data=itinerary_data,
                status="edited",
                version=SavedItinerary.version + 1,
                updated_at=utc_now(),
            )
        )
        if changed.rowcount != 1:
            db.rollback()
            raise _version_conflict()
        db.commit()
        return _itinerary_response(_owned_itinerary(db, trip_id, itinerary_id, user.id))

    @router.delete(
        "/{trip_id}/itineraries/{itinerary_id}",
        status_code=status.HTTP_204_NO_CONTENT,
        dependencies=[Depends(require_csrf)],
    )
    def delete_itinerary(
        trip_id: UUID,
        itinerary_id: UUID,
        db: Session = Depends(database_session),
        user: User = Depends(get_current_user),
    ) -> Response:
        _owned_trip(db, trip_id, user.id)
        record = _owned_itinerary(db, trip_id, itinerary_id, user.id)
        db.delete(record)
        db.commit()
        return Response(status_code=status.HTTP_204_NO_CONTENT)

    @router.get(
        "/{trip_id}/itineraries/{itinerary_id}/pdf",
    )
    def export_itinerary_pdf(
        trip_id: UUID,
        itinerary_id: UUID,
        db: Session = Depends(database_session),
        user: User = Depends(get_current_user),
    ) -> Response:
        _owned_trip(db, trip_id, user.id)
        record = _owned_itinerary(db, trip_id, itinerary_id, user.id)
        document = build_itinerary_pdf(record.title, record.itinerary_data)
        return Response(
            content=document,
            media_type="application/pdf",
            headers={
                "Content-Disposition": f'attachment; filename="itinerary-{record.id}.pdf"'
            },
        )

    return router


def _owned_trip(db: Session, trip_id: UUID, user_id: UUID) -> SavedTrip:
    trip = db.query(SavedTrip).filter_by(id=trip_id, user_id=user_id).first()
    if trip is None:
        raise HTTPException(status_code=404, detail="Saved trip not found.")
    return trip


def _owned_itinerary(
    db: Session,
    trip_id: UUID,
    itinerary_id: UUID,
    user_id: UUID,
) -> SavedItinerary:
    record = (
        db.query(SavedItinerary)
        .filter_by(id=itinerary_id, trip_id=trip_id, user_id=user_id)
        .first()
    )
    if record is None:
        raise HTTPException(status_code=404, detail="Saved itinerary not found.")
    return record


def _require_version(record: SavedItinerary, expected_version: int) -> None:
    if record.version != expected_version:
        raise _version_conflict()


def _version_conflict() -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_409_CONFLICT,
        detail="The itinerary has changed; reload it and retry.",
    )


def _budget_snapshot(
    request: Request,
    trip: SavedTrip,
    comparison: SavedTripComparison | None,
) -> TripBudgetSnapshot:
    return _budget_snapshot_direct(
        request.app.state.currency_conversion_service, trip, comparison
    )


def _budget_snapshot_direct(
    conversion_service: Any,
    trip: SavedTrip,
    comparison: SavedTripComparison | None,
) -> TripBudgetSnapshot:
    if comparison is not None and isinstance(comparison.budget_snapshot, dict):
        try:
            return TripBudgetSnapshot.model_validate(comparison.budget_snapshot)
        except ValidationError:
            pass
    request_data = trip.request_data if isinstance(trip.request_data, dict) else {}
    return calculate_trip_budget(
        request_data=request_data,
        selected_flight=None,
        flight_context={},
        selected_hotel=None,
        hotel_context={},
        assumptions=TripBudgetAssumptions(),
        target_currency=(trip.budget_currency or "USD").upper(),
        conversion_service=conversion_service,
    )


def _prepare_itinerary_inputs(
    *,
    request: Request,
    db: Session,
    trip: SavedTrip,
    user_id: UUID,
    dates: list[Any],
    radius_meters: int,
    place_limit: int,
) -> dict[str, Any]:
    return _prepare_itinerary_inputs_direct(
        places_service=request.app.state.places_search_service,
        conversion_service=request.app.state.currency_conversion_service,
        db=db,
        trip=trip,
        user_id=user_id,
        dates=dates,
        radius_meters=radius_meters,
        place_limit=place_limit,
    )


def _prepare_itinerary_inputs_direct(
    *,
    places_service: Any,
    conversion_service: Any,
    db: Session,
    trip: SavedTrip,
    user_id: UUID,
    dates: list[Any],
    radius_meters: int,
    place_limit: int,
) -> dict[str, Any]:
    with ThreadPoolExecutor(max_workers=2, thread_name_prefix="itinerary-places") as pool:
        rest_future = pool.submit(
            places_service.search,
            "restaurant",
            trip.destination_latitude,
            trip.destination_longitude,
            radius_meters,
            place_limit,
        )
        attr_future = pool.submit(
            places_service.search,
            "attraction",
            trip.destination_latitude,
            trip.destination_longitude,
            radius_meters,
            place_limit,
        )
        comparison = (
            db.query(SavedTripComparison)
            .filter_by(saved_trip_id=trip.id, user_id=user_id)
            .one_or_none()
        )
        budget = _budget_snapshot_direct(conversion_service, trip, comparison)
        preferences = db.query(TravelPreference).filter_by(user_id=user_id).one_or_none()
        restaurants_response = rest_future.result()
        attractions_response = attr_future.result()

    restaurants = restaurants_response.results
    attractions = attractions_response.results
    selected_options = _selected_options(comparison)
    compact_context = build_compact_itinerary_context(
        trip=trip,
        dates=dates,
        preferences=preferences,
        selected_options=selected_options,
        budget=budget,
        restaurants=restaurants,
        attractions=attractions,
    )
    return {
        "restaurants_response": restaurants_response,
        "attractions_response": attractions_response,
        "restaurants": restaurants,
        "attractions": attractions,
        "comparison": comparison,
        "budget": budget,
        "selected_options": selected_options,
        "context": compact_context,
    }


def _generate_draft_cached(
    *,
    request: Request,
    generator: Any,
    prepared: dict[str, Any],
    force_refresh: bool,
) -> tuple[ItineraryDraft, str]:
    search_cache: SingleFlightCache | None = getattr(request.app.state, "search_cache", None)
    ttl_seconds = getattr(request.app.state.settings, "itinerary_cache_ttl_seconds", 1800)
    return _generate_draft_cached_direct(
        search_cache=search_cache,
        ttl_seconds=ttl_seconds,
        generator=generator,
        prepared=prepared,
        force_refresh=force_refresh,
    )


def _generate_draft_cached_direct(
    *,
    search_cache: SingleFlightCache | None,
    ttl_seconds: int,
    generator: Any,
    prepared: dict[str, Any],
    force_refresh: bool,
) -> tuple[ItineraryDraft, str]:
    model_name = getattr(generator, "model_name", None)
    context = prepared["context"]
    if search_cache is None or not model_name or ttl_seconds <= 0:
        return generator.generate(context), "miss"

    cache_key = build_canonical_cache_key(
        "itinerary",
        {
            "model": model_name,
            "prompt_version": ITINERARY_PROMPT_VERSION,
            "context": context,
        },
    )
    return search_cache.get_or_compute(
        cache_key,
        ttl_seconds=ttl_seconds,
        compute=lambda: generator.generate(context),
        cache_if=lambda draft: bool(draft.days),
        force_refresh=force_refresh,
        encode=lambda draft: draft.model_dump(mode="json"),
        decode=ItineraryDraft.model_validate,
    )


def _persist_generated_itinerary(
    *,
    db: Session,
    trip: SavedTrip,
    user_id: UUID,
    mode: str,
    prepared: dict[str, Any],
    draft: ItineraryDraft,
) -> SavedItinerary:
    restaurants_response = prepared["restaurants_response"]
    attractions_response = prepared["attractions_response"]
    comparison = prepared["comparison"]
    itinerary_data = build_itinerary_document(
        trip,
        draft,
        prepared["restaurants"],
        prepared["attractions"],
        restaurants_response.status,
        attractions_response.status,
        restaurants_response.attribution_url or attractions_response.attribution_url,
        prepared["budget"],
    )
    itinerary_data["selected_options"] = prepared["selected_options"]
    record = SavedItinerary(
        user_id=user_id,
        trip_id=trip.id,
        source_search_execution_id=(
            comparison.source_execution_id if comparison is not None else None
        ),
        title=f"{trip.title} itinerary",
        status="saved" if mode == "verified_places" else "generated",
        version=1,
        itinerary_data=itinerary_data,
    )
    db.add(record)
    db.commit()
    db.refresh(record)
    return record


async def _stream_itinerary_events(
    *,
    request: Request,
    store: Any,
    job_id: str,
    user_key: str,
    last_event_id: int,
    cancel_event: threading.Event | None = None,
) -> AsyncIterator[str]:
    cursor = max(0, last_event_id)
    yield "retry: 3000\n\n"
    try:
        while not await request.is_disconnected():
            events, terminal, exists = await asyncio.to_thread(
                store.wait_stream_events,
                execution_id=job_id,
                user_id=user_key,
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


def _selected_options(comparison: SavedTripComparison | None) -> dict[str, Any]:
    if comparison is None:
        return {"flight": None, "hotel": None}
    return {
        "source_execution_id": (
            str(comparison.source_execution_id) if comparison.source_execution_id else None
        ),
        "flight": comparison.flight_result,
        "hotel": comparison.hotel_result,
    }


def _verified_place_map(itinerary_data: dict[str, Any]) -> dict[str, dict[str, Any]]:
    discovery = itinerary_data.get("discovery", {})
    if not isinstance(discovery, dict):
        return {}
    return {
        str(place["provider_place_id"]): place
        for key in ("restaurants", "attractions")
        for place in discovery.get(key, [])
        if isinstance(place, dict) and place.get("provider_place_id")
    }


def _places_from_data(data: Any) -> list[PlaceResult]:
    if not isinstance(data, list):
        return []
    return [
        PlaceResult.model_validate(value)
        for value in data
        if isinstance(value, dict)
    ]


def _itinerary_response(record: SavedItinerary) -> SavedItineraryResponse:
    data = deepcopy(record.itinerary_data) if isinstance(record.itinerary_data, dict) else {}
    data.setdefault("days", [])
    discovery = data.get("discovery")
    if not isinstance(discovery, dict):
        data["discovery"] = {
            "provider": "geoapify",
            "attribution_url": None,
            "restaurant_status": "unavailable",
            "attraction_status": "unavailable",
            "restaurants": [],
            "attractions": [],
        }
    data.setdefault("overall_cost_status", "unavailable")
    data.setdefault("target_currency", "USD")
    data.setdefault("selected_options", {"flight": None, "hotel": None})
    data.setdefault("assumptions", [])
    return SavedItineraryResponse(
        id=record.id,
        trip_id=record.trip_id,
        title=record.title,
        status=record.status,
        version=record.version,
        itinerary_data=data,
        created_at=record.created_at,
        updated_at=record.updated_at,
    )

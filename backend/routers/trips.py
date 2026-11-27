from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from sqlalchemy import update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from backend.budget import calculate_trip_budget
from backend.bus_search import BusSearchResponse
from backend.country_currency import resolve_user_request_currency
from backend.comparison_selection import (
    ComparisonSelectionError,
    select_normalized_result,
    selected_result_snapshot,
)
from backend.dependencies import database_session, get_current_user, require_csrf
from backend.models import (
    SavedTrip,
    SavedTripComparison,
    TravelSearchHistory,
    TripSearchAgentRun,
    TripSearchExecution,
    User,
)
from backend.models.base import utc_now
from backend.places import PlacesSearchRequest, PlacesSearchResponse
from backend.trip_schemas import (
    SavedTripComparisonResponse,
    SavedTripComparisonUpdateRequest,
    SavedTripCreateRequest,
    SavedTripDetailResponse,
    SavedTripResponse,
    SavedTripUpdateRequest,
    SearchHistoryResponse,
)

TERMINAL_SEARCH_STATES = {"COMPLETED", "PARTIAL_SUCCESS", "FAILED", "CANCELLED"}


def build_trip_router(api_prefix: str) -> APIRouter:
    router = APIRouter(prefix=f"{api_prefix}/trips", tags=["trips"])

    @router.get("", response_model=list[SavedTripResponse])
    def list_saved_trips(
        db: Session = Depends(database_session),
        user: User = Depends(get_current_user),
    ) -> list[SavedTripResponse]:
        trips = (
            db.query(SavedTrip)
            .filter_by(user_id=user.id)
            .order_by(SavedTrip.departure_date, SavedTrip.created_at.desc())
            .limit(100)
            .all()
        )
        return [SavedTripResponse.model_validate(trip) for trip in trips]

    @router.post(
        "",
        response_model=SavedTripResponse,
        status_code=status.HTTP_201_CREATED,
        dependencies=[Depends(require_csrf)],
    )
    def save_trip(
        body: SavedTripCreateRequest,
        request: Request,
        db: Session = Depends(database_session),
        user: User = Depends(get_current_user),
    ) -> SavedTripResponse:
        resolved_currency = resolve_user_request_currency(
            explicit_currency=body.budget_currency if "budget_currency" in body.model_fields_set else None,
            user=user,
            accept_language=request.headers.get("accept-language"),
        )
        request_data = body.model_dump(mode="json", exclude={"title"})
        request_data["budget_currency"] = resolved_currency
        trip = SavedTrip(
            user_id=user.id,
            title=body.title or f"{body.origin} to {body.destination}",
            origin=body.origin,
            destination=body.destination,
            departure_date=body.departure_date,
            return_date=body.return_date,
            trip_type=body.trip_type,
            adults=body.adults,
            children=body.children,
            rooms=body.rooms,
            budget_amount=body.budget_amount,
            budget_currency=resolved_currency,
            destination_latitude=body.destination_latitude,
            destination_longitude=body.destination_longitude,
            request_data=request_data,
            status="saved",
        )
        db.add(trip)
        db.commit()
        db.refresh(trip)
        return SavedTripResponse.model_validate(trip)

    @router.get("/search-history", response_model=list[SearchHistoryResponse])
    def list_search_history(
        db: Session = Depends(database_session),
        user: User = Depends(get_current_user),
    ) -> list[SearchHistoryResponse]:
        searches = (
            db.query(TravelSearchHistory)
            .filter_by(user_id=user.id)
            .order_by(TravelSearchHistory.created_at.desc())
            .limit(20)
            .all()
        )
        return [SearchHistoryResponse.model_validate(search) for search in searches]

    @router.delete(
        "/search-history/{history_id}",
        status_code=status.HTTP_204_NO_CONTENT,
        dependencies=[Depends(require_csrf)],
    )
    def delete_search_history(
        history_id: UUID,
        db: Session = Depends(database_session),
        user: User = Depends(get_current_user),
    ) -> Response:
        record = (
            db.query(TravelSearchHistory)
            .filter_by(id=history_id, user_id=user.id)
            .first()
        )
        if record is None:
            raise HTTPException(status_code=404, detail="Search history record not found.")
        db.delete(record)
        db.commit()
        return Response(status_code=status.HTTP_204_NO_CONTENT)

    @router.get("/{trip_id}", response_model=SavedTripDetailResponse)
    def get_saved_trip(
        trip_id: UUID,
        db: Session = Depends(database_session),
        user: User = Depends(get_current_user),
    ) -> SavedTripDetailResponse:
        trip = db.query(SavedTrip).filter_by(id=trip_id, user_id=user.id).first()
        if trip is None:
            raise HTTPException(status_code=404, detail="Saved trip not found.")
        comparison = (
            db.query(SavedTripComparison)
            .filter_by(saved_trip_id=trip.id, user_id=user.id)
            .one_or_none()
        )
        return SavedTripDetailResponse(
            trip=SavedTripResponse.model_validate(trip),
            comparison=(
                _comparison_response(db, comparison, user.id)
                if comparison is not None
                else None
            ),
        )

    @router.put(
        "/{trip_id}/comparison",
        response_model=SavedTripComparisonResponse,
        dependencies=[Depends(require_csrf)],
    )
    def update_saved_trip_comparison(
        trip_id: UUID,
        body: SavedTripComparisonUpdateRequest,
        request: Request,
        db: Session = Depends(database_session),
        user: User = Depends(get_current_user),
    ) -> SavedTripComparisonResponse:
        trip = db.query(SavedTrip).filter_by(id=trip_id, user_id=user.id).first()
        if trip is None:
            raise HTTPException(status_code=404, detail="Saved trip not found.")
        execution = (
            db.query(TripSearchExecution)
            .filter_by(id=body.execution_id, user_id=user.id)
            .first()
        )
        if execution is None:
            raise HTTPException(status_code=404, detail="Trip search execution not found.")
        if execution.status not in TERMINAL_SEARCH_STATES:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Selections can be saved after the search has finished.",
            )
        if not _search_matches_trip(execution.request_data, trip):
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail="The search request does not match this saved trip.",
            )

        runs = {
            run.category: run
            for run in db.query(TripSearchAgentRun)
            .filter_by(execution_id=execution.id)
            .all()
        }
        try:
            flight = select_normalized_result(
                runs.get("flights"),
                body.selected_flight_result_index,
                "flights",
            )
            hotel = select_normalized_result(
                runs.get("hotels"),
                body.selected_hotel_result_index,
                "hotels",
            )
            flight_snapshot = selected_result_snapshot(
                runs.get("flights"),
                body.selected_flight_result_index,
                "flights",
            )
            hotel_snapshot = selected_result_snapshot(
                runs.get("hotels"),
                body.selected_hotel_result_index,
                "hotels",
            )
        except ComparisonSelectionError as error:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail=str(error),
            ) from error

        flight_run = runs.get("flights")
        hotel_run = runs.get("hotels")
        assumptions = body.budget_assumptions.model_dump(mode="json")
        snapshot = calculate_trip_budget(
            request_data=execution.request_data,
            selected_flight=flight,
            flight_context=flight_run.provider_request_data if flight_run else {},
            selected_hotel=hotel,
            hotel_context=hotel_run.provider_request_data if hotel_run else {},
            assumptions=body.budget_assumptions,
            target_currency=body.target_currency,
            conversion_service=request.app.state.currency_conversion_service,
        ).model_dump(mode="json")

        comparison = (
            db.query(SavedTripComparison)
            .filter_by(saved_trip_id=trip.id, user_id=user.id)
            .one_or_none()
        )
        updated_at = utc_now()
        values = {
            "source_execution_id": execution.id,
            "selected_flight_result_index": body.selected_flight_result_index,
            "selected_hotel_result_index": body.selected_hotel_result_index,
            "flight_result": flight_snapshot,
            "hotel_result": hotel_snapshot,
            "flight_context": flight_run.provider_request_data if flight_run else {},
            "hotel_context": hotel_run.provider_request_data if hotel_run else {},
            "request_data": execution.request_data,
            "target_currency": body.target_currency,
            "budget_assumptions": assumptions,
            "budget_snapshot": snapshot,
            "updated_at": updated_at,
        }
        if comparison is None:
            if body.expected_version != 0:
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail="Saved trip comparison has changed; reload it and retry.",
                )
            comparison = SavedTripComparison(
                saved_trip_id=trip.id,
                user_id=user.id,
                version=1,
                **values,
            )
            db.add(comparison)
            try:
                db.commit()
            except IntegrityError as error:
                db.rollback()
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail="Saved trip comparison has changed; reload it and retry.",
                ) from error
        else:
            changed = db.execute(
                update(SavedTripComparison)
                .where(
                    SavedTripComparison.id == comparison.id,
                    SavedTripComparison.user_id == user.id,
                    SavedTripComparison.version == body.expected_version,
                )
                .values(**values, version=SavedTripComparison.version + 1)
            )
            if changed.rowcount != 1:
                db.rollback()
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail="Saved trip comparison has changed; reload it and retry.",
                )
            db.commit()
        comparison = (
            db.query(SavedTripComparison)
            .filter_by(saved_trip_id=trip.id, user_id=user.id)
            .one()
        )
        return _comparison_response(db, comparison, user.id)

    @router.post(
        "/{trip_id}/buses/search",
        response_model=BusSearchResponse,
        dependencies=[Depends(require_csrf)],
    )
    def search_trip_buses(
        trip_id: UUID,
        request: Request,
        db: Session = Depends(database_session),
        user: User = Depends(get_current_user),
    ) -> BusSearchResponse:
        trip = db.query(SavedTrip).filter_by(id=trip_id, user_id=user.id).first()
        if trip is None:
            raise HTTPException(status_code=404, detail="Saved trip not found.")
        return request.app.state.bus_search_service.search(
            origin=trip.origin,
            destination=trip.destination,
            departure_date=trip.departure_date,
            return_date=trip.return_date,
            adults=trip.adults,
            children=trip.children,
        )

    @router.post(
        "/{trip_id}/places/search",
        response_model=PlacesSearchResponse,
        dependencies=[Depends(require_csrf)],
    )
    def search_trip_places(
        trip_id: UUID,
        body: PlacesSearchRequest,
        request: Request,
        db: Session = Depends(database_session),
        user: User = Depends(get_current_user),
    ) -> PlacesSearchResponse:
        trip = db.query(SavedTrip).filter_by(id=trip_id, user_id=user.id).first()
        if trip is None:
            raise HTTPException(status_code=404, detail="Saved trip not found.")
        return request.app.state.places_search_service.search(
            kind=body.kind,
            latitude=body.latitude,
            longitude=body.longitude,
            radius_meters=body.radius_meters,
            limit=body.limit,
        )

    @router.patch(
        "/{trip_id}",
        response_model=SavedTripResponse,
        dependencies=[Depends(require_csrf)],
    )
    def update_saved_trip(
        trip_id: UUID,
        body: SavedTripUpdateRequest,
        db: Session = Depends(database_session),
        user: User = Depends(get_current_user),
    ) -> SavedTripResponse:
        trip = db.query(SavedTrip).filter_by(id=trip_id, user_id=user.id).first()
        if trip is None:
            raise HTTPException(status_code=404, detail="Saved trip not found.")
        changes = body.model_dump(exclude_unset=True)
        if not changes:
            raise HTTPException(status_code=422, detail="At least one field is required.")
        if "budget_currency" in changes and changes["budget_currency"] is not None:
            changes["budget_currency"] = changes["budget_currency"].upper()
        for field, value in changes.items():
            if value is not None:
                setattr(trip, field, value)
        trip.updated_at = utc_now()
        db.commit()
        db.refresh(trip)
        return SavedTripResponse.model_validate(trip)

    @router.delete(
        "/{trip_id}",
        status_code=status.HTTP_204_NO_CONTENT,
        dependencies=[Depends(require_csrf)],
    )
    def delete_saved_trip(
        trip_id: UUID,
        db: Session = Depends(database_session),
        user: User = Depends(get_current_user),
    ) -> Response:
        trip = db.query(SavedTrip).filter_by(id=trip_id, user_id=user.id).first()
        if trip is None:
            raise HTTPException(status_code=404, detail="Saved trip not found.")
        db.delete(trip)
        db.commit()
        return Response(status_code=status.HTTP_204_NO_CONTENT)

    return router


def _search_matches_trip(request_data: dict, trip: SavedTrip) -> bool:
    return (
        str(request_data.get("origin", "")).casefold() == trip.origin.casefold()
        and str(request_data.get("destination", "")).casefold()
        == trip.destination.casefold()
        and request_data.get("departure_date") == trip.departure_date.isoformat()
        and request_data.get("return_date")
        == (trip.return_date.isoformat() if trip.return_date else None)
        and request_data.get("adults", trip.adults) == trip.adults
        and request_data.get("children", trip.children) == trip.children
        and request_data.get("rooms", trip.rooms) == trip.rooms
    )


def _comparison_response(
    db: Session,
    comparison: SavedTripComparison,
    user_id: UUID,
) -> SavedTripComparisonResponse:
    source_available = (
        comparison.source_execution_id is not None
        and db.query(TripSearchExecution.id)
        .filter_by(id=comparison.source_execution_id, user_id=user_id)
        .first()
        is not None
    )
    return SavedTripComparisonResponse(
        id=comparison.id,
        saved_trip_id=comparison.saved_trip_id,
        source_execution_id=comparison.source_execution_id,
        source_search_available=source_available,
        historical_snapshot=not source_available,
        selected_flight_result_index=comparison.selected_flight_result_index,
        selected_hotel_result_index=comparison.selected_hotel_result_index,
        flight_result=comparison.flight_result,
        hotel_result=comparison.hotel_result,
        flight_context=comparison.flight_context,
        hotel_context=comparison.hotel_context,
        request_data=comparison.request_data,
        target_currency=comparison.target_currency,
        budget_assumptions=comparison.budget_assumptions,
        budget_snapshot=comparison.budget_snapshot,
        version=comparison.version,
        updated_at=comparison.updated_at,
    )

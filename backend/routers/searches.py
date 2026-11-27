import asyncio
import json
import time
from collections.abc import AsyncIterator
from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Request, status
from fastapi.responses import StreamingResponse
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from backend.budget import calculate_trip_budget
from backend.country_currency import resolve_user_request_currency
from backend.comparison_selection import (
    ComparisonSelectionError,
    select_normalized_result,
)
from backend.budget_schemas import (
    TripBudgetAssumptions,
    TripBudgetSnapshot,
    TripSearchComparisonResponse,
    TripSearchComparisonUpdateRequest,
)
from backend.dependencies import database_session, get_current_user, require_csrf
from backend.models import (
    TripSearchAgentRun,
    TripSearchComparison,
    TripSearchEvent,
    TripSearchExecution,
    User,
)
from backend.models.base import utc_now
from backend.result_normalization import normalize_provider_results
from backend.search_schemas import (
    TripSearchAgentResponse,
    TripSearchCreateRequest,
    TripSearchExecutionResponse,
)
from backend.search_orchestration import TERMINAL_EXECUTION_STATES
from backend.services.pagination import (
    CategoryPagination,
    DEFAULT_FLIGHT_PAGE_SIZE,
    DEFAULT_HOTEL_PAGE_SIZE,
    PaginatedSearchResultsResponse,
)

SSE_POLL_SECONDS = 0.15
SSE_HEARTBEAT_SECONDS = 15
SSE_BATCH_SIZE = 100


def build_search_router(api_prefix: str) -> APIRouter:
    router = APIRouter(prefix=f"{api_prefix}/trips/searches", tags=["trip-searches"])

    @router.post(
        "",
        response_model=TripSearchExecutionResponse,
        status_code=status.HTTP_202_ACCEPTED,
        dependencies=[Depends(require_csrf)],
    )
    def create_search(
        body: TripSearchCreateRequest,
        request: Request,
        idempotency_key: Annotated[
            str, Header(alias="Idempotency-Key", min_length=16, max_length=128)
        ],
        db: Session = Depends(database_session),
        user: User = Depends(get_current_user),
    ) -> TripSearchExecutionResponse:
        worker = request.app.state.trip_search_worker
        if worker is None:
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="Trip search execution is not configured.",
            )

        resolved_currency = resolve_user_request_currency(
            explicit_currency=body.budget_currency if "budget_currency" in body.model_fields_set else None,
            user=user,
            accept_language=request.headers.get("accept-language"),
        )
        effective_body = body.model_copy(update={"budget_currency": resolved_currency})

        key_hash = request.app.state.auth_service.digest(
            idempotency_key,
            "trip-search-idempotency",
        )
        request_fingerprint = request.app.state.auth_service.digest(
            effective_body.model_dump_json(),
            "trip-search-request",
        )
        execution = (
            db.query(TripSearchExecution)
            .filter_by(user_id=user.id, idempotency_key_hash=key_hash)
            .first()
        )
        if execution is not None:
            if execution.request_fingerprint != request_fingerprint:
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail="This idempotency key is already associated with another request.",
                )
            worker.wake()
            return _execution_response(db, execution)

        execution = TripSearchExecution(
            user_id=user.id,
            idempotency_key_hash=key_hash,
            request_fingerprint=request_fingerprint,
            request_data=effective_body.model_dump(mode="json"),
        )
        db.add(execution)
        try:
            db.flush()
            for category in body.requested_categories:
                db.add(
                    TripSearchAgentRun(
                        execution_id=execution.id,
                        category=category,
                        provider="serpapi",
                        status="PENDING",
                        results=[],
                    )
                )
            db.add(
                TripSearchEvent(
                    execution_id=execution.id,
                    event_type="execution.queued",
                    payload={"status": "PENDING"},
                )
            )
            db.commit()
        except IntegrityError:
            db.rollback()
            existing = (
                db.query(TripSearchExecution)
                .filter_by(user_id=user.id, idempotency_key_hash=key_hash)
                .first()
            )
            if existing is None or existing.request_fingerprint != request_fingerprint:
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail="This idempotency key could not be accepted.",
                )
            execution = existing

        worker.wake()
        return _execution_response(db, execution)

    @router.get(
        "/{execution_id}",
        response_model=TripSearchExecutionResponse,
    )
    def get_search(
        execution_id: UUID,
        db: Session = Depends(database_session),
        user: User = Depends(get_current_user),
    ) -> TripSearchExecutionResponse:
        execution = _owned_execution(db, execution_id, user.id)
        return _execution_response(db, execution)

    @router.get(
        "/{execution_id}/results",
        response_model=PaginatedSearchResultsResponse,
    )
    def get_paginated_execution_results(
        execution_id: UUID,
        category: Literal["flights", "hotels"] = Query(...),
        cursor: int = Query(default=0, ge=0),
        limit: int | None = Query(default=None, ge=1, le=20),
        db: Session = Depends(database_session),
        user: User = Depends(get_current_user),
    ) -> PaginatedSearchResultsResponse:
        execution = _owned_execution(db, execution_id, user.id)
        agent = (
            db.query(TripSearchAgentRun)
            .filter_by(execution_id=execution.id, category=category)
            .one_or_none()
        )
        if agent is None:
            raise HTTPException(
                status_code=404,
                detail=f"No {category} agent run exists for this execution.",
            )
        all_items = normalize_provider_results(
            agent.category,
            agent.results,
            agent.provider,
            agent.completed_at,
            agent.provider_request_data,
        )
        page_limit = limit or (
            DEFAULT_FLIGHT_PAGE_SIZE if category == "flights" else DEFAULT_HOTEL_PAGE_SIZE
        )
        slice_items = all_items[cursor : cursor + page_limit]
        next_pos = cursor + len(slice_items)
        has_more = next_pos < len(all_items)
        return PaginatedSearchResultsResponse(
            execution_id=str(execution.id),
            category=category,
            items=slice_items,  # type: ignore[arg-type]
            pagination=CategoryPagination(
                total_available=len(all_items),
                returned=len(slice_items),
                has_more=has_more,
                next_cursor=next_pos if has_more else None,
                provider_has_more=False,
            ),
        )

    @router.put(
        "/{execution_id}/comparison",
        response_model=TripSearchExecutionResponse,
        dependencies=[Depends(require_csrf)],
    )
    def update_comparison(
        execution_id: UUID,
        body: TripSearchComparisonUpdateRequest,
        request: Request,
        db: Session = Depends(database_session),
        user: User = Depends(get_current_user),
    ) -> TripSearchExecutionResponse:
        execution = _owned_execution(db, execution_id, user.id)
        if execution.status not in TERMINAL_EXECUTION_STATES:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Comparison selections are available after searches finish.",
            )

        agent_runs = {
            run.category: run
            for run in db.query(TripSearchAgentRun)
            .filter_by(execution_id=execution.id)
            .all()
        }
        selected_flight = _selected_result(
            agent_runs.get("flights"),
            body.selected_flight_result_index,
            "flights",
        )
        selected_hotel = _selected_result(
            agent_runs.get("hotels"),
            body.selected_hotel_result_index,
            "hotels",
        )
        snapshot = calculate_trip_budget(
            request_data=execution.request_data,
            selected_flight=selected_flight,
            flight_context=(
                agent_runs["flights"].provider_request_data
                if "flights" in agent_runs
                else {}
            ),
            selected_hotel=selected_hotel,
            hotel_context=(
                agent_runs["hotels"].provider_request_data
                if "hotels" in agent_runs
                else {}
            ),
            assumptions=body.budget_assumptions,
            target_currency=body.target_currency,
            conversion_service=request.app.state.currency_conversion_service,
        )
        comparison = (
            db.query(TripSearchComparison)
            .filter_by(execution_id=execution.id)
            .one_or_none()
        )
        if comparison is None:
            comparison = TripSearchComparison(execution_id=execution.id)
            db.add(comparison)
        comparison.selected_flight_result_index = body.selected_flight_result_index
        comparison.selected_hotel_result_index = body.selected_hotel_result_index
        comparison.target_currency = body.target_currency
        comparison.budget_assumptions = body.budget_assumptions.model_dump(mode="json")
        comparison.budget_snapshot = snapshot.model_dump(mode="json")
        comparison.updated_at = utc_now()
        db.commit()
        return _execution_response(db, execution)

    @router.get("/{execution_id}/events")
    async def stream_search_events(
        execution_id: UUID,
        request: Request,
        last_event_id: Annotated[int, Header(alias="Last-Event-ID", ge=0)] = 0,
        db: Session = Depends(database_session),
        user: User = Depends(get_current_user),
    ) -> StreamingResponse:
        _owned_execution(db, execution_id, user.id)
        session_factory = request.app.state.session_factory

        async def event_stream() -> AsyncIterator[str]:
            cursor = last_event_id
            last_heartbeat = time.monotonic()
            yield "retry: 3000\n\n"
            while not await request.is_disconnected():
                events, terminal = await asyncio.to_thread(
                    _read_event_batch,
                    session_factory,
                    execution_id,
                    cursor,
                )
                for event in events:
                    cursor = event.id
                    payload = json.dumps(event.payload, ensure_ascii=False, separators=(",", ":"))
                    yield (
                        f"id: {event.id}\nevent: {event.event_type}\ndata: {payload}\n\n"
                    )
                if terminal and not events:
                    return
                if not events:
                    if time.monotonic() - last_heartbeat >= SSE_HEARTBEAT_SECONDS:
                        yield ": keep-alive\n\n"
                        last_heartbeat = time.monotonic()
                    await asyncio.sleep(SSE_POLL_SECONDS)

        return StreamingResponse(
            event_stream(),
            media_type="text/event-stream",
            headers={
                "Cache-Control": "no-cache, no-transform",
                "X-Accel-Buffering": "no",
            },
        )

    @router.post(
        "/{execution_id}/cancel",
        response_model=TripSearchExecutionResponse,
        dependencies=[Depends(require_csrf)],
    )
    def cancel_search(
        execution_id: UUID,
        request: Request,
        db: Session = Depends(database_session),
        user: User = Depends(get_current_user),
    ) -> TripSearchExecutionResponse:
        execution = _owned_execution(db, execution_id, user.id)
        if execution.status not in TERMINAL_EXECUTION_STATES and not execution.cancel_requested:
            execution.cancel_requested = True
            execution.updated_at = utc_now()
            db.add(
                TripSearchEvent(
                    execution_id=execution.id,
                    event_type="execution.cancel_requested",
                    payload={"status": execution.status},
                )
            )
            db.commit()
            request.app.state.trip_search_worker.wake()
        return _execution_response(db, execution)

    return router


def _owned_execution(db: Session, execution_id: UUID, user_id: UUID) -> TripSearchExecution:
    execution = (
        db.query(TripSearchExecution)
        .filter_by(id=execution_id, user_id=user_id)
        .first()
    )
    if execution is None:
        raise HTTPException(status_code=404, detail="Trip search execution not found.")
    return execution


def _execution_response(
    db: Session,
    execution: TripSearchExecution,
) -> TripSearchExecutionResponse:
    agents = (
        db.query(TripSearchAgentRun)
        .filter_by(execution_id=execution.id)
        .order_by(TripSearchAgentRun.category)
        .all()
    )
    agent_responses = [
        TripSearchAgentResponse(
            category=agent.category,
            provider=agent.provider,
            status=agent.status,
            result_count=agent.result_count,
            results=agent.results,
            provider_request_data=agent.provider_request_data,
            normalized_results=normalize_provider_results(
                agent.category,
                agent.results,
                agent.provider,
                agent.completed_at,
                agent.provider_request_data,
            ),
            answer=agent.answer,
            error_code=agent.error_code,
            error_message=agent.error_message,
            started_at=agent.started_at,
            completed_at=agent.completed_at,
        )
        for agent in agents
    ]
    comparison_record = (
        db.query(TripSearchComparison)
        .filter_by(execution_id=execution.id)
        .one_or_none()
    )
    comparison_response = (
        TripSearchComparisonResponse(
            id=comparison_record.id,
            execution_id=comparison_record.execution_id,
            selected_flight_result_index=comparison_record.selected_flight_result_index,
            selected_hotel_result_index=comparison_record.selected_hotel_result_index,
            target_currency=comparison_record.target_currency,
            budget_assumptions=TripBudgetAssumptions.model_validate(
                comparison_record.budget_assumptions
            ),
            budget_snapshot=TripBudgetSnapshot.model_validate(
                comparison_record.budget_snapshot
            ),
        )
        if comparison_record is not None
        else None
    )
    return TripSearchExecutionResponse(
        id=execution.id,
        status=execution.status,
        cancel_requested=execution.cancel_requested,
        error_code=execution.error_code,
        created_at=execution.created_at,
        started_at=execution.started_at,
        completed_at=execution.completed_at,
        agents=agent_responses,
        comparison=comparison_response,
    )


def _selected_result(
    agent_run: TripSearchAgentRun | None,
    result_index: int | None,
    category: str,
):
    try:
        return select_normalized_result(agent_run, result_index, category)
    except ComparisonSelectionError as error:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=str(error),
        ) from error


def _read_event_batch(
    session_factory,
    execution_id: UUID,
    last_event_id: int,
) -> tuple[list[TripSearchEvent], bool]:
    with session_factory() as session:
        events = (
            session.query(TripSearchEvent)
            .filter(
                TripSearchEvent.execution_id == execution_id,
                TripSearchEvent.id > last_event_id,
            )
            .order_by(TripSearchEvent.id)
            .limit(SSE_BATCH_SIZE)
            .all()
        )
        execution = session.get(TripSearchExecution, execution_id)
        terminal = execution is None or execution.status in TERMINAL_EXECUTION_STATES
        return events, terminal

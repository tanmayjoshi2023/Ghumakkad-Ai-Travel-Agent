from __future__ import annotations

import logging
import threading
import time
from collections.abc import Callable
from concurrent.futures import FIRST_COMPLETED, Future, ThreadPoolExecutor, wait
from datetime import timedelta
from typing import Any
from uuid import UUID, uuid4

from sqlalchemy import and_, or_
from sqlalchemy.orm import Session, sessionmaker

from backend.models import (
    TripSearchAgentRun,
    TripSearchEvent,
    TripSearchExecution,
    TravelSearchHistory,
    UserProfile,
)
from backend.models.base import utc_now
from backend.schemas import SearchOutcome, TripPlanningRequest
from backend.service import run_trip_plan
from backend.services.flight_service import FlightSearchQuery, FlightSearchService
from backend.services.hotel_service import HotelDiscoveryService, HotelSearchQuery
from backend.services.location_airport import LocationAirportService

logger = logging.getLogger(__name__)

LEASE_SECONDS = 30
HEARTBEAT_SECONDS = 5
IDLE_POLL_SECONDS = 0.15
POLL_ERROR_RETRY_SECONDS = 5
AGENT_WORKERS = 2
TERMINAL_EXECUTION_STATES = {
    "COMPLETED",
    "PARTIAL_SUCCESS",
    "FAILED",
    "CANCELLED",
}
TERMINAL_AGENT_STATES = {"COMPLETED", "NO_RESULTS", "FAILED", "CANCELLED"}
TOOL_BY_CATEGORY = {"flights": "flights_finder", "hotels": "hotels_finder"}
LABEL_BY_CATEGORY = {"flights": "Flight", "hotels": "Hotel"}


class TripSearchWorker:
    def __init__(
        self,
        session_factory: sessionmaker[Session],
        agent_factory: Callable[[list[str]], Any],
        *,
        location_service: LocationAirportService | None = None,
        flight_service: FlightSearchService | None = None,
        hotel_service: HotelDiscoveryService | None = None,
        use_modular_services: bool | Callable[[], bool] = False,
    ) -> None:
        self._session_factory = session_factory
        self._agent_factory = agent_factory
        self._location_service = location_service or LocationAirportService()
        self._flight_service = flight_service or FlightSearchService()
        self._hotel_service = hotel_service or HotelDiscoveryService()
        self._use_modular_services = use_modular_services
        self._worker_id = str(uuid4())
        self._stopping = threading.Event()
        self._wake_requested = threading.Event()
        self._thread: threading.Thread | None = None

    def start(self) -> None:
        if self._thread is not None and self._thread.is_alive():
            return
        self._stopping.clear()
        self._thread = threading.Thread(
            target=self._run,
            name="trip-search-worker",
            daemon=True,
        )
        self._thread.start()

    def stop(self) -> None:
        self._stopping.set()
        self._wake_requested.set()
        if self._thread is not None:
            self._thread.join()

    def wake(self) -> None:
        self._wake_requested.set()

    def _run(self) -> None:
        while not self._stopping.is_set():
            try:
                execution_id = self._claim_next()
            except Exception as error:
                logger.error("Trip search queue poll failed (%s).", type(error).__name__)
                self._wake_requested.wait(POLL_ERROR_RETRY_SECONDS)
                self._wake_requested.clear()
                continue
            if execution_id is None:
                self._wake_requested.wait(IDLE_POLL_SECONDS)
                self._wake_requested.clear()
                continue
            try:
                self._execute(execution_id)
            except Exception as error:
                logger.error("Trip search worker failed (%s).", type(error).__name__)
                self._fail_execution(execution_id, "worker_error")

    def _claim_next(self) -> UUID | None:
        now = utc_now()
        active_statuses = ("VALIDATING", "SEARCHING")
        eligible = or_(
            TripSearchExecution.status == "PENDING",
            and_(
                TripSearchExecution.status.in_(active_statuses),
                TripSearchExecution.lease_expires_at.is_not(None),
                TripSearchExecution.lease_expires_at < now,
            ),
        )
        with self._session_factory() as session:
            candidate = (
                session.query(TripSearchExecution)
                .filter(eligible)
                .order_by(TripSearchExecution.created_at)
                .with_for_update(skip_locked=True)
                .first()
            )
            if candidate is None:
                return None

            previous_status = candidate.status
            claimed_status = "VALIDATING" if previous_status == "PENDING" else previous_status
            claim_filter = [TripSearchExecution.id == candidate.id]
            if previous_status == "PENDING":
                claim_filter.append(TripSearchExecution.status == "PENDING")
            else:
                claim_filter.extend(
                    [
                        TripSearchExecution.status == previous_status,
                        TripSearchExecution.lease_expires_at < now,
                    ]
                )
            claimed = (
                session.query(TripSearchExecution)
                .filter(*claim_filter)
                .update(
                    {
                        TripSearchExecution.status: claimed_status,
                        TripSearchExecution.lease_owner: self._worker_id,
                        TripSearchExecution.lease_expires_at: now
                        + timedelta(seconds=LEASE_SECONDS),
                        TripSearchExecution.started_at: candidate.started_at or now,
                        TripSearchExecution.updated_at: now,
                    },
                    synchronize_session=False,
                )
            )
            if not claimed:
                session.rollback()
                return None

            if previous_status == "PENDING":
                self._append_event(
                    session,
                    candidate.id,
                    "execution.validating",
                    {"status": "VALIDATING"},
                )
            else:
                self._append_event(
                    session,
                    candidate.id,
                    "execution.recovered",
                    {"status": claimed_status},
                )
            session.commit()
            return candidate.id

    def _execute(self, execution_id: UUID) -> None:
        with self._session_factory() as session:
            execution = session.get(TripSearchExecution, execution_id)
            if execution is None or execution.lease_owner != self._worker_id:
                return
            request_data = dict(execution.request_data)
            is_recovery = execution.status == "SEARCHING"
            cancelled = execution.cancel_requested

        try:
            trip_request = TripPlanningRequest.model_validate(request_data)
        except Exception:
            self._fail_execution(execution_id, "invalid_persisted_request")
            return

        with self._session_factory() as session:
            execution = session.get(TripSearchExecution, execution_id)
            if execution is None or execution.lease_owner != self._worker_id:
                return
            existing_runs = (
                session.query(TripSearchAgentRun)
                .filter_by(execution_id=execution_id)
                .all()
            )
            known_categories = {run.category for run in existing_runs}
            for category in trip_request.requested_categories:
                if category not in known_categories:
                    session.add(
                        TripSearchAgentRun(
                            execution_id=execution_id,
                            category=category,
                            provider="serpapi",
                            status="PENDING",
                            results=[],
                        )
                    )

            if is_recovery:
                for run in existing_runs:
                    if run.status == "RUNNING":
                        run.status = "PENDING"
                        run.started_at = None
                        self._append_event(
                            session,
                            execution_id,
                            "agent.requeued",
                            {"category": run.category, "reason": "worker_lease_expired"},
                        )

            if not cancelled and execution.status == "VALIDATING":
                execution.status = "SEARCHING"
                execution.updated_at = utc_now()
                self._append_event(
                    session,
                    execution_id,
                    "execution.searching",
                    {"status": "SEARCHING"},
                )
            execution.lease_expires_at = utc_now() + timedelta(seconds=LEASE_SECONDS)
            session.commit()

        if cancelled or self._is_cancel_requested(execution_id):
            self._cancel_pending_agents(execution_id)
            self._finish_execution(execution_id, "CANCELLED")
            return

        with self._session_factory() as session:
            pending_runs = (
                session.query(TripSearchAgentRun)
                .filter_by(execution_id=execution_id, status="PENDING")
                .all()
            )
            categories = [run.category for run in pending_runs]

        if categories:
            with ThreadPoolExecutor(
                max_workers=min(AGENT_WORKERS, len(categories)),
                thread_name_prefix="trip-search-agent",
            ) as executor:
                futures: set[Future[None]] = {
                    executor.submit(self._run_agent, execution_id, category, trip_request)
                    for category in categories
                }
                last_heartbeat = time.monotonic()
                while futures:
                    completed, futures = wait(
                        futures,
                        timeout=1,
                        return_when=FIRST_COMPLETED,
                    )
                    for future in completed:
                        future.result()
                    if time.monotonic() - last_heartbeat >= HEARTBEAT_SECONDS:
                        self._renew_lease(execution_id)
                        last_heartbeat = time.monotonic()

        if self._is_cancel_requested(execution_id):
            self._cancel_pending_agents(execution_id)
            self._finish_execution(execution_id, "CANCELLED")
        else:
            self._finish_execution(execution_id, self._aggregate_status(execution_id))

    def _run_agent(
        self,
        execution_id: UUID,
        category: str,
        trip_request: TripPlanningRequest,
    ) -> None:
        if not self._start_agent(execution_id, category):
            return

        try:
            use_modular = (
                self._use_modular_services()
                if callable(self._use_modular_services)
                else self._use_modular_services
            )
            if use_modular:
                answer, outcome = self._run_modular_category(execution_id, category, trip_request)
            else:
                agent = self._agent_factory([TOOL_BY_CATEGORY[category]])
                category_request = trip_request.model_copy(update={"requested_categories": [category]})
                answer, outcomes = run_trip_plan(agent, category_request)
                outcome = next((item for item in outcomes if item.category == category), None)
            if outcome is None:
                self._complete_agent(
                    execution_id,
                    category,
                    status="FAILED",
                    result_count=0,
                    results=[],
                    answer=answer,
                    error_code="search_not_executed",
                    error_message=(
                        f"{LABEL_BY_CATEGORY[category]} search did not return a verified "
                        "provider result."
                    ),
                )
                return
            self._persist_outcome(execution_id, category, answer, outcome)
        except Exception as error:
            logger.warning(
                "Travel search agent failed (category=%s, error_type=%s).",
                category,
                type(error).__name__,
            )
            self._complete_agent(
                execution_id,
                category,
                status="FAILED",
                result_count=0,
                results=[],
                answer=None,
                error_code="provider_or_agent_error",
                error_message=(
                    f"{LABEL_BY_CATEGORY[category]} search failed; no verified results were returned."
                ),
            )

    def _run_modular_category(
        self,
        execution_id: UUID,
        category: str,
        trip_request: TripPlanningRequest,
    ) -> tuple[str, SearchOutcome | None]:
        if category == "flights":
            saved_loc_kwargs: dict[str, Any] = {}
            preferred_iata: str | None = None
            with self._session_factory() as session:
                execution = session.get(TripSearchExecution, execution_id)
                if execution is not None:
                    profile = (
                        session.query(UserProfile)
                        .filter_by(user_id=execution.user_id)
                        .one_or_none()
                    )
                    if profile is not None:
                        preferred_iata = profile.preferred_departure_airport
                        loc = profile.default_location
                        if loc is not None and loc.latitude is not None and loc.longitude is not None:
                            saved_loc_kwargs = {
                                "latitude": float(loc.latitude),
                                "longitude": float(loc.longitude),
                                "country": loc.country,
                                "country_code": loc.country_code,
                                "city": loc.city,
                                "state": loc.state,
                            }
            with ThreadPoolExecutor(max_workers=2, thread_name_prefix="modular-airport-res") as pool:
                origin_future = pool.submit(
                    self._location_service.resolve_airport_for_query,
                    trip_request.origin,
                    explicit_iata=trip_request.departure_airport_override,
                    saved_preferred_iata=preferred_iata,
                    **saved_loc_kwargs,
                )
                dest_future = pool.submit(
                    self._location_service.resolve_airport_for_query,
                    trip_request.destination,
                    explicit_iata=trip_request.destination_airport_override,
                )
                origin_res = origin_future.result()
                dest_res = dest_future.result()
            if origin_res.selected_airport is None or dest_res.selected_airport is None:
                return (
                    f"{origin_res.message} {dest_res.message}".strip(),
                    SearchOutcome(
                        category="flights",
                        status="error",
                        result_count=0,
                        error="Could not automatically resolve departure or destination airport. Select an airport code manually.",
                    ),
                )
            res = self._flight_service.search(
                FlightSearchQuery(
                    departure_airport=origin_res.selected_airport.iata,
                    arrival_airport=dest_res.selected_airport.iata,
                    outbound_date=trip_request.departure_date,
                    return_date=(
                        trip_request.return_date
                        if trip_request.trip_type == "round_trip"
                        else None
                    ),
                    adults=trip_request.adults,
                    children=trip_request.children,
                    travel_class=trip_request.travel_class,
                    currency=trip_request.budget_currency,
                )
            )
            summary = (
                f"Flights {origin_res.selected_airport.iata} → {dest_res.selected_airport.iata}: "
                f"{res.message}"
            )
            if res.status == "success":
                return (
                    summary,
                    SearchOutcome(
                        category="flights",
                        status="success",
                        result_count=len(res.results),
                        results=res.results,
                        provider_context=res.request_context,
                    ),
                )
            if res.status == "no_results":
                return (
                    summary,
                    SearchOutcome(
                        category="flights",
                        status="no_results",
                        result_count=0,
                        provider_context=res.request_context,
                    ),
                )
            return (
                summary,
                SearchOutcome(
                    category="flights",
                    status="error",
                    result_count=0,
                    error=res.message,
                ),
            )

        if category == "hotels":
            dest_loc = self._location_service.resolve_location(trip_request.destination)
            res = self._hotel_service.search(
                HotelSearchQuery(
                    location=dest_loc.city or trip_request.destination,
                    check_in_date=trip_request.departure_date,
                    check_out_date=(
                        trip_request.return_date
                        if trip_request.trip_type == "round_trip"
                        else None
                    ),
                    adults=trip_request.adults,
                    children=trip_request.children,
                    rooms=trip_request.rooms,
                    currency=trip_request.budget_currency,
                )
            )
            summary = f"Hotels in {dest_loc.label}: {res.message}"
            if res.status == "success":
                return (
                    summary,
                    SearchOutcome(
                        category="hotels",
                        status="success",
                        result_count=len(res.results),
                        results=res.results,
                        provider_context=res.request_context,
                    ),
                )
            if res.status == "no_results":
                return (
                    summary,
                    SearchOutcome(
                        category="hotels",
                        status="no_results",
                        result_count=0,
                        provider_context=res.request_context,
                    ),
                )
            return (
                summary,
                SearchOutcome(
                    category="hotels",
                    status="error",
                    result_count=0,
                    error=res.message,
                ),
            )

        return ("", None)

    def _start_agent(self, execution_id: UUID, category: str) -> bool:
        with self._session_factory() as session:
            execution = session.get(TripSearchExecution, execution_id)
            run = (
                session.query(TripSearchAgentRun)
                .filter_by(execution_id=execution_id, category=category)
                .first()
            )
            if (
                execution is None
                or execution.lease_owner != self._worker_id
                or run is None
            ):
                return False
            if execution.cancel_requested:
                run.status = "CANCELLED"
                run.completed_at = utc_now()
                self._append_event(
                    session,
                    execution_id,
                    "agent.cancelled",
                    {"category": category, "status": "CANCELLED"},
                )
                session.commit()
                return False
            run.status = "RUNNING"
            run.started_at = utc_now()
            run.updated_at = utc_now()
            self._append_event(
                session,
                execution_id,
                "agent.started",
                {"category": category, "status": "RUNNING", "provider": run.provider},
            )
            session.commit()
            return True

    def _persist_outcome(
        self,
        execution_id: UUID,
        category: str,
        answer: str,
        outcome: SearchOutcome,
    ) -> None:
        if outcome.status == "success":
            status = "COMPLETED"
            error_code = None
            error_message = None
        elif outcome.status == "no_results":
            status = "NO_RESULTS"
            error_code = None
            error_message = None
        else:
            status = "FAILED"
            error_code = "provider_error"
            error_message = (
                f"{LABEL_BY_CATEGORY[category]} search failed; no verified results were returned."
            )
        self._complete_agent(
            execution_id,
            category,
            status=status,
            result_count=outcome.result_count,
            results=[item for item in outcome.results],
            provider_request_data=outcome.provider_context,
            answer=answer,
            error_code=error_code,
            error_message=error_message,
            outcome=outcome,
        )

    def _complete_agent(
        self,
        execution_id: UUID,
        category: str,
        *,
        status: str,
        result_count: int,
        results: list[dict[str, Any]],
        provider_request_data: dict[str, Any] | None = None,
        answer: str | None,
        error_code: str | None,
        error_message: str | None,
        outcome: SearchOutcome | None = None,
    ) -> bool:
        with self._session_factory() as session:
            execution = session.get(TripSearchExecution, execution_id)
            run = (
                session.query(TripSearchAgentRun)
                .filter_by(execution_id=execution_id, category=category)
                .first()
            )
            if (
                execution is None
                or execution.lease_owner != self._worker_id
                or run is None
            ):
                return False
            run.status = status
            run.result_count = result_count
            run.results = results
            run.provider_request_data = provider_request_data or {}
            run.answer = answer
            run.error_code = error_code
            run.error_message = error_message
            run.completed_at = utc_now()
            run.updated_at = utc_now()
            self._append_event(
                session,
                execution_id,
                "agent.completed" if status in {"COMPLETED", "NO_RESULTS"} else "agent.failed",
                {
                    "category": category,
                    "status": status,
                    "result_count": result_count,
                    "error_code": error_code,
                },
            )
            if outcome is not None:
                session.add(
                    TravelSearchHistory(
                        user_id=execution.user_id,
                        provider=outcome.provider,
                        category=category,
                        request_fingerprint=execution.request_fingerprint,
                        status=outcome.status,
                        result_count=outcome.result_count,
                        error_code=error_code,
                    )
                )
            session.commit()
            return True

    def _cancel_pending_agents(self, execution_id: UUID) -> None:
        with self._session_factory() as session:
            execution = session.get(TripSearchExecution, execution_id)
            if execution is None or execution.lease_owner != self._worker_id:
                return
            runs = (
                session.query(TripSearchAgentRun)
                .filter_by(execution_id=execution_id, status="PENDING")
                .all()
            )
            for run in runs:
                run.status = "CANCELLED"
                run.completed_at = utc_now()
                run.updated_at = utc_now()
                self._append_event(
                    session,
                    execution_id,
                    "agent.cancelled",
                    {"category": run.category, "status": "CANCELLED"},
                )
            session.commit()

    def _is_cancel_requested(self, execution_id: UUID) -> bool:
        with self._session_factory() as session:
            execution = session.get(TripSearchExecution, execution_id)
            return execution is None or execution.cancel_requested

    def _renew_lease(self, execution_id: UUID) -> None:
        with self._session_factory() as session:
            execution = session.get(TripSearchExecution, execution_id)
            if execution is not None and execution.lease_owner == self._worker_id:
                execution.lease_expires_at = utc_now() + timedelta(seconds=LEASE_SECONDS)
                execution.updated_at = utc_now()
                session.commit()

    def _aggregate_status(self, execution_id: UUID) -> str:
        with self._session_factory() as session:
            runs = (
                session.query(TripSearchAgentRun)
                .filter_by(execution_id=execution_id)
                .all()
            )
        if not runs or any(run.status not in TERMINAL_AGENT_STATES for run in runs):
            return "FAILED"
        failed = sum(run.status == "FAILED" for run in runs)
        verified = sum(run.status in {"COMPLETED", "NO_RESULTS"} for run in runs)
        if failed == 0:
            return "COMPLETED"
        return "PARTIAL_SUCCESS" if verified else "FAILED"

    def _finish_execution(self, execution_id: UUID, status: str) -> None:
        with self._session_factory() as session:
            execution = session.get(TripSearchExecution, execution_id)
            if (
                execution is None
                or execution.lease_owner != self._worker_id
                or execution.status in TERMINAL_EXECUTION_STATES
            ):
                return
            execution.status = status
            execution.error_code = "all_agents_failed" if status == "FAILED" else None
            execution.completed_at = utc_now()
            execution.updated_at = utc_now()
            execution.lease_owner = None
            execution.lease_expires_at = None
            self._append_event(
                session,
                execution_id,
                f"execution.{status.lower()}",
                {"status": status, "error_code": execution.error_code},
            )
            session.commit()

    def _fail_execution(self, execution_id: UUID, error_code: str) -> None:
        with self._session_factory() as session:
            execution = session.get(TripSearchExecution, execution_id)
            if (
                execution is None
                or execution.lease_owner != self._worker_id
                or execution.status in TERMINAL_EXECUTION_STATES
            ):
                return
            execution.status = "FAILED"
            execution.error_code = error_code
            execution.completed_at = utc_now()
            execution.updated_at = utc_now()
            execution.lease_owner = None
            execution.lease_expires_at = None
            self._append_event(
                session,
                execution_id,
                "execution.failed",
                {"status": "FAILED", "error_code": error_code},
            )
            session.commit()

    @staticmethod
    def _append_event(
        session: Session,
        execution_id: UUID,
        event_type: str,
        payload: dict[str, Any],
    ) -> None:
        session.add(
            TripSearchEvent(
                execution_id=execution_id,
                event_type=event_type,
                payload=payload,
            )
        )

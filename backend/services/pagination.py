from __future__ import annotations

import logging
import threading
import time
from dataclasses import dataclass, field
from datetime import timedelta
from typing import Any, Literal
from uuid import UUID, uuid4

from pydantic import BaseModel
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session, sessionmaker

from backend.models.base import utc_now
from backend.models.searches import SearchPaginationSession
from backend.search_schemas import NormalizedFlightResponse, NormalizedHotelResponse
from backend.services.hotel_service import HotelDiscoveryService, HotelSearchQuery

logger = logging.getLogger(__name__)
DEFAULT_FLIGHT_PAGE_SIZE = 5
DEFAULT_HOTEL_PAGE_SIZE = 8


class CategoryPagination(BaseModel):
    total_available: int
    returned: int
    has_more: bool
    next_cursor: int | None = None
    provider_has_more: bool = False


class PaginatedSearchResultsResponse(BaseModel):
    execution_id: str
    category: Literal["flights", "hotels"]
    items: list[NormalizedFlightResponse] | list[NormalizedHotelResponse]
    pagination: CategoryPagination
    provider_search_url: str | None = None


class PaginationContinuationError(RuntimeError):
    """Raised when fetching an additional provider page fails."""


@dataclass
class StreamEventRecord:
    id: int
    event_type: str
    payload: dict[str, Any]


@dataclass
class CachedSearchSession:
    execution_id: str
    user_id: str
    flights: list[NormalizedFlightResponse] = field(default_factory=list)
    hotels: list[NormalizedHotelResponse] = field(default_factory=list)
    hotel_query: HotelSearchQuery | None = None
    hotel_next_page_token: str | None = None
    hotel_provider_search_url: str | None = None
    created_at: float = field(default_factory=time.monotonic)
    stream_events: list[StreamEventRecord] = field(default_factory=list)
    stream_terminal: bool = False
    stream_condition: threading.Condition = field(default_factory=threading.Condition)


class SearchPaginationStore:
    """Thread-safe, user-owned pagination & SSE stream replay store with optional PostgreSQL persistence."""

    def __init__(
        self,
        *,
        ttl_seconds: int = 1800,
        max_sessions: int = 256,
        session_factory: sessionmaker[Session] | None = None,
    ) -> None:
        self._ttl_seconds = ttl_seconds
        self._max_sessions = max_sessions
        self._session_factory = session_factory
        self._lock = threading.Lock()
        self._sessions: dict[str, CachedSearchSession] = {}

    def create_session(
        self,
        *,
        user_id: str,
        flights: list[NormalizedFlightResponse],
        hotels: list[NormalizedHotelResponse],
        hotel_query: HotelSearchQuery | None = None,
        hotel_next_page_token: str | None = None,
        hotel_provider_search_url: str | None = None,
        execution_id: str | None = None,
        persist: bool = True,
    ) -> str:
        resolved_execution_id = execution_id or str(uuid4())
        session = CachedSearchSession(
            execution_id=resolved_execution_id,
            user_id=user_id,
            flights=list(flights),
            hotels=list(hotels),
            hotel_query=hotel_query,
            hotel_next_page_token=hotel_next_page_token,
            hotel_provider_search_url=hotel_provider_search_url,
        )
        with self._lock:
            self._prune_unlocked()
            if len(self._sessions) >= self._max_sessions:
                oldest_key = min(
                    self._sessions,
                    key=lambda key: self._sessions[key].created_at,
                )
                self._sessions.pop(oldest_key, None)
            self._sessions[resolved_execution_id] = session
        if persist:
            self._persist_session(session)
        return resolved_execution_id

    def update_session(
        self,
        *,
        execution_id: str,
        user_id: str,
        flights: list[NormalizedFlightResponse] | None = None,
        hotels: list[NormalizedHotelResponse] | None = None,
        hotel_query: HotelSearchQuery | None = None,
        hotel_next_page_token: str | None = None,
        hotel_provider_search_url: str | None = None,
        persist: bool = False,
    ) -> None:
        session = self._get_owned_session(execution_id, user_id)
        if session is None:
            return
        with self._lock:
            if flights is not None:
                session.flights = list(flights)
            if hotels is not None:
                session.hotels = list(hotels)
            if hotel_query is not None:
                session.hotel_query = hotel_query
            if hotel_next_page_token is not None:
                session.hotel_next_page_token = hotel_next_page_token
            if hotel_provider_search_url is not None:
                session.hotel_provider_search_url = hotel_provider_search_url
        if persist:
            self._persist_session(session)

    def append_stream_event(
        self,
        *,
        execution_id: str,
        user_id: str,
        event_type: str,
        payload: dict[str, Any],
        terminal: bool = False,
        notify: bool = True,
    ) -> StreamEventRecord | None:
        session = self._get_owned_session(execution_id, user_id)
        if session is None:
            return None
        with session.stream_condition:
            next_id = len(session.stream_events) + 1
            record = StreamEventRecord(id=next_id, event_type=event_type, payload=payload)
            session.stream_events.append(record)
            if terminal:
                session.stream_terminal = True
            if notify:
                session.stream_condition.notify_all()
            return record

    def mark_stream_terminal(self, *, execution_id: str, user_id: str) -> None:
        session = self._get_owned_session(execution_id, user_id)
        if session is None:
            return
        with session.stream_condition:
            session.stream_terminal = True
            session.stream_condition.notify_all()

    def wait_stream_events(
        self,
        *,
        execution_id: str,
        user_id: str,
        after_id: int,
        timeout_seconds: float = 15.0,
    ) -> tuple[list[StreamEventRecord], bool, bool]:
        session = self._get_owned_session(execution_id, user_id)
        if session is None:
            return [], True, False
        with session.stream_condition:
            pending = [ev for ev in session.stream_events if ev.id > after_id]
            if not pending and not session.stream_terminal:
                session.stream_condition.wait(timeout=timeout_seconds)
                pending = [ev for ev in session.stream_events if ev.id > after_id]
            return pending, session.stream_terminal, True

    def get_page(
        self,
        *,
        execution_id: str,
        user_id: str,
        category: Literal["flights", "hotels"],
        cursor: int,
        limit: int,
        hotel_service: HotelDiscoveryService | None = None,
    ) -> PaginatedSearchResultsResponse | None:
        session = self._get_owned_session(execution_id, user_id)
        if session is None:
            return None

        if category == "flights":
            with self._lock:
                total = len(session.flights)
                slice_items = list(session.flights[cursor : cursor + limit])
                next_pos = cursor + len(slice_items)
                has_more = next_pos < total
            return PaginatedSearchResultsResponse(
                execution_id=execution_id,
                category="flights",
                items=slice_items,
                pagination=CategoryPagination(
                    total_available=total,
                    returned=len(slice_items),
                    has_more=has_more,
                    next_cursor=next_pos if has_more else None,
                    provider_has_more=False,
                ),
            )

        # Hotels: serve already-retrieved results first; only fetch provider next_page_token if exhausted.
        while True:
            with self._lock:
                available = len(session.hotels)
                needed_end = cursor + limit
                token = session.hotel_next_page_token
                query = session.hotel_query
                if available >= needed_end or not token or query is None or hotel_service is None:
                    slice_items = list(session.hotels[cursor:needed_end])
                    next_pos = cursor + len(slice_items)
                    has_more = next_pos < available or bool(token)
                    return PaginatedSearchResultsResponse(
                        execution_id=execution_id,
                        category="hotels",
                        items=slice_items,
                        pagination=CategoryPagination(
                            total_available=available,
                            returned=len(slice_items),
                            has_more=has_more,
                            next_cursor=next_pos if has_more else None,
                            provider_has_more=bool(token),
                        ),
                        provider_search_url=session.hotel_provider_search_url,
                    )

            next_response = hotel_service.search(
                query.model_copy(update={"next_page_token": token})
            )
            if next_response.status == "error":
                raise PaginationContinuationError(next_response.message)

            with self._lock:
                if next_response.status != "success" or not next_response.normalized_results:
                    session.hotel_next_page_token = None
                else:
                    existing_keys = {
                        (item.name.casefold(), item.address.casefold() if item.address else None)
                        for item in session.hotels
                    }
                    added = 0
                    for item in next_response.normalized_results:
                        key = (item.name.casefold(), item.address.casefold() if item.address else None)
                        if key in existing_keys:
                            continue
                        existing_keys.add(key)
                        idx = len(session.hotels)
                        session.hotels.append(item.model_copy(update={"source_result_index": idx}))
                        added += 1
                    new_token = (
                        next_response.next_page_token
                        if next_response.next_page_token and next_response.next_page_token != token and added > 0
                        else None
                    )
                    session.hotel_next_page_token = new_token
                    session_snapshot = session
                self._persist_session(session_snapshot)

    def _get_owned_session(self, execution_id: str, user_id: str) -> CachedSearchSession | None:
        with self._lock:
            self._prune_unlocked()
            session = self._sessions.get(execution_id)
            if session is not None:
                return session if session.user_id == user_id else None

        loaded = self._load_session(execution_id, user_id)
        if loaded is None:
            return None
        with self._lock:
            existing = self._sessions.get(execution_id)
            if existing is not None:
                return existing if existing.user_id == user_id else None
            self._sessions[execution_id] = loaded
        return loaded

    def _persist_session(self, session: CachedSearchSession) -> None:
        if self._session_factory is None:
            return
        try:
            user_uuid = UUID(session.user_id)
        except ValueError:
            return
        expires_at = utc_now() + timedelta(seconds=self._ttl_seconds)
        flights_data = [item.model_dump(mode="json") for item in session.flights]
        hotels_data = [item.model_dump(mode="json") for item in session.hotels]
        hotel_query_data = session.hotel_query.model_dump(mode="json") if session.hotel_query else None
        with session.stream_condition:
            stream_events_data = [
                {"id": ev.id, "event_type": ev.event_type, "payload": ev.payload}
                for ev in session.stream_events
            ]
        try:
            with self._session_factory() as db:
                row = db.get(SearchPaginationSession, session.execution_id)
                if row is None:
                    db.add(
                        SearchPaginationSession(
                            execution_id=session.execution_id,
                            user_id=user_uuid,
                            flights=flights_data,
                            hotels=hotels_data,
                            hotel_query=hotel_query_data,
                            hotel_next_page_token=session.hotel_next_page_token,
                            hotel_provider_search_url=session.hotel_provider_search_url,
                            stream_events=stream_events_data,
                            expires_at=expires_at,
                        )
                    )
                else:
                    row.flights = flights_data
                    row.hotels = hotels_data
                    row.hotel_query = hotel_query_data
                    row.hotel_next_page_token = session.hotel_next_page_token
                    row.hotel_provider_search_url = session.hotel_provider_search_url
                    row.stream_events = stream_events_data
                    row.expires_at = expires_at
                db.commit()
        except SQLAlchemyError:
            logger.debug("Ignoring pagination persistence error.", exc_info=True)

    def _load_session(self, execution_id: str, user_id: str) -> CachedSearchSession | None:
        if self._session_factory is None:
            return None
        try:
            user_uuid = UUID(user_id)
        except ValueError:
            return None
        now = utc_now()
        try:
            with self._session_factory() as db:
                row = (
                    db.query(SearchPaginationSession)
                    .filter(
                        SearchPaginationSession.execution_id == execution_id,
                        SearchPaginationSession.user_id == user_uuid,
                        SearchPaginationSession.expires_at > now,
                    )
                    .one_or_none()
                )
                if row is None:
                    return None
                flights = [NormalizedFlightResponse.model_validate(item) for item in (row.flights or [])]
                hotels = [NormalizedHotelResponse.model_validate(item) for item in (row.hotels or [])]
                hotel_query = (
                    HotelSearchQuery.model_validate(row.hotel_query)
                    if isinstance(row.hotel_query, dict)
                    else None
                )
                remaining_ttl = max(1.0, (row.expires_at - now).total_seconds())
                created_at = time.monotonic() - max(0.0, self._ttl_seconds - remaining_ttl)
                loaded_events = [
                    StreamEventRecord(
                        id=int(ev["id"]),
                        event_type=str(ev["event_type"]),
                        payload=dict(ev.get("payload") or {}),
                    )
                    for ev in (getattr(row, "stream_events", None) or [])
                    if isinstance(ev, dict) and "id" in ev and "event_type" in ev
                ]
                return CachedSearchSession(
                    execution_id=row.execution_id,
                    user_id=str(row.user_id),
                    flights=flights,
                    hotels=hotels,
                    hotel_query=hotel_query,
                    hotel_next_page_token=row.hotel_next_page_token,
                    hotel_provider_search_url=row.hotel_provider_search_url,
                    created_at=created_at,
                    stream_events=loaded_events,
                    stream_terminal=True,
                )
        except SQLAlchemyError:
            logger.debug("Ignoring pagination load error.", exc_info=True)
            return None

    def _prune_unlocked(self) -> None:
        cutoff = time.monotonic() - self._ttl_seconds
        expired = [k for k, v in self._sessions.items() if v.created_at < cutoff]
        for key in expired:
            self._sessions.pop(key, None)

from __future__ import annotations

from datetime import datetime
from typing import Any
from uuid import UUID, uuid4

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    ForeignKey,
    Index,
    Integer,
    JSON,
    String,
    Text,
    UniqueConstraint,
    false,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column
from sqlalchemy.types import Uuid

from backend.models.base import Base, UTCDateTime, utc_now

FlexibleJSON = JSON().with_variant(JSONB, "postgresql")


class TripSearchExecution(Base):
    __tablename__ = "trip_search_executions"
    __table_args__ = (
        UniqueConstraint(
            "user_id",
            "idempotency_key_hash",
            name="uq_trip_search_execution_user_idempotency",
        ),
        Index("ix_trip_search_executions_status_lease", "status", "lease_expires_at"),
        Index("ix_trip_search_executions_user_created", "user_id", "created_at"),
    )

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    user_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
    )
    idempotency_key_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    request_fingerprint: Mapped[str] = mapped_column(String(64), nullable=False)
    request_data: Mapped[dict[str, Any]] = mapped_column(FlexibleJSON, nullable=False)
    status: Mapped[str] = mapped_column(
        String(32), nullable=False, default="PENDING", server_default="PENDING"
    )
    cancel_requested: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default=false()
    )
    lease_owner: Mapped[str | None] = mapped_column(String(64), nullable=True)
    lease_expires_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True)
    error_code: Mapped[str | None] = mapped_column(String(48), nullable=True)
    started_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True)
    completed_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        UTCDateTime(), nullable=False, default=utc_now, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        UTCDateTime(),
        nullable=False,
        default=utc_now,
        onupdate=utc_now,
        server_default=func.now(),
    )


class TripSearchAgentRun(Base):
    __tablename__ = "trip_search_agent_runs"
    __table_args__ = (
        UniqueConstraint(
            "execution_id",
            "category",
            name="uq_trip_search_agent_runs_execution_category",
        ),
        Index("ix_trip_search_agent_runs_execution_status", "execution_id", "status"),
    )

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    execution_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("trip_search_executions.id", ondelete="CASCADE"),
        nullable=False,
    )
    category: Mapped[str] = mapped_column(String(32), nullable=False)
    provider: Mapped[str] = mapped_column(String(48), nullable=False, default="serpapi")
    status: Mapped[str] = mapped_column(
        String(24), nullable=False, default="PENDING", server_default="PENDING"
    )
    result_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default="0")
    results: Mapped[list[dict[str, Any]]] = mapped_column(
        FlexibleJSON, nullable=False, default=list
    )
    provider_request_data: Mapped[dict[str, Any]] = mapped_column(
        FlexibleJSON, nullable=False, default=dict
    )
    answer: Mapped[str | None] = mapped_column(Text, nullable=True)
    error_code: Mapped[str | None] = mapped_column(String(48), nullable=True)
    error_message: Mapped[str | None] = mapped_column(String(240), nullable=True)
    started_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True)
    completed_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        UTCDateTime(), nullable=False, default=utc_now, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        UTCDateTime(),
        nullable=False,
        default=utc_now,
        onupdate=utc_now,
        server_default=func.now(),
    )


class TripSearchEvent(Base):
    __tablename__ = "trip_search_events"
    __table_args__ = (Index("ix_trip_search_events_execution_id", "execution_id", "id"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    execution_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("trip_search_executions.id", ondelete="CASCADE"),
        nullable=False,
    )
    event_type: Mapped[str] = mapped_column(String(48), nullable=False)
    payload: Mapped[dict[str, Any]] = mapped_column(FlexibleJSON, nullable=False, default=dict)
    created_at: Mapped[datetime] = mapped_column(
        UTCDateTime(), nullable=False, default=utc_now, server_default=func.now()
    )


class TripSearchComparison(Base):
    __tablename__ = "trip_search_comparisons"
    __table_args__ = (
        UniqueConstraint("execution_id", name="uq_trip_search_comparisons_execution"),
        CheckConstraint(
            "selected_flight_result_index IS NULL OR selected_flight_result_index >= 0",
            name="selected_flight_index_nonnegative",
        ),
        CheckConstraint(
            "selected_hotel_result_index IS NULL OR selected_hotel_result_index >= 0",
            name="selected_hotel_index_nonnegative",
        ),
        Index("ix_trip_search_comparisons_updated", "updated_at"),
    )

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    execution_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("trip_search_executions.id", ondelete="CASCADE"),
        nullable=False,
    )
    selected_flight_result_index: Mapped[int | None] = mapped_column(Integer, nullable=True)
    selected_hotel_result_index: Mapped[int | None] = mapped_column(Integer, nullable=True)
    target_currency: Mapped[str] = mapped_column(String(3), nullable=False)
    budget_assumptions: Mapped[dict[str, Any]] = mapped_column(
        FlexibleJSON, nullable=False, default=dict
    )
    budget_snapshot: Mapped[dict[str, Any]] = mapped_column(
        FlexibleJSON, nullable=False, default=dict
    )
    created_at: Mapped[datetime] = mapped_column(
        UTCDateTime(), nullable=False, default=utc_now, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        UTCDateTime(),
        nullable=False,
        default=utc_now,
        onupdate=utc_now,
        server_default=func.now(),
    )


class SearchPaginationSession(Base):
    __tablename__ = "search_pagination_sessions"
    __table_args__ = (
        Index("ix_search_pagination_sessions_user_expires", "user_id", "expires_at"),
        Index("ix_search_pagination_sessions_expires", "expires_at"),
    )

    execution_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    user_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
    )
    flights: Mapped[list[dict[str, Any]]] = mapped_column(
        FlexibleJSON, nullable=False, default=list
    )
    hotels: Mapped[list[dict[str, Any]]] = mapped_column(
        FlexibleJSON, nullable=False, default=list
    )
    hotel_query: Mapped[dict[str, Any] | None] = mapped_column(FlexibleJSON, nullable=True)
    hotel_next_page_token: Mapped[str | None] = mapped_column(Text, nullable=True)
    hotel_provider_search_url: Mapped[str | None] = mapped_column(Text, nullable=True)
    stream_events: Mapped[list[dict[str, Any]]] = mapped_column(
        FlexibleJSON, nullable=False, default=list
    )
    expires_at: Mapped[datetime] = mapped_column(UTCDateTime(), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        UTCDateTime(), nullable=False, default=utc_now, server_default=func.now()
    )


class SearchResultCache(Base):
    __tablename__ = "search_result_cache"
    __table_args__ = (
        Index("ix_search_result_cache_expires", "expires_at"),
        Index("ix_search_result_cache_ns_expires", "namespace", "expires_at"),
    )

    cache_key: Mapped[str] = mapped_column(String(96), primary_key=True)
    namespace: Mapped[str] = mapped_column(String(32), nullable=False)
    payload: Mapped[dict[str, Any]] = mapped_column(FlexibleJSON, nullable=False)
    observed_at: Mapped[datetime] = mapped_column(UTCDateTime(), nullable=False)
    expires_at: Mapped[datetime] = mapped_column(UTCDateTime(), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        UTCDateTime(), nullable=False, default=utc_now, server_default=func.now()
    )

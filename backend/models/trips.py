from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal
from typing import TYPE_CHECKING, Any
from uuid import UUID, uuid4

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Date,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    Integer,
    JSON,
    Numeric,
    String,
    UniqueConstraint,
    func,
    true,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship
from sqlalchemy.types import Uuid

from backend.models.base import Base, UTCDateTime, utc_now

if TYPE_CHECKING:
    from backend.models.users import User

FlexibleJSON = JSON().with_variant(JSONB, "postgresql")


class TravelPreference(Base):
    __tablename__ = "travel_preferences"

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    user_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        unique=True,
    )
    travel_styles: Mapped[list[str]] = mapped_column(FlexibleJSON, nullable=False, default=list)
    dietary_preferences: Mapped[list[str]] = mapped_column(
        FlexibleJSON, nullable=False, default=list
    )
    accessibility_needs: Mapped[list[str]] = mapped_column(
        FlexibleJSON, nullable=False, default=list
    )
    travel_interests: Mapped[list[str]] = mapped_column(
        FlexibleJSON, nullable=False, default=list
    )
    inferred_interests: Mapped[list[str]] = mapped_column(
        FlexibleJSON, nullable=False, default=list
    )
    saved_filters: Mapped[dict[str, Any]] = mapped_column(
        FlexibleJSON, nullable=False, default=dict
    )
    filter_prompt_enabled: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=True, server_default=true()
    )
    additional_preferences: Mapped[dict[str, Any]] = mapped_column(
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

    user: Mapped["User"] = relationship(back_populates="preferences")


class TravellerProfile(Base):
    __tablename__ = "traveller_profiles"
    __table_args__ = (
        CheckConstraint("age IS NULL OR (age >= 0 AND age <= 120)", name="age_range"),
        Index("ix_traveller_profiles_user_created", "user_id", "created_at"),
    )

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    user_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    full_name: Mapped[str] = mapped_column(String(160), nullable=False)
    date_of_birth: Mapped[date | None] = mapped_column(Date, nullable=True)
    age: Mapped[int | None] = mapped_column(Integer, nullable=True)
    gender: Mapped[str | None] = mapped_column(String(32), nullable=True)
    relationship_label: Mapped[str | None] = mapped_column(String(48), nullable=True)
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

    user: Mapped["User"] = relationship(back_populates="travellers")


class SavedTrip(Base):
    __tablename__ = "saved_trips"
    __table_args__ = (
        UniqueConstraint("id", "user_id", name="uq_saved_trips_id_user"),
        CheckConstraint("adults >= 1 AND adults <= 9", name="adults_range"),
        CheckConstraint("children >= 0 AND children <= 8", name="children_range"),
        CheckConstraint("rooms >= 1 AND rooms <= 8", name="rooms_range"),
        CheckConstraint("budget_amount IS NULL OR budget_amount > 0", name="budget_positive"),
        CheckConstraint(
            "(destination_latitude IS NULL AND destination_longitude IS NULL) OR "
            "(destination_latitude >= -90 AND destination_latitude <= 90 AND "
            "destination_longitude >= -180 AND destination_longitude <= 180)",
            name="destination_coordinates_valid",
        ),
        Index("ix_saved_trips_user_departure", "user_id", "departure_date"),
    )

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    user_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    title: Mapped[str] = mapped_column(String(160), nullable=False)
    origin: Mapped[str] = mapped_column(String(160), nullable=False)
    destination: Mapped[str] = mapped_column(String(160), nullable=False)
    departure_date: Mapped[date] = mapped_column(Date, nullable=False)
    return_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    trip_type: Mapped[str] = mapped_column(String(16), nullable=False)
    adults: Mapped[int] = mapped_column(nullable=False, default=1)
    children: Mapped[int] = mapped_column(nullable=False, default=0)
    rooms: Mapped[int] = mapped_column(nullable=False, default=1)
    budget_amount: Mapped[Decimal | None] = mapped_column(Numeric(12, 2), nullable=True)
    budget_currency: Mapped[str] = mapped_column(String(3), nullable=False, default="USD")
    destination_latitude: Mapped[Decimal | None] = mapped_column(
        Numeric(9, 6), nullable=True
    )
    destination_longitude: Mapped[Decimal | None] = mapped_column(
        Numeric(9, 6), nullable=True
    )
    request_data: Mapped[dict[str, Any]] = mapped_column(FlexibleJSON, nullable=False, default=dict)
    status: Mapped[str] = mapped_column(String(24), nullable=False, default="draft")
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

    user: Mapped["User"] = relationship(back_populates="saved_trips")
    search_history: Mapped[list["TravelSearchHistory"]] = relationship(
        back_populates="trip",
        cascade="all, delete-orphan",
        foreign_keys="TravelSearchHistory.trip_id",
    )
    itineraries: Mapped[list["SavedItinerary"]] = relationship(
        back_populates="trip",
        foreign_keys="SavedItinerary.trip_id",
    )
    comparison: Mapped["SavedTripComparison | None"] = relationship(
        back_populates="trip",
        cascade="all, delete-orphan",
        uselist=False,
    )


class SavedTripComparison(Base):
    __tablename__ = "saved_trip_comparisons"
    __table_args__ = (
        UniqueConstraint("saved_trip_id", name="uq_saved_trip_comparisons_trip"),
        ForeignKeyConstraint(
            ["saved_trip_id", "user_id"],
            ["saved_trips.id", "saved_trips.user_id"],
            name="fk_saved_trip_comparisons_trip_owner",
            ondelete="CASCADE",
        ),
        CheckConstraint("version >= 1", name="version_positive"),
        CheckConstraint("length(target_currency) = 3", name="currency_length"),
        Index("ix_saved_trip_comparisons_user_updated", "user_id", "updated_at"),
    )

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    saved_trip_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    user_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    source_execution_id: Mapped[UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("trip_search_executions.id", ondelete="SET NULL"),
        nullable=True,
    )
    selected_flight_result_index: Mapped[int | None] = mapped_column(Integer, nullable=True)
    selected_hotel_result_index: Mapped[int | None] = mapped_column(Integer, nullable=True)
    flight_result: Mapped[dict[str, Any] | None] = mapped_column(FlexibleJSON, nullable=True)
    hotel_result: Mapped[dict[str, Any] | None] = mapped_column(FlexibleJSON, nullable=True)
    flight_context: Mapped[dict[str, Any]] = mapped_column(FlexibleJSON, nullable=False, default=dict)
    hotel_context: Mapped[dict[str, Any]] = mapped_column(FlexibleJSON, nullable=False, default=dict)
    request_data: Mapped[dict[str, Any]] = mapped_column(FlexibleJSON, nullable=False, default=dict)
    target_currency: Mapped[str] = mapped_column(String(3), nullable=False)
    budget_assumptions: Mapped[dict[str, Any]] = mapped_column(
        FlexibleJSON, nullable=False, default=dict
    )
    budget_snapshot: Mapped[dict[str, Any]] = mapped_column(
        FlexibleJSON, nullable=False, default=dict
    )
    version: Mapped[int] = mapped_column(Integer, nullable=False, default=1, server_default="1")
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

    trip: Mapped[SavedTrip] = relationship(back_populates="comparison")


class TravelSearchHistory(Base):
    __tablename__ = "travel_search_history"
    __table_args__ = (
        ForeignKeyConstraint(
            ["trip_id", "user_id"],
            ["saved_trips.id", "saved_trips.user_id"],
            name="fk_search_history_trip_owner",
            ondelete="CASCADE",
        ),
        Index("ix_travel_search_history_user_created", "user_id", "created_at"),
        Index("ix_travel_search_history_trip_created", "trip_id", "created_at"),
    )

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    user_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    trip_id: Mapped[UUID | None] = mapped_column(Uuid(as_uuid=True), nullable=True)
    provider: Mapped[str] = mapped_column(String(48), nullable=False)
    category: Mapped[str] = mapped_column(String(32), nullable=False)
    request_fingerprint: Mapped[str] = mapped_column(String(64), nullable=False)
    status: Mapped[str] = mapped_column(String(24), nullable=False)
    result_count: Mapped[int] = mapped_column(nullable=False, default=0)
    error_code: Mapped[str | None] = mapped_column(String(48), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        UTCDateTime(), nullable=False, default=utc_now, server_default=func.now()
    )

    user: Mapped["User"] = relationship(back_populates="search_history")
    trip: Mapped[SavedTrip | None] = relationship(
        back_populates="search_history",
        foreign_keys=[trip_id],
    )


class SavedItinerary(Base):
    __tablename__ = "saved_itineraries"
    __table_args__ = (
        ForeignKeyConstraint(
            ["trip_id", "user_id"],
            ["saved_trips.id", "saved_trips.user_id"],
            name="fk_saved_itineraries_trip_owner",
            ondelete="CASCADE",
        ),
        CheckConstraint("version >= 1", name="version_positive"),
        Index("ix_saved_itineraries_user_updated", "user_id", "updated_at"),
    )

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    user_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    trip_id: Mapped[UUID | None] = mapped_column(Uuid(as_uuid=True), nullable=True)
    source_search_execution_id: Mapped[UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("trip_search_executions.id", ondelete="SET NULL"),
        nullable=True,
    )
    title: Mapped[str] = mapped_column(String(160), nullable=False)
    status: Mapped[str] = mapped_column(String(24), nullable=False, default="draft")
    version: Mapped[int] = mapped_column(Integer, nullable=False, default=1, server_default="1")
    itinerary_data: Mapped[dict[str, Any]] = mapped_column(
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

    user: Mapped["User"] = relationship(back_populates="itineraries")
    trip: Mapped[SavedTrip | None] = relationship(
        back_populates="itineraries",
        foreign_keys=[trip_id],
    )

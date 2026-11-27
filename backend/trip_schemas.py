from datetime import date, datetime
from decimal import Decimal
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from backend.budget_schemas import TripBudgetAssumptions, TripBudgetSnapshot
from backend.schemas import TripPlanningRequest


class SavedTripCreateRequest(TripPlanningRequest):
    title: str | None = Field(default=None, min_length=1, max_length=160)
    destination_latitude: Decimal | None = Field(default=None, ge=-90, le=90)
    destination_longitude: Decimal | None = Field(default=None, ge=-180, le=180)

    @field_validator("title")
    @classmethod
    def normalize_title(cls, value: str | None) -> str | None:
        if value is None:
            return None
        title = value.strip()
        if not title:
            raise ValueError("Trip title cannot be empty.")
        return title

    @model_validator(mode="after")
    def validate_destination_coordinates(self) -> "SavedTripCreateRequest":
        if (self.destination_latitude is None) != (self.destination_longitude is None):
            raise ValueError("Destination coordinates must include both latitude and longitude.")
        return self


class SavedTripUpdateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    title: str | None = Field(default=None, min_length=1, max_length=160)
    status: Literal["draft", "saved", "archived"] | None = None
    budget_amount: Decimal | None = Field(default=None, gt=0, max_digits=12, decimal_places=2)
    budget_currency: str | None = Field(default=None, pattern=r"^[A-Za-z]{3}$")


class SavedTripResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    title: str
    origin: str
    destination: str
    departure_date: date
    return_date: date | None
    trip_type: Literal["one_way", "round_trip"]
    adults: int
    children: int
    rooms: int
    budget_amount: Decimal | None
    budget_currency: str
    destination_latitude: Decimal | None
    destination_longitude: Decimal | None
    status: str
    created_at: datetime
    updated_at: datetime


class SearchHistoryResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    provider: str
    category: str
    status: str
    result_count: int
    created_at: datetime


class SavedTripComparisonUpdateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    execution_id: UUID
    expected_version: int = Field(ge=0)
    selected_flight_result_index: int | None
    selected_hotel_result_index: int | None
    target_currency: str = Field(pattern=r"^[A-Za-z]{3}$")
    budget_assumptions: TripBudgetAssumptions = Field(
        default_factory=TripBudgetAssumptions
    )

    @field_validator("selected_flight_result_index", "selected_hotel_result_index")
    @classmethod
    def validate_result_index(cls, value: int | None) -> int | None:
        if value is not None and value < 0:
            raise ValueError("Selected result indexes must be zero or greater.")
        return value

    @field_validator("target_currency")
    @classmethod
    def normalize_currency(cls, value: str) -> str:
        return value.upper()


class SavedTripComparisonResponse(BaseModel):
    id: UUID
    saved_trip_id: UUID
    source_execution_id: UUID | None
    source_search_available: bool
    historical_snapshot: bool
    selected_flight_result_index: int | None
    selected_hotel_result_index: int | None
    flight_result: dict[str, object] | None
    hotel_result: dict[str, object] | None
    flight_context: dict[str, object]
    hotel_context: dict[str, object]
    request_data: dict[str, object]
    target_currency: str
    budget_assumptions: TripBudgetAssumptions
    budget_snapshot: TripBudgetSnapshot
    version: int
    updated_at: datetime


class SavedTripDetailResponse(BaseModel):
    trip: SavedTripResponse
    comparison: SavedTripComparisonResponse | None

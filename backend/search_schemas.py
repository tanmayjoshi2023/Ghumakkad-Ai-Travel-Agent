from decimal import Decimal
from datetime import datetime
from typing import Annotated, Any, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from backend.budget_schemas import TripSearchComparisonResponse
from backend.schemas import TravelCategory, TripPlanningRequest

ExecutionStatus = Literal[
    "PENDING",
    "VALIDATING",
    "SEARCHING",
    "COMPLETED",
    "PARTIAL_SUCCESS",
    "FAILED",
    "CANCELLED",
]
AgentStatus = Literal[
    "PENDING",
    "RUNNING",
    "COMPLETED",
    "NO_RESULTS",
    "FAILED",
    "CANCELLED",
]


class TripSearchCreateRequest(TripPlanningRequest):
    pass


class NormalizedFlightSegmentResponse(BaseModel):
    airline: str | None = None
    flight_number: str | None = None
    departure_airport_name: str | None = None
    departure_airport_code: str | None = None
    departure_time: str | None = None
    arrival_airport_name: str | None = None
    arrival_airport_code: str | None = None
    arrival_time: str | None = None
    duration_minutes: int | None = None


class NormalizedFlightResponse(BaseModel):
    kind: Literal["flight"] = "flight"
    airline: str | None = None
    airline_logo: str | None = None
    flight_number: str | None = None
    departure_time: str | None = None
    arrival_time: str | None = None
    duration_minutes: int | None = None
    stops: int | None = None
    fare: Decimal | None = None
    currency: str | None = None
    currency_source: Literal["provider_result", "search_request"] | None = None
    segments: list[NormalizedFlightSegmentResponse] = Field(default_factory=list)
    baggage_information: list[str] = Field(default_factory=list)
    booking_url: str | None = None
    provider: str
    observed_at: datetime | None = None
    source_result_index: int


class NormalizedHotelResponse(BaseModel):
    kind: Literal["hotel"] = "hotel"
    name: str
    address: str | None = None
    rating: Decimal | None = None
    review_count: int | None = None
    nightly_price: Decimal | None = None
    nightly_price_label: str | None = None
    nightly_price_before_taxes: Decimal | None = None
    total_stay_price: Decimal | None = None
    total_stay_price_label: str | None = None
    total_stay_price_before_taxes: Decimal | None = None
    currency: str | None = None
    currency_source: Literal["provider_result", "search_request"] | None = None
    image_urls: list[str] = Field(default_factory=list)
    amenities: list[str] = Field(default_factory=list)
    cancellation_policy: str | None = None
    free_cancellation: bool | None = None
    hotel_class: str | None = None
    check_in_time: str | None = None
    check_out_time: str | None = None
    booking_url: str | None = None
    provider_url: str | None = None
    booking_url_kind: Literal["direct_hotel", "provider_search"] | None = None
    latitude: Decimal | None = None
    longitude: Decimal | None = None
    provider: str
    observed_at: datetime | None = None
    source_result_index: int


NormalizedTripSearchResult = Annotated[
    NormalizedFlightResponse | NormalizedHotelResponse,
    Field(discriminator="kind"),
]


class TripSearchAgentResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    category: TravelCategory
    provider: str
    status: AgentStatus
    result_count: int
    results: list[dict[str, Any]]
    provider_request_data: dict[str, Any] = Field(default_factory=dict)
    normalized_results: list[NormalizedTripSearchResult] = Field(default_factory=list)
    answer: str | None
    error_code: str | None
    error_message: str | None
    started_at: datetime | None
    completed_at: datetime | None


class TripSearchExecutionResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    status: ExecutionStatus
    cancel_requested: bool
    error_code: str | None
    created_at: datetime
    started_at: datetime | None
    completed_at: datetime | None
    agents: list[TripSearchAgentResponse]
    comparison: TripSearchComparisonResponse | None = None


class TripSearchEventResponse(BaseModel):
    id: int
    event_type: str
    payload: dict[str, Any]
    created_at: datetime

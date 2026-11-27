import re
from decimal import Decimal
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator

from backend.currency import CurrencyConversion


class BudgetEstimateInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    amount: Decimal = Field(ge=0, max_digits=12, decimal_places=2)
    currency: str

    @field_validator("currency")
    @classmethod
    def validate_currency(cls, value: str) -> str:
        currency = value.strip().upper()
        if not re.fullmatch(r"[A-Z]{3}", currency):
            raise ValueError("Currency must be a three-letter ISO code.")
        return currency


class TripBudgetAssumptions(BaseModel):
    model_config = ConfigDict(extra="forbid")

    food_per_person_per_day: BudgetEstimateInput | None = None
    local_transport_per_person_per_day: BudgetEstimateInput | None = None
    activities_per_person_per_trip: BudgetEstimateInput | None = None
    trip_days: int | None = Field(default=None, ge=1, le=365)


class TripSearchComparisonUpdateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    selected_flight_result_index: int | None
    selected_hotel_result_index: int | None
    target_currency: str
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
    def validate_target_currency(cls, value: str) -> str:
        currency = value.strip().upper()
        if not re.fullmatch(r"[A-Z]{3}", currency):
            raise ValueError("Target currency must be a three-letter ISO code.")
        return currency


BudgetLineStatus = Literal[
    "quoted",
    "estimated",
    "included",
    "not_supplied",
    "not_selected",
    "not_requested",
    "not_calculable",
    "conversion_unavailable",
]


class TripBudgetLineItem(BaseModel):
    category: Literal[
        "transport",
        "accommodation",
        "food",
        "local_transport",
        "activities",
        "taxes_and_fees",
    ]
    status: BudgetLineStatus
    source_kind: Literal["provider_quote", "user_estimate", "provider_component"] | None
    original_amount: Decimal | None = None
    original_currency: str | None = None
    unit_amount: Decimal | None = None
    quantity: Decimal | None = None
    amount_in_target_currency: Decimal | None = None
    target_currency: str
    price_basis: str | None = None
    included_in_parent: bool = False
    conversion: CurrencyConversion | None = None
    note: str | None = None


class TripBudgetSnapshot(BaseModel):
    status: Literal["complete", "partial", "unavailable"]
    target_currency: str
    line_items: list[TripBudgetLineItem]
    traveler_count: int
    trip_days: int | None
    hotel_nights: int | None
    known_subtotal: Decimal | None
    total_estimated_cost: Decimal | None
    per_person_estimated_cost: Decimal | None
    budget_amount: Decimal | None
    budget_currency: str
    budget_amount_in_target_currency: Decimal | None
    budget_conversion: CurrencyConversion | None
    budget_remaining: Decimal | None
    assumptions: list[str]
    warnings: list[str]
    calculation_trace: list[str] = Field(default_factory=list)


class TripSearchComparisonResponse(BaseModel):
    id: UUID
    execution_id: UUID
    selected_flight_result_index: int | None
    selected_hotel_result_index: int | None
    target_currency: str
    budget_assumptions: TripBudgetAssumptions
    budget_snapshot: TripBudgetSnapshot

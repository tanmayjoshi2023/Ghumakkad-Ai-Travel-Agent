import re
from datetime import date, datetime
from decimal import Decimal
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

TravelCategory = Literal['flights', 'hotels']
TravelStyle = Literal[
    'budget',
    'luxury',
    'family',
    'solo',
    'business',
    'adventure',
    'history',
    'food',
]
TravelClass = Literal['economy', 'premium_economy', 'business', 'first']


class TripPlanningRequest(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra='forbid')

    origin: str = Field(min_length=2, max_length=160)
    destination: str = Field(min_length=2, max_length=160)
    departure_date: date
    return_date: date | None = None
    trip_type: Literal['one_way', 'round_trip'] = 'round_trip'
    adults: int = Field(default=1, ge=1, le=9)
    children: int = Field(default=0, ge=0, le=8)
    rooms: int = Field(default=1, ge=1, le=8)
    travel_class: TravelClass = 'economy'
    budget_amount: Decimal | None = Field(default=None, gt=0, max_digits=12, decimal_places=2)
    budget_currency: str = 'USD'
    requested_categories: list[TravelCategory] = Field(
        default_factory=lambda: ['flights', 'hotels'],
        min_length=1,
        max_length=2,
    )
    travel_styles: list[TravelStyle] = Field(default_factory=list, max_length=8)
    additional_instructions: str = Field(default='', max_length=1500)
    departure_airport_override: str | None = Field(default=None, pattern=r'^[A-Za-z]{3}$')
    destination_airport_override: str | None = Field(default=None, pattern=r'^[A-Za-z]{3}$')

    @field_validator('departure_airport_override', 'destination_airport_override')
    @classmethod
    def normalize_airport_override(cls, value: str | None) -> str | None:
        return value.strip().upper() if value else None

    @field_validator('origin', 'destination')
    @classmethod
    def validate_locations(cls, value: str) -> str:
        location = value.strip()
        if not location:
            raise ValueError('Origin and destination are required.')
        return location

    @field_validator('departure_date', 'return_date')
    @classmethod
    def validate_dates_not_in_past(cls, value: date | None) -> date | None:
        if value is not None and value < date.today():
            raise ValueError('Travel dates must be today or later.')
        return value

    @field_validator('budget_currency')
    @classmethod
    def validate_currency(cls, value: str) -> str:
        currency = value.strip().upper()
        if not re.fullmatch(r'[A-Z]{3}', currency):
            raise ValueError('Budget currency must be a three-letter ISO currency code.')
        return currency

    @field_validator('requested_categories')
    @classmethod
    def validate_unique_categories(cls, value: list[TravelCategory]) -> list[TravelCategory]:
        if len(set(value)) != len(value):
            raise ValueError('Requested categories must be unique.')
        return value

    @field_validator('travel_styles')
    @classmethod
    def validate_unique_styles(cls, value: list[TravelStyle]) -> list[TravelStyle]:
        if len(set(value)) != len(value):
            raise ValueError('Travel styles must be unique.')
        return value

    @model_validator(mode='after')
    def validate_trip_dates(self) -> 'TripPlanningRequest':
        if self.origin.casefold() == self.destination.casefold():
            raise ValueError('Origin and destination must be different.')
        if self.trip_type == 'round_trip' and self.return_date is None:
            raise ValueError('A return date is required for a round trip.')
        if self.trip_type == 'one_way' and self.return_date is not None:
            raise ValueError('A one-way trip cannot have a return date.')
        if self.return_date is not None and self.return_date < self.departure_date:
            raise ValueError('Return date must be on or after departure date.')
        return self


class SearchOutcome(BaseModel):
    category: TravelCategory
    provider: Literal['serpapi'] = 'serpapi'
    status: Literal['success', 'no_results', 'error']
    result_count: int = Field(ge=0)
    results: list[dict[str, Any]] = Field(default_factory=list)
    provider_context: dict[str, Any] = Field(default_factory=dict)
    error: str | None = None


class TripPlanningResponse(BaseModel):
    answer: str
    search_outcomes: list[SearchOutcome] = Field(default_factory=list)
    generated_at: datetime

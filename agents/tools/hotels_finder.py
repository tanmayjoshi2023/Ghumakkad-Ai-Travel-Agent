import re
from datetime import date
from typing import Optional

from langchain_core.tools import tool
from pydantic import BaseModel, Field, field_validator, model_validator

from agents.tools.serpapi_client import SearchConfigurationError, SearchError, search_serpapi


class HotelsInput(BaseModel):
    q: str = Field(description='Location of the hotel')
    check_in_date: str = Field(description='Check-in date in YYYY-MM-DD format.')
    check_out_date: str = Field(description='Check-out date in YYYY-MM-DD format.')
    sort_by: int = Field(default=8, description='SerpApi sort option: 3 lowest price, 8 highest rating, 13 most reviewed.')
    adults: int = Field(default=1, ge=1, le=9)
    children: int = Field(default=0, ge=0, le=8)
    rooms: int = Field(default=1, ge=1, le=8)
    currency: str = Field(default="USD", description="Three-letter currency code for rates.")
    hotel_class: Optional[str] = Field(
        default=None, description='Optional comma-separated hotel classes from 2, 3, 4, and 5.')

    @field_validator('q')
    @classmethod
    def validate_location(cls, value: str) -> str:
        location = value.strip()
        if not location:
            raise ValueError('A hotel location is required.')
        return location

    @field_validator('check_in_date', 'check_out_date')
    @classmethod
    def validate_stay_date(cls, value: str) -> str:
        if not re.fullmatch(r'\d{4}-\d{2}-\d{2}', value):
            raise ValueError('Dates must use YYYY-MM-DD format.')
        try:
            stay_date = date.fromisoformat(value)
        except (TypeError, ValueError) as error:
            raise ValueError('Dates must use YYYY-MM-DD format.') from error
        if stay_date < date.today():
            raise ValueError('Hotel dates must be today or later.')
        return stay_date.isoformat()

    @field_validator('sort_by')
    @classmethod
    def validate_sort_by(cls, value: int) -> int:
        if value not in {3, 8, 13}:
            raise ValueError('sort_by must be 3, 8, or 13.')
        return value

    @field_validator("currency")
    @classmethod
    def validate_currency(cls, value: str) -> str:
        currency = value.strip().upper()
        if not re.fullmatch(r"[A-Z]{3}", currency):
            raise ValueError("Currency must be a three-letter ISO code.")
        return currency

    @field_validator('hotel_class')
    @classmethod
    def validate_hotel_class(cls, value: Optional[str]) -> Optional[str]:
        if value is None:
            return None
        classes = [hotel_class.strip() for hotel_class in value.split(',')]
        if any(hotel_class not in {'2', '3', '4', '5'} for hotel_class in classes):
            raise ValueError('hotel_class may contain only 2, 3, 4, and 5.')
        return ','.join(dict.fromkeys(classes))

    @model_validator(mode='after')
    def validate_stay(self) -> 'HotelsInput':
        if self.check_out_date <= self.check_in_date:
            raise ValueError('Check-out must be after check-in.')
        return self


class HotelsInputSchema(BaseModel):
    params: HotelsInput


@tool(args_schema=HotelsInputSchema)
def hotels_finder(params: HotelsInput):
    """Find hotels using the Google Hotels engine."""
    search_params = {
        'engine': 'google_hotels',
        'hl': 'en',
        'gl': 'us',
        'q': params.q,
        'check_in_date': params.check_in_date,
        'check_out_date': params.check_out_date,
        'currency': params.currency,
        'adults': params.adults,
        'children': params.children,
        'rooms': params.rooms,
        'sort_by': params.sort_by,
    }
    if params.hotel_class:
        search_params['hotel_class'] = params.hotel_class

    try:
        search_results = search_serpapi(search_params)
    except SearchConfigurationError as error:
        return {'error': f'Hotel search unavailable: {error}'}
    except SearchError as error:
        return {'error': f'Hotel search failed: {error}'}

    properties = search_results.get('properties') or []
    results = properties[:24]
    return {
        'results': results,
        'count': len(results),
        'request_context': {
            "currency": params.currency,
            "adults": params.adults,
            "children": params.children,
            "rooms": params.rooms,
            "check_in_date": params.check_in_date,
            "check_out_date": params.check_out_date,
        },
    }

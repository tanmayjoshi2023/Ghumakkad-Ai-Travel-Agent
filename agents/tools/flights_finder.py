import re
from datetime import date
from typing import Optional

from langchain_core.tools import tool
from pydantic import BaseModel, Field, field_validator, model_validator

from agents.tools.serpapi_client import SearchConfigurationError, SearchError, search_serpapi


class FlightsInput(BaseModel):
    departure_airport: str = Field(description='Three-letter IATA airport code, such as SFO.')
    arrival_airport: str = Field(description='Three-letter IATA airport code, such as JFK.')
    outbound_date: str = Field(description='Departure date in YYYY-MM-DD format.')
    return_date: Optional[str] = Field(default=None, description='Optional return date in YYYY-MM-DD format.')
    adults: int = Field(default=1, ge=1, le=9)
    children: int = Field(default=0, ge=0, le=8)
    currency: str = Field(default="USD", description="Three-letter currency code for fares.")
    infants_in_seat: int = Field(default=0, ge=0, le=8)
    infants_on_lap: int = Field(default=0, ge=0, le=8)

    @field_validator('departure_airport', 'arrival_airport')
    @classmethod
    def validate_airport_code(cls, value: str) -> str:
        airport_code = value.strip().upper()
        if not re.fullmatch(r'[A-Z]{3}', airport_code):
            raise ValueError('Airport codes must be three letters.')
        return airport_code

    @field_validator("currency")
    @classmethod
    def validate_currency(cls, value: str) -> str:
        currency = value.strip().upper()
        if not re.fullmatch(r"[A-Z]{3}", currency):
            raise ValueError("Currency must be a three-letter ISO code.")
        return currency

    @field_validator('outbound_date', 'return_date')
    @classmethod
    def validate_travel_date(cls, value: Optional[str]) -> Optional[str]:
        if value is None:
            return None
        if not re.fullmatch(r'\d{4}-\d{2}-\d{2}', value):
            raise ValueError('Dates must use YYYY-MM-DD format.')
        try:
            travel_date = date.fromisoformat(value)
        except (TypeError, ValueError) as error:
            raise ValueError('Dates must use YYYY-MM-DD format.') from error
        if travel_date < date.today():
            raise ValueError('Travel dates must be today or later.')
        return travel_date.isoformat()

    @model_validator(mode='after')
    def validate_trip(self) -> 'FlightsInput':
        if self.return_date and self.return_date < self.outbound_date:
            raise ValueError('The return date must be on or after the outbound date.')
        if self.infants_in_seat + self.infants_on_lap > self.adults:
            raise ValueError('The number of infants cannot exceed the number of adults.')
        return self


class FlightsInputSchema(BaseModel):
    params: FlightsInput


@tool(args_schema=FlightsInputSchema)
def flights_finder(params: FlightsInput):
    '''
    Find flights using the Google Flights engine.

    Returns:
        dict: Flight search results.
    '''

    search_params = {
        'engine': 'google_flights',
        'hl': 'en',
        'gl': 'us',
        'departure_id': params.departure_airport,
        'arrival_id': params.arrival_airport,
        'outbound_date': params.outbound_date,
        'type': 1 if params.return_date else 2,
        'currency': params.currency,
        'adults': params.adults,
        'infants_in_seat': params.infants_in_seat,
        'stops': '1',
        'infants_on_lap': params.infants_on_lap,
        'children': params.children
    }
    if params.return_date:
        search_params['return_date'] = params.return_date

    try:
        search_results = search_serpapi(search_params)
    except SearchConfigurationError as error:
        return {'error': f'Flight search unavailable: {error}'}
    except SearchError as error:
        return {'error': f'Flight search failed: {error}'}

    results = [* (search_results.get('best_flights') or []), * (search_results.get('other_flights') or [])]
    return {
        'results': results[:20],
        'count': len(results[:20]),
        'request_context': {
            "currency": params.currency,
            "adults": params.adults,
            "children": params.children,
            "infants_in_seat": params.infants_in_seat,
            "infants_on_lap": params.infants_on_lap,
            "outbound_date": params.outbound_date,
            "return_date": params.return_date,
        },
    }

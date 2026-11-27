from datetime import datetime
from decimal import Decimal
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator


class LocationSearchRequest(BaseModel):
    query: str = Field(min_length=3, max_length=200)
    limit: int = Field(default=5, ge=1, le=10)

    @field_validator("query")
    @classmethod
    def trim_query(cls, value: str) -> str:
        value = value.strip()
        if len(value) < 3:
            raise ValueError("Search query must contain at least 3 characters.")
        return value


class LocationCreateRequest(BaseModel):
    label: str = Field(default="Home", min_length=1, max_length=80)
    country: str = Field(min_length=1, max_length=100)
    country_code: str = Field(min_length=2, max_length=2, pattern=r"^[A-Za-z]{2}$")
    state: str | None = Field(default=None, max_length=100)
    district: str | None = Field(default=None, max_length=100)
    city: str | None = Field(default=None, max_length=100)
    locality: str | None = Field(default=None, max_length=160)
    postal_code: str | None = Field(default=None, max_length=24)
    latitude: Decimal | None = Field(default=None, ge=-90, le=90)
    longitude: Decimal | None = Field(default=None, ge=-180, le=180)
    source: Literal["manual", "geocoding", "browser_geolocation"] = "manual"
    coordinates_storage_consent: bool = False

    @model_validator(mode="after")
    def validate_coordinates_and_consent(self):
        if not self.label or not self.country:
            raise ValueError("Label and country cannot be empty.")
        if (self.latitude is None) != (self.longitude is None):
            raise ValueError("Latitude and longitude must be provided together.")
        if self.latitude is not None and not self.coordinates_storage_consent:
            raise ValueError("Explicit consent is required to store coordinates.")
        if self.source == "browser_geolocation" and self.latitude is None:
            raise ValueError("Browser geolocation requires coordinates and explicit consent.")
        return self

    @field_validator("country_code")
    @classmethod
    def normalize_country_code(cls, value: str) -> str:
        return value.upper()

    @field_validator("label", "country", "state", "district", "city", "locality", "postal_code")
    @classmethod
    def trim_location_text(cls, value: str | None) -> str | None:
        return value.strip() if value is not None else None


class LocationUpdateRequest(BaseModel):
    label: str | None = Field(default=None, min_length=1, max_length=80)
    country: str | None = Field(default=None, min_length=1, max_length=100)
    country_code: str | None = Field(
        default=None, min_length=2, max_length=2, pattern=r"^[A-Za-z]{2}$"
    )
    state: str | None = Field(default=None, max_length=100)
    district: str | None = Field(default=None, max_length=100)
    city: str | None = Field(default=None, max_length=100)
    locality: str | None = Field(default=None, max_length=160)
    postal_code: str | None = Field(default=None, max_length=24)
    latitude: Decimal | None = Field(default=None, ge=-90, le=90)
    longitude: Decimal | None = Field(default=None, ge=-180, le=180)
    coordinates_storage_consent: bool = False

    @field_validator("country_code")
    @classmethod
    def normalize_country_code(cls, value: str | None) -> str | None:
        return value.upper() if value is not None else None

    @field_validator("label", "country", "state", "district", "city", "locality", "postal_code")
    @classmethod
    def trim_location_text(cls, value: str | None) -> str | None:
        return value.strip() if value is not None else None

    @model_validator(mode="after")
    def reject_null_required_fields(self):
        for field in ("label", "country", "country_code"):
            if field in self.model_fields_set:
                value = getattr(self, field)
                if value is None or not value:
                    raise ValueError(f"{field} cannot be empty or null.")
        return self

    @model_validator(mode="after")
    def require_consent_for_coordinates(self):
        if (
            self.latitude is not None or self.longitude is not None
        ) and not self.coordinates_storage_consent:
            raise ValueError("Explicit consent is required to store coordinates.")
        return self


class LocationResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    label: str
    country: str
    country_code: str
    state: str | None
    district: str | None
    city: str | None
    locality: str | None
    postal_code: str | None
    latitude: Decimal | None
    longitude: Decimal | None
    source: str
    coordinates_consented_at: datetime | None
    created_at: datetime
    updated_at: datetime


class ProfileUpdateRequest(BaseModel):
    full_name: str | None = Field(default=None, min_length=1, max_length=160)
    preferred_currency: str | None = Field(default=None, pattern=r"^[A-Za-z]{3}$")
    preferred_departure_airport: str | None = Field(default=None, pattern=r"^[A-Za-z]{3}$")
    country_code: str | None = Field(default=None, pattern=r"^[A-Za-z]{2}$")
    theme_preference: Literal["light", "dark", "system"] | None = None
    locale: str | None = Field(default=None, min_length=2, max_length=16)
    timezone_name: str | None = Field(default=None, min_length=1, max_length=64)

    @field_validator("preferred_departure_airport", "country_code")
    @classmethod
    def uppercase_profile_code(cls, value: str | None) -> str | None:
        return value.upper() if value is not None else None

    @field_validator("full_name")
    @classmethod
    def normalize_full_name(cls, value: str | None) -> str | None:
        if value is None:
            return None
        value = value.strip()
        if not value:
            raise ValueError("Name cannot be empty.")
        return value

    @model_validator(mode="after")
    def require_at_least_one_field(self):
        if not self.model_fields_set:
            raise ValueError("At least one profile field must be provided.")
        return self


class ProfileResponse(BaseModel):
    id: UUID
    full_name: str
    email: str
    preferred_currency: str
    resolved_currency: str | None = None
    currency_source: str | None = None
    currency_selection_required: bool = False
    currency_overridden: bool = False
    preferred_departure_airport: str | None = None
    country_code: str | None = None
    theme_preference: str = "light"
    locale: str
    timezone_name: str
    default_location: LocationResponse | None


class LocationSuggestion(BaseModel):
    id: str
    label: str
    country: str
    country_code: str
    state: str | None = None
    district: str | None = None
    city: str | None = None
    locality: str | None = None
    postal_code: str | None = None
    latitude: Decimal
    longitude: Decimal
    provider: str = "Geoapify"
    attribution_url: str = "https://www.geoapify.com/"


class LocationSearchResponse(BaseModel):
    results: list[LocationSuggestion]
    attribution: str = "Geoapify"

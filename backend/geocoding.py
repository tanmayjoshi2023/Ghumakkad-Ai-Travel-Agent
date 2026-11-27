import time
from decimal import Decimal, InvalidOperation
from typing import Protocol
from urllib.parse import urlencode
from urllib.request import urlopen

from agents.observability import record_api_call
from backend.location_schemas import LocationSuggestion
from backend.performance import (
    ProviderRequestError,
    env_float,
    fetch_json_with_pool,
)

GEOAPIFY_AUTOCOMPLETE_URL = "https://api.geoapify.com/v1/geocode/autocomplete"
_STDLIB_URLOPEN = urlopen
MAX_GEOAPIFY_ATTEMPTS = 2
GEOAPIFY_RETRY_BACKOFF_SECONDS = 0.25


class GeocodingConfigurationError(RuntimeError):
    pass


class GeocodingProviderError(RuntimeError):
    def __init__(self, message: str, status_code: int | None = None) -> None:
        super().__init__(message)
        self.status_code = status_code


class Geocoder(Protocol):
    def search(self, query: str, limit: int) -> list[LocationSuggestion]: ...


class GeoapifyGeocoder:
    def __init__(self, api_key: str | None) -> None:
        self.api_key = api_key

    def search(self, query: str, limit: int) -> list[LocationSuggestion]:
        return self.search_with_status(query, limit)[0]

    def search_with_status(
        self,
        query: str,
        limit: int,
    ) -> tuple[list[LocationSuggestion], int | None]:
        if not self.api_key:
            raise GeocodingConfigurationError("Geoapify API key is not configured.")
        params = urlencode(
            {
                "text": query,
                "format": "json",
                "limit": limit,
                "apiKey": self.api_key,
            }
        )
        connect_timeout = env_float("GEOAPIFY_CONNECT_TIMEOUT_SECONDS", 2.5, minimum=0.5, maximum=10.0)
        read_timeout = env_float("GEOAPIFY_READ_TIMEOUT_SECONDS", 5.0, minimum=1.0, maximum=20.0)
        started_at = time.monotonic()
        try:
            payload, status_code = fetch_json_with_pool(
                provider="geoapify",
                url=f"{GEOAPIFY_AUTOCOMPLETE_URL}?{params}",
                headers={"User-Agent": "AI-Travel-Agent/0.1"},
                connect_timeout=connect_timeout,
                read_timeout=read_timeout,
                max_attempts=MAX_GEOAPIFY_ATTEMPTS,
                retry_backoff_seconds=GEOAPIFY_RETRY_BACKOFF_SECONDS,
                error_message="Location search is temporarily unavailable.",
                custom_urlopen=urlopen if urlopen is not _STDLIB_URLOPEN else None,
            )
        except ProviderRequestError as error:
            raise GeocodingProviderError(
                "Location search is temporarily unavailable.",
                status_code=error.status_code,
            ) from None

        results = payload.get("results") if isinstance(payload, dict) else None
        if not isinstance(results, list):
            record_api_call(
                "geoapify",
                success=False,
                duration_seconds=time.monotonic() - started_at,
                status_code=status_code,
            )
            raise GeocodingProviderError(
                "Location provider returned an invalid response.",
                status_code=status_code,
            )
        record_api_call(
            "geoapify",
            success=True,
            duration_seconds=time.monotonic() - started_at,
            status_code=status_code,
        )

        suggestions: list[LocationSuggestion] = []
        for index, result in enumerate(results[:limit]):
            suggestion = self._normalize_result(result, index)
            if suggestion is not None:
                suggestions.append(suggestion)
        return suggestions, status_code

    @staticmethod
    def _normalize_result(result: object, index: int) -> LocationSuggestion | None:
        if not isinstance(result, dict):
            return None
        country = result.get("country")
        country_code = result.get("country_code")
        label = result.get("formatted") or result.get("name")
        if not all(
            isinstance(value, str) and value.strip() for value in (country, country_code, label)
        ):
            return None
        if len(country_code) != 2:
            return None
        try:
            latitude = Decimal(str(result["lat"]))
            longitude = Decimal(str(result["lon"]))
        except (KeyError, InvalidOperation, TypeError, ValueError):
            return None
        if not -90 <= latitude <= 90 or not -180 <= longitude <= 180:
            return None

        place_id = result.get("place_id")
        suggestion_id = (
            place_id
            if isinstance(place_id, str) and place_id
            else f"{latitude}:{longitude}:{index}"
        )
        return LocationSuggestion(
            id=suggestion_id,
            label=label.strip(),
            country=country.strip(),
            country_code=country_code.upper(),
            state=_optional_text(result.get("state")),
            district=_optional_text(result.get("district") or result.get("county")),
            city=_optional_text(result.get("city") or result.get("town") or result.get("village")),
            locality=_optional_text(
                result.get("suburb") or result.get("neighbourhood") or result.get("quarter")
            ),
            postal_code=_optional_text(result.get("postcode")),
            latitude=latitude,
            longitude=longitude,
        )


def _optional_text(value: object) -> str | None:
    return value.strip() if isinstance(value, str) and value.strip() else None

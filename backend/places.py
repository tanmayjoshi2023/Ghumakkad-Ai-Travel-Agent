import logging
import time
from decimal import Decimal, InvalidOperation
from typing import Any, Literal, Protocol
from urllib.parse import urlencode, urlsplit
from urllib.request import urlopen

from pydantic import BaseModel, Field

from agents.observability import record_api_call
from agents.tools.serpapi_client import SearchConfigurationError, SearchError, search_serpapi
from backend.performance import (
    ProviderRequestError,
    env_float,
    fetch_json_with_pool,
)

logger = logging.getLogger(__name__)
GEOAPIFY_PLACES_URL = "https://api.geoapify.com/v2/places"
GEOAPIFY_ATTRIBUTION_URL = "https://www.geoapify.com/"
PLACES_TIMEOUT_SECONDS = 8
_STDLIB_URLOPEN = urlopen
MAX_PLACES_ATTEMPTS = 2
PLACES_RETRY_BACKOFF_SECONDS = 0.25
PlaceKind = Literal["restaurant", "attraction", "cafe", "hotel"]


class PlaceResult(BaseModel):
    kind: PlaceKind
    provider: Literal["geoapify", "serpapi_local"] = "geoapify"
    provider_place_id: str | None = None
    name: str
    cuisine: str | None = None
    address: str | None = None
    latitude: Decimal | None = None
    longitude: Decimal | None = None
    rating: Decimal | None = None
    review_count: int | None = None
    rating_source: str | None = None
    price_category: str | None = None
    opening_hours: str | None = None
    distance_meters: Decimal | None = None
    website: str | None = None
    booking_url: str | None = None
    image_url: str | None = None
    provider_categories: list[str] = Field(default_factory=list)


class PlacesSearchResponse(BaseModel):
    status: Literal["available", "unavailable", "error"]
    kind: PlaceKind
    provider: str | None
    results: list[PlaceResult]
    attribution_url: str | None
    message: str


class PlacesSearchRequest(BaseModel):
    kind: PlaceKind
    latitude: Decimal = Field(ge=-90, le=90)
    longitude: Decimal = Field(ge=-180, le=180)
    radius_meters: int = Field(default=5000, ge=500, le=50000)
    limit: int = Field(default=20, ge=1, le=50)


class PlacesProvider(Protocol):
    def search(
        self,
        kind: PlaceKind,
        latitude: Decimal,
        longitude: Decimal,
        radius_meters: int,
        limit: int,
    ) -> list[PlaceResult]: ...


class PlacesSearchService:
    def __init__(self, provider: PlacesProvider | None) -> None:
        self._provider = provider

    def search(
        self,
        kind: PlaceKind,
        latitude: Decimal,
        longitude: Decimal,
        radius_meters: int,
        limit: int,
    ) -> PlacesSearchResponse:
        if self._provider is None:
            return PlacesSearchResponse(
                status="unavailable",
                kind=kind,
                provider=None,
                results=[],
                attribution_url=None,
                message="Place discovery is not configured.",
            )
        try:
            results = self._provider.search(
                kind,
                latitude,
                longitude,
                radius_meters,
                limit,
            )
        except PlacesConfigurationError:
            return PlacesSearchResponse(
                status="unavailable",
                kind=kind,
                provider="geoapify",
                results=[],
                attribution_url=GEOAPIFY_ATTRIBUTION_URL,
                message="Place discovery is not configured.",
            )
        except PlacesProviderError as error:
            logger.warning(
                "Place discovery failed (provider=geoapify, error_type=%s).",
                type(error).__name__,
            )
            return PlacesSearchResponse(
                status="error",
                kind=kind,
                provider="geoapify",
                results=[],
                attribution_url=GEOAPIFY_ATTRIBUTION_URL,
                message="Place discovery is temporarily unavailable.",
            )
        return PlacesSearchResponse(
            status="available",
            kind=kind,
            provider="geoapify",
            results=results,
            attribution_url=GEOAPIFY_ATTRIBUTION_URL,
            message="Results are provider-sourced; missing fields were not inferred.",
        )


class PlacesConfigurationError(RuntimeError):
    pass


class PlacesProviderError(RuntimeError):
    pass


class GeoapifyPlacesProvider:
    _CATEGORY_MAP: dict[str, str] = {
        "restaurant": "catering.restaurant",
        "cafe": "catering.cafe",
        "hotel": "accommodation.hotel",
        "attraction": "tourism.attraction",
    }

    def __init__(self, api_key: str | None) -> None:
        self._api_key = api_key

    def search(
        self,
        kind: PlaceKind,
        latitude: Decimal,
        longitude: Decimal,
        radius_meters: int,
        limit: int,
        *,
        categories_override: str | None = None,
    ) -> list[PlaceResult]:
        if not self._api_key:
            raise PlacesConfigurationError("Geoapify API key is not configured.")
        category = categories_override or self._CATEGORY_MAP.get(kind, "tourism.attraction")
        params = urlencode(
            {
                "categories": category,
                "filter": f"circle:{longitude},{latitude},{radius_meters}",
                "limit": limit,
                "apiKey": self._api_key,
            }
        )
        connect_timeout = env_float("GEOAPIFY_CONNECT_TIMEOUT_SECONDS", 2.5, minimum=0.5, maximum=10.0)
        read_timeout = env_float(
            "GEOAPIFY_PLACES_TIMEOUT_SECONDS", float(PLACES_TIMEOUT_SECONDS), minimum=1.0, maximum=20.0
        )
        started_at = time.monotonic()
        try:
            payload, status_code = fetch_json_with_pool(
                provider="geoapify",
                url=f"{GEOAPIFY_PLACES_URL}?{params}",
                headers={"Accept": "application/json", "User-Agent": "AI-Travel-Agent/0.1"},
                connect_timeout=connect_timeout,
                read_timeout=read_timeout,
                max_attempts=MAX_PLACES_ATTEMPTS,
                retry_backoff_seconds=PLACES_RETRY_BACKOFF_SECONDS,
                error_message="Geoapify request failed.",
                custom_urlopen=urlopen if urlopen is not _STDLIB_URLOPEN else None,
            )
        except ProviderRequestError:
            raise PlacesProviderError("Geoapify request failed.") from None

        features = payload.get("features") if isinstance(payload, dict) else None
        if not isinstance(features, list):
            record_api_call(
                "geoapify",
                success=False,
                duration_seconds=time.monotonic() - started_at,
                status_code=status_code,
            )
            raise PlacesProviderError("Geoapify returned an invalid response.")
        record_api_call(
            "geoapify",
            success=True,
            duration_seconds=time.monotonic() - started_at,
            status_code=status_code,
        )
        return [
            result
            for feature in features[:limit]
            if (result := _normalize_feature(feature, kind)) is not None
        ]


class SerpApiLocalPlacesProvider:
    """Real business/place discovery backed by SerpApi Google Local engine."""

    _QUERY_LABEL: dict[str, str] = {
        "restaurant": "restaurants",
        "cafe": "cafes",
        "hotel": "hotels",
        "attraction": "tourist attractions",
    }

    def search_query(
        self,
        *,
        kind: PlaceKind,
        location_query: str,
        limit: int = 12,
        query_override: str | None = None,
    ) -> list[PlaceResult]:
        q_label = self._QUERY_LABEL.get(kind, "places to visit")
        query_text = query_override or f"{q_label} in {location_query.strip()}"
        try:
            payload = search_serpapi(
                {
                    "engine": "google_local",
                    "q": query_text,
                    "hl": "en",
                }
            )
        except SearchConfigurationError:
            raise PlacesConfigurationError("SerpApi API key is not configured.") from None
        except SearchError as error:
            raise PlacesProviderError(str(error)) from None

        items = payload.get("local_results")
        if not isinstance(items, list):
            return []
        results: list[PlaceResult] = []
        for entry in items[:limit]:
            normalized = _normalize_serpapi_local(entry, kind)
            if normalized is not None:
                results.append(normalized)
        return results


def _normalize_serpapi_local(entry: Any, kind: PlaceKind) -> PlaceResult | None:
    if not isinstance(entry, dict):
        return None
    name = _text(entry.get("title"))
    if not name:
        return None
    gps = entry.get("gps_coordinates") if isinstance(entry.get("gps_coordinates"), dict) else {}
    latitude = _decimal(gps.get("latitude"))
    longitude = _decimal(gps.get("longitude"))
    if latitude is not None and not (-90 <= latitude <= 90):
        latitude = None
    if longitude is not None and not (-180 <= longitude <= 180):
        longitude = None
    links = entry.get("links") if isinstance(entry.get("links"), dict) else {}
    website = _safe_website(links.get("website") or entry.get("website"), allow_http=True)
    booking_url = _safe_website(links.get("booking") or links.get("reserve_a_table"), allow_http=True)
    image_url = _safe_website(entry.get("thumbnail"), allow_http=True)
    place_type = _text(entry.get("type"))
    categories = [place_type] if place_type else []
    rating = _decimal(entry.get("rating"))
    reviews = _integer(entry.get("reviews"))
    return PlaceResult(
        kind=kind,
        provider="serpapi_local",
        provider_place_id=_text(entry.get("place_id") or entry.get("data_id")),
        name=name,
        cuisine=place_type if kind in {"restaurant", "cafe"} else None,
        address=_text(entry.get("address")),
        latitude=latitude,
        longitude=longitude,
        rating=rating,
        review_count=reviews,
        rating_source="Google Local via SerpApi" if rating is not None else None,
        price_category=_text(entry.get("price")),
        opening_hours=_text(entry.get("hours") or entry.get("open_state")),
        distance_meters=None,
        website=website,
        booking_url=booking_url,
        image_url=image_url,
        provider_categories=categories,
    )


def _normalize_feature(feature: Any, kind: PlaceKind) -> PlaceResult | None:
    if not isinstance(feature, dict):
        return None
    properties = feature.get("properties")
    geometry = feature.get("geometry")
    if not isinstance(properties, dict) or not isinstance(geometry, dict):
        return None
    coordinates = geometry.get("coordinates")
    if not isinstance(coordinates, list) or len(coordinates) < 2:
        return None
    name = _text(properties.get("name"))
    latitude = _decimal(properties.get("lat"))
    longitude = _decimal(properties.get("lon"))
    if latitude is None or longitude is None:
        try:
            longitude = _decimal(coordinates[0])
            latitude = _decimal(coordinates[1])
        except (IndexError, TypeError):
            return None
    if (
        name is None
        or latitude is None
        or longitude is None
        or not -90 <= latitude <= 90
        or not -180 <= longitude <= 180
    ):
        return None
    datasource = properties.get("datasource")
    raw = datasource.get("raw") if isinstance(datasource, dict) else {}
    if not isinstance(raw, dict):
        raw = {}
    categories = properties.get("categories")
    provider_categories = (
        [value for value in categories if isinstance(value, str)]
        if isinstance(categories, list)
        else []
    )
    return PlaceResult(
        kind=kind,
        provider="geoapify",
        provider_place_id=_text(properties.get("place_id")),
        name=name,
        cuisine=_text(raw.get("cuisine")),
        address=_text(properties.get("formatted")),
        latitude=latitude,
        longitude=longitude,
        rating=_decimal(properties.get("rating")),
        review_count=_integer(properties.get("review_count")),
        rating_source=None,
        price_category=_text(raw.get("price_level") or properties.get("price_level")),
        opening_hours=_text(raw.get("opening_hours") or properties.get("opening_hours")),
        distance_meters=_decimal(properties.get("distance")),
        website=_safe_website(raw.get("website") or properties.get("website")),
        booking_url=None,
        image_url=None,
        provider_categories=provider_categories,
    )


def _text(value: object) -> str | None:
    return value.strip() if isinstance(value, str) and value.strip() else None


def _decimal(value: object) -> Decimal | None:
    if isinstance(value, bool) or not isinstance(value, (str, int, float, Decimal)):
        return None
    try:
        number = Decimal(str(value))
    except (InvalidOperation, ValueError):
        return None
    return number if number.is_finite() else None


def _integer(value: object) -> int | None:
    number = _decimal(value)
    if number is None or number < 0 or number != number.to_integral_value():
        return None
    return int(number)


def _safe_website(value: object, *, allow_http: bool = False) -> str | None:
    website = _text(value)
    if website is None:
        return None
    try:
        parsed = urlsplit(website)
    except ValueError:
        return None
    allowed_schemes = {"https", "http"} if allow_http else {"https"}
    if parsed.scheme not in allowed_schemes or not parsed.hostname:
        return None
    if parsed.username or parsed.password:
        return None
    return website

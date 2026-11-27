from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
import logging
from decimal import Decimal
from typing import Literal
from urllib.parse import quote_plus

from pydantic import BaseModel, Field

from backend.geocoding import Geocoder, GeocodingConfigurationError, GeocodingProviderError
from backend.places import (
    GeoapifyPlacesProvider,
    PlaceKind,
    PlaceResult,
    PlacesConfigurationError,
    PlacesProviderError,
    SerpApiLocalPlacesProvider,
)

logger = logging.getLogger(__name__)


def build_google_maps_url(
    *,
    latitude: float | Decimal | None = None,
    longitude: float | Decimal | None = None,
    name: str | None = None,
    address: str | None = None,
) -> str | None:
    if latitude is not None and longitude is not None:
        return f"https://www.google.com/maps/search/?api=1&query={latitude},{longitude}"
    location_parts = [part.strip() for part in (name, address) if isinstance(part, str) and part.strip()]
    if not location_parts:
        return None
    encoded = quote_plus(", ".join(location_parts))
    return f"https://www.google.com/maps/search/?api=1&query={encoded}"


class LivePlaceCard(BaseModel):
    kind: PlaceKind
    name: str
    category_label: str
    address: str | None = None
    latitude: float | None = None
    longitude: float | None = None
    rating: float | None = None
    review_count: int | None = None
    rating_source: str | None = None
    image_url: str | None = None
    opening_hours: str | None = None
    price_category: str | None = None
    highlights: list[str] = Field(default_factory=list)
    provider: str
    website: str | None = None
    booking_url: str | None = None
    maps_url: str | None = None


class ProviderStatusItem(BaseModel):
    provider: str
    status: Literal["available", "unavailable", "error"]
    result_count: int = 0
    message: str


class LiveDiscoveryResponse(BaseModel):
    query: str
    kind: PlaceKind
    overall_status: Literal["available", "partial", "unavailable"]
    provider_statuses: list[ProviderStatusItem] = Field(default_factory=list)
    places: list[LivePlaceCard] = Field(default_factory=list)
    message: str


class LiveDiscoveryService:
    """Queries live places across SerpApi Google Local and Geoapify Places with per-provider isolation."""

    def __init__(
        self,
        *,
        geocoder: Geocoder,
        geoapify_places: GeoapifyPlacesProvider | None,
        serpapi_local: SerpApiLocalPlacesProvider | None = None,
    ) -> None:
        self._geocoder = geocoder
        self._geoapify = geoapify_places
        self._serpapi = serpapi_local or SerpApiLocalPlacesProvider()

    def search(
        self,
        *,
        query: str,
        kind: PlaceKind = "restaurant",
        latitude: float | None = None,
        longitude: float | None = None,
        limit: int = 12,
    ) -> LiveDiscoveryResponse:
        statuses: list[ProviderStatusItem] = []
        raw_places: list[PlaceResult] = []
        lat_dec = Decimal(str(latitude)) if latitude is not None else None
        lon_dec = Decimal(str(longitude)) if longitude is not None else None

        def _fetch_serp() -> tuple[ProviderStatusItem, list[PlaceResult]]:
            try:
                serp_results = self._serpapi.search_query(
                    kind=kind,
                    location_query=query,
                    limit=limit,
                )
                return (
                    ProviderStatusItem(
                        provider="serpapi_local",
                        status="available",
                        result_count=len(serp_results),
                        message=f"Returned {len(serp_results)} live place(s) with verified ratings/photos where supplied.",
                    ),
                    serp_results,
                )
            except PlacesConfigurationError:
                return (
                    ProviderStatusItem(
                        provider="serpapi_local",
                        status="unavailable",
                        message="SerpApi local search key is not configured.",
                    ),
                    [],
                )
            except PlacesProviderError as error:
                logger.warning("SerpApi local discovery failed: %s", error)
                return (
                    ProviderStatusItem(
                        provider="serpapi_local",
                        status="error",
                        message="SerpApi local discovery is temporarily unavailable.",
                    ),
                    [],
                )

        def _geocode_coords() -> tuple[Decimal | None, Decimal | None]:
            try:
                suggestions = self._geocoder.search(query, 1)
                if suggestions:
                    return suggestions[0].latitude, suggestions[0].longitude
            except (GeocodingConfigurationError, GeocodingProviderError) as error:
                logger.warning("Geoapify geocoding skipped in Live Discovery: %s", error)
            return None, None

        # Run SerpApi Local and coordinate geocoding concurrently when coordinates are omitted.
        with ThreadPoolExecutor(max_workers=2, thread_name_prefix="live-discovery") as pool:
            serp_future = pool.submit(_fetch_serp)
            geo_coord_future = (
                pool.submit(_geocode_coords)
                if (lat_dec is None or lon_dec is None)
                else None
            )
            serp_status, serp_results = serp_future.result()
            statuses.append(serp_status)
            raw_places.extend(serp_results)
            if geo_coord_future is not None:
                lat_dec, lon_dec = geo_coord_future.result()

        if (lat_dec is None or lon_dec is None) and raw_places:
            for candidate in raw_places:
                if candidate.latitude is not None and candidate.longitude is not None:
                    lat_dec = candidate.latitude
                    lon_dec = candidate.longitude
                    break

        # Geoapify Places (OSM coordinates, opening hours, website; isolated if unavailable)
        if self._geoapify is not None and lat_dec is not None and lon_dec is not None:
            try:
                geo_results = self._geoapify.search(kind, lat_dec, lon_dec, 8000, limit)
                statuses.append(
                    ProviderStatusItem(
                        provider="geoapify",
                        status="available",
                        result_count=len(geo_results),
                        message=f"Returned {len(geo_results)} OpenStreetMap place(s) via Geoapify.",
                    )
                )
                raw_places.extend(geo_results)
            except PlacesConfigurationError:
                statuses.append(
                    ProviderStatusItem(
                        provider="geoapify",
                        status="unavailable",
                        message="Geoapify Places key is not configured.",
                    )
                )
            except PlacesProviderError as error:
                logger.warning("Geoapify places failed in Live Discovery: %s", error)
                statuses.append(
                    ProviderStatusItem(
                        provider="geoapify",
                        status="error",
                        message="Geoapify Places is temporarily unavailable.",
                    )
                )

        deduped = self._deduplicate_cards(raw_places, limit=limit)
        available_providers = sum(1 for item in statuses if item.status == "available")
        if available_providers == 0:
            overall: Literal["available", "partial", "unavailable"] = "unavailable"
            msg = "All configured place discovery providers are currently unavailable."
        elif available_providers < len(statuses):
            overall = "partial"
            msg = f"Loaded {len(deduped)} verified place(s) with partial provider coverage."
        else:
            overall = "available"
            msg = f"Loaded {len(deduped)} verified {kind} result(s) for {query}."

        return LiveDiscoveryResponse(
            query=query,
            kind=kind,
            overall_status=overall,
            provider_statuses=statuses,
            places=deduped,
            message=msg,
        )

    @staticmethod
    def _deduplicate_cards(places: list[PlaceResult], *, limit: int) -> list[LivePlaceCard]:
        seen: set[str] = set()
        cards: list[LivePlaceCard] = []
        for place in places:
            norm_name = place.name.strip().casefold()
            if not norm_name or norm_name in seen:
                continue
            seen.add(norm_name)
            highlights: list[str] = []
            if place.cuisine:
                highlights.append(place.cuisine)
            if place.price_category:
                highlights.append(f"Price tier: {place.price_category}")
            highlights.extend(place.provider_categories[:2])
            category_label = (
                place.provider_categories[0]
                if place.provider_categories
                else place.cuisine
                or place.kind.replace("_", " ").title()
            )
            maps_url = build_google_maps_url(
                latitude=place.latitude,
                longitude=place.longitude,
                name=place.name,
                address=place.address,
            )
            cards.append(
                LivePlaceCard(
                    kind=place.kind,
                    name=place.name,
                    category_label=category_label,
                    address=place.address,
                    latitude=float(place.latitude) if place.latitude is not None else None,
                    longitude=float(place.longitude) if place.longitude is not None else None,
                    rating=float(place.rating) if place.rating is not None else None,
                    review_count=place.review_count,
                    rating_source=place.rating_source,
                    image_url=place.image_url,
                    opening_hours=place.opening_hours,
                    price_category=place.price_category,
                    highlights=highlights[:3],
                    provider=(
                        "Google Local via SerpApi"
                        if place.provider == "serpapi_local"
                        else "Geoapify / OpenStreetMap"
                    ),
                    website=place.website,
                    booking_url=place.booking_url,
                    maps_url=maps_url,
                )
            )
            if len(cards) >= limit:
                break
        return cards

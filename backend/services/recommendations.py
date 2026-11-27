from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from decimal import Decimal
import logging
from typing import Any, Literal

from pydantic import BaseModel, Field

from backend.geocoding import Geocoder, GeocodingConfigurationError, GeocodingProviderError
from backend.places import (
    GeoapifyPlacesProvider,
    PlaceResult,
    PlacesConfigurationError,
    PlacesProviderError,
    SerpApiLocalPlacesProvider,
)
from backend.services.location_airport import LocationAirportService

logger = logging.getLogger(__name__)

InterestCategory = Literal[
    "mountains",
    "hill_stations",
    "beaches",
    "forests",
    "wildlife",
    "adventure",
    "historical",
    "cultural",
    "snow",
    "nature",
    "luxury",
    "budget",
]

ALL_INTERESTS: tuple[InterestCategory, ...] = (
    "mountains",
    "hill_stations",
    "beaches",
    "forests",
    "wildlife",
    "adventure",
    "historical",
    "cultural",
    "snow",
    "nature",
    "luxury",
    "budget",
)

_GEOAPIFY_CATEGORY_BY_INTEREST: dict[str, str] = {
    "mountains": "natural,tourism.sights,tourism.attraction",
    "hill_stations": "natural,tourism.sights,tourism.attraction",
    "beaches": "beach,natural.water,tourism.attraction",
    "forests": "natural.forest,national_park,leisure.park",
    "wildlife": "national_park,natural,tourism.attraction",
    "adventure": "natural,sport,tourism.attraction",
    "historical": "heritage,tourism.sights,entertainment.museum",
    "cultural": "entertainment.culture,entertainment.museum,heritage",
    "snow": "natural,tourism.sights,tourism.attraction",
    "nature": "natural,national_park,leisure.park",
    "luxury": "tourism.attraction,leisure.resort,tourism.sights",
    "budget": "tourism.attraction,leisure.park,tourism.sights",
}

_SEARCH_PHRASE_BY_INTEREST: dict[str, str] = {
    "mountains": "hill stations and mountain viewpoints",
    "hill_stations": "hill stations and scenic towns",
    "beaches": "beaches and coastal towns",
    "forests": "forest reserves and nature trails",
    "wildlife": "wildlife sanctuaries and national parks",
    "adventure": "adventure and trekking destinations",
    "historical": "historical monuments and heritage sites",
    "cultural": "cultural landmarks and museums",
    "snow": "snow destinations and winter resorts",
    "nature": "scenic natural attractions",
    "luxury": "luxury retreats and resorts",
    "budget": "top sightseeing places",
}


class RecommendationCard(BaseModel):
    slug: str
    name: str
    country: str
    region: str
    airport_iata: str | None = None
    description: str
    best_time_to_visit: str | None = None
    matched_interests: list[str] = Field(default_factory=list)
    interests: list[str] = Field(default_factory=list)
    major_attractions: list[str] = Field(default_factory=list)
    highlights: list[str] = Field(default_factory=list)
    supported_transport: list[str] = Field(default_factory=list)
    image_url: str | None = None
    website: str | None = None
    booking_url: str | None = None
    latitude: float | None = None
    longitude: float | None = None
    rating: float | None = None
    review_count: int | None = None
    provider: str
    freshness_status: Literal["live", "last_observed", "unverified", "unavailable"] = "live"
    observed_at: str | None = None
    budget_note: str = "Plan a live search to confirm current transport and hotel pricing."
    match_reason: str


class DiscoverFeedResponse(BaseModel):
    status: Literal["personalized", "query_based", "needs_context", "unavailable"]
    context_destinations: list[str] = Field(default_factory=list)
    context_region: str | None = None
    message: str
    recommendations: list[RecommendationCard] = Field(default_factory=list)


class RecommendationService:
    """Dynamic Personalized Discover service powered by real search history, Geoapify, and SerpApi."""

    def __init__(
        self,
        *,
        geocoder: Geocoder | None = None,
        geoapify_places: GeoapifyPlacesProvider | None = None,
        serpapi_local: SerpApiLocalPlacesProvider | None = None,
        location_airport_service: LocationAirportService | None = None,
    ) -> None:
        self._geocoder = geocoder
        self._geoapify_places = geoapify_places
        self._serpapi_local = serpapi_local or SerpApiLocalPlacesProvider()
        self._location_airport = location_airport_service

    def discover(
        self,
        *,
        search_destinations: list[str] | None = None,
        home_location: dict[str, Any] | None = None,
        explicit_interests: list[str] | None = None,
        inferred_interests: list[str] | None = None,
        category_filter: str | None = None,
        explicit_query: str | None = None,
        personalization_enabled: bool = True,
        limit: int = 8,
    ) -> DiscoverFeedResponse:
        recent_anchors = [
            item.strip()
            for item in (search_destinations or [])
            if isinstance(item, str) and len(item.strip()) >= 2
        ]
        if not personalization_enabled:
            recent_anchors = []

        selected_interest = (
            category_filter.strip().lower()
            if category_filter and category_filter.strip().lower() in ALL_INTERESTS
            else None
        )
        user_interests = [
            i.strip().lower()
            for i in (explicit_interests or [])
            if isinstance(i, str) and i.strip().lower() in ALL_INTERESTS
        ]
        target_interests = (
            [selected_interest]
            if selected_interest
            else list(dict.fromkeys(user_interests))[:3]
        )
        active_interest = target_interests[0] if target_interests else None

        anchor_query: str | None = explicit_query.strip() if explicit_query and explicit_query.strip() else None
        context_source = "query"
        if anchor_query is None and recent_anchors:
            anchor_query = recent_anchors[0]
            context_source = "search_history"
        elif anchor_query is None and home_location and personalization_enabled:
            anchor_parts = [
                home_location.get("city"),
                home_location.get("state"),
                home_location.get("country"),
            ]
            joined = ", ".join(str(part).strip() for part in anchor_parts if part)
            if joined:
                anchor_query = joined
                context_source = "home_region"

        if anchor_query is None:
            return DiscoverFeedResponse(
                status="needs_context",
                context_destinations=[],
                context_region=None,
                message=(
                    "Run a trip search or enter a region above to generate personalized nearby "
                    "destination recommendations from live travel providers."
                ),
                recommendations=[],
            )

        region_name, country_name, lat, lon = self._resolve_geographic_context(
            anchor_query, home_location=home_location
        )
        geo_context_label = ", ".join(
            part for part in (region_name or anchor_query, country_name) if part
        )

        # Fetch dynamic places concurrently from live external providers (SerpApi Local + Geoapify Places)
        raw_places: list[PlaceResult] = []
        if len(target_interests) >= 2:
            phrases = [_SEARCH_PHRASE_BY_INTEREST.get(item, item.replace("_", " ")) for item in target_interests[:3]]
            phrase = " and ".join(phrases)
            merged_cats = ",".join(
                dict.fromkeys(
                    cat
                    for item in target_interests[:3]
                    for cat in _GEOAPIFY_CATEGORY_BY_INTEREST.get(item, "tourism.sights").split(",")
                    if cat
                )
            )
        else:
            phrase = (
                _SEARCH_PHRASE_BY_INTEREST.get(active_interest, "places to visit nearby")
                if active_interest
                else "tourist attractions and nearby destinations"
            )
            merged_cats = _GEOAPIFY_CATEGORY_BY_INTEREST.get(
                active_interest or "",
                "tourism.sights,tourism.attraction,natural",
            )
        area_query = region_name or anchor_query
        if country_name and country_name.casefold() not in area_query.casefold():
            area_query = f"{area_query}, {country_name}"

        def _fetch_serp() -> list[PlaceResult]:
            try:
                return self._serpapi_local.search_query(
                    kind="attraction",
                    location_query=area_query,
                    query_override=f"{phrase} near {area_query}",
                    limit=max(limit * 2, 12),
                )
            except (PlacesConfigurationError, PlacesProviderError) as error:
                logger.warning("SerpApi Discover lookup unavailable: %s", error)
                return []

        def _fetch_geo() -> list[PlaceResult]:
            if self._geoapify_places is None or lat is None or lon is None:
                return []
            try:
                return self._geoapify_places.search(
                    "attraction",
                    Decimal(str(lat)),
                    Decimal(str(lon)),
                    45000,
                    max(limit * 2, 12),
                    categories_override=merged_cats,
                )
            except (PlacesConfigurationError, PlacesProviderError) as error:
                logger.warning("Geoapify Places Discover lookup unavailable: %s", error)
                return []

        with ThreadPoolExecutor(max_workers=2, thread_name_prefix="discover-places") as pool:
            serp_future = pool.submit(_fetch_serp)
            geo_future = pool.submit(_fetch_geo)
            raw_places.extend(serp_future.result())
            raw_places.extend(geo_future.result())

        if not raw_places:
            return DiscoverFeedResponse(
                status="unavailable",
                context_destinations=recent_anchors[:5],
                context_region=geo_context_label,
                message=(
                    f"Live destination providers could not return recommendations around "
                    f"{geo_context_label} right now."
                ),
                recommendations=[],
            )

        cards = self._rank_and_build_cards(
            places=raw_places,
            anchor_query=anchor_query,
            context_source=context_source,
            region_name=region_name or anchor_query,
            country_name=country_name or "",
            active_interest=active_interest,
            explicit_interests=user_interests,
            limit=limit,
        )

        return DiscoverFeedResponse(
            status="personalized" if context_source != "query" else "query_based",
            context_destinations=recent_anchors[:5],
            context_region=geo_context_label,
            message=(
                f"Recommendations near {geo_context_label} based on your recent search for {anchor_query}."
                if context_source == "search_history"
                else f"Destinations around {geo_context_label}."
            ),
            recommendations=cards,
        )

    def _resolve_geographic_context(
        self,
        query: str,
        *,
        home_location: dict[str, Any] | None = None,
    ) -> tuple[str | None, str | None, float | None, float | None]:
        if self._geocoder is not None:
            try:
                suggestions = self._geocoder.search(query, 1)
                if suggestions:
                    top = suggestions[0]
                    return (
                        top.state or top.city or top.label,
                        top.country,
                        float(top.latitude),
                        float(top.longitude),
                    )
            except (GeocodingConfigurationError, GeocodingProviderError) as error:
                logger.warning("Discover geocoding failed (%s); falling back safely.", error)

        if self._location_airport is not None:
            resolved = self._location_airport.resolve_airport_for_query(query)
            loc = resolved.location
            if loc.latitude is not None and loc.longitude is not None:
                return (
                    loc.state or loc.city or query,
                    loc.country,
                    loc.latitude,
                    loc.longitude,
                )

        if home_location:
            return (
                home_location.get("state") or home_location.get("city"),
                home_location.get("country"),
                float(home_location["latitude"]) if home_location.get("latitude") else None,
                float(home_location["longitude"]) if home_location.get("longitude") else None,
            )
        return None, None, None, None

    def _rank_and_build_cards(
        self,
        *,
        places: list[PlaceResult],
        anchor_query: str,
        context_source: str,
        region_name: str,
        country_name: str,
        active_interest: str | None,
        explicit_interests: list[str],
        limit: int,
    ) -> list[RecommendationCard]:
        seen: set[str] = set()
        scored: list[tuple[float, RecommendationCard]] = []
        anchor_lower = anchor_query.strip().casefold()

        for place in places:
            norm_name = place.name.strip().casefold()
            if not norm_name or norm_name in seen:
                continue
            seen.add(norm_name)

            # Nearby airport lookup scoped cleanly to the discovered place coordinates
            airport_iata: str | None = None
            if (
                self._location_airport is not None
                and place.latitude is not None
                and place.longitude is not None
            ):
                ranked_airports = self._location_airport.rank_nearby_airports(
                    float(place.latitude),
                    float(place.longitude),
                    limit=1,
                )
                if ranked_airports:
                    airport_iata = ranked_airports[0].iata

            rating_val = float(place.rating) if place.rating is not None else None
            reviews = max(0, place.review_count or 0)
            bayesian_rating = (
                ((rating_val * reviews) + (3.8 * 20.0)) / (reviews + 20.0)
                if rating_val is not None
                else 3.5
            )
            cats_lower = " ".join(place.provider_categories).lower()
            interest_bonus = (
                12.0
                if active_interest and active_interest.replace("_", " ") in cats_lower
                else 6.0
                if any(term.replace("_", " ") in cats_lower for term in explicit_interests)
                else 0.0
            )
            score = bayesian_rating * 12.0 + (12.0 if place.website else 0.0) + interest_bonus
            if norm_name != anchor_lower:
                score += 5.0

            if context_source == "search_history":
                reason = f"Near {region_name} — tailored to your recent search for {anchor_query}."
            elif context_source == "home_region":
                reason = f"Explore {region_name} near your saved home region."
            else:
                reason = f"Live destination match around {region_name}."

            matched = [
                term
                for term in (([active_interest] if active_interest and len(explicit_interests) <= 1 else explicit_interests) or [])
                if any(
                    tok in f"{cats_lower} {place.name.lower()}"
                    for tok in (term, term.replace("_", " "), *(_GEOAPIFY_CATEGORY_BY_INTEREST.get(term, "").replace(".", " ").replace(",", " ").split()))
                    if len(tok) >= 4
                )
            ][:3]
            if not matched:
                matched = [active_interest] if active_interest else explicit_interests[:2]

            highlights = [
                part
                for part in [place.address, place.opening_hours, *(place.provider_categories[:2])]
                if part
            ][:3]
            slug = "-".join(norm_name.split())[:64]

            card = RecommendationCard(
                slug=slug or "destination",
                name=place.name,
                country=country_name or "Regional",
                region=region_name,
                airport_iata=airport_iata,
                description=place.address or f"Point of interest in {region_name}.",
                best_time_to_visit=None,
                matched_interests=matched,
                interests=matched,
                major_attractions=place.provider_categories[:3],
                highlights=highlights,
                supported_transport=(
                    [f"flights (via {airport_iata})", "road / regional transit"]
                    if airport_iata
                    else ["road / regional transit"]
                ),
                image_url=place.image_url,
                website=place.website,
                booking_url=place.booking_url,
                latitude=float(place.latitude) if place.latitude is not None else None,
                longitude=float(place.longitude) if place.longitude is not None else None,
                rating=rating_val,
                review_count=place.review_count,
                provider=(
                    "Google Local via SerpApi"
                    if place.provider == "serpapi_local"
                    else "Geoapify / OpenStreetMap"
                ),
                freshness_status="live",
                observed_at=datetime.now(timezone.utc).isoformat(),
                match_reason=reason,
            )
            scored.append((score, card))

        scored.sort(key=lambda pair: (-pair[0], pair[1].name))
        if not active_interest or len(explicit_interests) < 2:
            return [card for _, card in scored[:limit]]

        # Balance multi-interest feeds round-robin across distinct user interests before filling remaining slots.
        ordered_cards = [card for _, card in scored]
        selected: list[RecommendationCard] = []
        used_slugs: set[str] = set()
        for interest in explicit_interests[:3]:
            for card in ordered_cards:
                if card.slug not in used_slugs and interest in card.matched_interests:
                    selected.append(card)
                    used_slugs.add(card.slug)
                    break
        for card in ordered_cards:
            if len(selected) >= limit:
                break
            if card.slug not in used_slugs:
                selected.append(card)
                used_slugs.add(card.slug)
        return selected[:limit]

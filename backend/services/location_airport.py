from __future__ import annotations

import logging
import math
import re
import threading
from dataclasses import dataclass
from datetime import timedelta
from typing import Any, Literal

from pydantic import BaseModel, Field
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session, sessionmaker

from backend.geocoding import Geocoder, GeocodingConfigurationError, GeocodingProviderError
from backend.models.base import utc_now
from backend.models.locations import GeocodingCache
from backend.services.search_cache import SingleFlightCache, build_canonical_cache_key

logger = logging.getLogger(__name__)
IATA_PATTERN = re.compile(r"^[A-Z]{3}$")


@dataclass(frozen=True)
class AirportEntry:
    iata: str
    name: str
    city: str
    state: str | None
    country: str
    country_code: str
    latitude: float
    longitude: float
    hub_tier: Literal[1, 2, 3]
    operational_status: Literal["operational", "limited"] = "operational"
    connectivity_note: str = "Scheduled domestic and international routes"


@dataclass(frozen=True)
class CityEntry:
    name: str
    state: str | None
    country: str
    country_code: str
    latitude: float
    longitude: float
    aliases: tuple[str, ...] = ()


# Verified operational airport reference directory (coordinates and hub tiers).
AIRPORT_DIRECTORY: tuple[AirportEntry, ...] = (
    # India
    AirportEntry("DEL", "Indira Gandhi International Airport", "New Delhi", "Delhi", "India", "IN", 28.5562, 77.1000, 1, "operational", "Primary northern India international & domestic hub"),
    AirportEntry("BOM", "Chhatrapati Shivaji Maharaj International Airport", "Mumbai", "Maharashtra", "India", "IN", 19.0896, 72.8656, 1, "operational", "Primary western India international & domestic hub"),
    AirportEntry("BLR", "Kempegowda International Airport", "Bengaluru", "Karnataka", "India", "IN", 13.1986, 77.7066, 1, "operational", "Major southern India international & domestic hub"),
    AirportEntry("MAA", "Chennai International Airport", "Chennai", "Tamil Nadu", "India", "IN", 12.9941, 80.1709, 1, "operational", "Major southern India international & domestic hub"),
    AirportEntry("HYD", "Rajiv Gandhi International Airport", "Hyderabad", "Telangana", "India", "IN", 17.2403, 78.4294, 1, "operational", "Major central/southern India hub"),
    AirportEntry("CCU", "Netaji Subhas Chandra Bose International Airport", "Kolkata", "West Bengal", "India", "IN", 22.6547, 88.4467, 1, "operational", "Primary eastern India hub"),
    AirportEntry("IXC", "Shaheed Bhagat Singh International Airport", "Chandigarh", "Chandigarh", "India", "IN", 30.6735, 76.7885, 2, "operational", "High-frequency Punjab/Haryana regional hub"),
    AirportEntry("ATQ", "Sri Guru Ram Dass Jee International Airport", "Amritsar", "Punjab", "India", "IN", 31.7096, 74.7973, 2, "operational", "Major Punjab domestic & select international airport"),
    AirportEntry("LUH", "Sahnewal Airport", "Ludhiana", "Punjab", "India", "IN", 30.8547, 75.9526, 3, "limited", "Small regional airfield with very limited scheduled commercial service"),
    AirportEntry("JAI", "Jaipur International Airport", "Jaipur", "Rajasthan", "India", "IN", 26.8242, 75.8122, 2, "operational", "Major Rajasthan domestic & regional hub"),
    AirportEntry("PNQ", "Pune Airport", "Pune", "Maharashtra", "India", "IN", 18.5822, 73.9197, 2, "operational", "Major Maharashtra domestic airport"),
    AirportEntry("GOI", "Dabolim Airport", "Goa", "Goa", "India", "IN", 15.3808, 73.8314, 2, "operational", "Goa coastal leisure airport"),
    AirportEntry("COK", "Cochin International Airport", "Kochi", "Kerala", "India", "IN", 10.1520, 76.4019, 2, "operational", "Major Kerala international & domestic hub"),
    AirportEntry("AMD", "Sardar Vallabhbhai Patel International Airport", "Ahmedabad", "Gujarat", "India", "IN", 23.0772, 72.6347, 2, "operational", "Major Gujarat international & domestic hub"),
    AirportEntry("LKO", "Chaudhary Charan Singh International Airport", "Lucknow", "Uttar Pradesh", "India", "IN", 26.7606, 80.8893, 2, "operational", "Major Uttar Pradesh hub"),
    AirportEntry("SXR", "Sheikh ul-Alam International Airport", "Srinagar", "Jammu and Kashmir", "India", "IN", 33.9871, 74.7742, 2, "operational", "Primary Kashmir valley airport"),
    AirportEntry("DED", "Jolly Grant Airport", "Dehradun", "Uttarakhand", "India", "IN", 30.1897, 78.1803, 2, "operational", "Primary Uttarakhand & Garhwal gateway airport"),
    AirportEntry("VNS", "Lal Bahadur Shastri International Airport", "Varanasi", "Uttar Pradesh", "India", "IN", 25.4524, 82.8593, 2, "operational", "Eastern UP domestic & regional airport"),
    AirportEntry("UDR", "Maharana Pratap Airport", "Udaipur", "Rajasthan", "India", "IN", 24.6177, 73.8961, 2, "operational", "Southern Rajasthan domestic airport"),
    AirportEntry("IXL", "Kushok Bakula Rimpochee Airport", "Leh", "Ladakh", "India", "IN", 34.1359, 77.5465, 2, "operational", "Ladakh high-altitude gateway airport"),
    # North America
    AirportEntry("JFK", "John F. Kennedy International Airport", "New York", "New York", "United States", "US", 40.6413, -73.7781, 1, "operational", "Primary NYC international & transcontinental hub"),
    AirportEntry("EWR", "Newark Liberty International Airport", "Newark", "New Jersey", "United States", "US", 40.6895, -74.1745, 1, "operational", "NYC metro international & domestic hub"),
    AirportEntry("LGA", "LaGuardia Airport", "New York", "New York", "United States", "US", 40.7769, -73.8740, 2, "operational", "NYC domestic & regional airport"),
    AirportEntry("SFO", "San Francisco International Airport", "San Francisco", "California", "United States", "US", 37.6213, -122.3790, 1, "operational", "Primary Northern California hub"),
    AirportEntry("LAX", "Los Angeles International Airport", "Los Angeles", "California", "United States", "US", 33.9416, -118.4085, 1, "operational", "Primary Southern California international hub"),
    AirportEntry("ORD", "O'Hare International Airport", "Chicago", "Illinois", "United States", "US", 41.9742, -87.9073, 1, "operational", "Major Midwest international & domestic hub"),
    AirportEntry("ATL", "Hartsfield-Jackson Atlanta International Airport", "Atlanta", "Georgia", "United States", "US", 33.6407, -84.4277, 1, "operational", "Major Southeast US international hub"),
    AirportEntry("DFW", "Dallas/Fort Worth International Airport", "Dallas", "Texas", "United States", "US", 32.8998, -97.0403, 1, "operational", "Major South-Central US hub"),
    AirportEntry("SEA", "Seattle-Tacoma International Airport", "Seattle", "Washington", "United States", "US", 47.4502, -122.3088, 1, "operational", "Pacific Northwest international hub"),
    AirportEntry("BOS", "Logan International Airport", "Boston", "Massachusetts", "United States", "US", 42.3656, -71.0096, 1, "operational", "New England international hub"),
    AirportEntry("MIA", "Miami International Airport", "Miami", "Florida", "United States", "US", 25.7959, -80.2870, 1, "operational", "South Florida & Latin America hub"),
    AirportEntry("DEN", "Denver International Airport", "Denver", "Colorado", "United States", "US", 39.8561, -104.6737, 1, "operational", "Mountain West hub"),
    AirportEntry("YYZ", "Toronto Pearson International Airport", "Toronto", "Ontario", "Canada", "CA", 43.6777, -79.6248, 1, "operational", "Primary Canadian international hub"),
    AirportEntry("YVR", "Vancouver International Airport", "Vancouver", "British Columbia", "Canada", "CA", 49.1947, -123.1792, 1, "operational", "Western Canada international hub"),
    # Europe
    AirportEntry("LHR", "Heathrow Airport", "London", "England", "United Kingdom", "GB", 51.4700, -0.4543, 1, "operational", "Primary UK international hub"),
    AirportEntry("LGW", "Gatwick Airport", "London", "England", "United Kingdom", "GB", 51.1537, -0.1821, 2, "operational", "London secondary international & leisure hub"),
    AirportEntry("CDG", "Charles de Gaulle Airport", "Paris", "Ile-de-France", "France", "FR", 49.0097, 2.5479, 1, "operational", "Primary French international hub"),
    AirportEntry("AMS", "Amsterdam Airport Schiphol", "Amsterdam", "North Holland", "Netherlands", "NL", 52.3105, 4.7683, 1, "operational", "Major European connecting hub"),
    AirportEntry("FRA", "Frankfurt Airport", "Frankfurt", "Hesse", "Germany", "DE", 50.0379, 8.5622, 1, "operational", "Primary German international hub"),
    AirportEntry("MUC", "Munich Airport", "Munich", "Bavaria", "Germany", "DE", 48.3537, 11.7750, 1, "operational", "Major southern German hub"),
    AirportEntry("MAD", "Adolfo Suarez Madrid-Barajas Airport", "Madrid", "Madrid", "Spain", "ES", 40.4983, -3.5676, 1, "operational", "Primary Spanish hub"),
    AirportEntry("BCN", "Barcelona-El Prat Airport", "Barcelona", "Catalonia", "Spain", "ES", 41.2974, 2.0833, 1, "operational", "Major Mediterranean & Spanish hub"),
    AirportEntry("FCO", "Leonardo da Vinci-Fiumicino Airport", "Rome", "Lazio", "Italy", "IT", 41.8003, 12.2389, 1, "operational", "Primary Italian international hub"),
    AirportEntry("ZRH", "Zurich Airport", "Zurich", "Zurich", "Switzerland", "CH", 47.4647, 8.5492, 1, "operational", "Primary Swiss international hub"),
    AirportEntry("LIS", "Humberto Delgado Airport", "Lisbon", "Lisbon", "Portugal", "PT", 38.7742, -9.1342, 1, "operational", "Primary Portuguese international hub"),
    AirportEntry("CPH", "Copenhagen Airport", "Copenhagen", "Capital Region", "Denmark", "DK", 55.6180, 12.6508, 1, "operational", "Primary Nordic international hub"),
    AirportEntry("IST", "Istanbul Airport", "Istanbul", "Istanbul", "Turkey", "TR", 41.2753, 28.7519, 1, "operational", "Major Europe-Asia connecting hub"),
    # Middle East & Asia-Pacific
    AirportEntry("DXB", "Dubai International Airport", "Dubai", "Dubai", "United Arab Emirates", "AE", 25.2532, 55.3657, 1, "operational", "Major Middle East international hub"),
    AirportEntry("DOH", "Hamad International Airport", "Doha", "Doha", "Qatar", "QA", 25.2731, 51.6081, 1, "operational", "Major Middle East connecting hub"),
    AirportEntry("SIN", "Singapore Changi Airport", "Singapore", None, "Singapore", "SG", 1.3644, 103.9915, 1, "operational", "Primary Southeast Asia international hub"),
    AirportEntry("BKK", "Suvarnabhumi Airport", "Bangkok", "Bangkok", "Thailand", "TH", 13.6900, 100.7501, 1, "operational", "Primary Thailand international hub"),
    AirportEntry("NRT", "Narita International Airport", "Tokyo", "Chiba", "Japan", "JP", 35.7720, 140.3929, 1, "operational", "Tokyo international hub"),
    AirportEntry("HND", "Haneda Airport", "Tokyo", "Tokyo", "Japan", "JP", 35.5494, 139.7798, 1, "operational", "Central Tokyo domestic & international hub"),
    AirportEntry("KIX", "Kansai International Airport", "Osaka", "Osaka", "Japan", "JP", 34.4320, 135.2304, 1, "operational", "Kansai region gateway serving Kyoto & Osaka"),
    AirportEntry("ICN", "Incheon International Airport", "Seoul", "Incheon", "South Korea", "KR", 37.4602, 126.4407, 1, "operational", "Primary South Korea international hub"),
    AirportEntry("SYD", "Sydney Kingsford Smith Airport", "Sydney", "New South Wales", "Australia", "AU", -33.9399, 151.1753, 1, "operational", "Primary Australian international hub"),
    AirportEntry("RAK", "Marrakesh Menara Airport", "Marrakech", "Marrakesh-Safi", "Morocco", "MA", 31.6069, -8.0363, 2, "operational", "Marrakech international gateway"),
)

CITY_DIRECTORY: tuple[CityEntry, ...] = (
    CityEntry("Ludhiana", "Punjab", "India", "IN", 30.9010, 75.8573, ("ludhiana", "ludhiana punjab")),
    CityEntry("Shimla", "Himachal Pradesh", "India", "IN", 31.1048, 77.1734, ("shimla", "simla")),
    CityEntry("Manali", "Himachal Pradesh", "India", "IN", 32.2432, 77.1892, ("manali", "kullu manali")),
    CityEntry("Rishikesh", "Uttarakhand", "India", "IN", 30.0869, 78.2676, ("rishikesh",)),
    CityEntry("Agra", "Uttar Pradesh", "India", "IN", 27.1767, 78.0081, ("agra",)),
    CityEntry("Jalandhar", "Punjab", "India", "IN", 31.3260, 75.5762, ("jalandhar",)),
    CityEntry("Patiala", "Punjab", "India", "IN", 30.3398, 76.3869, ("patiala",)),
    CityEntry("Delhi", "Delhi", "India", "IN", 28.6139, 77.2090, ("delhi", "new delhi")),
    CityEntry("Goa", "Goa", "India", "IN", 15.4909, 73.8278, ("goa", "panaji", "panjim", "North Goa", "South Goa")),
    CityEntry("Kyoto", "Kyoto", "Japan", "JP", 35.0116, 135.7681, ("kyoto",)),
    CityEntry("Interlaken", "Bern", "Switzerland", "CH", 46.6863, 7.8632, ("interlaken",)),
    CityEntry("Banff", "Alberta", "Canada", "CA", 51.1784, -115.5708, ("banff",)),
)


class RankedAirport(BaseModel):
    iata: str
    name: str
    city: str
    state: str | None = None
    country: str
    country_code: str
    latitude: float
    longitude: float
    distance_km: float
    hub_tier: int
    operational_status: str
    score: float
    reason: str
    recommended: bool = False


class ResolvedLocation(BaseModel):
    query: str
    label: str
    country: str
    country_code: str
    state: str | None = None
    city: str | None = None
    latitude: float | None = None
    longitude: float | None = None
    resolution_source: Literal["geoapify", "verified_directory", "iata_code", "manual"]
    warning: str | None = None


class AirportResolutionResult(BaseModel):
    location: ResolvedLocation
    selected_airport: RankedAirport | None
    alternatives: list[RankedAirport] = Field(default_factory=list)
    selection_mode: Literal["manual_override", "saved_preference", "automatic_ranked", "unresolved"]
    message: str


def haversine_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    radius_earth_km = 6371.0
    d_lat = math.radians(lat2 - lat1)
    d_lon = math.radians(lon2 - lon1)
    a = (
        math.sin(d_lat / 2) ** 2
        + math.cos(math.radians(lat1))
        * math.cos(math.radians(lat2))
        * math.sin(d_lon / 2) ** 2
    )
    return 2 * radius_earth_km * math.atan2(math.sqrt(a), math.sqrt(1 - a))


class LocationAirportService:
    """Resolves cities/home locations to coordinates and ranks nearby operational airports."""

    def __init__(
        self,
        geocoder: Geocoder | None = None,
        *,
        cache: SingleFlightCache | None = None,
        session_factory: sessionmaker[Session] | None = None,
        cache_ttl_seconds: int = 86400,
    ) -> None:
        self._geocoder = geocoder
        self._cache = cache if cache is not None else SingleFlightCache(max_entries=512)
        self._session_factory = session_factory
        self._cache_ttl_seconds = cache_ttl_seconds

    @staticmethod
    def validate_iata(code: str | None) -> str | None:
        if not code:
            return None
        normalized = code.strip().upper()
        return normalized if IATA_PATTERN.fullmatch(normalized) else None

    @staticmethod
    def find_airport(iata: str | None) -> AirportEntry | None:
        code = LocationAirportService.validate_iata(iata)
        if not code:
            return None
        return next((item for item in AIRPORT_DIRECTORY if item.iata == code), None)

    def resolve_location(
        self,
        query: str,
        *,
        latitude: float | None = None,
        longitude: float | None = None,
        country: str | None = None,
        country_code: str | None = None,
        city: str | None = None,
        state: str | None = None,
    ) -> ResolvedLocation:
        cleaned = query.strip()
        if latitude is not None and longitude is not None:
            return ResolvedLocation(
                query=cleaned,
                label=cleaned,
                country=country or "",
                country_code=(country_code or "").upper(),
                state=state,
                city=city or cleaned,
                latitude=latitude,
                longitude=longitude,
                resolution_source="manual",
            )

        iata = self.validate_iata(cleaned)
        if iata:
            airport = self.find_airport(iata)
            if airport is not None:
                return ResolvedLocation(
                    query=cleaned,
                    label=f"{airport.city} ({airport.iata})",
                    country=airport.country,
                    country_code=airport.country_code,
                    state=airport.state,
                    city=airport.city,
                    latitude=airport.latitude,
                    longitude=airport.longitude,
                    resolution_source="iata_code",
                )

        geocoder_warning: str | None = None
        if self._geocoder is not None and len(cleaned) >= 3:
            try:
                cached_location = self._resolve_via_geocoder_cached(cleaned)
                if cached_location is not None:
                    return cached_location
            except GeocodingConfigurationError:
                geocoder_warning = "Geoapify geocoding is not configured; using verified city directory where available."
            except GeocodingProviderError as error:
                logger.warning(
                    "Geoapify lookup failed during location resolution (status=%s).",
                    error.status_code,
                )
                geocoder_warning = (
                    "Location autocomplete provider is temporarily unavailable "
                    f"(HTTP {error.status_code}); using verified city directory where available."
                    if error.status_code
                    else "Location autocomplete provider is temporarily unavailable; using verified city directory where available."
                )

        directory_match = self._match_directory(cleaned)
        if directory_match is not None:
            if geocoder_warning:
                directory_match = directory_match.model_copy(update={"warning": geocoder_warning})
            return directory_match

        return ResolvedLocation(
            query=cleaned,
            label=cleaned,
            country=country or "",
            country_code=(country_code or "").upper(),
            state=state,
            city=city or cleaned,
            latitude=None,
            longitude=None,
            resolution_source="manual",
            warning=geocoder_warning
            or "Coordinates could not be resolved for this location. Select a city suggestion or provide an airport code.",
        )

    def _resolve_via_geocoder_cached(self, cleaned: str) -> ResolvedLocation | None:
        normalized_query = " ".join(cleaned.lower().split())
        cache_key = build_canonical_cache_key("geo_resolve", {"q": normalized_query})
        db_cache_key = cache_key.split(":", 1)[1]

        def _load_db_fallback() -> dict[str, Any] | None:
            if self._session_factory is None:
                return None
            now = utc_now()
            try:
                with self._session_factory() as db:
                    cached_row = (
                        db.query(GeocodingCache)
                        .filter(
                            GeocodingCache.cache_key == db_cache_key,
                            GeocodingCache.expires_at > now,
                        )
                        .one_or_none()
                    )
                    if cached_row is not None and cached_row.suggestions:
                        item = cached_row.suggestions[0]
                        if isinstance(item, dict) and item.get("country_code"):
                            return dict(item)
            except SQLAlchemyError:
                logger.debug("Ignoring geocoding cache read error.", exc_info=True)
            return None

        def _persist_db(payload: dict[str, Any]) -> None:
            if self._session_factory is None:
                return
            now = utc_now()
            try:
                with self._session_factory() as db:
                    expires_at = now + timedelta(seconds=self._cache_ttl_seconds)
                    existing = db.get(GeocodingCache, db_cache_key)
                    if existing is None:
                        db.add(
                            GeocodingCache(
                                cache_key=db_cache_key,
                                suggestions=[payload],
                                expires_at=expires_at,
                            )
                        )
                    else:
                        existing.suggestions = [payload]
                        existing.expires_at = expires_at
                    db.commit()
            except SQLAlchemyError:
                logger.debug("Ignoring geocoding cache write error.", exc_info=True)

        def _compute() -> dict[str, Any] | None:
            assert self._geocoder is not None
            try:
                suggestions = self._geocoder.search(cleaned, 3)
            except GeocodingProviderError:
                # Only fall back to remote DB GeocodingCache when Geoapify fails,
                # avoiding ~1-5s WAN DB query RTT before fast ~500-900ms Geoapify calls.
                fallback = _load_db_fallback()
                if fallback is not None:
                    return fallback
                raise
            if not suggestions:
                return None
            first = suggestions[0]
            payload = {
                "query": cleaned,
                "label": first.label,
                "country": first.country,
                "country_code": first.country_code,
                "state": first.state,
                "city": first.city or cleaned,
                "latitude": float(first.latitude),
                "longitude": float(first.longitude),
                "resolution_source": "geoapify",
            }
            if self._session_factory is not None:
                bind = self._session_factory.kw.get("bind")
                dialect = getattr(getattr(bind, "dialect", None), "name", None)
                if dialect == "sqlite":
                    _persist_db(payload)
                else:
                    threading.Thread(
                        target=_persist_db,
                        args=(payload,),
                        name="geo-cache-persist",
                        daemon=True,
                    ).start()
            return payload

        payload, _ = self._cache.get_or_compute(
            cache_key,
            ttl_seconds=self._cache_ttl_seconds,
            compute=_compute,
            cache_if=lambda item: item is not None,
        )
        if not payload:
            return None
        return ResolvedLocation.model_validate(
            {**payload, "query": cleaned, "resolution_source": "geoapify"}
        )

    def rank_nearby_airports(
        self,
        latitude: float,
        longitude: float,
        *,
        preferred_country_code: str | None = None,
        max_distance_km: float = 450.0,
        limit: int = 5,
    ) -> list[RankedAirport]:
        candidates: list[RankedAirport] = []
        for entry in AIRPORT_DIRECTORY:
            dist = haversine_km(latitude, longitude, entry.latitude, entry.longitude)
            if dist > max_distance_km:
                continue
            tier_bonus = {1: 95.0, 2: 55.0, 3: 5.0}[entry.hub_tier]
            status_penalty = 0.0 if entry.operational_status == "operational" else 140.0
            country_bonus = (
                20.0
                if preferred_country_code and entry.country_code == preferred_country_code.upper()
                else 0.0
            )
            # Balance proximity against route connectivity so small limited airfields don't outrank major hubs.
            score = round(100.0 + tier_bonus + country_bonus - (dist * 0.28) - status_penalty, 2)
            reason = (
                f"{round(dist)} km away · {entry.connectivity_note}"
                if entry.operational_status == "operational"
                else f"{round(dist)} km away · Limited commercial connectivity ({entry.iata})"
            )
            candidates.append(
                RankedAirport(
                    iata=entry.iata,
                    name=entry.name,
                    city=entry.city,
                    state=entry.state,
                    country=entry.country,
                    country_code=entry.country_code,
                    latitude=entry.latitude,
                    longitude=entry.longitude,
                    distance_km=round(dist, 1),
                    hub_tier=entry.hub_tier,
                    operational_status=entry.operational_status,
                    score=score,
                    reason=reason,
                )
            )
        candidates.sort(key=lambda item: (-item.score, item.distance_km))
        ranked = candidates[:limit]
        if ranked:
            ranked[0] = ranked[0].model_copy(update={"recommended": True})
        return ranked

    def resolve_airport_for_query(
        self,
        query: str,
        *,
        explicit_iata: str | None = None,
        saved_preferred_iata: str | None = None,
        latitude: float | None = None,
        longitude: float | None = None,
        country: str | None = None,
        country_code: str | None = None,
        city: str | None = None,
        state: str | None = None,
    ) -> AirportResolutionResult:
        resolved_loc = self.resolve_location(
            query,
            latitude=latitude,
            longitude=longitude,
            country=country,
            country_code=country_code,
            city=city,
            state=state,
        )

        # 1. Explicit manual IATA override (or query that is a known uppercase IATA code, avoiding 3-letter cities like "Goa")
        raw_query = query.strip()
        query_iata = (
            self.validate_iata(raw_query)
            if (self.find_airport(raw_query) is not None or raw_query.isupper())
            else None
        )
        manual_code = self.validate_iata(explicit_iata) or query_iata
        if manual_code:
            known = self.find_airport(manual_code)
            selected = RankedAirport(
                iata=manual_code,
                name=known.name if known else f"Airport {manual_code}",
                city=known.city if known else resolved_loc.city or query,
                state=known.state if known else resolved_loc.state,
                country=known.country if known else resolved_loc.country,
                country_code=known.country_code if known else resolved_loc.country_code,
                latitude=known.latitude if known else (resolved_loc.latitude or 0.0),
                longitude=known.longitude if known else (resolved_loc.longitude or 0.0),
                distance_km=0.0,
                hub_tier=known.hub_tier if known else 2,
                operational_status=known.operational_status if known else "operational",
                score=200.0,
                reason="Manually selected airport code",
                recommended=True,
            )
            alternatives = (
                self.rank_nearby_airports(
                    resolved_loc.latitude,
                    resolved_loc.longitude,
                    preferred_country_code=resolved_loc.country_code or None,
                )
                if resolved_loc.latitude is not None and resolved_loc.longitude is not None
                else []
            )
            return AirportResolutionResult(
                location=resolved_loc,
                selected_airport=selected,
                alternatives=[alt for alt in alternatives if alt.iata != manual_code],
                selection_mode="manual_override",
                message=f"Using selected airport {manual_code}.",
            )

        # 2. Discover & rank nearby operational airports from coordinates
        alternatives: list[RankedAirport] = []
        if resolved_loc.latitude is not None and resolved_loc.longitude is not None:
            alternatives = self.rank_nearby_airports(
                resolved_loc.latitude,
                resolved_loc.longitude,
                preferred_country_code=resolved_loc.country_code or None,
            )

        # 3. Saved user preferred airport (when not overridden)
        saved_code = self.validate_iata(saved_preferred_iata)
        if saved_code:
            known = self.find_airport(saved_code)
            matched = next((a for a in alternatives if a.iata == saved_code), None)
            selected = matched or RankedAirport(
                iata=saved_code,
                name=known.name if known else f"Airport {saved_code}",
                city=known.city if known else resolved_loc.city or query,
                state=known.state if known else resolved_loc.state,
                country=known.country if known else resolved_loc.country,
                country_code=known.country_code if known else resolved_loc.country_code,
                latitude=known.latitude if known else (resolved_loc.latitude or 0.0),
                longitude=known.longitude if known else (resolved_loc.longitude or 0.0),
                distance_km=0.0,
                hub_tier=known.hub_tier if known else 2,
                operational_status=known.operational_status if known else "operational",
                score=190.0,
                reason="Saved preferred airport",
                recommended=True,
            )
            return AirportResolutionResult(
                location=resolved_loc,
                selected_airport=selected,
                alternatives=[alt for alt in alternatives if alt.iata != saved_code],
                selection_mode="saved_preference",
                message=f"Using your saved preferred airport {saved_code}.",
            )

        if alternatives:
            best = alternatives[0]
            return AirportResolutionResult(
                location=resolved_loc,
                selected_airport=best,
                alternatives=alternatives[1:],
                selection_mode="automatic_ranked",
                message=(
                    f"Automatically selected {best.iata} ({best.name}) — {best.reason}."
                ),
            )

        return AirportResolutionResult(
            location=resolved_loc,
            selected_airport=None,
            alternatives=[],
            selection_mode="unresolved",
            message=(
                resolved_loc.warning
                or "No operational nearby airport found within range. Please select an airport code manually."
            ),
        )

    @staticmethod
    def _match_directory(query: str) -> ResolvedLocation | None:
        normalized = " ".join(query.casefold().split())
        tokens = [part.strip() for part in normalized.split(",") if part.strip()]
        primary = tokens[0] if tokens else normalized

        for city in CITY_DIRECTORY:
            names = {city.name.casefold(), *city.aliases}
            if normalized in names or primary in names or any(alias in normalized for alias in names if len(alias) >= 4):
                label = ", ".join(p for p in (city.name, city.state, city.country) if p)
                return ResolvedLocation(
                    query=query,
                    label=label,
                    country=city.country,
                    country_code=city.country_code,
                    state=city.state,
                    city=city.name,
                    latitude=city.latitude,
                    longitude=city.longitude,
                    resolution_source="verified_directory",
                )

        for airport in AIRPORT_DIRECTORY:
            city_cf = airport.city.casefold()
            if normalized == city_cf or primary == city_cf or (len(city_cf) >= 4 and city_cf in normalized):
                label = ", ".join(p for p in (airport.city, airport.state, airport.country) if p)
                return ResolvedLocation(
                    query=query,
                    label=label,
                    country=airport.country,
                    country_code=airport.country_code,
                    state=airport.state,
                    city=airport.city,
                    latitude=airport.latitude,
                    longitude=airport.longitude,
                    resolution_source="verified_directory",
                )
        return None

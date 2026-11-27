from __future__ import annotations

from fastapi import APIRouter, Query, Request
from pydantic import BaseModel, Field

from backend.services.location_airport import (
    AirportResolutionResult,
    LocationAirportService,
    RankedAirport,
)


class AirportResolveRequest(BaseModel):
    query: str = Field(min_length=2, max_length=200)
    explicit_iata: str | None = Field(default=None, min_length=3, max_length=3)
    saved_preferred_iata: str | None = Field(default=None, min_length=3, max_length=3)
    latitude: float | None = Field(default=None, ge=-90, le=90)
    longitude: float | None = Field(default=None, ge=-180, le=180)
    country: str | None = None
    country_code: str | None = Field(default=None, min_length=2, max_length=2)


def build_airports_router(api_prefix: str) -> APIRouter:
    router = APIRouter(prefix=f"{api_prefix}/airports", tags=["airports"])

    @router.post("/resolve", response_model=AirportResolutionResult)
    def resolve_airport(
        body: AirportResolveRequest,
        request: Request,
    ) -> AirportResolutionResult:
        service: LocationAirportService = request.app.state.location_airport_service
        return service.resolve_airport_for_query(
            body.query,
            explicit_iata=body.explicit_iata,
            saved_preferred_iata=body.saved_preferred_iata,
            latitude=body.latitude,
            longitude=body.longitude,
            country=body.country,
            country_code=body.country_code,
        )

    @router.get("/nearby", response_model=list[RankedAirport])
    def nearby_airports(
        request: Request,
        latitude: float = Query(ge=-90, le=90),
        longitude: float = Query(ge=-180, le=180),
        country_code: str | None = Query(default=None, min_length=2, max_length=2),
        limit: int = Query(default=5, ge=1, le=10),
    ) -> list[RankedAirport]:
        service: LocationAirportService = request.app.state.location_airport_service
        return service.rank_nearby_airports(
            latitude,
            longitude,
            preferred_country_code=country_code,
            limit=limit,
        )

    return router

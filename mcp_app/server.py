from __future__ import annotations

import argparse
import json
import logging
import os
import sys
import threading
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path
from types import SimpleNamespace
from typing import Any, Literal
from uuid import uuid4

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from dotenv import load_dotenv

load_dotenv(PROJECT_ROOT / ".env")

from mcp.server.fastmcp import FastMCP
from mcp.types import CallToolResult, TextContent

from agents.tools.flights_finder import FlightsInput, flights_finder
from agents.tools.hotels_finder import HotelsInput, hotels_finder
from backend.budget import calculate_trip_budget
from backend.budget_schemas import BudgetEstimateInput, TripBudgetAssumptions
from backend.currency import build_currency_conversion_service
from backend.itinerary import (
    ItineraryGenerationError,
    build_itinerary_document,
    build_itinerary_generator,
)
from backend.places import GeoapifyPlacesProvider, PlacesSearchService
from backend.result_normalization import normalize_provider_results
from backend.search_schemas import NormalizedFlightResponse, NormalizedHotelResponse
from backend.settings import Settings

logger = logging.getLogger(__name__)

APP_URI = "ui://travel/app.html"
INLINE_META = {"ui": {"resourceUri": APP_URI}}
PANE_META = {
    "ui": {"resourceUri": APP_URI},
    "com.google.antigravity/ui": {
        "entrypoints": [
            {"type": "aux_pane", "title": "Travel Studio"},
            {"type": "global", "title": "Travel Studio"},
        ]
    },
}
APP_ONLY_META = {"ui": {"visibility": ["app"]}}
DEFAULT_HTML_PATH = PROJECT_ROOT / "mcp_app" / "ui" / "dist" / "index.html"


def _load_settings() -> Settings:
    env_file = PROJECT_ROOT / ".env"
    return Settings(_env_file=env_file if env_file.exists() else None)


class TripStore:
    """Thread-safe JSON file store for saved MCP App trips."""

    def __init__(self, data_dir: Path) -> None:
        self._data_dir = data_dir
        self._path = data_dir / "trips.json"
        self._lock = threading.Lock()

    def list_trips(self) -> list[dict[str, Any]]:
        with self._lock:
            if not self._path.exists():
                return []
            try:
                raw = json.loads(self._path.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError):
                return []
            return raw if isinstance(raw, list) else []

    def save_trip(self, trip: dict[str, Any]) -> list[dict[str, Any]]:
        with self._lock:
            self._data_dir.mkdir(parents=True, exist_ok=True)
            trips = self._read_unlocked()
            trip_id = trip.get("id") or str(uuid4())
            record = {
                **trip,
                "id": trip_id,
                "created_at": trip.get("created_at") or datetime.now(timezone.utc).isoformat(),
            }
            updated = [record, *[item for item in trips if item.get("id") != trip_id]][:50]
            self._write_unlocked(updated)
            return updated

    def delete_trip(self, trip_id: str) -> list[dict[str, Any]]:
        with self._lock:
            trips = self._read_unlocked()
            updated = [item for item in trips if item.get("id") != trip_id]
            self._data_dir.mkdir(parents=True, exist_ok=True)
            self._write_unlocked(updated)
            return updated

    def _read_unlocked(self) -> list[dict[str, Any]]:
        if not self._path.exists():
            return []
        try:
            raw = json.loads(self._path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return []
        return raw if isinstance(raw, list) else []

    def _write_unlocked(self, trips: list[dict[str, Any]]) -> None:
        tmp = self._path.with_suffix(".tmp")
        tmp.write_text(json.dumps(trips, indent=2, default=str), encoding="utf-8")
        tmp.replace(self._path)


def _integration_status(settings: Settings) -> dict[str, bool]:
    return {
        "gemini": settings.has_gemini_credentials,
        "serpapi": bool(settings.serpapi_api_key_value),
        "geoapify": bool(settings.geoapify_api_key_value),
        "database": bool(settings.database_url_value),
    }


def _default_dates(
    departure_date: str | None,
    return_date: str | None,
) -> tuple[str, str | None]:
    dep = departure_date or (date.today() + timedelta(days=14)).isoformat()
    if return_date is None and departure_date is None:
        ret: str | None = (date.today() + timedelta(days=18)).isoformat()
    else:
        ret = return_date or None
    return dep, ret


def _run_flight_search(
    origin_airport: str | None,
    destination_airport: str | None,
    departure_date: str,
    return_date: str | None,
    adults: int,
    children: int,
    currency: str,
) -> tuple[str, str | None, list[dict[str, Any]], dict[str, Any]]:
    if not origin_airport or not destination_airport:
        return (
            "skipped",
            "Provide 3-letter origin and destination IATA airport codes (e.g. SFO, JFK) to search live flights.",
            [],
            {},
        )
    try:
        params = FlightsInput(
            departure_airport=origin_airport,
            arrival_airport=destination_airport,
            outbound_date=departure_date,
            return_date=return_date,
            adults=adults,
            children=children,
            currency=currency,
        )
    except Exception as error:
        return ("error", str(error), [], {})

    raw = flights_finder.func(params)
    if isinstance(raw, dict) and raw.get("error"):
        return ("error", str(raw["error"]), [], {})

    raw_results = raw.get("results", []) if isinstance(raw, dict) else []
    request_context = raw.get("request_context", {}) if isinstance(raw, dict) else {}
    normalized = [
        item.model_dump(mode="json")
        for item in normalize_provider_results(
            "flights",
            raw_results,
            "serpapi",
            datetime.now(timezone.utc),
            request_context,
        )
    ]
    status = "available" if normalized else "no_results"
    message = None if normalized else "SerpApi returned no matching flights."
    return (status, message, normalized, request_context)


def _run_hotel_search(
    destination: str,
    departure_date: str,
    return_date: str | None,
    adults: int,
    children: int,
    rooms: int,
    currency: str,
    hotel_class: str | None,
) -> tuple[str, str | None, list[dict[str, Any]], dict[str, Any]]:
    check_out = return_date
    if not check_out:
        check_out = (date.fromisoformat(departure_date) + timedelta(days=1)).isoformat()
    try:
        params = HotelsInput(
            q=destination,
            check_in_date=departure_date,
            check_out_date=check_out,
            adults=adults,
            children=children,
            rooms=rooms,
            currency=currency,
            hotel_class=hotel_class or None,
        )
    except Exception as error:
        return ("error", str(error), [], {})

    raw = hotels_finder.func(params)
    if isinstance(raw, dict) and raw.get("error"):
        return ("error", str(raw["error"]), [], {})

    raw_results = raw.get("results", []) if isinstance(raw, dict) else []
    request_context = raw.get("request_context", {}) if isinstance(raw, dict) else {}
    normalized = [
        item.model_dump(mode="json")
        for item in normalize_provider_results(
            "hotels",
            raw_results,
            "serpapi",
            datetime.now(timezone.utc),
            request_context,
        )
    ]
    status = "available" if normalized else "no_results"
    message = None if normalized else "SerpApi returned no matching hotels."
    return (status, message, normalized, request_context)


def _build_assumptions(
    raw: dict[str, Any] | None,
    currency: str,
) -> TripBudgetAssumptions:
    data = raw or {}

    def estimate(value: Any) -> BudgetEstimateInput | None:
        if value is None or value == "":
            return None
        return BudgetEstimateInput(amount=Decimal(str(value)), currency=currency)

    return TripBudgetAssumptions(
        food_per_person_per_day=estimate(data.get("food_per_person_per_day")),
        local_transport_per_person_per_day=estimate(
            data.get("local_transport_per_person_per_day")
        ),
        activities_per_person_per_trip=estimate(
            data.get("activities_per_person_per_trip")
        ),
        trip_days=int(data["trip_days"]) if data.get("trip_days") else None,
    )


def _compute_budget_dict(
    settings: Settings,
    params: dict[str, Any],
    selected_flight: dict[str, Any] | None,
    selected_hotel: dict[str, Any] | None,
    assumptions_raw: dict[str, Any] | None,
    target_currency: str,
) -> dict[str, Any]:
    currency = (target_currency or params.get("currency") or "USD").upper()
    requested_categories = ["flights", "hotels"]
    request_data = {
        "adults": int(params.get("adults") or 1),
        "children": int(params.get("children") or 0),
        "rooms": int(params.get("rooms") or 1),
        "departure_date": params.get("departure_date"),
        "return_date": params.get("return_date"),
        "requested_categories": requested_categories,
        "budget_currency": currency,
    }
    flight_model = (
        NormalizedFlightResponse.model_validate(selected_flight)
        if selected_flight is not None
        else None
    )
    hotel_model = (
        NormalizedHotelResponse.model_validate(selected_hotel)
        if selected_hotel is not None
        else None
    )
    flight_ctx = (
        {
            "currency": flight_model.currency or currency,
            "adults": request_data["adults"],
            "children": request_data["children"],
            "outbound_date": params.get("departure_date"),
            "return_date": params.get("return_date"),
        }
        if flight_model is not None
        else {}
    )
    hotel_ctx = (
        {
            "currency": hotel_model.currency or currency,
            "adults": request_data["adults"],
            "children": request_data["children"],
            "rooms": request_data["rooms"],
            "check_in_date": params.get("departure_date"),
            "check_out_date": params.get("return_date"),
        }
        if hotel_model is not None
        else {}
    )
    conversion_service = build_currency_conversion_service(settings)
    snapshot = calculate_trip_budget(
        request_data=request_data,
        selected_flight=flight_model,
        flight_context=flight_ctx,
        selected_hotel=hotel_model,
        hotel_context=hotel_ctx,
        assumptions=_build_assumptions(assumptions_raw, currency),
        target_currency=currency,
        conversion_service=conversion_service,
    )
    return snapshot.model_dump(mode="json")


def _execute_trip_search(
    settings: Settings,
    store: TripStore,
    *,
    origin: str,
    destination: str,
    origin_airport: str | None = None,
    destination_airport: str | None = None,
    departure_date: str | None = None,
    return_date: str | None = None,
    adults: int = 1,
    children: int = 0,
    rooms: int = 1,
    currency: str = "USD",
    hotel_class: str | None = None,
) -> tuple[str, dict[str, Any]]:
    dep, ret = _default_dates(departure_date, return_date)
    curr = (currency or "USD").strip().upper()
    flight_status, flight_message, flights, _ = _run_flight_search(
        origin_airport,
        destination_airport,
        dep,
        ret,
        adults,
        children,
        curr,
    )
    hotel_status, hotel_message, hotels, _ = _run_hotel_search(
        destination,
        dep,
        ret,
        adults,
        children,
        rooms,
        curr,
        hotel_class,
    )
    params = {
        "origin": origin,
        "destination": destination,
        "origin_airport": origin_airport.upper() if origin_airport else None,
        "destination_airport": destination_airport.upper() if destination_airport else None,
        "departure_date": dep,
        "return_date": ret,
        "adults": adults,
        "children": children,
        "rooms": rooms,
        "currency": curr,
        "hotel_class": hotel_class,
    }
    selected_flight_idx = flights[0]["source_result_index"] if flights else None
    selected_hotel_idx = hotels[0]["source_result_index"] if hotels else None
    budget = _compute_budget_dict(
        settings,
        params,
        flights[0] if flights else None,
        hotels[0] if hotels else None,
        None,
        curr,
    )
    summary_lines = [
        f"### Trip Search: {origin} -> {destination} ({dep}{f' to {ret}' if ret else ''})",
        f"- Flights ({flight_status}): {len(flights)} option(s)"
        + (f" — {flight_message}" if flight_message else ""),
        f"- Hotels ({hotel_status}): {len(hotels)} option(s)"
        + (f" — {hotel_message}" if hotel_message else ""),
    ]
    if budget.get("total_estimated_cost") is not None:
        summary_lines.append(
            f"- Estimated total: {budget['total_estimated_cost']} {budget['target_currency']}"
        )
    structured = {
        "view": "search",
        "params": params,
        "flights": flights,
        "hotels": hotels,
        "flight_status": flight_status,
        "flight_message": flight_message,
        "hotel_status": hotel_status,
        "hotel_message": hotel_message,
        "selected_flight_index": selected_flight_idx,
        "selected_hotel_index": selected_hotel_idx,
        "budget": budget,
        "saved_trips": store.list_trips(),
        "integrations": _integration_status(settings),
    }
    return "\n".join(summary_lines), structured


def create_travel_mcp(
    *,
    data_dir: Path | None = None,
    html_path: Path | None = None,
    settings: Settings | None = None,
) -> FastMCP:
    """Create and configure the Northstar Travel Studio FastMCP server."""
    runtime_settings = settings or _load_settings()
    store = TripStore(
        data_dir
        or Path(os.environ.get("TRAVEL_MCP_DATA_DIR") or (PROJECT_ROOT / "mcp_app" / "data"))
    )
    resolved_html_path = html_path or Path(
        os.environ.get("TRAVEL_APP_HTML") or DEFAULT_HTML_PATH
    )

    mcp = FastMCP("Northstar Travel Studio")

    @mcp.resource(
        APP_URI,
        name="Northstar Travel Studio",
        description="Interactive MCP App UI for searching flights, hotels, places, budgets, and saved trips.",
        mime_type="text/html;profile=mcp-app",
        meta={"ui": {"prefersBorder": False}},
    )
    def travel_app_html() -> str:
        target = Path(os.environ.get("TRAVEL_APP_HTML") or resolved_html_path)
        if not target.exists():
            raise FileNotFoundError(f"MCP App bundle not found at {target}")
        return target.read_text(encoding="utf-8")

    @mcp.tool(
        name="open_travel_studio",
        title="Travel Studio",
        description="Open the interactive Northstar Travel Studio workspace to plan trips, compare options, and review saved plans.",
        meta=PANE_META,
    )
    def open_travel_studio(
        origin: str | None = None,
        destination: str | None = None,
        departure_date: str | None = None,
        return_date: str | None = None,
    ) -> CallToolResult:
        dep, ret = _default_dates(departure_date, return_date)
        saved = store.list_trips()
        params = {
            "origin": origin or "San Francisco",
            "destination": destination or "New York",
            "departure_date": dep,
            "return_date": ret,
        }
        return CallToolResult(
            content=[
                TextContent(
                    type="text",
                    text=(
                        f"Opened Northstar Travel Studio ({params['origin']} -> {params['destination']}, "
                        f"{len(saved)} saved trip(s))."
                    ),
                )
            ],
            structuredContent={
                "view": "studio",
                "params": params,
                "saved_trips": saved,
                "integrations": _integration_status(runtime_settings),
            },
        )

    @mcp.tool(
        name="search_trip",
        title="Search Flights and Hotels",
        description="Search live flight and hotel options and open an interactive comparison card in the conversation.",
        meta=INLINE_META,
    )
    def search_trip(
        origin: str = "San Francisco",
        destination: str = "New York",
        origin_airport: str | None = None,
        destination_airport: str | None = None,
        departure_date: str | None = None,
        return_date: str | None = None,
        adults: int = 1,
        children: int = 0,
        rooms: int = 1,
        currency: str = "USD",
        hotel_class: str | None = None,
    ) -> CallToolResult:
        summary, structured = _execute_trip_search(
            runtime_settings,
            store,
            origin=origin,
            destination=destination,
            origin_airport=origin_airport,
            destination_airport=destination_airport,
            departure_date=departure_date,
            return_date=return_date,
            adults=adults,
            children=children,
            rooms=rooms,
            currency=currency,
            hotel_class=hotel_class,
        )
        return CallToolResult(
            content=[TextContent(type="text", text=summary)],
            structuredContent=structured,
        )

    @mcp.tool(meta=APP_ONLY_META)
    def app_search_trip(
        origin: str,
        destination: str,
        origin_airport: str | None = None,
        destination_airport: str | None = None,
        departure_date: str | None = None,
        return_date: str | None = None,
        adults: int = 1,
        children: int = 0,
        rooms: int = 1,
        currency: str = "USD",
        hotel_class: str | None = None,
    ) -> CallToolResult:
        summary, structured = _execute_trip_search(
            runtime_settings,
            store,
            origin=origin,
            destination=destination,
            origin_airport=origin_airport,
            destination_airport=destination_airport,
            departure_date=departure_date,
            return_date=return_date,
            adults=adults,
            children=children,
            rooms=rooms,
            currency=currency,
            hotel_class=hotel_class,
        )
        return CallToolResult(
            content=[TextContent(type="text", text=summary)],
            structuredContent=structured,
        )

    @mcp.tool(meta=APP_ONLY_META)
    def app_calculate_budget(
        params: dict[str, Any],
        selected_flight: dict[str, Any] | None = None,
        selected_hotel: dict[str, Any] | None = None,
        assumptions: dict[str, Any] | None = None,
        target_currency: str = "USD",
    ) -> CallToolResult:
        budget = _compute_budget_dict(
            runtime_settings,
            params,
            selected_flight,
            selected_hotel,
            assumptions,
            target_currency,
        )
        return CallToolResult(
            content=[TextContent(type="text", text="Budget updated.")],
            structuredContent={"budget": budget},
        )

    @mcp.tool(meta=APP_ONLY_META)
    def app_search_places(
        kind: Literal["restaurant", "attraction"],
        latitude: float,
        longitude: float,
        radius_meters: int = 5000,
        limit: int = 12,
    ) -> CallToolResult:
        service = PlacesSearchService(
            GeoapifyPlacesProvider(runtime_settings.geoapify_api_key_value)
        )
        response = service.search(
            kind,
            Decimal(str(latitude)),
            Decimal(str(longitude)),
            radius_meters,
            limit,
        )
        data = response.model_dump(mode="json")
        return CallToolResult(
            content=[TextContent(type="text", text=response.message)],
            structuredContent={"places": data},
        )

    @mcp.tool(meta=APP_ONLY_META)
    def app_generate_itinerary(
        params: dict[str, Any],
        latitude: float,
        longitude: float,
        selected_flight: dict[str, Any] | None = None,
        selected_hotel: dict[str, Any] | None = None,
        budget: dict[str, Any] | None = None,
    ) -> CallToolResult:
        generator = build_itinerary_generator(runtime_settings)
        if generator is None:
            return CallToolResult(
                content=[TextContent(type="text", text="Gemini itinerary generation is not configured.")],
                structuredContent={
                    "itinerary": {
                        "title": "Itinerary unavailable",
                        "days": [],
                        "message": "Configure GEMINI_API_KEY in .env to generate AI itineraries.",
                    }
                },
            )
        dep = date.fromisoformat(str(params.get("departure_date")))
        ret = (
            date.fromisoformat(str(params["return_date"]))
            if params.get("return_date")
            else None
        )
        places_service = PlacesSearchService(
            GeoapifyPlacesProvider(runtime_settings.geoapify_api_key_value)
        )
        restaurants_res = places_service.search(
            "restaurant",
            Decimal(str(latitude)),
            Decimal(str(longitude)),
            5000,
            10,
        )
        attractions_res = places_service.search(
            "attraction",
            Decimal(str(latitude)),
            Decimal(str(longitude)),
            5000,
            10,
        )
        budget_dict = budget or _compute_budget_dict(
            runtime_settings,
            params,
            selected_flight,
            selected_hotel,
            None,
            str(params.get("currency") or "USD"),
        )
        from backend.budget_schemas import TripBudgetSnapshot

        budget_snapshot = TripBudgetSnapshot.model_validate(budget_dict)
        trip_stub = SimpleNamespace(
            origin=params.get("origin", ""),
            destination=params.get("destination", ""),
            departure_date=dep,
            return_date=ret,
            adults=int(params.get("adults") or 1),
            children=int(params.get("children") or 0),
            rooms=int(params.get("rooms") or 1),
        )
        context = {
            "trip": {
                "origin": trip_stub.origin,
                "destination": trip_stub.destination,
                "departure_date": dep.isoformat(),
                "return_date": ret.isoformat() if ret else None,
                "travellers": trip_stub.adults + trip_stub.children,
            },
            "selected_options": {
                "flight": selected_flight,
                "hotel": selected_hotel,
            },
            "budget": budget_dict,
            "restaurants": [p.model_dump(mode="json") for p in restaurants_res.results],
            "attractions": [p.model_dump(mode="json") for p in attractions_res.results],
        }
        try:
            draft = generator.generate(context)
        except ItineraryGenerationError as error:
            return CallToolResult(
                content=[TextContent(type="text", text=str(error))],
                structuredContent={
                    "itinerary": {
                        "title": "Itinerary unavailable",
                        "days": [],
                        "message": str(error),
                    }
                },
            )
        doc = build_itinerary_document(
            trip_stub,  # type: ignore[arg-type]
            draft,
            restaurants_res.results,
            attractions_res.results,
            restaurants_res.status,
            attractions_res.status,
            restaurants_res.attribution_url or attractions_res.attribution_url,
            budget_snapshot,
        )
        return CallToolResult(
            content=[TextContent(type="text", text="Generated day-wise itinerary.")],
            structuredContent={
                "itinerary": {
                    "title": f"{trip_stub.origin} to {trip_stub.destination}",
                    "days": doc["days"],
                }
            },
        )

    @mcp.tool(meta=APP_ONLY_META)
    def app_save_trip(
        title: str,
        params: dict[str, Any],
        selected_flight_index: int | None = None,
        selected_hotel_index: int | None = None,
        flights: list[dict[str, Any]] | None = None,
        hotels: list[dict[str, Any]] | None = None,
        budget: dict[str, Any] | None = None,
        assumptions: dict[str, Any] | None = None,
        trip_id: str | None = None,
    ) -> CallToolResult:
        saved = store.save_trip(
            {
                "id": trip_id,
                "title": title,
                "params": params,
                "selected_flight_index": selected_flight_index,
                "selected_hotel_index": selected_hotel_index,
                "flights": flights or [],
                "hotels": hotels or [],
                "budget": budget,
                "assumptions": assumptions or {},
            }
        )
        return CallToolResult(
            content=[TextContent(type="text", text=f"Saved trip '{title}'.")],
            structuredContent={"saved_trips": saved},
        )

    @mcp.tool(meta=APP_ONLY_META)
    def app_delete_trip(trip_id: str) -> CallToolResult:
        saved = store.delete_trip(trip_id)
        return CallToolResult(
            content=[TextContent(type="text", text="Deleted saved trip.")],
            structuredContent={"saved_trips": saved},
        )

    @mcp.tool(meta=APP_ONLY_META)
    def app_list_trips() -> CallToolResult:
        return CallToolResult(
            content=[TextContent(type="text", text="Loaded saved trips.")],
            structuredContent={
                "saved_trips": store.list_trips(),
                "integrations": _integration_status(runtime_settings),
            },
        )

    return mcp


def main() -> None:
    parser = argparse.ArgumentParser(description="Northstar Travel Studio MCP App server")
    parser.add_argument("--data_dir", type=Path, default=None)
    parser.add_argument("--html", type=Path, default=None)
    args = parser.parse_args()
    server = create_travel_mcp(data_dir=args.data_dir, html_path=args.html)
    server.run()


if __name__ == "__main__":
    main()

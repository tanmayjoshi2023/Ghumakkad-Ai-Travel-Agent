import logging
import os
from collections.abc import Callable
from datetime import datetime, timezone
from pathlib import Path

from alembic.config import Config
from alembic.script import ScriptDirectory
from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy.engine import make_url

from agents.agent import Agent
from agents.email_validation import is_valid_email_address
from agents.observability import recent_provider_statuses
from agents.tools.serpapi_client import clear_serpapi_client_pool
from backend.auth import AuthService, EmailSender, SendGridEmailService
from backend.performance import close_provider_sessions
from backend.bus_search import BusSearchService, build_bus_provider_from_settings
from backend.currency import DatabaseRateCache, build_currency_conversion_service
from backend.database import create_database_engine, create_session_factory
from backend.dependencies import get_current_user, optional_database_session
from backend.geocoding import Geocoder, GeoapifyGeocoder
from backend.itinerary import build_itinerary_generator
from backend.routers.airports import build_airports_router
from backend.routers.auth import build_auth_router
from backend.routers.discover import build_discover_router
from backend.routers.locations import build_location_router
from backend.routers.itineraries import build_itinerary_router
from backend.routers.preferences import build_preferences_router
from backend.routers.searches import build_search_router
from backend.routers.travellers import build_traveller_router
from backend.routers.trips import build_trip_router
from backend.models import User
from backend.models import TravelSearchHistory
from backend.places import GeoapifyPlacesProvider, PlacesSearchService
from backend.schemas import TripPlanningRequest, TripPlanningResponse
from backend.search_orchestration import TripSearchWorker
from backend.service import run_trip_plan
from backend.services.bus_service import BusService
from backend.services.comparison_service import TravelComparisonService
from backend.services.flight_service import FlightSearchService
from backend.services.hotel_service import HotelDiscoveryService
from backend.services.live_discovery import LiveDiscoveryService
from backend.services.location_airport import LocationAirportService
from backend.services.orchestration import TravelSearchOrchestrator
from backend.services.pagination import SearchPaginationStore
from backend.services.recommendations import RecommendationService
from backend.services.search_cache import SingleFlightCache
from backend.settings import Settings
from sqlalchemy.orm import Session

logger = logging.getLogger(__name__)
PROJECT_ROOT = Path(__file__).resolve().parents[1]


def current_migration_heads() -> set[str]:
    config = Config(str(PROJECT_ROOT / "alembic.ini"))
    return set(ScriptDirectory.from_config(config).get_heads())


def create_app(
    settings: Settings | None = None,
    agent_factory: Callable[[list[str]], Agent] | None = None,
    email_sender: EmailSender | None = None,
    geocoder: Geocoder | None = None,
) -> FastAPI:
    runtime_settings = settings or Settings()
    if runtime_settings.app_env == "production":
        validate_production_settings(runtime_settings)

    app = FastAPI(
        title="Ghumakkad Travel Studio API",
        version="2.0.0",
        description="Intelligent multi-modal travel discovery, regional currency, and planning API for Ghumakkad.",
        docs_url=None if runtime_settings.app_env == "production" else "/docs",
        redoc_url=None,
        openapi_url=None if runtime_settings.app_env == "production" else "/openapi.json",
    )
    app.state.settings = runtime_settings
    default_agent_factory = agent_factory or (
        lambda enabled_tools: Agent(enabled_tools=enabled_tools)
    )
    app.state.agent_factory = default_agent_factory
    app.state.database_engine = (
        create_database_engine(runtime_settings) if runtime_settings.database_url_value else None
    )
    app.state.session_factory = (
        create_session_factory(app.state.database_engine)
        if app.state.database_engine is not None
        else None
    )
    rate_cache = (
        DatabaseRateCache(app.state.session_factory)
        if app.state.session_factory is not None
        else None
    )
    app.state.currency_conversion_service = build_currency_conversion_service(
        runtime_settings,
        shared_cache=rate_cache,
    )
    app.state.email_sender = email_sender or SendGridEmailService(runtime_settings)
    app.state.auth_service = AuthService(runtime_settings, app.state.email_sender)
    app.state.geocoder = geocoder or GeoapifyGeocoder(runtime_settings.geoapify_api_key_value)
    app.state.search_cache = SingleFlightCache(
        max_entries=512,
        session_factory=app.state.session_factory,
    )
    app.state.location_airport_service = LocationAirportService(
        app.state.geocoder,
        cache=app.state.search_cache,
        session_factory=app.state.session_factory,
        cache_ttl_seconds=runtime_settings.geocoding_cache_ttl_seconds,
    )
    bus_provider = build_bus_provider_from_settings(runtime_settings)
    app.state.bus_search_service = BusSearchService(
        bus_provider,
        cache_ttl_seconds=runtime_settings.bus_cache_ttl_seconds,
    )
    app.state.flight_search_service = FlightSearchService(
        cache=app.state.search_cache,
        cache_ttl_seconds=runtime_settings.search_cache_ttl_seconds,
    )
    app.state.bus_service = BusService(search_service=app.state.bus_search_service)
    app.state.hotel_discovery_service = HotelDiscoveryService(
        cache=app.state.search_cache,
        cache_ttl_seconds=runtime_settings.search_cache_ttl_seconds,
    )
    app.state.travel_comparison_service = TravelComparisonService(
        app.state.currency_conversion_service
    )
    app.state.travel_orchestrator = TravelSearchOrchestrator(
        location_service=app.state.location_airport_service,
        flight_service=app.state.flight_search_service,
        bus_service=app.state.bus_service,
        hotel_service=app.state.hotel_discovery_service,
        comparison_service=app.state.travel_comparison_service,
        conversion_service=app.state.currency_conversion_service,
    )
    app.state.search_pagination_store = SearchPaginationStore(
        ttl_seconds=runtime_settings.pagination_ttl_seconds,
        session_factory=app.state.session_factory,
    )
    geoapify_places_provider = GeoapifyPlacesProvider(runtime_settings.geoapify_api_key_value)
    app.state.places_search_service = PlacesSearchService(geoapify_places_provider)
    app.state.live_discovery_service = LiveDiscoveryService(
        geocoder=app.state.geocoder,
        geoapify_places=geoapify_places_provider,
    )
    app.state.recommendation_service = RecommendationService(
        geocoder=app.state.geocoder,
        geoapify_places=geoapify_places_provider,
        location_airport_service=app.state.location_airport_service,
    )
    app.state.trip_search_worker = (
        TripSearchWorker(
            app.state.session_factory,
            lambda enabled_tools: app.state.agent_factory(enabled_tools),
            location_service=app.state.location_airport_service,
            flight_service=app.state.flight_search_service,
            hotel_service=app.state.hotel_discovery_service,
            use_modular_services=(
                lambda: agent_factory is None and app.state.agent_factory is default_agent_factory
            ),
        )
        if app.state.session_factory is not None
        else None
    )
    app.state.itinerary_generator = build_itinerary_generator(runtime_settings)

    if runtime_settings.allowed_origins:
        app.add_middleware(
            CORSMiddleware,
            allow_origins=runtime_settings.allowed_origins,
            allow_credentials=True,
            allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE"],
            allow_headers=["Content-Type", "Idempotency-Key", "X-CSRF-Token"],
        )

    @app.middleware("http")
    async def add_security_headers(request: Request, call_next):
        response = await call_next(request)
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("X-Frame-Options", "DENY")
        response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
        response.headers.setdefault(
            "Permissions-Policy", "camera=(), microphone=(), geolocation=()"
        )
        if runtime_settings.app_env == "production":
            response.headers.setdefault(
                "Strict-Transport-Security", "max-age=31536000; includeSubDomains"
            )
        return response
    app.include_router(build_auth_router(runtime_settings.api_prefix))
    app.include_router(build_location_router(runtime_settings.api_prefix))
    app.include_router(build_traveller_router(runtime_settings.api_prefix))
    app.include_router(build_preferences_router(runtime_settings.api_prefix))
    app.include_router(build_airports_router(runtime_settings.api_prefix))
    app.include_router(build_discover_router(runtime_settings.api_prefix))
    app.include_router(build_trip_router(runtime_settings.api_prefix))
    app.include_router(build_itinerary_router(runtime_settings.api_prefix))
    app.include_router(build_search_router(runtime_settings.api_prefix))
    if app.state.trip_search_worker is not None:
        app.add_event_handler("startup", app.state.trip_search_worker.start)
        app.add_event_handler("shutdown", app.state.trip_search_worker.stop)
    if app.state.database_engine is not None:
        app.add_event_handler("shutdown", app.state.database_engine.dispose)
    app.add_event_handler("shutdown", close_provider_sessions)
    app.add_event_handler("shutdown", clear_serpapi_client_pool)

    @app.get("/")
    def root() -> dict[str, object]:
        payload: dict[str, object] = {
            "service": app.title,
            "version": app.version,
            "status": "ok",
            "api_prefix": runtime_settings.api_prefix,
            "health": "/health",
            "readiness": "/health/ready",
            "integrations": "/health/integrations",
        }
        if runtime_settings.app_env != "production":
            payload["docs"] = "/docs"
        return payload

    @app.get(runtime_settings.api_prefix)
    def api_root() -> dict[str, object]:
        return {
            "service": app.title,
            "version": app.version,
            "status": "ok",
            "api_prefix": runtime_settings.api_prefix,
            "endpoints": {
                "auth": f"{runtime_settings.api_prefix}/auth",
                "profile": f"{runtime_settings.api_prefix}/users/me/profile",
                "locations": f"{runtime_settings.api_prefix}/users/me/locations",
                "trips": f"{runtime_settings.api_prefix}/trips",
                "searches": f"{runtime_settings.api_prefix}/trips/searches",
            },
        }

    @app.get("/health/live")
    def liveness() -> dict[str, str]:
        return {"status": "ok"}

    @app.get("/health")
    def health() -> dict[str, str]:
        return {"status": "ok"}

    @app.get("/health/integrations")
    def integration_status() -> dict[str, object]:
        tracing_enabled = os.getenv("ENABLE_LANGSMITH_TRACING", "false").strip().lower() in {
            "1",
            "true",
            "yes",
        }
        langsmith_configured = bool(
            os.getenv("LANGCHAIN_API_KEY") or os.getenv("LANGSMITH_API_KEY")
        )
        return {
            "status": "configuration_only",
            "connectivity_checked": False,
            "recent_observations": recent_provider_statuses(
                ["gemini", "serpapi", "geoapify", "sendgrid"]
            ),
            "integrations": {
                "database": "configured" if runtime_settings.database_url_value else "not_configured",
                "gemini": (
                    "configured" if runtime_settings.has_gemini_credentials else "not_configured"
                ),
                "serpapi": (
                    "configured"
                    if runtime_settings.serpapi_api_key_value
                    else "not_configured"
                ),
                "flight_provider": (
                    "configured"
                    if runtime_settings.serpapi_api_key_value
                    else "not_configured"
                ),
                "hotel_provider": (
                    "configured"
                    if runtime_settings.serpapi_api_key_value
                    else "not_configured"
                ),
                "geoapify": (
                    "configured"
                    if runtime_settings.geoapify_api_key_value
                    else "not_configured"
                ),
                "sendgrid": (
                    "configured"
                    if runtime_settings.sendgrid_api_key_value
                    and is_valid_email_address(
                        (runtime_settings.sendgrid_from_email or "").strip()
                    )
                    else "not_configured"
                ),
                "langsmith": (
                    "configured"
                    if tracing_enabled and langsmith_configured
                    else "disabled"
                    if not tracing_enabled
                    else "not_configured"
                ),
                "maptiler": "not_configured",
            },
        }

    @app.get("/health/ready")
    def readiness() -> JSONResponse:
        auth_secret = runtime_settings.auth_secret_key_value
        sender = (runtime_settings.sendgrid_from_email or "").strip()
        sendgrid_configured = (
            runtime_settings.sendgrid_api_key_value is not None
            and is_valid_email_address(sender)
        )
        auth_configured = (
            auth_secret is not None
            and len(auth_secret.encode("utf-8")) >= 32
            and sendgrid_configured
        )
        provider_configuration = {
            "gemini": runtime_settings.has_gemini_credentials,
            "serpapi": runtime_settings.serpapi_api_key_value is not None,
            "geoapify": runtime_settings.geoapify_api_key_value is not None,
            "sendgrid": sendgrid_configured,
        }
        recent_statuses = recent_provider_statuses(list(provider_configuration))
        checks = {
            name: (
                recent_statuses[name]
                if configured
                else "not_configured"
            )
            for name, configured in provider_configuration.items()
        }
        database_ready = app.state.database_engine is not None
        if database_ready:
            try:
                with app.state.database_engine.connect() as connection:
                    database_ready = connection.exec_driver_sql("SELECT 1").scalar_one() == 1
                    if database_ready:
                        applied_revisions = {
                            row[0]
                            for row in connection.exec_driver_sql(
                                "SELECT version_num FROM alembic_version"
                            ).fetchall()
                        }
                        expected_revisions = current_migration_heads()
                        database_ready = bool(expected_revisions) and (
                            applied_revisions == expected_revisions
                        )
            except Exception as error:
                logger.warning(
                    "Readiness database check failed (%s).",
                    type(error).__name__,
                )
                database_ready = False
        checks["database"] = "ready" if database_ready else (
            "not_ready" if app.state.database_engine is not None else "not_configured"
        )
        ready = (
            auth_configured
            and all(provider_configuration.values())
            and database_ready
            and all(status != "not_ready" for status in recent_statuses.values())
        )
        return JSONResponse(
            status_code=200 if ready else 503,
            content={"status": "ready" if ready else "not_ready", "checks": checks},
        )

    @app.post(
        f"{runtime_settings.api_prefix}/trips/plan",
        response_model=TripPlanningResponse,
    )
    def plan_trip(
        trip_request: TripPlanningRequest,
        request: Request,
        user: User = Depends(get_current_user),
        db: Session | None = Depends(optional_database_session),
    ) -> TripPlanningResponse:
        if not runtime_settings.has_gemini_credentials:
            raise HTTPException(
                status_code=503,
                detail="Travel planning is not configured. Check the server environment.",
            )
        enabled_tools = [
            "flights_finder" if category == "flights" else "hotels_finder"
            for category in trip_request.requested_categories
        ]
        try:
            agent = request.app.state.agent_factory(enabled_tools)
        except Exception as error:
            logger.error("Travel agent initialization failed (%s).", type(error).__name__)
            raise HTTPException(
                status_code=503,
                detail="Travel planning is temporarily unavailable.",
            ) from error
        try:
            answer, search_outcomes = run_trip_plan(agent, trip_request)
        except Exception as error:
            logger.error("Trip planning failed (%s).", type(error).__name__)
            raise HTTPException(
                status_code=502,
                detail="Travel planning failed. Please try again later.",
            ) from error
        response = TripPlanningResponse(
            answer=answer,
            search_outcomes=search_outcomes,
            generated_at=datetime.now(timezone.utc),
        )
        if db is not None and search_outcomes:
            fingerprint = request.app.state.auth_service.digest(
                trip_request.model_dump_json(),
                "travel-search",
            )
            for outcome in search_outcomes:
                db.add(
                    TravelSearchHistory(
                        user_id=user.id,
                        provider=outcome.provider,
                        category=outcome.category,
                        request_fingerprint=fingerprint,
                        status=outcome.status,
                        result_count=outcome.result_count,
                        error_code="provider_error" if outcome.status == "error" else None,
                    )
                )
            db.commit()
        return response

    return app


def validate_production_settings(settings: Settings) -> None:
    database_url = settings.database_url_value
    try:
        parsed_database_url = make_url(database_url) if database_url else None
    except Exception:
        parsed_database_url = None
    if (
        parsed_database_url is None
        or parsed_database_url.get_backend_name() != "postgresql"
        or parsed_database_url.drivername not in {"postgresql", "postgresql+psycopg"}
    ):
        raise RuntimeError("Production requires a PostgreSQL DATABASE_URL using psycopg.")
    auth_secret = settings.auth_secret_key_value
    if auth_secret is None or len(auth_secret.encode("utf-8")) < 32:
        raise RuntimeError("Production requires an AUTH_SECRET_KEY of at least 32 characters.")
    if not settings.has_gemini_credentials:
        raise RuntimeError("Production requires a configured Gemini API key.")
    if not settings.serpapi_api_key_value:
        raise RuntimeError("Production requires a SerpApi API key.")
    if not settings.sendgrid_api_key_value or not is_valid_email_address(
        (settings.sendgrid_from_email or "").strip()
    ):
        raise RuntimeError("Production requires SendGrid credentials and a valid sender address.")
    if not settings.geoapify_api_key_value:
        raise RuntimeError("Production requires a Geoapify API key for location autocomplete.")
    if not settings.allowed_origins or any(
        not origin.startswith("https://") for origin in settings.allowed_origins
    ):
        raise RuntimeError("Production requires exact HTTPS CORS origins.")


app = create_app()

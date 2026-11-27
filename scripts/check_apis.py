from __future__ import annotations

import argparse
import json
import os
import socket
import sys
import time
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any
from uuid import uuid4

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from alembic.config import Config
from alembic.script import ScriptDirectory
from dotenv import load_dotenv
from langchain_google_genai import ChatGoogleGenerativeAI
from langsmith import Client as LangSmithClient
from sendgrid import SendGridAPIClient
from sqlalchemy import inspect
from sqlalchemy.engine import Connection

from agents.email_validation import is_valid_email_address
from agents.tools.serpapi_client import search_serpapi
from backend.database import create_database_engine
from backend.geocoding import GeoapifyGeocoder
from backend.settings import Settings

REPORT_PATH = ROOT / "reports" / "api_health_report.md"
HEALTH_TIMEOUT_SECONDS = 10
GEMINI_TIMEOUT_SECONDS = 15
VALID_ERROR_CATEGORIES = {
    "authentication",
    "permission_or_scope",
    "model_unavailable",
    "quota_or_rate_limit",
    "provider_unavailable",
    "request_timeout",
    "network_connection",
    "invalid_response",
    "request_rejected",
    "configuration",
    "database_connection",
    "migration_state",
    "provider_error",
    "not_run",
}


class HTTPStatusError(RuntimeError):
    def __init__(self, status_code: int) -> None:
        super().__init__("Provider returned an unsuccessful HTTP status.")
        self.status_code = status_code


@dataclass(frozen=True)
class CheckResult:
    name: str
    status: str
    test: str
    result: str
    response_time_ms: float | None = None
    http_status: int | None = None
    error_category: str | None = None
    recommendation: str = "No action required."
    required: bool = False


def _result(
    name: str,
    status: str,
    test: str,
    result: str,
    *,
    response_time_ms: float | None = None,
    http_status: int | None = None,
    error_category: str | None = None,
    recommendation: str = "No action required.",
    required: bool = False,
) -> CheckResult:
    return CheckResult(
        name=name,
        status=status,
        test=test,
        result=result,
        response_time_ms=(
            round(max(0.0, response_time_ms), 2)
            if response_time_ms is not None
            else None
        ),
        http_status=http_status,
        error_category=error_category,
        recommendation=recommendation,
        required=required,
    )


def _elapsed_ms(started_at: float) -> float:
    return (time.monotonic() - started_at) * 1000


def _error_chain(error: BaseException) -> Iterator[BaseException]:
    seen: set[int] = set()
    current: BaseException | None = error
    while current is not None and id(current) not in seen:
        seen.add(id(current))
        yield current
        current = current.__cause__ or current.__context__


def _http_status(error: BaseException) -> int | None:
    for current in _error_chain(error):
        for candidate in (
            getattr(current, "status_code", None),
            getattr(current, "code", None),
            getattr(getattr(current, "response", None), "status_code", None),
        ):
            try:
                status_code = int(candidate)
            except (TypeError, ValueError):
                continue
            if 100 <= status_code <= 599:
                return status_code
    return None


def _error_category(error: BaseException) -> str:
    for current in _error_chain(error):
        category = getattr(current, "error_category", None)
        if category in VALID_ERROR_CATEGORIES:
            return category

    status_code = _http_status(error)
    if status_code == 429:
        return "quota_or_rate_limit"
    if status_code == 401:
        return "authentication"
    if status_code == 403:
        return "permission_or_scope"
    if status_code == 404:
        return "model_unavailable"
    if status_code is not None and status_code >= 500:
        return "provider_unavailable"
    if status_code is not None and status_code >= 400:
        messages = " ".join(str(item).lower() for item in _error_chain(error))
        if "api key" in messages or "invalid key" in messages or "unauthorized" in messages:
            return "authentication"
        if "quota" in messages or "rate limit" in messages:
            return "quota_or_rate_limit"
        return "request_rejected"

    names = " ".join(type(item).__name__.lower() for item in _error_chain(error))
    if any(term in names for term in ("operationalerror", "dbapierror", "databaseerror")):
        return "database_connection"
    if isinstance(error, (TimeoutError, socket.timeout)) or "timeout" in names:
        return "request_timeout"
    if isinstance(error, (ConnectionError, OSError)) or any(
        term in names for term in ("connection", "connecterror", "operationalerror")
    ):
        return "network_connection"
    if isinstance(error, (ValueError, json.JSONDecodeError)):
        return "invalid_response"
    return "provider_error"


def _recommendation(category: str | None, integration: str | None = None) -> str:
    recommendations = {
        "authentication": "Verify the provider key and account status; do not share the key.",
        "permission_or_scope": "Verify the API key permissions required for this read-only endpoint.",
        "model_unavailable": "Check the configured Gemini model name and whether it is enabled for this account.",
        "quota_or_rate_limit": "Check provider quota and rate limits; retry only after the provider permits it.",
        "provider_unavailable": "Check provider status and retry later.",
        "request_timeout": "Check network latency and provider responsiveness; review the configured timeout.",
        "network_connection": "Check DNS, firewall, proxy, and outbound HTTPS connectivity.",
        "invalid_response": "Check provider/API version compatibility and response parsing.",
        "request_rejected": "Review the request parameters and provider capability requirements.",
        "configuration": "Set the required environment variables using local secrets management.",
        "database_connection": "Verify the PostgreSQL URL/driver, network access, TLS, and database availability.",
        "migration_state": "Review migrations and apply pending migrations through the normal deployment process.",
        "provider_error": "Review provider account status and the integration configuration.",
        "not_run": "Run this script with --live to verify connectivity and authentication.",
    }
    if category == "authentication" and integration == "GEMINI":
        return "Verify the Google AI credential, account status, and configured Gemini model; do not share the key."
    if category == "authentication" and integration == "GEOAPIFY":
        return "Verify the Geoapify key, account status, and API access; do not share the key."
    return recommendations.get(category, "No action required.")


def _skipped(
    name: str,
    test: str,
    variable: str,
    *,
    required: bool,
) -> CheckResult:
    return _result(
        name,
        "SKIPPED",
        test,
        f"Required configuration is missing: {variable}.",
        error_category="configuration",
        recommendation=f"Configure {variable} if this integration is required.",
        required=required,
    )


def _not_run(name: str, test: str, *, required: bool) -> CheckResult:
    return _result(
        name,
        "WARNING",
        test,
        "Configuration is present; live connectivity was not tested.",
        error_category="not_run",
        recommendation=_recommendation("not_run"),
        required=required,
    )


def _failed(
    name: str,
    test: str,
    error: BaseException,
    started_at: float,
    *,
    required: bool,
) -> CheckResult:
    category = _error_category(error)
    return _result(
        name,
        "FAIL",
        test,
        f"The check failed ({category}). Provider details were not recorded.",
        response_time_ms=_elapsed_ms(started_at),
        http_status=_http_status(error),
        error_category=category,
        recommendation=_recommendation(category, name),
        required=required,
    )


def _migration_state(connection: Connection) -> str:
    migration_directory = ROOT / "migrations" / "versions"
    if not migration_directory.is_dir() or not list(migration_directory.glob("*.py")):
        return "migration scripts are unavailable"
    if not inspect(connection).has_table("alembic_version"):
        return "Alembic version table is missing"

    revisions = {
        row[0]
        for row in connection.exec_driver_sql(
            "SELECT version_num FROM alembic_version"
        ).fetchall()
    }
    if not revisions:
        return "Alembic version table has no recorded revision"
    config = Config(str(ROOT / "alembic.ini"))
    heads = set(ScriptDirectory.from_config(config).get_heads())
    if not heads:
        return "migration heads are unavailable"
    return "current" if revisions == heads else "database revision differs from current migration head"


def _check_database(settings: Settings, live: bool) -> CheckResult:
    required = settings.app_env == "production"
    test = "Initialize SQLAlchemy engine; run SELECT 1; inspect pool and Alembic revision."
    if not settings.database_url_value:
        return _skipped("DATABASE", test, "DATABASE_URL", required=required)
    if not live:
        return _not_run("DATABASE", test, required=required)

    started_at = time.monotonic()
    engine = None
    try:
        engine = create_database_engine(settings)
        with engine.connect() as connection:
            if connection.exec_driver_sql("SELECT 1").scalar_one() != 1:
                raise ValueError("Database returned an unexpected SELECT 1 result.")
            migration_state = _migration_state(connection)
        pool = engine.pool
        pool_name = type(pool).__name__
        pool_size = pool.size() if callable(getattr(pool, "size", None)) else None
        details = f"SELECT 1 succeeded; SQLAlchemy pool={pool_name}"
        if pool_size is not None:
            details += f" (size={pool_size})"
        details += f"; {migration_state}."
        migration_current = migration_state == "current"
        return _result(
            "DATABASE",
            "PASS" if migration_current else "WARNING",
            test,
            details,
            response_time_ms=_elapsed_ms(started_at),
            error_category=None if migration_current else "migration_state",
            recommendation=(
                "No action required."
                if migration_current
                else _recommendation("migration_state", "DATABASE")
            ),
            required=required,
        )
    except Exception as error:
        return _failed("DATABASE", test, error, started_at, required=required)
    finally:
        if engine is not None:
            engine.dispose()


def _response_text(content: object) -> str:
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        return "".join(
            item.get("text", "")
            for item in content
            if isinstance(item, dict) and isinstance(item.get("text"), str)
        )
    return ""


def _check_gemini(settings: Settings, live: bool) -> CheckResult:
    required = settings.app_env == "production"
    test = "Send one minimal prompt with SDK retries disabled and a 15-second timeout."
    if not settings.has_gemini_credentials:
        return _skipped(
            "GEMINI",
            test,
            "GEMINI_API_KEY or GOOGLE_API_KEY",
            required=required,
        )
    if not live:
        return _not_run("GEMINI", test, required=required)

    started_at = time.monotonic()
    try:
        model = os.getenv("GEMINI_MODEL", "gemini-3.6-flash")
        client = ChatGoogleGenerativeAI(
            model=model,
            timeout=GEMINI_TIMEOUT_SECONDS,
            max_retries=0,
        )
        response = client.invoke("Reply with OK only.")
        if not _response_text(getattr(response, "content", None)).strip():
            return _result(
                "GEMINI",
                "FAIL",
                test,
                "The provider returned an empty or invalid response.",
                response_time_ms=_elapsed_ms(started_at),
                error_category="invalid_response",
                recommendation=_recommendation("invalid_response"),
                required=required,
            )
        return _result(
            "GEMINI",
            "PASS",
            test,
            "A non-empty model response was received.",
            response_time_ms=_elapsed_ms(started_at),
            required=required,
        )
    except Exception as error:
        return _failed("GEMINI", test, error, started_at, required=required)


def _check_search(
    settings: Settings,
    live: bool,
    *,
    flight_search: bool,
) -> CheckResult:
    name = "FLIGHT PROVIDER" if flight_search else "HOTEL PROVIDER"
    provider = "Google Flights" if flight_search else "Google Hotels"
    test = f"Run one minimal {provider} search through the existing SerpApi client."
    required = settings.app_env == "production"
    if not settings.serpapi_api_key_value:
        return _skipped(name, test, "SERPAPI_API_KEY", required=required)
    if not live:
        return _not_run(name, test, required=required)

    travel_date = (date.today() + timedelta(days=60)).isoformat()
    if flight_search:
        params = {
            "engine": "google_flights",
            "hl": "en",
            "gl": "us",
            "departure_id": "SFO",
            "arrival_id": "LAX",
            "outbound_date": travel_date,
            "type": 2,
            "currency": "USD",
            "adults": 1,
        }
        result_keys = ("best_flights", "other_flights")
    else:
        params = {
            "engine": "google_hotels",
            "hl": "en",
            "gl": "us",
            "q": "London",
            "check_in_date": travel_date,
            "check_out_date": (date.today() + timedelta(days=62)).isoformat(),
            "currency": "USD",
            "adults": 1,
            "rooms": 1,
            "sort_by": 8,
        }
        result_keys = ("properties",)

    started_at = time.monotonic()
    try:
        response = search_serpapi(params)
        counts = []
        for key in result_keys:
            values = response.get(key)
            if values is not None:
                if not isinstance(values, list):
                    raise ValueError("Provider result field has an invalid shape.")
                counts.append(len(values))
        if not counts and not isinstance(response.get("search_metadata"), dict):
            raise ValueError("Provider response is missing search metadata.")
        count = sum(counts)
        return _result(
            name,
            "PASS",
            test,
            f"Provider returned a valid response schema with {count} result(s).",
            response_time_ms=_elapsed_ms(started_at),
            required=required,
        )
    except Exception as error:
        return _failed(name, test, error, started_at, required=required)


def _aggregate_serpapi(results: list[CheckResult], *, required: bool) -> CheckResult:
    statuses = {result.status for result in results}
    if "FAIL" in statuses:
        status = "FAIL"
        category = next(
            (result.error_category for result in results if result.status == "FAIL"),
            "provider_error",
        )
    elif "WARNING" in statuses:
        status, category = "WARNING", "not_run"
    elif "SKIPPED" in statuses:
        status, category = "SKIPPED", "configuration"
    else:
        status, category = "PASS", None
    return _result(
        "SERPAPI",
        status,
        "Aggregate the flight and hotel checks; no additional provider request.",
        f"Flight status: {results[0].status}; hotel status: {results[1].status}.",
        response_time_ms=sum(item.response_time_ms or 0 for item in results),
        error_category=category,
        recommendation=_recommendation(category, "SERPAPI"),
        required=required,
    )


def _check_geoapify(settings: Settings, live: bool) -> CheckResult:
    required = settings.app_env == "production"
    test = "Run one London autocomplete request through the existing Geoapify adapter."
    if not settings.geoapify_api_key_value:
        return _skipped("GEOAPIFY", test, "GEOAPIFY_API_KEY", required=required)
    if not live:
        return _not_run("GEOAPIFY", test, required=required)

    started_at = time.monotonic()
    try:
        geocoder = GeoapifyGeocoder(settings.geoapify_api_key_value)
        suggestions, status_code = geocoder.search_with_status("London", 1)
        return _result(
            "GEOAPIFY",
            "PASS",
            test,
            f"Autocomplete response was valid; {len(suggestions)} normalized suggestion(s).",
            response_time_ms=_elapsed_ms(started_at),
            http_status=status_code,
            required=required,
        )
    except Exception as error:
        return _failed("GEOAPIFY", test, error, started_at, required=required)


def _response_body(response: Any) -> bytes:
    body = response.body
    return body if isinstance(body, bytes) else str(body).encode("utf-8")


def _check_sendgrid(settings: Settings, live: bool) -> CheckResult:
    required = settings.app_env == "production"
    test = "GET /v3/scopes to verify authentication; inspect sender configuration without sending email."
    if not settings.sendgrid_api_key_value:
        return _skipped("SENDGRID", test, "SENDGRID_API_KEY", required=required)
    if not live:
        return _not_run("SENDGRID", test, required=required)

    started_at = time.monotonic()
    client = None
    try:
        client = SendGridAPIClient(api_key=settings.sendgrid_api_key_value)
        client.client.timeout = HEALTH_TIMEOUT_SECONDS
        response = client.client.scopes.get()
        status_code = response.status_code
        if status_code != 200:
            return _failed(
                "SENDGRID",
                test,
                HTTPStatusError(status_code),
                started_at,
                required=required,
            )
        payload = json.loads(_response_body(response))
        if not isinstance(payload, dict) or not isinstance(payload.get("scopes"), list):
            return _result(
                "SENDGRID",
                "FAIL",
                test,
                "The authentication endpoint returned an invalid response schema.",
                response_time_ms=_elapsed_ms(started_at),
                http_status=status_code,
                error_category="invalid_response",
                recommendation=_recommendation("invalid_response"),
                required=required,
            )

        sender = (settings.sendgrid_from_email or "").strip()
        if not is_valid_email_address(sender):
            return _result(
                "SENDGRID",
                "WARNING",
                test,
                "API authentication passed; sender address is missing or invalid.",
                response_time_ms=_elapsed_ms(started_at),
                http_status=status_code,
                error_category="configuration",
                recommendation="Configure SENDGRID_FROM_EMAIL with a valid, verified sender address.",
                required=required,
            )

        try:
            sender_response = client.client.verified_senders.get()
        except Exception as error:
            category = _error_category(error)
            return _result(
                "SENDGRID",
                "WARNING",
                test,
                "API authentication passed; sender verification could not be confirmed.",
                response_time_ms=_elapsed_ms(started_at),
                http_status=_http_status(error) or status_code,
                error_category=category,
                recommendation="Confirm this sender in the SendGrid console and verify API scope for sender lookup.",
                required=required,
            )

        sender_status = sender_response.status_code
        if sender_status != 200:
            category = _error_category(HTTPStatusError(sender_status))
            return _result(
                "SENDGRID",
                "WARNING",
                test,
                f"API authentication passed; sender lookup returned HTTP {sender_status}, so verification could not be confirmed.",
                response_time_ms=_elapsed_ms(started_at),
                http_status=sender_status,
                error_category=category,
                recommendation=(
                    "Verify this sender in the SendGrid console or grant the key read access to verified senders."
                    if category == "permission_or_scope"
                    else _recommendation(category, "SENDGRID")
                ),
                required=required,
            )
        sender_payload = json.loads(_response_body(sender_response))
        senders = sender_payload.get("results") if isinstance(sender_payload, dict) else None
        if not isinstance(senders, list):
            return _result(
                "SENDGRID",
                "WARNING",
                test,
                "API authentication passed; sender verification response was not recognized.",
                response_time_ms=_elapsed_ms(started_at),
                http_status=sender_status,
                error_category="invalid_response",
                recommendation=_recommendation("invalid_response"),
                required=required,
            )
        sender_verified = any(
            isinstance(item, dict)
            and isinstance(item.get("from_email"), str)
            and item["from_email"].strip().casefold() == sender.casefold()
            for item in senders
        )
        return _result(
            "SENDGRID",
            "PASS" if sender_verified else "WARNING",
            test,
            (
                "API authentication passed and configured sender was listed as verified."
                if sender_verified
                else "API authentication passed, but configured sender was not listed as verified."
            ),
            response_time_ms=_elapsed_ms(started_at),
            http_status=sender_status,
            error_category=None if sender_verified else "configuration",
            recommendation=(
                "No action required."
                if sender_verified
                else "Verify SENDGRID_FROM_EMAIL in the SendGrid console before sending email."
            ),
            required=required,
        )
    except Exception as error:
        return _failed("SENDGRID", test, error, started_at, required=required)
    finally:
        close = getattr(getattr(client, "client", None), "close", None)
        if callable(close):
            close()


def _check_langsmith(live: bool) -> CheckResult:
    test = "Write and complete one trace containing only synthetic health-check metadata."
    tracing_enabled = os.getenv("ENABLE_LANGSMITH_TRACING", "false").strip().lower() in {
        "1",
        "true",
        "yes",
    }
    if not tracing_enabled:
        return _result(
            "LANGSMITH",
            "SKIPPED",
            test,
            "Tracing is disabled; no trace was sent.",
            recommendation="Enable ENABLE_LANGSMITH_TRACING only when tracing is intended.",
        )
    api_key = os.getenv("LANGSMITH_API_KEY") or os.getenv("LANGCHAIN_API_KEY")
    if not api_key:
        return _skipped(
            "LANGSMITH",
            test,
            "LANGSMITH_API_KEY or LANGCHAIN_API_KEY",
            required=False,
        )
    if not live:
        return _not_run("LANGSMITH", test, required=False)

    started_at = time.monotonic()
    client = None
    try:
        client = LangSmithClient(api_key=api_key, timeout_ms=HEALTH_TIMEOUT_SECONDS * 1000)
        run_id = uuid4()
        trace_start = datetime.now(timezone.utc)
        client.create_run(
            name="api-health-check",
            inputs={"health_check": True},
            run_type="chain",
            project_name=os.getenv("LANGCHAIN_PROJECT", "ai-travel-agent"),
            start_time=trace_start,
            id=run_id,
        )
        client.update_run(
            run_id,
            end_time=datetime.now(timezone.utc),
            outputs={"status": "ok"},
        )
        return _result(
            "LANGSMITH",
            "PASS",
            test,
            "Synthetic trace was submitted to the configured LangSmith project.",
            response_time_ms=_elapsed_ms(started_at),
        )
    except Exception as error:
        return _failed("LANGSMITH", test, error, started_at, required=False)
    finally:
        close = getattr(client, "close", None)
        if callable(close):
            close()


def _isolate_check(
    name: str,
    test: str,
    check: Callable[[], CheckResult],
    *,
    required: bool,
) -> CheckResult:
    started_at = time.monotonic()
    try:
        return check()
    except Exception as error:
        return _failed(name, test, error, started_at, required=required)


def check_integrations(settings: Settings, *, live: bool) -> list[CheckResult]:
    required = settings.app_env == "production"
    database = _isolate_check(
        "DATABASE",
        "Database health check.",
        lambda: _check_database(settings, live),
        required=required,
    )
    gemini = _isolate_check(
        "GEMINI",
        "Gemini health check.",
        lambda: _check_gemini(settings, live),
        required=required,
    )
    flight = _isolate_check(
        "FLIGHT PROVIDER",
        "Flight provider health check.",
        lambda: _check_search(settings, live, flight_search=True),
        required=required,
    )
    hotel = _isolate_check(
        "HOTEL PROVIDER",
        "Hotel provider health check.",
        lambda: _check_search(settings, live, flight_search=False),
        required=required,
    )
    return [
        database,
        gemini,
        _aggregate_serpapi([flight, hotel], required=required),
        flight,
        hotel,
        _check_geoapify(settings, live),
        _result(
            "MAPTILER",
            "NOT CONFIGURED",
            "Repository source/configuration audit; no MapTiler integration is used.",
            "Not used by the application; no request was made.",
            recommendation="No action required unless a MapTiler feature is added.",
        ),
        _check_sendgrid(settings, live),
        _check_langsmith(live),
    ]


def render_report(results: list[CheckResult], *, live: bool) -> str:
    mode = "live connectivity checks" if live else "configuration-only checks"
    lines = [
        "# API Health Report",
        "",
        f"- Generated: {datetime.now(timezone.utc).isoformat()}",
        f"- Mode: {mode}",
        "- Safety: no email, booking, payment, or database write operations were performed.",
        "",
        "| Integration | Status | Test performed | Result | HTTP status | Response time | Error category | Recommendation |",
        "|---|---|---|---|---:|---:|---|---|",
    ]
    for item in results:
        http_status = str(item.http_status) if item.http_status is not None else "N/A"
        response_time = (
            f"{item.response_time_ms:.2f} ms"
            if item.response_time_ms is not None
            else "N/A"
        )
        category = item.error_category or "None"
        values = (
            item.name,
            item.status,
            item.test,
            item.result,
            http_status,
            response_time,
            category,
            item.recommendation,
        )
        lines.append("| " + " | ".join(value.replace("|", "\\|") for value in values) + " |")
    lines.extend(
        [
            "",
            "## Status meanings",
            "",
            "- **PASS**: The relevant connectivity/authentication operation and response were verified.",
            "- **FAIL**: A live check returned an error or invalid response.",
            "- **WARNING**: Connectivity succeeded, but a capability such as sender verification or migration state could not be verified.",
            "- **SKIPPED**: A configured integration was not tested because credentials are missing or an optional feature is disabled.",
            "- **NOT CONFIGURED**: The application does not use this integration.",
            "",
            "Provider response bodies, credentials, database URLs, sender addresses, and exception messages are intentionally excluded.",
            "",
        ]
    )
    return "\n".join(lines)


def print_report(results: list[CheckResult], report_path: Path) -> None:
    for item in results:
        response_time = (
            f"{item.response_time_ms:.2f} ms"
            if item.response_time_ms is not None
            else "N/A"
        )
        print(
            f"{item.name}\n"
            f"Status: {item.status}\n"
            f"Response Time: {response_time}"
        )
        if item.http_status is not None:
            print(f"HTTP Status: {item.http_status}")
        if item.error_category is not None:
            print(f"Error Category: {item.error_category}")
        print(f"Result: {item.result}")
    print(f"\nDetailed report: {report_path}")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Check configured integrations without exposing credentials."
    )
    parser.add_argument(
        "--live",
        action="store_true",
        help="Make bounded external health-check requests (may consume provider quota).",
    )
    parser.add_argument(
        "--report",
        type=Path,
        default=REPORT_PATH,
        help="Markdown report destination.",
    )
    args = parser.parse_args(argv)

    load_dotenv(ROOT / ".env", override=False)
    settings = Settings(_env_file=ROOT / ".env")
    results = check_integrations(settings, live=args.live)
    report_path = args.report if args.report.is_absolute() else ROOT / args.report
    report_path.parent.mkdir(parents=True, exist_ok=True)
    report_path.write_text(render_report(results, live=args.live), encoding="utf-8")
    print_report(results, report_path)

    failed = any(item.status == "FAIL" for item in results)
    required_not_ready = any(
        item.required and item.status in {"SKIPPED", "WARNING"}
        for item in results
    )
    return 1 if failed or required_not_ready else 0


if __name__ == "__main__":
    raise SystemExit(main())

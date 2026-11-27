import hashlib
import os
import threading
import time
from typing import Any

import serpapi
from requests.adapters import HTTPAdapter

from agents.observability import record_api_call
from backend.performance import (
    DEFAULT_POOL_CONNECTIONS,
    DEFAULT_POOL_MAXSIZE,
    compute_retry_delay,
    env_float,
    parse_retry_after_seconds,
)

SERPAPI_TIMEOUT_SECONDS = 10
SERPAPI_CONNECT_TIMEOUT_SECONDS = 3.0
MAX_SEARCH_ATTEMPTS = 2
RETRY_BACKOFF_SECONDS = 0.5

_ORIGINAL_SERPAPI_CLIENT = serpapi.Client
_CLIENT_POOL_LOCK = threading.Lock()
_CLIENT_POOL: dict[tuple[str, float], serpapi.Client] = {}


class SearchConfigurationError(Exception):
    pass


class SearchError(Exception):
    def __init__(
        self,
        message: str,
        *,
        status_code: int | None = None,
        error_category: str | None = None,
    ) -> None:
        super().__init__(message)
        self.status_code = status_code
        self.error_category = error_category


def _is_retryable(error: Exception) -> bool:
    connection_error = getattr(serpapi, 'HTTPConnectionError', None)
    timeout_error = getattr(serpapi, 'TimeoutError', TimeoutError)
    if isinstance(error, (timeout_error, TimeoutError, ConnectionError)):
        return True
    if connection_error is not None and isinstance(error, connection_error):
        return True
    if isinstance(error, serpapi.HTTPError):
        try:
            status_code = int(getattr(error, 'status_code', 0) or 0)
        except (TypeError, ValueError):
            return False
        return status_code == 429 or status_code >= 500
    return False


def _resolve_timeout(params: dict[str, Any]) -> tuple[float, float | int]:
    """Return (connect_timeout, read_timeout) per SerpApi engine without breaking defaults."""
    engine = str(params.get("engine") or "").strip().lower()
    connect_timeout = env_float(
        "SERPAPI_CONNECT_TIMEOUT_SECONDS", SERPAPI_CONNECT_TIMEOUT_SECONDS, minimum=0.5, maximum=15.0
    )
    if engine == "google_flights":
        read_timeout: float | int = env_float(
            "SERPAPI_FLIGHT_TIMEOUT_SECONDS", float(SERPAPI_TIMEOUT_SECONDS), minimum=2.0, maximum=30.0
        )
    elif engine == "google_hotels":
        read_timeout = env_float(
            "SERPAPI_HOTEL_TIMEOUT_SECONDS", float(SERPAPI_TIMEOUT_SECONDS), minimum=2.0, maximum=30.0
        )
    else:
        read_timeout = env_float(
            "SERPAPI_TIMEOUT_SECONDS", float(SERPAPI_TIMEOUT_SECONDS), minimum=2.0, maximum=30.0
        )
    if read_timeout == float(SERPAPI_TIMEOUT_SECONDS):
        read_timeout = SERPAPI_TIMEOUT_SECONDS
    return connect_timeout, read_timeout


def _get_serpapi_client(api_key: str, *, read_timeout: float | int) -> serpapi.Client:
    """Reuse a pooled serpapi.Client (keep-alive session) unless serpapi.Client is mocked."""
    if serpapi.Client is not _ORIGINAL_SERPAPI_CLIENT:
        return serpapi.Client(api_key=api_key, timeout=read_timeout)
    key_digest = hashlib.sha256(api_key.encode("utf-8")).hexdigest()
    cache_key = (key_digest, float(read_timeout))
    with _CLIENT_POOL_LOCK:
        cached = _CLIENT_POOL.get(cache_key)
        if cached is not None:
            return cached
        client = serpapi.Client(api_key=api_key, timeout=read_timeout)
        session = getattr(client, "session", None)
        if session is not None and hasattr(session, "mount"):
            adapter = HTTPAdapter(
                pool_connections=DEFAULT_POOL_CONNECTIONS,
                pool_maxsize=DEFAULT_POOL_MAXSIZE,
                max_retries=0,
            )
            session.mount("https://", adapter)
            session.mount("http://", adapter)
        _CLIENT_POOL[cache_key] = client
        return client


def clear_serpapi_client_pool() -> None:
    """Close and clear pooled SerpApi HTTP sessions cleanly."""
    with _CLIENT_POOL_LOCK:
        clients = list(_CLIENT_POOL.values())
        _CLIENT_POOL.clear()
    for client in clients:
        session = getattr(client, "session", None)
        if session is not None and hasattr(session, "close"):
            try:
                session.close()
            except Exception:
                pass


def _retry_delay_for_error(attempt: int, error: Exception) -> float:
    response = getattr(error, "response", None)
    headers = getattr(response, "headers", None) if response is not None else None
    retry_after = parse_retry_after_seconds(headers)
    return compute_retry_delay(attempt, RETRY_BACKOFF_SECONDS, retry_after=retry_after)


def search_serpapi(params: dict[str, Any]) -> dict[str, Any]:
    api_key = os.getenv('SERPAPI_API_KEY')
    if not api_key:
        raise SearchConfigurationError('SERPAPI_API_KEY is not configured.')

    connect_timeout, read_timeout = _resolve_timeout(params)
    use_real_client = serpapi.Client is _ORIGINAL_SERPAPI_CLIENT
    client = _get_serpapi_client(api_key, read_timeout=read_timeout)
    request_params = dict(params)
    for attempt in range(MAX_SEARCH_ATTEMPTS):
        started_at = time.monotonic()
        try:
            response = (
                client.search(dict(request_params), timeout=(connect_timeout, float(read_timeout)))
                if use_real_client
                else client.search(request_params)
            )
            results = response.as_dict() if hasattr(response, 'as_dict') else response
            if not isinstance(results, dict):
                raise SearchError(
                    'SerpApi returned an invalid response.',
                    error_category='invalid_response',
                )
            if results.get('error'):
                provider_error = str(results['error']).lower()
                if any(term in provider_error for term in ('api key', 'unauthorized', 'invalid key')):
                    error_category = 'authentication'
                elif any(term in provider_error for term in ('quota', 'rate limit', 'limit reached')):
                    error_category = 'quota_or_rate_limit'
                else:
                    error_category = 'provider_error'
                raise SearchError(
                    'SerpApi returned an error response.',
                    error_category=error_category,
                )
        except SearchError as error:
            record_api_call(
                'serpapi',
                success=False,
                duration_seconds=time.monotonic() - started_at,
                status_code=error.status_code,
            )
            raise
        except Exception as error:
            status_code = getattr(error, 'status_code', None)
            record_api_call(
                'serpapi',
                success=False,
                duration_seconds=time.monotonic() - started_at,
                status_code=status_code,
            )
            if attempt + 1 < MAX_SEARCH_ATTEMPTS and _is_retryable(error):
                time.sleep(_retry_delay_for_error(attempt, error))
                continue
            raise SearchError(
                f'SerpApi request failed ({type(error).__name__}).',
                status_code=status_code,
                error_category=(
                    'quota_or_rate_limit'
                    if status_code == 429
                    else 'provider_unavailable'
                    if (status_code or 0) >= 500
                    else None
                ),
            ) from error
        else:
            record_api_call(
                'serpapi',
                success=True,
                duration_seconds=time.monotonic() - started_at,
            )
            return results

    raise SearchError('SerpApi request failed after the retry limit.')

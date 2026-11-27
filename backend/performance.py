from __future__ import annotations

import json
import logging
import os
import random
import threading
import time
from collections.abc import Callable, Iterator, Mapping
from contextlib import contextmanager
from email.utils import parsedate_to_datetime
from typing import Any
from urllib.error import HTTPError as UrllibHTTPError, URLError
from urllib.request import Request

import requests
from requests.adapters import HTTPAdapter

from agents.observability import record_api_call

logger = logging.getLogger(__name__)

_SESSION_LOCK = threading.Lock()
_PROVIDER_SESSIONS: dict[str, requests.Session] = {}

DEFAULT_POOL_CONNECTIONS = 16
DEFAULT_POOL_MAXSIZE = 32
MAX_RETRY_AFTER_SECONDS = 5.0


def build_pooled_session(
    *,
    pool_connections: int = DEFAULT_POOL_CONNECTIONS,
    pool_maxsize: int = DEFAULT_POOL_MAXSIZE,
) -> requests.Session:
    """Create a requests Session configured for HTTP keep-alive connection pooling."""
    session = requests.Session()
    adapter = HTTPAdapter(
        pool_connections=pool_connections,
        pool_maxsize=pool_maxsize,
        max_retries=0,
    )
    session.mount("https://", adapter)
    session.mount("http://", adapter)
    return session


def get_provider_session(provider: str) -> requests.Session:
    """Return a shared, pooled requests Session dedicated to a provider."""
    key = provider.strip().lower() or "default"
    with _SESSION_LOCK:
        existing = _PROVIDER_SESSIONS.get(key)
        if existing is not None:
            return existing
        created = build_pooled_session()
        _PROVIDER_SESSIONS[key] = created
        return created


def close_provider_sessions() -> None:
    """Close and clear all shared provider HTTP sessions (called on app shutdown)."""
    with _SESSION_LOCK:
        sessions = list(_PROVIDER_SESSIONS.values())
        _PROVIDER_SESSIONS.clear()
    for session in sessions:
        try:
            session.close()
        except Exception:  # pragma: no cover - defensive shutdown cleanup
            logger.debug("Ignoring session close error during shutdown.", exc_info=True)


def parse_retry_after_seconds(headers: Mapping[str, Any] | None) -> float | None:
    """Extract numeric or HTTP-date Retry-After seconds clamped to a safe ceiling."""
    if not headers:
        return None
    raw_value: Any = None
    for key, value in headers.items():
        if str(key).lower() == "retry-after":
            raw_value = value
            break
    if raw_value is None:
        return None
    text = str(raw_value).strip()
    if not text:
        return None
    try:
        parsed = float(text)
        if parsed > 0:
            return min(parsed, MAX_RETRY_AFTER_SECONDS)
        return 0.0
    except ValueError:
        try:
            retry_dt = parsedate_to_datetime(text)
            delta = retry_dt.timestamp() - time.time()
            if delta > 0:
                return min(delta, MAX_RETRY_AFTER_SECONDS)
            return 0.0
        except (TypeError, ValueError, OverflowError):
            return None


def compute_retry_delay(
    attempt: int,
    base_seconds: float,
    *,
    retry_after: float | None = None,
    jitter_ratio: float = 0.25,
) -> float:
    """Compute bounded exponential backoff with jitter, honoring Retry-After when supplied."""
    exponential = max(0.0, base_seconds * (2**attempt))
    jitter = random.uniform(0.0, max(0.01, base_seconds * jitter_ratio))
    delay = exponential + jitter
    if retry_after is not None and retry_after > 0:
        delay = max(delay, min(retry_after, MAX_RETRY_AFTER_SECONDS))
    return min(delay, MAX_RETRY_AFTER_SECONDS)


def env_float(name: str, default: float, *, minimum: float = 0.5, maximum: float = 60.0) -> float:
    """Read a bounded positive float environment setting without raising."""
    raw = os.getenv(name)
    if not raw:
        return default
    try:
        parsed = float(raw.strip())
    except ValueError:
        return default
    return max(minimum, min(maximum, parsed))


class ProviderRequestError(RuntimeError):
    """Unified provider HTTP error preserving status code without leaking transport internals."""

    def __init__(self, message: str, *, status_code: int | None = None) -> None:
        super().__init__(message)
        self.status_code = status_code


def fetch_json_with_pool(
    *,
    provider: str,
    url: str,
    headers: Mapping[str, str],
    connect_timeout: float,
    read_timeout: float,
    max_attempts: int = 2,
    retry_backoff_seconds: float = 0.25,
    error_message: str = "Provider request failed.",
    custom_urlopen: Callable[..., Any] | None = None,
) -> tuple[Any, int | None]:
    """Fetch JSON over a pooled provider HTTP session with bounded retries and Retry-After handling."""
    started_at = time.monotonic()
    status_code: int | None = None

    if custom_urlopen is not None:
        request = Request(url, headers=dict(headers))
        try:
            with custom_urlopen(request, timeout=read_timeout) as response:
                status_code = getattr(response, "status", None)
                payload = json.loads(response.read(2_000_000))
        except UrllibHTTPError as error:
            record_api_call(
                provider,
                success=False,
                duration_seconds=time.monotonic() - started_at,
                status_code=error.code,
            )
            raise ProviderRequestError(error_message, status_code=error.code) from None
        except (URLError, TimeoutError, OSError, ValueError):
            record_api_call(
                provider,
                success=False,
                duration_seconds=time.monotonic() - started_at,
                status_code=status_code,
            )
            raise ProviderRequestError(error_message, status_code=status_code) from None
        return payload, status_code

    session = get_provider_session(provider)
    last_status: int | None = None
    for attempt in range(max_attempts):
        attempt_start = time.monotonic()
        try:
            response = session.get(
                url,
                headers=dict(headers),
                timeout=(connect_timeout, read_timeout),
            )
            status_code = response.status_code
            last_status = status_code
            if status_code == 429 or status_code >= 500:
                retry_after = parse_retry_after_seconds(response.headers)
                record_api_call(
                    provider,
                    success=False,
                    duration_seconds=time.monotonic() - attempt_start,
                    status_code=status_code,
                )
                if attempt + 1 < max_attempts:
                    time.sleep(
                        compute_retry_delay(
                            attempt,
                            retry_backoff_seconds,
                            retry_after=retry_after,
                        )
                    )
                    continue
                raise ProviderRequestError(error_message, status_code=status_code)
            if status_code >= 400:
                record_api_call(
                    provider,
                    success=False,
                    duration_seconds=time.monotonic() - attempt_start,
                    status_code=status_code,
                )
                raise ProviderRequestError(error_message, status_code=status_code)
            payload = json.loads(response.content[:2_000_000])
            return payload, status_code
        except ProviderRequestError:
            raise
        except (requests.RequestException, TimeoutError, OSError, ValueError):
            record_api_call(
                provider,
                success=False,
                duration_seconds=time.monotonic() - attempt_start,
                status_code=last_status,
            )
            if attempt + 1 < max_attempts:
                time.sleep(compute_retry_delay(attempt, retry_backoff_seconds))
                continue
            raise ProviderRequestError(error_message, status_code=last_status) from None

    raise ProviderRequestError(error_message, status_code=last_status)


class SearchLatencyTracker:
    """Thread-safe monotonic stage latency and cache-hit tracker scoped to a search execution."""

    def __init__(self, execution_id: str | None = None) -> None:
        self.execution_id = execution_id or "unassigned"
        self._started_at = time.monotonic()
        self._lock = threading.Lock()
        self._stage_ms: dict[str, float] = {}
        self._cache_status: dict[str, str] = {}
        self._initial_ready_ms: float | None = None

    def elapsed_ms(self) -> float:
        return round((time.monotonic() - self._started_at) * 1000.0, 1)

    @contextmanager
    def stage(self, name: str) -> Iterator[None]:
        stage_start = time.monotonic()
        try:
            yield
        finally:
            self.record_duration(name, (time.monotonic() - stage_start) * 1000.0)

    def record_duration(self, name: str, duration_ms: float) -> None:
        rounded = round(max(0.0, duration_ms), 1)
        with self._lock:
            self._stage_ms[name] = rounded

    def set_cache_status(self, key: str, status: str) -> None:
        with self._lock:
            self._cache_status[key] = status

    def mark_initial_ready(self) -> None:
        with self._lock:
            if self._initial_ready_ms is None:
                self._initial_ready_ms = self.elapsed_ms()

    def snapshot(self) -> dict[str, Any]:
        with self._lock:
            total_ms = self.elapsed_ms()
            return {
                "execution_id": self.execution_id,
                "total_ms": total_ms,
                "initial_ready_ms": (
                    self._initial_ready_ms if self._initial_ready_ms is not None else total_ms
                ),
                "stages_ms": dict(self._stage_ms),
                "cache": dict(self._cache_status),
            }

    def emit_log(self, *, event: str = "search.completed", overall_status: str | None = None) -> dict[str, Any]:
        data = self.snapshot()
        logger.info(
            "telemetry=%s execution_id=%s status=%s total_ms=%.1f initial_ready_ms=%.1f stages_ms=%s cache=%s",
            event,
            data["execution_id"],
            overall_status or "unknown",
            data["total_ms"],
            data["initial_ready_ms"],
            data["stages_ms"],
            data["cache"],
        )
        return data

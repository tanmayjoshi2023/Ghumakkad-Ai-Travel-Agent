import logging
import os
import random
import time
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from typing import Callable, TypeVar

from agents.observability import record_api_call

MAX_GEMINI_RETRIES = 3
MAX_GATEWAY_RETRIES = 1
RETRY_DELAYS_SECONDS = (2.0, 5.0, 10.0)
RETRY_JITTER_SECONDS = 0.5
MAX_AUTOMATIC_RETRY_WAIT_SECONDS = 30.0
RETRYABLE_STATUS_CODES = {429, 500, 502, 503, 504}
GATEWAY_STATUS_CODES = {502, 504}
logger = logging.getLogger(__name__)

T = TypeVar('T')

GOOGLE_ERROR_STATUS_NAMES = {
    'RESOURCE_EXHAUSTED': 429,
    'INTERNAL': 500,
    'UNAVAILABLE': 503,
    'DEADLINE_EXCEEDED': 504,
    'GATEWAY_TIMEOUT': 504,
}
GOOGLE_EXCEPTION_STATUS_CODES = {
    'GoogleRateLimitError': 429,
    'GoogleAuthenticationError': 401,
    'GooglePermissionDeniedError': 403,
    'GoogleModelNotFoundError': 404,
    'GoogleInvalidRequestError': 400,
}


class GeminiRequestError(RuntimeError):
    def __init__(self, message: str, status_code: int | None = None):
        super().__init__(message)
        self.status_code = status_code


def _exception_chain(error: Exception):
    seen = set()
    current: Exception | None = error
    while current is not None and id(current) not in seen:
        seen.add(id(current))
        yield current
        current = current.__cause__ or current.__context__


def _status_code(error: Exception) -> int | None:
    for current in _exception_chain(error):
        mapped_status = GOOGLE_EXCEPTION_STATUS_CODES.get(type(current).__name__)
        if mapped_status is not None:
            return mapped_status
        response = getattr(current, 'response', None)
        candidates = (
            getattr(current, 'code', None),
            getattr(current, 'status_code', None),
            getattr(response, 'status_code', None),
            getattr(current, 'status', None),
        )
        for candidate in candidates:
            if isinstance(candidate, str) and candidate.upper() in GOOGLE_ERROR_STATUS_NAMES:
                return GOOGLE_ERROR_STATUS_NAMES[candidate.upper()]
            try:
                status = int(candidate)
            except (TypeError, ValueError):
                continue
            if 100 <= status <= 599:
                return status
    return None


def _retry_after_seconds(error: Exception) -> float | None:
    for current in _exception_chain(error):
        response = getattr(current, 'response', None)
        headers = getattr(response, 'headers', None) or getattr(current, 'headers', None)
        if not headers:
            continue
        value = headers.get('Retry-After') or headers.get('retry-after')
        if not value:
            continue
        try:
            return max(0.0, float(value))
        except (TypeError, ValueError):
            try:
                retry_at = parsedate_to_datetime(str(value))
            except (TypeError, ValueError, OverflowError):
                return None
            if retry_at.tzinfo is None:
                retry_at = retry_at.replace(tzinfo=timezone.utc)
            return max(0.0, (retry_at - datetime.now(timezone.utc)).total_seconds())
    return None


def _sanitized_detail(error: Exception) -> str:
    detail = getattr(error, 'message', None) or str(error) or type(error).__name__
    for name, value in os.environ.items():
        if any(secret_name in name.upper() for secret_name in ('API_KEY', 'SECRET', 'TOKEN')) and value:
            detail = detail.replace(value, '[redacted]')
    return ' '.join(detail.split())[:300]


def _user_message(
    status_code: int | None,
    retries_exhausted: bool = False,
    retry_limit: int = MAX_GEMINI_RETRIES,
) -> str:
    retry_word = 'retry' if retry_limit == 1 else 'retries'
    suffix = (
        f' Automatic retries exhausted after {retry_limit} {retry_word}.'
        if retries_exhausted
        else ''
    )
    if status_code == 429:
        return f'Gemini rate limit or quota reached (HTTP 429). Please wait and check your Google AI quota.{suffix}'
    if status_code == 503:
        return f'Gemini is temporarily overloaded (HTTP 503). Please try again shortly.{suffix}'
    if status_code == 502:
        return f'Gemini returned a temporary gateway error (HTTP 502). Please try again shortly.{suffix}'
    if status_code == 504:
        return f'Gemini gateway timed out (HTTP 504). Please try again shortly.{suffix}'
    if status_code == 500:
        return f'Gemini encountered a temporary internal error (HTTP 500). Please try again shortly.{suffix}'
    if status_code in {401, 403}:
        return 'Gemini authentication failed. Check the configured Gemini API credentials.'
    if status_code == 404:
        return 'The configured Gemini model was not found. Check GEMINI_MODEL.'
    if status_code in {400, 422}:
        return 'Gemini rejected the request. Check the request details and model configuration.'
    return 'Gemini request failed. Please try again or check the application logs.'


def invoke_gemini(call: Callable[[], T]) -> T:
    for retry_index in range(MAX_GEMINI_RETRIES + 1):
        started_at = time.monotonic()
        try:
            response = call()
        except Exception as error:
            record_api_call(
                'gemini',
                success=False,
                duration_seconds=time.monotonic() - started_at,
                status_code=_status_code(error),
            )
            status_code = _status_code(error)
            detail = _sanitized_detail(error)
            if status_code not in RETRYABLE_STATUS_CODES:
                message = (
                    'Gemini request timed out. Please try again.'
                    if 'timeout' in type(error).__name__.lower()
                    else _user_message(status_code)
                )
                logger.error(
                    'Gemini request failed: status=%s error=%s',
                    status_code,
                    detail,
                )
                raise GeminiRequestError(message, status_code) from error

            retry_limit = (
                MAX_GATEWAY_RETRIES
                if status_code in GATEWAY_STATUS_CODES
                else MAX_GEMINI_RETRIES
            )
            if retry_index >= retry_limit:
                logger.error(
                    'Gemini retries exhausted: status=%s retries=%s error=%s',
                    status_code,
                    retry_limit,
                    detail,
                )
                raise GeminiRequestError(
                    _user_message(
                        status_code,
                        retries_exhausted=True,
                        retry_limit=retry_limit,
                    ),
                    status_code,
                ) from error

            base_delay = RETRY_DELAYS_SECONDS[retry_index]
            jitter = random.uniform(0.0, RETRY_JITTER_SECONDS)
            retry_after = _retry_after_seconds(error) or 0.0
            delay = max(base_delay + jitter, retry_after)
            if delay > MAX_AUTOMATIC_RETRY_WAIT_SECONDS:
                logger.warning(
                    'Gemini retry deferred by Retry-After: status=%s wait=%.2fs error=%s',
                    status_code,
                    delay,
                    detail,
                )
                raise GeminiRequestError(
                    f'{_user_message(status_code)} Google requested a longer wait; retry later.',
                    status_code,
                ) from error

            logger.warning(
                'Retrying Gemini request: status=%s retry=%s/%s wait=%.2fs error=%s',
                status_code,
                retry_index + 1,
                retry_limit,
                delay,
                detail,
            )
            time.sleep(delay)
        else:
            usage = getattr(response, 'usage_metadata', None)
            if not isinstance(usage, dict):
                usage = {}

            def token_count(name: str) -> int | None:
                value = usage.get(name)
                return value if isinstance(value, int) and value >= 0 else None

            record_api_call(
                'gemini',
                success=True,
                duration_seconds=time.monotonic() - started_at,
                input_tokens=token_count('input_tokens'),
                output_tokens=token_count('output_tokens'),
            )
            return response

    raise RuntimeError('Gemini retry loop ended unexpectedly.')

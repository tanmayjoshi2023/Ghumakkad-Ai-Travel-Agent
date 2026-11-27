import json
import logging
import os
import threading
import time
from collections import defaultdict
from typing import Any

logger = logging.getLogger(__name__)
logger.setLevel(logging.INFO)
PROVIDER_STATUS_MAX_AGE_SECONDS = 300
_lock = threading.Lock()
_metrics: dict[str, dict[str, Any]] = defaultdict(
    lambda: {
        'calls': 0,
        'successes': 0,
        'failures': 0,
        'duration_seconds': 0.0,
        'input_tokens': 0,
        'output_tokens': 0,
        'estimated_cost_usd': 0.0,
        'unpriced_calls': 0,
        'last_call_success': None,
        'last_call_at_monotonic': None,
    }
)


def _configured_rate(name: str) -> float | None:
    value = os.getenv(name)
    if not value:
        return None
    try:
        rate = float(value)
    except ValueError:
        logger.warning('Ignoring invalid cost configuration: %s', name)
        return None
    if rate < 0:
        logger.warning('Ignoring negative cost configuration: %s', name)
        return None
    return rate


def _estimated_cost(
    provider: str,
    input_tokens: int | None,
    output_tokens: int | None,
) -> float | None:
    if provider == 'gemini':
        input_rate = _configured_rate('GEMINI_INPUT_USD_PER_1M_TOKENS')
        output_rate = _configured_rate('GEMINI_OUTPUT_USD_PER_1M_TOKENS')
        if input_rate is None or output_rate is None or input_tokens is None or output_tokens is None:
            return None
        return (input_tokens * input_rate + output_tokens * output_rate) / 1_000_000

    rate_names = {
        'serpapi': 'SERPAPI_USD_PER_SEARCH',
        'sendgrid': 'SENDGRID_USD_PER_EMAIL',
        'geoapify': 'GEOAPIFY_USD_PER_REQUEST',
    }
    rate_name = rate_names.get(provider)
    return _configured_rate(rate_name) if rate_name else None


def record_api_call(
    provider: str,
    *,
    success: bool,
    duration_seconds: float,
    status_code: int | None = None,
    input_tokens: int | None = None,
    output_tokens: int | None = None,
) -> None:
    estimated_cost = _estimated_cost(provider, input_tokens, output_tokens)
    event = {
        'event': 'external_api_call',
        'provider': provider,
        'success': success,
        'duration_seconds': round(max(0.0, duration_seconds), 4),
        'status_code': status_code,
        'input_tokens': input_tokens,
        'output_tokens': output_tokens,
        'estimated_cost_usd': (
            round(estimated_cost, 8) if estimated_cost is not None else None
        ),
    }
    with _lock:
        metric = _metrics[provider]
        metric['calls'] += 1
        metric['successes' if success else 'failures'] += 1
        metric['duration_seconds'] += event['duration_seconds']
        metric['input_tokens'] += input_tokens or 0
        metric['output_tokens'] += output_tokens or 0
        if estimated_cost is None:
            metric['unpriced_calls'] += 1
        else:
            metric['estimated_cost_usd'] += estimated_cost
        metric['last_call_success'] = success
        metric['last_call_at_monotonic'] = time.monotonic()
    logger.info('external_api_call %s', json.dumps(event, sort_keys=True))


def recent_provider_statuses(providers: list[str]) -> dict[str, str]:
    now = time.monotonic()
    statuses = {}
    with _lock:
        for provider in providers:
            metric = _metrics.get(provider)
            if metric is None:
                statuses[provider] = 'unknown'
                continue
            observed_at = metric['last_call_at_monotonic']
            if (
                not isinstance(observed_at, (int, float))
                or now - observed_at > PROVIDER_STATUS_MAX_AGE_SECONDS
            ):
                statuses[provider] = 'unknown'
            else:
                statuses[provider] = (
                    'ready' if metric['last_call_success'] is True else 'not_ready'
                )
    return statuses


def metrics_snapshot() -> dict[str, dict[str, int | float | bool | None]]:
    with _lock:
        return {
            provider: dict(metric)
            for provider, metric in _metrics.items()
        }

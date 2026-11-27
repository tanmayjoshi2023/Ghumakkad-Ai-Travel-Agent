from datetime import datetime
from typing import Any, Protocol

from backend.result_normalization import normalize_provider_results
from backend.search_schemas import NormalizedTripSearchResult


class SearchAgentRun(Protocol):
    status: str
    results: list[dict[str, Any]]
    provider: str
    completed_at: datetime | None
    provider_request_data: dict[str, Any]


class ComparisonSelectionError(ValueError):
    pass


def select_normalized_result(
    agent_run: SearchAgentRun | None,
    result_index: int | None,
    category: str,
) -> NormalizedTripSearchResult | None:
    if result_index is None:
        return None
    if agent_run is None or agent_run.status != "COMPLETED":
        raise ComparisonSelectionError(
            f"No completed {category} results are available for selection."
        )
    normalized_results = normalize_provider_results(
        category,
        agent_run.results,
        agent_run.provider,
        agent_run.completed_at,
        agent_run.provider_request_data,
    )
    for result in normalized_results:
        if result.source_result_index == result_index:
            return result
    raise ComparisonSelectionError(
        f"The selected {category} result is not available in this search."
    )


def selected_result_snapshot(
    agent_run: SearchAgentRun | None,
    result_index: int | None,
    category: str,
) -> dict[str, object] | None:
    normalized = select_normalized_result(agent_run, result_index, category)
    if normalized is None or agent_run is None or result_index is None:
        return None
    raw_result = next(
        (
            result
            for index, result in enumerate(agent_run.results)
            if index == result_index
        ),
        None,
    )
    if raw_result is None:
        raise ComparisonSelectionError(
            f"The selected {category} result is not available in this search."
        )
    return {
        "normalized": normalized.model_dump(mode="json"),
        "provider_result": raw_result,
    }

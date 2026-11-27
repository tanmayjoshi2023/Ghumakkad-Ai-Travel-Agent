import json
from typing import Any

from langchain_core.messages import HumanMessage, ToolMessage

from agents.agent import MAX_GRAPH_STEPS
from backend.country_currency import currency_name
from backend.schemas import SearchOutcome, TripPlanningRequest


def build_agent_prompt(request: TripPlanningRequest) -> str:
    requested = ', '.join(
        category
        for category in ('flights', 'hotels')
        if category in request.requested_categories
    )
    trip_dates = f'departing {request.departure_date.isoformat()}'
    if request.return_date:
        trip_dates += f' and returning {request.return_date.isoformat()}'

    details = [
        f'Plan a {request.trip_type.replace("_", " ")} trip from {request.origin} to {request.destination}.',
        f'Travel dates: {trip_dates}.',
        f'Travellers: {request.adults} adult(s) and {request.children} child(ren); rooms: {request.rooms}.',
        f'Travel class: {request.travel_class.replace("_", " ")}.',
        f'Search only for these currently supported categories: {requested}.',
        f'Pass {request.budget_currency} as the currency to each provider search tool.',
        'Use verified provider results only. The existing search tools require valid airport codes; ask a follow-up instead of guessing when a code or required detail is unclear.',
    ]
    if request.budget_amount is not None:
        curr_code = request.budget_currency.upper()
        curr_label = currency_name(curr_code)
        details.append(
            f'User Budget: {request.budget_amount} {curr_code} ({curr_label}). '
            f'Strictly interpret this budget amount in {curr_code}; NEVER treat it as USD or convert currencies without explicit user request. '
            'Treat this as a user-provided budget, not as a verified price.'
        )
    if request.travel_styles:
        details.append(f'Travel preferences: {", ".join(request.travel_styles)}.')
    if request.additional_instructions:
        details.append(f'Additional user instructions: {request.additional_instructions}')
    return '\n'.join(details)


def run_trip_plan(agent: Any, request: TripPlanningRequest) -> tuple[str, list[SearchOutcome]]:
    state = agent.graph.invoke(
        {
            'messages': [HumanMessage(content=build_agent_prompt(request))],
            'model_iterations': 0,
            'tool_calls': 0,
            'tool_call_signatures': [],
        },
        config={'recursion_limit': MAX_GRAPH_STEPS},
    )
    messages = state.get('messages', [])
    if not messages:
        raise RuntimeError('The travel workflow returned no messages.')

    answer = _message_text(getattr(messages[-1], 'content', None))
    if not answer.strip():
        raise RuntimeError('The travel workflow returned an empty answer.')

    outcomes = [
        _search_outcome(message)
        for message in messages
        if isinstance(message, ToolMessage)
    ]
    return answer, outcomes


def _message_text(content: object) -> str:
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        return ''.join(
            block.get('text', '')
            for block in content
            if isinstance(block, dict) and isinstance(block.get('text'), str)
        )
    return ''


def _search_outcome(message: ToolMessage) -> SearchOutcome:
    tool_categories = {
        'flights_finder': 'flights',
        'hotels_finder': 'hotels',
    }
    category = tool_categories.get(message.name)
    if category is None:
        raise RuntimeError('The travel workflow returned an unsupported search result.')
    try:
        payload = json.loads(message.content)
    except (TypeError, json.JSONDecodeError):
        return SearchOutcome(
            category=category,
            status='error',
            result_count=0,
            error='Provider response could not be parsed.',
        )
    if not isinstance(payload, dict):
        return SearchOutcome(
            category=category,
            status='error',
            result_count=0,
            error='Provider response had an unexpected format.',
        )
    if payload.get('error'):
        return SearchOutcome(
            category=category,
            status='error',
            result_count=0,
            error=str(payload['error'])[:300],
        )
    results = payload.get('results', [])
    if not isinstance(results, list) or any(not isinstance(item, dict) for item in results):
        return SearchOutcome(
            category=category,
            status='error',
            result_count=0,
            error='Provider results did not match the expected format.',
        )
    return SearchOutcome(
        category=category,
        status='success' if results else 'no_results',
        result_count=len(results),
        results=results,
        provider_context=(
            payload.get("request_context")
            if isinstance(payload.get("request_context"), dict)
            else {}
        ),
    )

from collections.abc import Mapping
from datetime import datetime
from decimal import Decimal, InvalidOperation
import re
from typing import Any, Iterable
from urllib.parse import urlsplit

from backend.search_schemas import (
    NormalizedFlightResponse,
    NormalizedFlightSegmentResponse,
    NormalizedHotelResponse,
    NormalizedTripSearchResult,
)

CURRENCY_CODE = re.compile(r"^[A-Z]{3}$")


def normalize_provider_results(
    category: str,
    results: list[dict[str, Any]],
    provider: str,
    observed_at: datetime | None,
    request_context: Mapping[str, Any] | None = None,
) -> list[NormalizedTripSearchResult]:
    context = request_context or {}
    if category == "flights":
        return [
            normalized
            for index, result in enumerate(results)
            if (
                normalized := _normalize_flight(
                    result, provider, observed_at, index, context
                )
            )
            is not None
        ]
    if category == "hotels":
        return [
            normalized
            for index, result in enumerate(results)
            if (
                normalized := _normalize_hotel(
                    result, provider, observed_at, index, context
                )
            )
            is not None
        ]
    return []


def _normalize_flight(
    result: Mapping[str, Any],
    provider: str,
    observed_at: datetime | None,
    index: int,
    request_context: Mapping[str, Any],
) -> NormalizedFlightResponse | None:
    raw_segments = _mapping_list(result.get("flights"))
    segments = [_normalize_segment(segment) for segment in raw_segments]
    airlines = _distinct(
        segment.airline for segment in segments if segment.airline is not None
    )
    flight_numbers = _distinct(
        segment.flight_number
        for segment in segments
        if segment.flight_number is not None
    )
    airline = " / ".join(airlines) or _text(result.get("airline"))
    flight_number = " / ".join(flight_numbers) or _text(result.get("flight_number"))
    fare = _decimal(result.get("price"))
    if not segments and not airline and not flight_number:
        return None

    layovers = result.get("layovers")
    stops = len(layovers) if isinstance(layovers, list) else (
        len(segments) - 1 if segments else None
    )
    baggage = _distinct(
        value
        for source in [result, *raw_segments]
        if isinstance(source, Mapping)
        for value in _text_list(source.get("extensions"))
    )

    result_currency = _currency(result.get("currency") or result.get("price_currency"))
    request_currency = _currency(request_context.get("currency"))
    return NormalizedFlightResponse(
        airline=airline,
        airline_logo=_safe_url(result.get("airline_logo")),
        flight_number=flight_number,
        departure_time=segments[0].departure_time if segments else None,
        arrival_time=segments[-1].arrival_time if segments else None,
        duration_minutes=_positive_int(result.get("total_duration")),
        stops=stops,
        fare=fare,
        currency=result_currency or request_currency,
        currency_source=(
            "provider_result"
            if result_currency
            else "search_request" if request_currency else None
        ),
        segments=segments,
        baggage_information=baggage,
        booking_url=_safe_url(result.get("booking_url") or result.get("booking_link") or result.get("link")),
        provider=provider,
        observed_at=observed_at,
        source_result_index=index,
    )


def _normalize_segment(value: Mapping[str, Any]) -> NormalizedFlightSegmentResponse:
    departure = _mapping(value.get("departure_airport"))
    arrival = _mapping(value.get("arrival_airport"))
    return NormalizedFlightSegmentResponse(
        airline=_text(value.get("airline")),
        flight_number=_text(value.get("flight_number")),
        departure_airport_name=_text(departure.get("name")),
        departure_airport_code=_text(departure.get("id")),
        departure_time=_text(departure.get("time")),
        arrival_airport_name=_text(arrival.get("name")),
        arrival_airport_code=_text(arrival.get("id")),
        arrival_time=_text(arrival.get("time")),
        duration_minutes=_positive_int(value.get("duration")),
    )


def _normalize_hotel(
    result: Mapping[str, Any],
    provider: str,
    observed_at: datetime | None,
    index: int,
    request_context: Mapping[str, Any],
) -> NormalizedHotelResponse | None:
    name = _text(result.get("name") or result.get("title") or result.get("hotel_name"))
    if name is None:
        return None

    nightly = _mapping(result.get("rate_per_night"))
    total = _mapping(result.get("total_rate"))
    coordinates = _mapping(result.get("gps_coordinates"))
    free_cancellation = result.get("free_cancellation")
    if not isinstance(free_cancellation, bool):
        free_cancellation = None

    result_currency = _currency(result.get("currency") or result.get("price_currency"))
    request_currency = _currency(request_context.get("currency"))
    direct_url = _safe_url(
        result.get("booking_url") or result.get("booking_link") or result.get("link")
    )
    provider_url = _safe_url(
        result.get("serpapi_property_details_link") or result.get("provider_url")
    )
    return NormalizedHotelResponse(
        name=name,
        address=_text(result.get("address") or result.get("neighborhood")),
        rating=_decimal(result.get("overall_rating") or result.get("rating")),
        review_count=_positive_int(result.get("reviews")),
        nightly_price=_decimal(nightly.get("extracted_lowest")),
        nightly_price_label=_text(nightly.get("lowest")),
        nightly_price_before_taxes=_decimal(
            nightly.get("extracted_before_taxes_fees")
        ),
        total_stay_price=_decimal(total.get("extracted_lowest")),
        total_stay_price_label=_text(total.get("lowest")),
        total_stay_price_before_taxes=_decimal(
            total.get("extracted_before_taxes_fees")
        ),
        currency=result_currency or request_currency,
        currency_source=(
            "provider_result"
            if result_currency
            else "search_request" if request_currency else None
        ),
        image_urls=_hotel_images(result),
        amenities=_text_list(result.get("amenities")),
        cancellation_policy=_text(result.get("cancellation_policy")),
        free_cancellation=free_cancellation,
        hotel_class=_text(result.get("hotel_class")) or (
            f"{int(result['extracted_hotel_class'])}-star"
            if isinstance(result.get("extracted_hotel_class"), (int, float))
            else None
        ),
        check_in_time=_text(result.get("check_in_time")),
        check_out_time=_text(result.get("check_out_time")),
        booking_url=direct_url,
        provider_url=provider_url,
        booking_url_kind=(
            "direct_hotel"
            if direct_url
            else "provider_search" if provider_url else None
        ),
        latitude=_decimal(coordinates.get("latitude")),
        longitude=_decimal(coordinates.get("longitude")),
        provider=provider,
        observed_at=observed_at,
        source_result_index=index,
    )


def _hotel_images(result: Mapping[str, Any]) -> list[str]:
    image_values: list[Any] = [result.get("thumbnail")]
    images = result.get("images")
    if isinstance(images, list):
        for image in images:
            if isinstance(image, Mapping):
                image_values.extend(
                    [image.get("original_image"), image.get("thumbnail")]
                )
            else:
                image_values.append(image)
    return _distinct(
        url
        for value in image_values
        if (url := _safe_url(value)) is not None
    )[:5]


def _mapping(value: Any) -> Mapping[str, Any]:
    return value if isinstance(value, Mapping) else {}


def _mapping_list(value: Any) -> list[Mapping[str, Any]]:
    if not isinstance(value, list):
        return []
    return [item for item in value if isinstance(item, Mapping)]


def _text(value: Any) -> str | None:
    if isinstance(value, str) and value.strip():
        return value.strip()
    return None


def _text_list(value: Any) -> list[str]:
    if isinstance(value, list):
        return _distinct(text for item in value if (text := _text(item)) is not None)
    return []


def _distinct(values: Iterable[str]) -> list[str]:
    return list(dict.fromkeys(value for value in values if value))


def _decimal(value: Any) -> Decimal | None:
    if isinstance(value, bool) or not isinstance(value, (str, int, float, Decimal)):
        return None
    try:
        amount = Decimal(str(value).replace(",", "").strip())
    except (InvalidOperation, ValueError):
        return None
    return amount if amount.is_finite() and amount >= 0 else None


def _positive_int(value: Any) -> int | None:
    number = _decimal(value)
    if number is None or number != number.to_integral_value():
        return None
    return int(number)


def _currency(value: Any) -> str | None:
    text = _text(value)
    if text is None:
        return None
    currency = text.upper()
    return currency if CURRENCY_CODE.fullmatch(currency) else None


def _safe_url(value: Any) -> str | None:
    url = _text(value)
    if url is None:
        return None
    try:
        parsed = urlsplit(url)
    except ValueError:
        return None
    if parsed.scheme != "https" or not parsed.hostname:
        return None
    if parsed.username or parsed.password:
        return None
    return url

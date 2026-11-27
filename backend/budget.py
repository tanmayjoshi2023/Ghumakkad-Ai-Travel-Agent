from collections.abc import Mapping
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
import re
from typing import Any

from backend.budget_schemas import (
    BudgetEstimateInput,
    TripBudgetAssumptions,
    TripBudgetLineItem,
    TripBudgetSnapshot,
)
from backend.currency import CurrencyConversionService
from backend.search_schemas import NormalizedFlightResponse, NormalizedHotelResponse

CURRENCY_CODE = re.compile(r"^[A-Z]{3}$")


def calculate_trip_budget(
    request_data: Mapping[str, Any],
    selected_flight: NormalizedFlightResponse | None,
    flight_context: Mapping[str, Any],
    selected_hotel: NormalizedHotelResponse | None,
    hotel_context: Mapping[str, Any],
    assumptions: TripBudgetAssumptions,
    target_currency: str,
    conversion_service: CurrencyConversionService,
) -> TripBudgetSnapshot:
    target = target_currency.upper()
    if not CURRENCY_CODE.fullmatch(target):
        raise ValueError("Target currency must be a three-letter ISO code.")

    adults = _integer(request_data.get("adults"))
    children = _integer(request_data.get("children"))
    traveler_count = adults + children if adults is not None and children is not None else 0
    requested_categories = set(request_data.get("requested_categories", []))
    departure_date = _date(request_data.get("departure_date"))
    return_date = _date(request_data.get("return_date"))
    date_trip_days = (
        (return_date - departure_date).days + 1
        if departure_date is not None and return_date is not None
        else None
    )
    trip_days = date_trip_days or assumptions.trip_days
    hotel_nights = _hotel_nights(hotel_context)
    if date_trip_days is not None and assumptions.trip_days not in (None, date_trip_days):
        trip_days = date_trip_days

    warnings: list[str] = []
    line_items: list[TripBudgetLineItem] = []
    flight_line = _flight_line(
        selected_flight,
        flight_context,
        requested_categories,
        request_data,
        target,
        conversion_service,
    )
    hotel_line, tax_line = _hotel_lines(
        selected_hotel,
        hotel_context,
        requested_categories,
        request_data,
        departure_date,
        return_date,
        assumptions,
        target,
        conversion_service,
    )
    line_items.extend(
        [
            flight_line,
            hotel_line,
            _estimate_line(
                "food",
                assumptions.food_per_person_per_day,
                "per person per day",
                traveler_count,
                trip_days,
                target,
                conversion_service,
            ),
            _estimate_line(
                "local_transport",
                assumptions.local_transport_per_person_per_day,
                "per person per day",
                traveler_count,
                trip_days,
                target,
                conversion_service,
            ),
            _estimate_line(
                "activities",
                assumptions.activities_per_person_per_trip,
                "per person per trip",
                traveler_count,
                1,
                target,
                conversion_service,
            ),
            tax_line,
        ]
    )

    incomplete_lines = [
        item
        for item in line_items
        if not item.included_in_parent
        and item.status
        not in {"quoted", "estimated", "not_requested"}
    ]
    converted_items = [
        item.amount_in_target_currency
        for item in line_items
        if not item.included_in_parent and item.amount_in_target_currency is not None
    ]
    known_subtotal = (
        sum(converted_items, Decimal("0")) if converted_items else None
    )

    budget_amount = _decimal(request_data.get("budget_amount"))
    budget_currency = str(request_data.get("budget_currency") or "").strip().upper()
    budget_conversion = None
    budget_in_target = None
    if budget_amount is not None and CURRENCY_CODE.fullmatch(budget_currency):
        budget_conversion = conversion_service.convert(
            budget_amount,
            budget_currency,
            target,
        )
        if budget_conversion is not None:
            budget_in_target = budget_conversion.converted_amount
        else:
            warnings.append(
                f"Budget conversion from {budget_currency} to {target} is unavailable."
            )
    elif budget_amount is not None:
        warnings.append(
            "Budget currency is missing or invalid; budget comparison skipped without guessing a currency."
        )
    elif budget_amount is None:
        warnings.append("No trip budget was supplied.")

    stale_conversions = [
        item.conversion
        for item in line_items
        if item.conversion is not None and item.conversion.is_stale
    ]
    if budget_conversion is not None and budget_conversion.is_stale:
        stale_conversions.append(budget_conversion)
    if stale_conversions:
        warnings.append(
            "One or more exchange rates are stale; review each rate date before relying on totals."
        )
    if any(item.status == "conversion_unavailable" for item in line_items):
        warnings.append(
            "Some amounts remain in their original currencies and are excluded from target-currency totals."
        )
    if any(
        item.status in {"not_supplied", "not_selected", "not_calculable"}
        and not item.included_in_parent
        for item in line_items
    ):
        warnings.append(
            "The total is incomplete because one or more expense categories are not supplied or calculable."
        )
    if trip_days is None and (
        assumptions.food_per_person_per_day
        or assumptions.local_transport_per_person_per_day
    ):
        warnings.append(
            "Trip duration is required to calculate daily food and local-transport estimates."
        )

    complete = not incomplete_lines and not stale_conversions
    total_estimated_cost = known_subtotal if complete else None
    per_person = (
        total_estimated_cost / traveler_count
        if total_estimated_cost is not None and traveler_count > 0
        else None
    )
    budget_remaining = (
        budget_in_target - total_estimated_cost
        if budget_in_target is not None and total_estimated_cost is not None
        else None
    )
    assumptions_used = [
        "Flight fares are treated as provider quotes for the passenger counts recorded with that search."
        if flight_line.status == "quoted"
        else "",
        "Hotel total-stay quotes are used as returned; reported taxes/fees are informational and not added twice."
        if hotel_line.status == "quoted"
        else "",
    ]
    assumptions_used = [item for item in assumptions_used if item]
    trace: list[str] = []
    for item in line_items:
        if item.amount_in_target_currency is not None:
            rate_info = (
                f" @ {item.conversion.exchange_rate} ({item.conversion.provider}, {item.conversion.rate_date})"
                if item.conversion and item.original_currency != item.target_currency
                else ""
            )
            parent_note = " [included in parent; excluded from sum]" if item.included_in_parent else ""
            trace.append(
                f"{item.category}: {item.original_amount} {item.original_currency} -> "
                f"{item.amount_in_target_currency} {item.target_currency}{rate_info}{parent_note}"
            )
        else:
            trace.append(f"{item.category}: status={item.status} ({item.note or item.price_basis or 'not included'})")
    if budget_in_target is not None:
        rate_note = (
            f" @ {budget_conversion.exchange_rate} ({budget_conversion.provider})"
            if budget_conversion and budget_currency != target
            else ""
        )
        trace.append(f"budget: {budget_amount} {budget_currency} -> {budget_in_target} {target}{rate_note}")
    trace.append(
        f"total: known_subtotal={known_subtotal} {target}, "
        f"total_estimated_cost={total_estimated_cost} {target}, status={'complete' if complete else 'partial' if known_subtotal is not None else 'unavailable'}"
    )
    return TripBudgetSnapshot(
        status=(
            "complete"
            if complete
            else "partial" if known_subtotal is not None else "unavailable"
        ),
        target_currency=target,
        line_items=line_items,
        traveler_count=traveler_count,
        trip_days=trip_days,
        hotel_nights=hotel_nights,
        known_subtotal=known_subtotal,
        total_estimated_cost=total_estimated_cost,
        per_person_estimated_cost=per_person,
        budget_amount=budget_amount,
        budget_currency=budget_currency,
        budget_amount_in_target_currency=budget_in_target,
        budget_conversion=budget_conversion,
        budget_remaining=budget_remaining,
        assumptions=assumptions_used,
        warnings=_distinct(warnings),
        calculation_trace=trace,
    )


def _flight_line(
    flight: NormalizedFlightResponse | None,
    context: Mapping[str, Any],
    requested_categories: set[str],
    request_data: Mapping[str, Any],
    target: str,
    conversion_service: CurrencyConversionService,
) -> TripBudgetLineItem:
    if "flights" not in requested_categories:
        return _unavailable_line(
            "transport", "not_requested", target, "Flights were not requested."
        )
    if flight is None:
        return _unavailable_line(
            "transport",
            "not_selected",
            target,
            "Select a verified flight result to include transport.",
        )
    if flight.fare is None or flight.currency is None:
        return _unavailable_line(
            "transport",
            "not_calculable",
            target,
            "The selected flight has no usable fare amount or currency.",
            amount=flight.fare,
            currency=flight.currency,
        )
    if not _flight_context_matches(context, request_data):
        return _unavailable_line(
            "transport",
            "not_calculable",
            target,
            "Passenger or travel-date context for this provider quote is missing or differs from the trip request.",
            amount=flight.fare,
            currency=flight.currency,
        )
    return _money_line(
        "transport",
        flight.fare,
        flight.currency,
        target,
        conversion_service,
        source_kind="provider_quote",
        price_basis=(
            "Provider fare for the recorded search party "
            f"({context['adults']} adults, {context['children']} children)."
        ),
        note="The fare is used as returned; it is not multiplied by traveler count.",
    )


def _hotel_lines(
    hotel: NormalizedHotelResponse | None,
    context: Mapping[str, Any],
    requested_categories: set[str],
    request_data: Mapping[str, Any],
    departure_date: date | None,
    return_date: date | None,
    assumptions: TripBudgetAssumptions,
    target: str,
    conversion_service: CurrencyConversionService,
) -> tuple[TripBudgetLineItem, TripBudgetLineItem]:
    if "hotels" not in requested_categories:
        return (
            _unavailable_line(
                "accommodation", "not_requested", target, "Hotels were not requested."
            ),
            _unavailable_line(
                "taxes_and_fees",
                "not_requested",
                target,
                "Hotels were not requested.",
                included=True,
            ),
        )
    if hotel is None:
        return (
            _unavailable_line(
                "accommodation",
                "not_selected",
                target,
                "Select a verified hotel result to include accommodation.",
            ),
            _unavailable_line(
                "taxes_and_fees",
                "not_supplied",
                target,
                "No selected hotel provides a tax/fee breakdown.",
                included=True,
            ),
        )
    if hotel.currency is None:
        return (
            _unavailable_line(
                "accommodation",
                "not_calculable",
                target,
                "The selected hotel has no explicit or recorded search currency.",
            ),
            _unavailable_line(
                "taxes_and_fees",
                "not_supplied",
                target,
                "The selected hotel has no usable currency for taxes/fees.",
                included=True,
            ),
        )
    if not _hotel_context_matches(
        context,
        request_data,
        departure_date,
        return_date,
        assumptions,
    ):
        return (
            _unavailable_line(
                "accommodation",
                "not_calculable",
                target,
                "Hotel room, traveler, or date context is missing or differs from the trip request.",
                amount=hotel.total_stay_price or hotel.nightly_price,
                currency=hotel.currency,
            ),
            _unavailable_line(
                "taxes_and_fees",
                "not_supplied",
                target,
                "Hotel search context could not be verified.",
                included=True,
            ),
        )

    nights = _hotel_nights(context)
    rooms = _integer(context.get("rooms"))
    if hotel.total_stay_price is not None:
        accommodation = _money_line(
            "accommodation",
            hotel.total_stay_price,
            hotel.currency,
            target,
            conversion_service,
            source_kind="provider_quote",
            price_basis=f"Provider total-stay amount for the recorded {rooms}-room search.",
            note="Used as returned; no nights/rooms multiplier is applied to a provider total.",
        )
        total_amount = hotel.total_stay_price
        before_taxes = hotel.total_stay_price_before_taxes
    elif hotel.nightly_price is not None and nights is not None and rooms is not None:
        quantity = Decimal(nights * rooms)
        total_amount = hotel.nightly_price * quantity
        accommodation = _money_line(
            "accommodation",
            total_amount,
            hotel.currency,
            target,
            conversion_service,
            source_kind="provider_quote",
            unit_amount=hotel.nightly_price,
            quantity=quantity,
            price_basis=(
                f"Provider rate per night × {nights} nights × {rooms} rooms."
            ),
            status="estimated",
            note="Calculated from the provider's nightly rate and verified search context.",
        )
        before_taxes = (
            hotel.nightly_price_before_taxes * quantity
            if hotel.nightly_price_before_taxes is not None
            else None
        )
    else:
        accommodation = _unavailable_line(
            "accommodation",
            "not_calculable",
            target,
            "A provider stay total or a nightly rate with verified nights and rooms is required.",
            amount=hotel.nightly_price,
            currency=hotel.currency,
        )
        total_amount = None
        before_taxes = None

    if total_amount is not None and before_taxes is not None:
        tax_amount = total_amount - before_taxes
        if tax_amount >= 0:
            taxes = _money_line(
                "taxes_and_fees",
                tax_amount,
                hotel.currency,
                target,
                conversion_service,
                source_kind="provider_component",
                status="included",
                included=True,
                price_basis="Provider total minus its before-taxes-and-fees amount.",
                note="Informational only; already included in accommodation and not added twice.",
            )
        else:
            taxes = _unavailable_line(
                "taxes_and_fees",
                "not_supplied",
                target,
                "Provider tax/fee figures were inconsistent and were not calculated.",
                included=True,
            )
    else:
        taxes = _unavailable_line(
            "taxes_and_fees",
            "not_supplied",
            target,
            "The provider did not return both total and before-taxes/fees amounts.",
            included=True,
        )
    return accommodation, taxes


def _estimate_line(
    category: str,
    estimate: BudgetEstimateInput | None,
    basis: str,
    traveler_count: int,
    days: int | None,
    target: str,
    conversion_service: CurrencyConversionService,
) -> TripBudgetLineItem:
    if estimate is None:
        return _unavailable_line(
            category,
            "not_supplied",
            target,
            f"No {category.replace('_', ' ')} estimate was supplied; it is not treated as zero.",
        )
    if traveler_count < 1:
        return _unavailable_line(
            category,
            "not_calculable",
            target,
            "A valid traveler count is required for per-person estimates.",
            amount=estimate.amount,
            currency=estimate.currency,
            basis=basis,
        )
    if basis == "per person per day" and days is None:
        return _unavailable_line(
            category,
            "not_calculable",
            target,
            "Trip duration is required to calculate this daily estimate.",
            amount=estimate.amount,
            currency=estimate.currency,
            basis=basis,
        )
    quantity = Decimal(
        traveler_count * (days if basis == "per person per day" and days else 1)
    )
    amount = estimate.amount * quantity
    return _money_line(
        category,
        amount,
        estimate.currency,
        target,
        conversion_service,
        source_kind="user_estimate",
        unit_amount=estimate.amount,
        quantity=quantity,
        price_basis=f"{basis} × {quantity} traveler/day unit(s).",
        status="estimated",
        note="User-entered estimate, not a provider quote.",
    )


def _money_line(
    category: str,
    amount: Decimal,
    currency: str,
    target: str,
    conversion_service: CurrencyConversionService,
    *,
    source_kind: str,
    price_basis: str,
    status: str = "quoted",
    note: str | None = None,
    unit_amount: Decimal | None = None,
    quantity: Decimal | None = None,
    included: bool = False,
) -> TripBudgetLineItem:
    conversion = conversion_service.convert(amount, currency, target)
    return TripBudgetLineItem(
        category=category,
        status=status if conversion is not None else "conversion_unavailable",
        source_kind=source_kind,
        original_amount=amount,
        original_currency=currency,
        unit_amount=unit_amount,
        quantity=quantity,
        amount_in_target_currency=(
            conversion.converted_amount if conversion is not None else None
        ),
        target_currency=target,
        price_basis=price_basis,
        included_in_parent=included,
        conversion=conversion,
        note=(
            note
            if conversion is not None
            else f"{note or ''} Conversion from {currency} to {target} is unavailable.".strip()
        ),
    )


def _unavailable_line(
    category: str,
    status: str,
    target: str,
    note: str,
    *,
    amount: Decimal | None = None,
    currency: str | None = None,
    basis: str | None = None,
    included: bool = False,
) -> TripBudgetLineItem:
    return TripBudgetLineItem(
        category=category,
        status=status,
        source_kind=None,
        original_amount=amount,
        original_currency=currency,
        target_currency=target,
        price_basis=basis,
        included_in_parent=included,
        note=note,
    )


def _flight_context_matches(
    context: Mapping[str, Any],
    request_data: Mapping[str, Any],
) -> bool:
    if not {"adults", "children", "outbound_date", "return_date"}.issubset(context):
        return False
    return (
        _integer(context.get("adults")) == _integer(request_data.get("adults"))
        and _integer(context.get("children")) == _integer(request_data.get("children"))
        and context.get("outbound_date") == request_data.get("departure_date")
        and context.get("return_date") == request_data.get("return_date")
    )


def _hotel_context_matches(
    context: Mapping[str, Any],
    request_data: Mapping[str, Any],
    departure_date: date | None,
    return_date: date | None,
    assumptions: TripBudgetAssumptions,
) -> bool:
    required = {
        "adults",
        "children",
        "rooms",
        "check_in_date",
        "check_out_date",
    }
    if not required.issubset(context):
        return False
    if (
        _integer(context.get("adults")) != _integer(request_data.get("adults"))
        or _integer(context.get("children")) != _integer(request_data.get("children"))
        or _integer(context.get("rooms")) != _integer(request_data.get("rooms"))
        or _date(context.get("check_in_date")) != departure_date
    ):
        return False
    check_out = _date(context.get("check_out_date"))
    if return_date is not None:
        return check_out == return_date
    if assumptions.trip_days is None or check_out is None or departure_date is None:
        return False
    return (check_out - departure_date).days == assumptions.trip_days - 1


def _hotel_nights(context: Mapping[str, Any]) -> int | None:
    check_in = _date(context.get("check_in_date"))
    check_out = _date(context.get("check_out_date"))
    if check_in is None or check_out is None or check_out <= check_in:
        return None
    return (check_out - check_in).days


def _date(value: Any) -> date | None:
    if isinstance(value, date) and not isinstance(value, datetime):
        return value
    if isinstance(value, str):
        try:
            return date.fromisoformat(value)
        except ValueError:
            return None
    return None


def _decimal(value: Any) -> Decimal | None:
    if isinstance(value, bool) or not isinstance(value, (str, int, float, Decimal)):
        return None
    try:
        number = Decimal(str(value))
    except (InvalidOperation, ValueError):
        return None
    return number if number.is_finite() and number >= 0 else None


def _integer(value: Any) -> int | None:
    if isinstance(value, bool):
        return None
    try:
        number = int(value)
    except (TypeError, ValueError, OverflowError):
        return None
    return number if number >= 0 and str(number) == str(value) else None


def _distinct(values: list[str]) -> list[str]:
    return list(dict.fromkeys(values))

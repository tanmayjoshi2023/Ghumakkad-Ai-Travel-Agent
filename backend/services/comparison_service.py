from __future__ import annotations

from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, Field

from backend.currency import CurrencyConversionService, quantize_currency_amount
from backend.search_schemas import NormalizedFlightResponse
from backend.services.bus_service import NormalizedBusOption


class TransportComparisonRow(BaseModel):
    mode: Literal["flight", "bus"]
    title: str
    operator_or_airline: str | None = None
    departure_time: str | None = None
    arrival_time: str | None = None
    duration_minutes: int | None = None
    estimated_transfer_minutes: int | None = None
    total_estimated_duration_minutes: int | None = None
    boarding_or_departure_point: str | None = None
    dropping_or_arrival_point: str | None = None
    original_fare: Decimal | None = None
    original_currency: str | None = None
    converted_fare: Decimal | None = None
    target_currency: str
    availability_status: str
    stops: int | None = None
    booking_url: str | None = None
    provider: str
    source_result_index: int


class ComparisonInsight(BaseModel):
    category: Literal["cheapest", "fastest", "best_value", "most_convenient"]
    mode: Literal["flight", "bus"]
    title: str
    summary: str
    reasoning: str
    source_result_index: int


class TravelComparisonReport(BaseModel):
    origin: str
    destination: str
    target_currency: str
    flight_count: int
    bus_count: int
    options: list[TransportComparisonRow] = Field(default_factory=list)
    insights: list[ComparisonInsight] = Field(default_factory=list)
    notes: list[str] = Field(default_factory=list)


class TravelComparisonService:
    """Independent service comparing flight and bus options by cost, time, and convenience."""

    DEFAULT_AIRPORT_TRANSFER_BUFFER_MINUTES = 90

    def __init__(self, conversion_service: CurrencyConversionService | None = None) -> None:
        self._conversion = conversion_service

    def compare(
        self,
        *,
        origin: str,
        destination: str,
        flights: list[NormalizedFlightResponse],
        buses: list[NormalizedBusOption],
        target_currency: str = "USD",
        departure_airport_distance_km: float | None = None,
    ) -> TravelComparisonReport:
        target = target_currency.upper()
        rows: list[TransportComparisonRow] = []

        # Include realistic airport check-in/transfer disclosure when airport distance is known.
        transfer_minutes = self.DEFAULT_AIRPORT_TRANSFER_BUFFER_MINUTES
        if departure_airport_distance_km is not None and departure_airport_distance_km > 20:
            transfer_minutes += int(round((departure_airport_distance_km / 50.0) * 60))

        for flight in flights:
            converted_fare = self._convert_fare(flight.fare, flight.currency, target)
            total_duration = (
                flight.duration_minutes + transfer_minutes
                if flight.duration_minutes is not None
                else None
            )
            dep_code = flight.segments[0].departure_airport_code if flight.segments else None
            arr_code = flight.segments[-1].arrival_airport_code if flight.segments else None
            rows.append(
                TransportComparisonRow(
                    mode="flight",
                    title=f"{flight.airline or 'Flight'} {flight.flight_number or ''}".strip(),
                    operator_or_airline=flight.airline,
                    departure_time=flight.departure_time,
                    arrival_time=flight.arrival_time,
                    duration_minutes=flight.duration_minutes,
                    estimated_transfer_minutes=transfer_minutes,
                    total_estimated_duration_minutes=total_duration,
                    boarding_or_departure_point=dep_code or origin,
                    dropping_or_arrival_point=arr_code or destination,
                    original_fare=flight.fare,
                    original_currency=flight.currency,
                    converted_fare=converted_fare,
                    target_currency=target,
                    availability_status="verified_provider_quote",
                    stops=flight.stops,
                    booking_url=flight.booking_url,
                    provider=flight.provider,
                    source_result_index=flight.source_result_index,
                )
            )

        for bus in buses:
            converted_fare = self._convert_fare(bus.fare, bus.currency, target)
            rows.append(
                TransportComparisonRow(
                    mode="bus",
                    title=f"{bus.operator or 'Bus'} ({bus.bus_type or 'Intercity'})",
                    operator_or_airline=bus.operator,
                    departure_time=bus.departure_time,
                    arrival_time=bus.arrival_time,
                    duration_minutes=bus.duration_minutes,
                    estimated_transfer_minutes=20,
                    total_estimated_duration_minutes=(
                        bus.duration_minutes + 20 if bus.duration_minutes is not None else None
                    ),
                    boarding_or_departure_point=bus.boarding_location or origin,
                    dropping_or_arrival_point=bus.dropping_location or destination,
                    original_fare=bus.fare,
                    original_currency=bus.currency,
                    converted_fare=converted_fare,
                    target_currency=target,
                    availability_status=(
                        f"{bus.seats_available} seats available"
                        if bus.seats_available is not None
                        else "verified_provider_schedule"
                    ),
                    stops=None,
                    booking_url=bus.booking_url,
                    provider=bus.provider,
                    source_result_index=bus.source_result_index,
                )
            )

        insights = self._build_insights(rows, target)
        notes = [
            "Flight door-to-door estimates include an advisory airport check-in and transfer buffer; actual transit time varies.",
            "Original provider fares and currencies are always preserved alongside optional conversions.",
        ]
        if not buses:
            notes.append(
                "Bus schedules are currently unavailable because no licensed bus provider is configured; comparison reflects verified flight options only."
            )
        return TravelComparisonReport(
            origin=origin,
            destination=destination,
            target_currency=target,
            flight_count=len(flights),
            bus_count=len(buses),
            options=rows,
            insights=insights,
            notes=notes,
        )

    def _convert_fare(
        self,
        fare: Decimal | None,
        source_currency: str | None,
        target_currency: str,
    ) -> Decimal | None:
        if fare is None or not source_currency:
            return None
        if source_currency.upper() == target_currency.upper():
            return fare
        if self._conversion is None:
            return None
        conversion = self._conversion.convert(fare, source_currency, target_currency)
        return (
            quantize_currency_amount(conversion.converted_amount, target_currency)
            if conversion
            else None
        )

    @staticmethod
    def _build_insights(rows: list[TransportComparisonRow], target: str) -> list[ComparisonInsight]:
        insights: list[ComparisonInsight] = []
        priced = [r for r in rows if r.converted_fare is not None]
        timed = [r for r in rows if r.total_estimated_duration_minutes is not None]

        if priced:
            cheapest = min(priced, key=lambda r: r.converted_fare or Decimal("999999999"))
            insights.append(
                ComparisonInsight(
                    category="cheapest",
                    mode=cheapest.mode,
                    title=cheapest.title,
                    summary=f"{cheapest.converted_fare} {target} ({cheapest.mode})",
                    reasoning="Lowest verified ticket fare in target currency; verify transfer convenience and stops before choosing.",
                    source_result_index=cheapest.source_result_index,
                )
            )

        if timed:
            fastest = min(timed, key=lambda r: r.total_estimated_duration_minutes or 999999)
            insights.append(
                ComparisonInsight(
                    category="fastest",
                    mode=fastest.mode,
                    title=fastest.title,
                    summary=f"~{fastest.total_estimated_duration_minutes} min door-to-door ({fastest.mode})",
                    reasoning="Shortest total travel duration including estimated boarding/transfer time.",
                    source_result_index=fastest.source_result_index,
                )
            )

        # Best value balances fare + total duration + nonstop bonus
        scored = [r for r in rows if r.converted_fare is not None and r.total_estimated_duration_minutes is not None]
        if scored:
            min_fare = min(float(r.converted_fare or 1) for r in scored) or 1.0
            min_dur = min(float(r.total_estimated_duration_minutes or 1) for r in scored) or 1.0

            def value_score(r: TransportComparisonRow) -> float:
                fare_ratio = float(r.converted_fare or min_fare) / min_fare
                dur_ratio = float(r.total_estimated_duration_minutes or min_dur) / min_dur
                stop_penalty = (r.stops or 0) * 0.2
                return (fare_ratio * 0.55) + (dur_ratio * 0.45) + stop_penalty

            best_value = min(scored, key=value_score)
            insights.append(
                ComparisonInsight(
                    category="best_value",
                    mode=best_value.mode,
                    title=best_value.title,
                    summary=f"{best_value.converted_fare} {target} · ~{best_value.total_estimated_duration_minutes} min",
                    reasoning="Balanced ratio between verified ticket cost, total travel duration, and fewer transfers/stops.",
                    source_result_index=best_value.source_result_index,
                )
            )

        convenient = sorted(
            rows,
            key=lambda r: (
                0 if (r.mode == "flight" and (r.stops or 0) == 0) else (1 if r.mode == "bus" else 2),
                r.total_estimated_duration_minutes or 999999,
            ),
        )
        if convenient:
            top_conv = convenient[0]
            insights.append(
                ComparisonInsight(
                    category="most_convenient",
                    mode=top_conv.mode,
                    title=top_conv.title,
                    summary=(
                        "Nonstop service"
                        if top_conv.mode == "flight" and (top_conv.stops or 0) == 0
                        else f"Direct {top_conv.mode} connection"
                    ),
                    reasoning=(
                        "Requires zero flight layovers, reducing missed-connection risk."
                        if top_conv.mode == "flight" and (top_conv.stops or 0) == 0
                        else "Direct city-to-city boarding without airport security queues."
                        if top_conv.mode == "bus"
                        else "Fewest transfers among available options."
                    ),
                    source_result_index=top_conv.source_result_index,
                )
            )

        return insights

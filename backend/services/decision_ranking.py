"""Deterministic multi-modal travel ranking and recommendation engine."""

from __future__ import annotations

from datetime import datetime
from decimal import Decimal
import re
from typing import Literal

from pydantic import BaseModel, Field

from backend.currency import CurrencyConversionService, quantize_currency_amount
from backend.search_schemas import NormalizedFlightResponse, NormalizedHotelResponse
from backend.services.bus_service import NormalizedBusOption

_TIME_HHMM = re.compile(r"(?:T|\s)(\d{1,2}):(\d{2})")
_STAR_INT = re.compile(r"([1-5])")


class ScoreBreakdown(BaseModel):
    affordability: float
    comfort: float
    speed_convenience: float
    composite_value: float


class TripRecommendationPick(BaseModel):
    category: Literal["cheapest", "best_value", "most_comfortable"]
    label: str
    summary: str
    reasoning: str
    tradeoff_note: str | None = None
    transport_mode: Literal["flight", "bus", "hotel_only"]
    transport_title: str | None = None
    transport_index: int | None = None
    hotel_name: str | None = None
    hotel_index: int | None = None
    total_estimated_cost: Decimal | None = None
    currency: str
    cost_basis: Literal["flight_plus_hotel", "bus_plus_hotel", "transport_only", "hotel_only", "unavailable"]
    budget_fit: Literal["within_budget", "over_budget", "budget_unspecified", "incomplete_pricing"]
    budget_delta: Decimal | None = None
    freshness_status: str = "live"
    booking_urls: list[str] = Field(default_factory=list)
    score_breakdown: ScoreBreakdown


class TravelRecommendationReport(BaseModel):
    currency: str
    budget_amount: Decimal | None = None
    budget_currency: str | None = None
    nights: int
    rooms: int
    picks: list[TripRecommendationPick] = Field(default_factory=list)
    recommended_flight_order: list[int] = Field(default_factory=list)
    recommended_hotel_order: list[int] = Field(default_factory=list)
    methodology: str
    limitations: list[str] = Field(default_factory=list)


def _convert_decimal(
    amount: Decimal | None,
    source_currency: str | None,
    target_currency: str,
    conversion_service: CurrencyConversionService | None,
) -> Decimal | None:
    if amount is None or not source_currency:
        return None
    src = source_currency.strip().upper()
    tgt = target_currency.strip().upper()
    if src == tgt:
        return quantize_currency_amount(amount, tgt)
    if conversion_service is None:
        return None
    converted = conversion_service.convert(amount, src, tgt)
    if converted is None:
        return None
    return quantize_currency_amount(converted.converted_amount, tgt)


def _extract_hour(timestamp: str | None) -> int | None:
    if not timestamp:
        return None
    match = _TIME_HHMM.search(timestamp)
    if match:
        hour = int(match.group(1))
        if 0 <= hour <= 23:
            return hour
    try:
        return datetime.fromisoformat(timestamp.replace("Z", "+00:00")).hour
    except ValueError:
        return None


def _flight_timing_score(flight: NormalizedFlightResponse) -> float:
    score = 10.0
    dep_hour = _extract_hour(flight.departure_time)
    arr_hour = _extract_hour(flight.arrival_time)
    if dep_hour is not None:
        if 7 <= dep_hour <= 20:
            score += 10.0
        elif 6 <= dep_hour <= 22:
            score += 5.0
        else:
            score -= 5.0
    if arr_hour is not None:
        if 8 <= arr_hour <= 22:
            score += 5.0
        elif 0 <= arr_hour <= 5:
            score -= 5.0
    return max(0.0, min(25.0, score))


def _flight_baggage_score(flight: NormalizedFlightResponse, travel_class: str) -> float:
    notes = " ".join(flight.baggage_information).lower()
    score = 0.0
    if any(term in notes for term in ("checked", "bag", "23 kg", "20 kg", "15 kg", "carry-on", "cabin")):
        score += 12.0
    if travel_class in {"business", "first", "premium_economy"}:
        score += 8.0
    if any("below average legroom" in item.lower() for item in flight.baggage_information):
        score -= 4.0
    elif any("above average legroom" in item.lower() or "extra legroom" in item.lower() for item in flight.baggage_information):
        score += 5.0
    return max(0.0, min(20.0, score))


def _bayesian_hotel_rating(hotel: NormalizedHotelResponse) -> float:
    rating = float(hotel.rating) if hotel.rating is not None else 3.5
    reviews = max(0, hotel.review_count or 0)
    # Dampens tiny review counts toward prior 3.8 across 25 pseudo-reviews.
    return (rating * reviews + 3.8 * 25.0) / (reviews + 25.0)


def _hotel_star_class(hotel: NormalizedHotelResponse) -> int:
    if not hotel.hotel_class:
        return 0
    match = _STAR_INT.search(hotel.hotel_class)
    return int(match.group(1)) if match else 0


def score_transport_options(
    *,
    flights: list[NormalizedFlightResponse],
    buses: list[NormalizedBusOption],
    target_currency: str,
    conversion_service: CurrencyConversionService | None,
    travel_class: str = "economy",
) -> list[dict]:
    entries: list[dict] = []
    for flight in flights:
        fare = _convert_decimal(flight.fare, flight.currency, target_currency, conversion_service)
        title = f"{flight.airline or 'Flight'} {flight.flight_number or ''}".strip()
        stops = flight.stops
        stops_score = 40.0 if stops == 0 else (20.0 if stops == 1 else (5.0 if stops is not None else 15.0))
        timing_score = _flight_timing_score(flight)
        baggage_score = _flight_baggage_score(flight, travel_class)
        entries.append(
            {
                "mode": "flight",
                "index": flight.source_result_index,
                "title": title,
                "fare": fare,
                "duration": flight.duration_minutes,
                "stops": stops,
                "raw_comfort": stops_score + timing_score + baggage_score,
                "booking_url": flight.booking_url,
                "observed_at": flight.observed_at.isoformat() if flight.observed_at else None,
            }
        )

    for bus in buses:
        fare = _convert_decimal(bus.fare, bus.currency, target_currency, conversion_service)
        title = f"{bus.operator or 'Bus'} ({bus.bus_type or 'Intercity'})"
        ac_bonus = 18.0 if bus.air_conditioned else 6.0
        sleeper_bonus = 12.0 if bus.sleeper else 4.0
        entries.append(
            {
                "mode": "bus",
                "index": bus.source_result_index,
                "title": title,
                "fare": fare,
                "duration": bus.duration_minutes,
                "stops": 0,
                "raw_comfort": 22.0 + ac_bonus + sleeper_bonus,
                "booking_url": bus.booking_url,
                "observed_at": bus.observed_at,
            }
        )

    fares = [float(e["fare"]) for e in entries if e["fare"] is not None]
    durations = [float(e["duration"]) for e in entries if e["duration"] is not None]
    min_f, max_f = (min(fares), max(fares)) if fares else (0.0, 0.0)
    min_d, max_d = (min(durations), max(durations)) if durations else (0.0, 0.0)

    for entry in entries:
        if entry["fare"] is None:
            affordability = 20.0
        elif max_f == min_f:
            affordability = 100.0
        else:
            affordability = max(0.0, min(100.0, 100.0 * (max_f - float(entry["fare"])) / (max_f - min_f)))

        if entry["duration"] is None:
            speed = 40.0
        elif max_d == min_d:
            speed = 100.0
        else:
            speed = max(0.0, min(100.0, 100.0 * (max_d - float(entry["duration"])) / (max_d - min_d)))

        # Normalize raw_comfort (0..85 max) plus 15% speed ergonomics for comfort score.
        comfort = min(100.0, (entry["raw_comfort"] / 85.0) * 85.0 + speed * 0.15)
        value = affordability * 0.45 + comfort * 0.30 + speed * 0.25
        entry["affordability"] = round(affordability, 1)
        entry["speed"] = round(speed, 1)
        entry["comfort"] = round(comfort, 1)
        entry["value"] = round(value, 1)

    return entries


def score_hotel_options(
    *,
    hotels: list[NormalizedHotelResponse],
    nights: int,
    rooms: int,
    target_currency: str,
    conversion_service: CurrencyConversionService | None,
) -> list[dict]:
    entries: list[dict] = []
    safe_nights = max(1, nights)
    safe_rooms = max(1, rooms)
    for hotel in hotels:
        stay_raw: Decimal | None = hotel.total_stay_price
        if stay_raw is None and hotel.nightly_price is not None:
            stay_raw = hotel.nightly_price * Decimal(safe_nights * safe_rooms)
        stay_cost = _convert_decimal(stay_raw, hotel.currency, target_currency, conversion_service)
        bayes_rating = _bayesian_hotel_rating(hotel)
        star_cls = _hotel_star_class(hotel)
        cancel_bonus = 15.0 if hotel.free_cancellation else 0.0
        amenity_bonus = min(10.0, len(hotel.amenities) * 1.25)
        raw_comfort = ((bayes_rating / 5.0) * 55.0) + (star_cls * 4.0) + cancel_bonus + amenity_bonus
        entries.append(
            {
                "index": hotel.source_result_index,
                "name": hotel.name,
                "stay_cost": stay_cost,
                "rating": float(hotel.rating) if hotel.rating is not None else None,
                "bayes_rating": round(bayes_rating, 2),
                "reviews": hotel.review_count or 0,
                "star_class": star_cls,
                "free_cancellation": bool(hotel.free_cancellation),
                "raw_comfort": min(100.0, raw_comfort),
                "booking_url": hotel.booking_url or hotel.provider_url,
            }
        )

    costs = [float(e["stay_cost"]) for e in entries if e["stay_cost"] is not None]
    min_c, max_c = (min(costs), max(costs)) if costs else (0.0, 0.0)
    for entry in entries:
        if entry["stay_cost"] is None:
            affordability = 20.0
        elif max_c == min_c:
            affordability = 100.0
        else:
            affordability = max(0.0, min(100.0, 100.0 * (max_c - float(entry["stay_cost"])) / (max_c - min_c)))
        comfort = round(min(100.0, entry["raw_comfort"]), 1)
        value = round(affordability * 0.50 + comfort * 0.50, 1)
        entry["affordability"] = round(affordability, 1)
        entry["comfort"] = comfort
        entry["value"] = value
    return entries


def _budget_fit_status(
    total_cost: Decimal | None,
    budget_target: Decimal | None,
) -> tuple[Literal["within_budget", "over_budget", "budget_unspecified", "incomplete_pricing"], Decimal | None]:
    if total_cost is None:
        return "incomplete_pricing", None
    if budget_target is None:
        return "budget_unspecified", None
    delta = budget_target - total_cost
    return ("within_budget" if delta >= 0 else "over_budget"), delta


def evaluate_travel_recommendations(
    *,
    flights: list[NormalizedFlightResponse],
    buses: list[NormalizedBusOption],
    hotels: list[NormalizedHotelResponse],
    nights: int,
    rooms: int,
    target_currency: str,
    conversion_service: CurrencyConversionService | None,
    budget_amount: Decimal | None = None,
    budget_currency: str | None = None,
    travel_class: str = "economy",
    freshness_status: str = "live",
) -> TravelRecommendationReport:
    target = target_currency.strip().upper()
    transport_scored = score_transport_options(
        flights=flights,
        buses=buses,
        target_currency=target,
        conversion_service=conversion_service,
        travel_class=travel_class,
    )
    hotel_scored = score_hotel_options(
        hotels=hotels,
        nights=nights,
        rooms=rooms,
        target_currency=target,
        conversion_service=conversion_service,
    )

    budget_in_target: Decimal | None = None
    if budget_amount is not None and budget_currency:
        budget_in_target = _convert_decimal(budget_amount, budget_currency, target, conversion_service)

    flight_order = [
        e["index"]
        for e in sorted(
            (e for e in transport_scored if e["mode"] == "flight"),
            key=lambda x: (-x["value"], float(x["fare"] or Decimal("999999999"))),
        )
    ]
    hotel_order = [
        e["index"]
        for e in sorted(
            hotel_scored,
            key=lambda x: (-x["value"], float(x["stay_cost"] or Decimal("999999999"))),
        )
    ]

    # Build candidate packages (top transport x top hotels, or single-mode when one category unavailable).
    top_transports = sorted(transport_scored, key=lambda x: (-x["value"], float(x["fare"] or Decimal("999999999"))))[:8]
    cheapest_t = min(
        (e for e in transport_scored if e["fare"] is not None),
        key=lambda x: float(x["fare"]),
        default=None,
    )
    comfortable_t = max(transport_scored, key=lambda x: (x["comfort"], x["speed"]), default=None)
    for extra in (cheapest_t, comfortable_t):
        if extra is not None and all((extra["mode"], extra["index"]) != (t["mode"], t["index"]) for t in top_transports):
            top_transports.append(extra)

    top_hotels = sorted(hotel_scored, key=lambda x: (-x["value"], float(x["stay_cost"] or Decimal("999999999"))))[:8]
    cheapest_h = min(
        (h for h in hotel_scored if h["stay_cost"] is not None),
        key=lambda x: float(x["stay_cost"]),
        default=None,
    )
    comfortable_h = max(hotel_scored, key=lambda x: (x["comfort"], x["bayes_rating"]), default=None)
    for extra in (cheapest_h, comfortable_h):
        if extra is not None and all(extra["index"] != h["index"] for h in top_hotels):
            top_hotels.append(extra)

    candidates: list[dict] = []
    if top_transports and top_hotels:
        for t in top_transports:
            for h in top_hotels:
                total = (
                    quantize_currency_amount(t["fare"] + h["stay_cost"], target)
                    if t["fare"] is not None and h["stay_cost"] is not None
                    else None
                )
                basis = "flight_plus_hotel" if t["mode"] == "flight" else "bus_plus_hotel"
                comfort = round(t["comfort"] * 0.55 + h["comfort"] * 0.45, 1)
                speed = t["speed"]
                afford = round(t["affordability"] * 0.50 + h["affordability"] * 0.50, 1)
                value = round(afford * 0.40 + comfort * 0.40 + speed * 0.20, 1)
                candidates.append(
                    {
                        "t": t,
                        "h": h,
                        "total": total,
                        "basis": basis,
                        "affordability": afford,
                        "comfort": comfort,
                        "speed": speed,
                        "value": value,
                    }
                )
    elif top_transports:
        for t in top_transports:
            candidates.append(
                {
                    "t": t,
                    "h": None,
                    "total": t["fare"],
                    "basis": "transport_only",
                    "affordability": t["affordability"],
                    "comfort": t["comfort"],
                    "speed": t["speed"],
                    "value": t["value"],
                }
            )
    elif top_hotels:
        for h in top_hotels:
            candidates.append(
                {
                    "t": None,
                    "h": h,
                    "total": h["stay_cost"],
                    "basis": "hotel_only",
                    "affordability": h["affordability"],
                    "comfort": h["comfort"],
                    "speed": 50.0,
                    "value": h["value"],
                }
            )

    def _pkg_key(c: dict) -> tuple[str | None, int | None, int | None]:
        return (
            c["t"]["mode"] if c["t"] else None,
            c["t"]["index"] if c["t"] else None,
            c["h"]["index"] if c["h"] else None,
        )

    picks: list[TripRecommendationPick] = []
    if candidates:
        priced_candidates = [c for c in candidates if c["total"] is not None]
        cheapest_pkg = (
            min(priced_candidates, key=lambda c: (float(c["total"]), -c["comfort"]))
            if priced_candidates
            else candidates[0]
        )
        comfort_pkg = max(
            candidates,
            key=lambda c: (
                c["comfort"],
                c["speed"],
                -float(c["total"]) if c["total"] is not None else -999999999.0,
            ),
        )
        # Respect strict budget constraints and verified pricing completeness for Best Value when viable options exist.
        within_budget_candidates = (
            [c for c in priced_candidates if c["total"] <= budget_in_target]
            if budget_in_target is not None
            else []
        )
        value_pool = within_budget_candidates or priced_candidates or candidates
        value_ranked = sorted(
            value_pool,
            key=lambda c: (
                -c["value"],
                -c["comfort"],
                float(c["total"]) if c["total"] is not None else 999999999.0,
            ),
        )
        best_value_pkg = value_ranked[0]
        if _pkg_key(best_value_pkg) == _pkg_key(cheapest_pkg) and len(value_ranked) > 1:
            for alt in value_ranked[1:]:
                if _pkg_key(alt) != _pkg_key(cheapest_pkg) and alt["comfort"] >= cheapest_pkg["comfort"] + 5.0:
                    if cheapest_pkg["total"] is None or alt["total"] is None or float(alt["total"]) <= float(cheapest_pkg["total"]) * 1.75:
                        best_value_pkg = alt
                        break

        specs = [
            ("cheapest", "Cheapest", cheapest_pkg),
            ("best_value", "Best Value", best_value_pkg),
            ("most_comfortable", "Most Comfortable", comfort_pkg),
        ]
        for cat, label, pkg in specs:
            t = pkg["t"]
            h = pkg["h"]
            fit, delta = _budget_fit_status(pkg["total"], budget_in_target)
            urls = [u for u in (t["booking_url"] if t else None, h["booking_url"] if h else None) if u]
            summary_parts = []
            if t:
                summary_parts.append(t["title"])
            if h:
                summary_parts.append(h["name"])
            summary = " + ".join(summary_parts) or "Option summary"

            tradeoff: str | None = None
            if cat == "best_value" and _pkg_key(pkg) != _pkg_key(cheapest_pkg) and pkg["total"] is not None and cheapest_pkg["total"] is not None:
                extra_cost = pkg["total"] - cheapest_pkg["total"]
                tradeoff = f"+{extra_cost} {target} vs cheapest for comfort score {pkg['comfort']}/100"
            elif cat == "most_comfortable" and _pkg_key(pkg) != _pkg_key(cheapest_pkg) and pkg["total"] is not None and cheapest_pkg["total"] is not None:
                extra_cost = pkg["total"] - cheapest_pkg["total"]
                tradeoff = f"+{extra_cost} {target} vs cheapest for top rating/nonstop comfort"

            if cat == "cheapest":
                reasoning = "Lowest verified combined cost in target currency without inventing unquoted discounts."
            elif cat == "best_value":
                reasoning = (
                    "Balances fare affordability (40%), hotel rating confidence & free cancellation/baggage comfort (40%), "
                    "and shorter stops/transit duration (20%)."
                )
            else:
                reasoning = (
                    "Prioritizes nonstop daytime flights, cabin/checked baggage allowances, higher hotel star class, "
                    "Bayesian-confidence guest ratings, and free cancellation over lowest fare."
                )

            picks.append(
                TripRecommendationPick(
                    category=cat,
                    label=label,
                    summary=summary,
                    reasoning=reasoning,
                    tradeoff_note=tradeoff,
                    transport_mode=t["mode"] if t else "hotel_only",
                    transport_title=t["title"] if t else None,
                    transport_index=t["index"] if t else None,
                    hotel_name=h["name"] if h else None,
                    hotel_index=h["index"] if h else None,
                    total_estimated_cost=pkg["total"],
                    currency=target,
                    cost_basis=pkg["basis"],
                    budget_fit=fit,
                    budget_delta=delta,
                    freshness_status=freshness_status,
                    booking_urls=urls,
                    score_breakdown=ScoreBreakdown(
                        affordability=pkg["affordability"],
                        comfort=pkg["comfort"],
                        speed_convenience=pkg["speed"],
                        composite_value=pkg["value"],
                    ),
                )
            )

    limitations = [
        "Numeric scores and cost comparisons are strictly deterministic from provider-returned quotes.",
        "Package totals reflect Transport + Hotel only and exclude unquoted meals, local transit, entrance fees, and paid airline baggage upgrades.",
    ]
    if budget_amount is not None and not budget_currency:
        limitations.append("Budget fit skipped because no explicit budget currency code was provided.")
    elif budget_in_target is not None and picks and all(p.budget_fit == "over_budget" for p in picks):
        limitations.append(
            f"No verified option combination fits within your {budget_in_target} {target} budget; showing closest available choices honestly marked over budget."
        )

    return TravelRecommendationReport(
        currency=target,
        budget_amount=budget_amount,
        budget_currency=budget_currency.upper() if budget_currency else None,
        nights=max(1, nights),
        rooms=max(1, rooms),
        picks=picks,
        recommended_flight_order=flight_order,
        recommended_hotel_order=hotel_order,
        methodology=(
            "Deterministic weighted scoring across affordability, Bayesian review-weighted comfort "
            "(stops, flight schedule timing, baggage, star class, free cancellation), and transit duration."
        ),
        limitations=limitations,
    )

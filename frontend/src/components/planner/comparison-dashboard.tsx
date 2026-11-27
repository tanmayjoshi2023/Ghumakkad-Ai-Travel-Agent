"use client";

import { useMemo, useState } from "react";
import { Check, LoaderCircle, SlidersHorizontal } from "lucide-react";
import { ProviderResultCard } from "@/components/planner/provider-result-card";
import {
  filterFlights,
  filterHotels,
  sortFlights,
  sortHotels,
} from "@/components/planner/comparison-utils";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { formatMoney } from "@/lib/currency";
import type {
  NormalizedFlightResult,
  NormalizedHotelResult,
  TripBudgetAssumptions,
  TripBudgetLineItem,
  TripSearchComparisonUpdate,
  TripSearchExecution,
} from "@/lib/api/types";

type Props = {
  execution: TripSearchExecution;
  defaultCurrency: string;
  onUpdate: (body: TripSearchComparisonUpdate) => Promise<void>;
  updating: boolean;
};

const emptyAssumptions: TripBudgetAssumptions = {
  food_per_person_per_day: null,
  local_transport_per_person_per_day: null,
  activities_per_person_per_trip: null,
  trip_days: null,
};

function amountInput(amount: number | string | null | undefined): string {
  return amount === null || amount === undefined ? "" : String(amount);
}

function budgetAmountText(amount: number | string, currency: string) {
  return formatMoney(amount, currency);
}

function availableCurrencies(
  results: (NormalizedFlightResult | NormalizedHotelResult)[],
) {
  return Array.from(
    new Set(
      results
        .map((result) => result.currency)
        .filter((currency): currency is string => Boolean(currency)),
    ),
  ).sort();
}

function PriceFilters({
  currencies,
  currency,
  onCurrencyChange,
  minPrice,
  maxPrice,
  onMinPriceChange,
  onMaxPriceChange,
  prefix,
}: {
  currencies: string[];
  currency: string;
  onCurrencyChange: (value: string) => void;
  minPrice: string;
  maxPrice: string;
  onMinPriceChange: (value: string) => void;
  onMaxPriceChange: (value: string) => void;
  prefix: string;
}) {
  return (
    <div className="grid gap-2 sm:grid-cols-3">
      <label className="text-muted-foreground text-xs">
        Price currency
        <select
          aria-label={`${prefix} price currency`}
          className="field-shell mt-1 h-10"
          value={currency}
          onChange={(event) => onCurrencyChange(event.target.value)}
        >
          <option value="">All currencies</option>
          {currencies.map((option) => (
            <option key={option} value={option}>
              {option}
            </option>
          ))}
        </select>
      </label>
      <label className="text-muted-foreground text-xs">
        Minimum price
        <Input
          aria-label={`${prefix} minimum price`}
          type="number"
          min="0"
          step="0.01"
          className="field-shell mt-1 h-10"
          value={minPrice}
          onChange={(event) => onMinPriceChange(event.target.value)}
        />
      </label>
      <label className="text-muted-foreground text-xs">
        Maximum price
        <Input
          aria-label={`${prefix} maximum price`}
          type="number"
          min="0"
          step="0.01"
          className="field-shell mt-1 h-10"
          value={maxPrice}
          onChange={(event) => onMaxPriceChange(event.target.value)}
        />
      </label>
      {(minPrice || maxPrice) && !currency ? (
        <p className="text-warning text-xs sm:col-span-3">
          Select a currency before filtering prices. Different currencies are
          never compared as if they were the same.
        </p>
      ) : null}
    </div>
  );
}

function BudgetLine({ line }: { line: TripBudgetLineItem }) {
  const value =
    line.amount_in_target_currency !== null
      ? budgetAmountText(line.amount_in_target_currency, line.target_currency)
      : line.original_amount !== null
        ? budgetAmountText(
            line.original_amount,
            line.original_currency ?? "currency unavailable",
          )
        : "Not provided";
  return (
    <li className="border-border flex flex-wrap items-start justify-between gap-2 border-b py-3 last:border-0">
      <span>
        <span className="block text-sm capitalize">
          {line.category.replaceAll("_", " ")}
        </span>
        <span className="text-muted-foreground mt-1 block text-xs">
          {line.price_basis ?? line.note ?? line.status.replaceAll("_", " ")}
        </span>
        {line.note && line.price_basis ? (
          <span className="text-muted-foreground mt-1 block text-xs">
            {line.note}
          </span>
        ) : null}
        {line.conversion ? (
          <span className="text-muted-foreground mt-1 block text-xs">
            Original{" "}
            {budgetAmountText(
              line.conversion.original_amount,
              line.conversion.original_currency,
            )}{" "}
            · {line.conversion.provider} rate {line.conversion.exchange_rate} ·
            rate date {line.conversion.rate_date ?? "unavailable"} ·{" "}
            {line.conversion.is_stale
              ? "stale"
              : line.conversion.is_estimated
                ? "estimated"
                : "reference"}
            {" · fetched "}
            {line.conversion.fetched_at}
            {" · converted "}
            {line.conversion.converted_at}
          </span>
        ) : null}
      </span>
      <span className="text-right text-sm">
        <span className="block">
          {line.status === "included"
            ? line.original_amount === null
              ? "Included"
              : `${value} · included`
            : value}
        </span>
        <span className="text-muted-foreground mt-1 block text-xs">
          {line.status.replaceAll("_", " ")}
        </span>
      </span>
    </li>
  );
}

export function ComparisonDashboard({
  execution,
  defaultCurrency,
  onUpdate,
  updating,
}: Props) {
  const comparison = execution.comparison;
  const flightAgent = execution.agents.find(
    (agent) => agent.category === "flights",
  );
  const hotelAgent = execution.agents.find(
    (agent) => agent.category === "hotels",
  );
  const flights = (flightAgent?.normalized_results ?? []).filter(
    (result): result is NormalizedFlightResult => result.kind === "flight",
  );
  const hotels = (hotelAgent?.normalized_results ?? []).filter(
    (result): result is NormalizedHotelResult => result.kind === "hotel",
  );
  const [selectedFlightIndex, setSelectedFlightIndex] = useState<number | null>(
    comparison?.selected_flight_result_index ?? null,
  );
  const [selectedHotelIndex, setSelectedHotelIndex] = useState<number | null>(
    comparison?.selected_hotel_result_index ?? null,
  );
  const [targetCurrency, setTargetCurrency] = useState(
    comparison?.target_currency ?? defaultCurrency,
  );
  const storedAssumptions = comparison?.budget_assumptions ?? emptyAssumptions;
  const [foodAmount, setFoodAmount] = useState(
    amountInput(storedAssumptions.food_per_person_per_day?.amount),
  );
  const [foodCurrency, setFoodCurrency] = useState(
    storedAssumptions.food_per_person_per_day?.currency ??
      comparison?.target_currency ??
      defaultCurrency,
  );
  const [localAmount, setLocalAmount] = useState(
    amountInput(storedAssumptions.local_transport_per_person_per_day?.amount),
  );
  const [localCurrency, setLocalCurrency] = useState(
    storedAssumptions.local_transport_per_person_per_day?.currency ??
      comparison?.target_currency ??
      defaultCurrency,
  );
  const [activitiesAmount, setActivitiesAmount] = useState(
    amountInput(storedAssumptions.activities_per_person_per_trip?.amount),
  );
  const [activitiesCurrency, setActivitiesCurrency] = useState(
    storedAssumptions.activities_per_person_per_trip?.currency ??
      comparison?.target_currency ??
      defaultCurrency,
  );
  const [tripDays, setTripDays] = useState(
    amountInput(storedAssumptions.trip_days),
  );
  const [flightSort, setFlightSort] = useState<
    "recommended" | "cheapest" | "fastest"
  >("recommended");
  const [hotelSort, setHotelSort] = useState<
    "recommended" | "cheapest" | "highest-rated"
  >("recommended");
  const [hotelPriceBasis, setHotelPriceBasis] = useState<
    "stay-total" | "nightly-rate"
  >("stay-total");
  const [airline, setAirline] = useState("");
  const [stops, setStops] = useState<"all" | "nonstop" | "with-stops">("all");
  const [flightCurrency, setFlightCurrency] = useState("");
  const [flightMinPrice, setFlightMinPrice] = useState("");
  const [flightMaxPrice, setFlightMaxPrice] = useState("");
  const [minRating, setMinRating] = useState("");
  const [amenity, setAmenity] = useState("");
  const [hotelCurrency, setHotelCurrency] = useState("");
  const [hotelMinPrice, setHotelMinPrice] = useState("");
  const [hotelMaxPrice, setHotelMaxPrice] = useState("");
  const [flightVisibleCount, setFlightVisibleCount] = useState(5);
  const [hotelVisibleCount, setHotelVisibleCount] = useState(8);

  const allFlightCurrencies = useMemo(
    () => availableCurrencies(flights),
    [flights],
  );
  const allHotelCurrencies = useMemo(
    () => availableCurrencies(hotels),
    [hotels],
  );
  const visibleFlights = sortFlights(
    filterFlights(flights, {
      airline,
      stops,
      currency: flightCurrency,
      minPrice: flightMinPrice,
      maxPrice: flightMaxPrice,
    }),
    flightSort,
  );
  const visibleHotels = sortHotels(
    filterHotels(hotels, {
      minRating,
      amenity,
      priceBasis: hotelPriceBasis,
      currency: hotelCurrency,
      minPrice: hotelMinPrice,
      maxPrice: hotelMaxPrice,
    }),
    hotelSort,
    hotelPriceBasis,
  );
  const snapshot = comparison?.budget_snapshot;
  const selectedFlight = flights.find(
    (flight) => flight.source_result_index === selectedFlightIndex,
  );
  const selectedHotel = hotels.find(
    (hotel) => hotel.source_result_index === selectedHotelIndex,
  );

  function buildAssumptions(): TripBudgetAssumptions | null {
    if (!/^[A-Z]{3}$/.test(targetCurrency.trim().toUpperCase())) return null;
    const makeEstimate = (amount: string, currency: string) => {
      if (!amount.trim()) return null;
      const parsed = Number(amount);
      if (!Number.isFinite(parsed) || parsed < 0) return null;
      const normalizedCurrency = currency.trim().toUpperCase();
      if (!/^[A-Z]{3}$/.test(normalizedCurrency)) return null;
      return { amount: parsed, currency: normalizedCurrency };
    };
    const parsedTripDays = tripDays.trim() ? Number(tripDays) : null;
    if (
      parsedTripDays !== null &&
      (!Number.isInteger(parsedTripDays) || parsedTripDays < 1)
    ) {
      return null;
    }
    if (
      (foodAmount.trim() && !makeEstimate(foodAmount, foodCurrency)) ||
      (localAmount.trim() && !makeEstimate(localAmount, localCurrency)) ||
      (activitiesAmount.trim() &&
        !makeEstimate(activitiesAmount, activitiesCurrency))
    ) {
      return null;
    }
    return {
      food_per_person_per_day: makeEstimate(foodAmount, foodCurrency),
      local_transport_per_person_per_day: makeEstimate(
        localAmount,
        localCurrency,
      ),
      activities_per_person_per_trip: makeEstimate(
        activitiesAmount,
        activitiesCurrency,
      ),
      trip_days: parsedTripDays,
    };
  }

  async function persist(
    nextFlightIndex = selectedFlightIndex,
    nextHotelIndex = selectedHotelIndex,
  ) {
    const assumptions = buildAssumptions();
    const currency = targetCurrency.trim().toUpperCase();
    if (!assumptions || !/^[A-Z]{3}$/.test(currency)) return;
    await onUpdate({
      selected_flight_result_index: nextFlightIndex,
      selected_hotel_result_index: nextHotelIndex,
      target_currency: currency,
      budget_assumptions: assumptions,
    });
  }

  const fieldsInvalid =
    !buildAssumptions() || !/^[A-Z]{3}$/.test(targetCurrency.trim());

  return (
    <section
      aria-label="Travel comparison and budget"
      className="space-y-5"
      aria-busy={updating}
    >
      <div className="border-border bg-card/50 rounded-3xl border p-5 sm:p-6">
        <div className="mb-5 flex flex-wrap items-start justify-between gap-3">
          <div>
            <p className="text-primary text-xs font-semibold tracking-[0.15em]">
              COMPARE YOUR OPTIONS
            </p>
            <h3 className="mt-1 text-xl font-semibold">Flights & stays</h3>
            <p className="text-muted-foreground mt-1 text-xs leading-5">
              Sort and filter provider results. Price sorting is grouped by
              original currency; it never ranks unlike currencies together.
            </p>
          </div>
          {updating ? (
            <span className="text-muted-foreground inline-flex items-center gap-2 text-xs">
              <LoaderCircle aria-hidden className="size-4 animate-spin" />
              Saving selections
            </span>
          ) : null}
        </div>

        <div className="grid gap-5 lg:grid-cols-2">
          <section aria-label="Flight comparison">
            <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
              <h4 className="font-semibold">Flight options</h4>
              <label className="text-muted-foreground inline-flex items-center gap-2 text-xs">
                <SlidersHorizontal aria-hidden className="size-3.5" />
                Sort
                <select
                  aria-label="Sort flights"
                  className="field-shell h-9 min-w-32"
                  value={flightSort}
                  onChange={(event) => {
                    setFlightSort(
                      event.target.value as
                        "recommended" | "cheapest" | "fastest",
                    );
                    setFlightVisibleCount(5);
                  }}
                >
                  <option value="recommended">Provider order</option>
                  <option value="cheapest">Lowest fare</option>
                  <option value="fastest">Shortest duration</option>
                </select>
              </label>
            </div>
            <div className="mb-3 grid gap-2 sm:grid-cols-2">
              <label className="text-muted-foreground text-xs">
                Airline
                <Input
                  aria-label="Filter airline"
                  value={airline}
                  onChange={(event) => {
                    setAirline(event.target.value);
                    setFlightVisibleCount(5);
                  }}
                  className="field-shell mt-1 h-10"
                  placeholder="Any airline"
                />
              </label>
              <label className="text-muted-foreground text-xs">
                Stops
                <select
                  aria-label="Filter flight stops"
                  className="field-shell mt-1 h-10"
                  value={stops}
                  onChange={(event) => {
                    setStops(event.target.value as typeof stops);
                    setFlightVisibleCount(5);
                  }}
                >
                  <option value="all">Any</option>
                  <option value="nonstop">Nonstop</option>
                  <option value="with-stops">With stops</option>
                </select>
              </label>
            </div>
            <PriceFilters
              prefix="Flight"
              currencies={allFlightCurrencies}
              currency={flightCurrency}
              onCurrencyChange={(v) => {
                setFlightCurrency(v);
                setFlightVisibleCount(5);
              }}
              minPrice={flightMinPrice}
              maxPrice={flightMaxPrice}
              onMinPriceChange={(v) => {
                setFlightMinPrice(v);
                setFlightVisibleCount(5);
              }}
              onMaxPriceChange={(v) => {
                setFlightMaxPrice(v);
                setFlightVisibleCount(5);
              }}
            />
            {flightAgent?.status === "FAILED" ? (
              <p className="text-destructive mt-3 text-sm" role="status">
                Flight search failed:{" "}
                {flightAgent.error_message ?? "Provider error."}
              </p>
            ) : null}
            {!flights.length && flightAgent?.status === "NO_RESULTS" ? (
              <p className="text-muted-foreground mt-3 rounded-xl border border-dashed p-4 text-sm">
                The provider returned no flight options.
              </p>
            ) : null}
            {!flights.length && flightAgent?.status === "COMPLETED" ? (
              <p className="text-muted-foreground mt-3 rounded-xl border border-dashed p-4 text-sm">
                Provider results were returned, but none contained comparable
                flight fields.
              </p>
            ) : null}
            {flights.length && !visibleFlights.length ? (
              <p className="text-muted-foreground mt-3 rounded-xl border border-dashed p-4 text-sm">
                No flight options match these filters.
              </p>
            ) : null}
            <div className="mt-3 space-y-3">
              {visibleFlights.slice(0, flightVisibleCount).map((flight) => {
                const selected =
                  selectedFlightIndex === flight.source_result_index;
                return (
                  <div
                    key={`flight-${flight.source_result_index}`}
                    className={`rounded-xl ${selected ? "ring-primary ring-2" : ""}`}
                  >
                    <ProviderResultCard result={flight} />
                    <Button
                      type="button"
                      variant={selected ? "secondary" : "outline"}
                      className="mt-2 h-9 w-full rounded-lg"
                      disabled={updating || fieldsInvalid}
                      aria-pressed={selected}
                      onClick={() => {
                        const next = selected
                          ? null
                          : flight.source_result_index;
                        setSelectedFlightIndex(next);
                        void persist(next, selectedHotelIndex);
                      }}
                    >
                      {selected ? (
                        <Check aria-hidden className="size-4" />
                      ) : null}
                      {selected ? "Selected flight" : "Select flight"}
                    </Button>
                  </div>
                );
              })}
              {flightVisibleCount < visibleFlights.length ? (
                <Button
                  type="button"
                  variant="outline"
                  className="w-full rounded-lg"
                  onClick={() => setFlightVisibleCount((n) => n + 5)}
                >
                  Load More Flights (
                  {visibleFlights.length - flightVisibleCount} remaining)
                </Button>
              ) : visibleFlights.length > 0 ? (
                <p className="text-muted-foreground text-xs">
                  You&apos;ve seen all available flight results (
                  {visibleFlights.length} shown).
                </p>
              ) : null}
            </div>
          </section>

          <section aria-label="Hotel comparison">
            <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
              <h4 className="font-semibold">Hotel options</h4>
              <label className="text-muted-foreground inline-flex items-center gap-2 text-xs">
                Sort
                <select
                  aria-label="Sort hotels"
                  className="field-shell h-9 min-w-36"
                  value={hotelSort}
                  onChange={(event) => {
                    setHotelSort(
                      event.target.value as
                        "recommended" | "cheapest" | "highest-rated",
                    );
                    setHotelVisibleCount(8);
                  }}
                >
                  <option value="recommended">Provider order</option>
                  <option value="cheapest">Lowest price in basis</option>
                  <option value="highest-rated">Highest rating</option>
                </select>
              </label>
            </div>
            <div className="mb-3 grid gap-2 sm:grid-cols-2">
              <label className="text-muted-foreground text-xs">
                Price basis
                <select
                  aria-label="Hotel price basis"
                  className="field-shell mt-1 h-10"
                  value={hotelPriceBasis}
                  onChange={(event) => {
                    setHotelPriceBasis(
                      event.target.value as typeof hotelPriceBasis,
                    );
                    setHotelVisibleCount(8);
                  }}
                >
                  <option value="stay-total">Full stay total</option>
                  <option value="nightly-rate">Nightly rate</option>
                </select>
              </label>
              <label className="text-muted-foreground text-xs">
                Minimum rating
                <select
                  aria-label="Filter hotel rating"
                  className="field-shell mt-1 h-10"
                  value={minRating}
                  onChange={(event) => {
                    setMinRating(event.target.value);
                    setHotelVisibleCount(8);
                  }}
                >
                  <option value="">Any rating</option>
                  <option value="3">3+</option>
                  <option value="4">4+</option>
                  <option value="4.5">4.5+</option>
                </select>
              </label>
              <label className="text-muted-foreground text-xs">
                Amenity
                <Input
                  aria-label="Filter hotel amenity"
                  value={amenity}
                  onChange={(event) => {
                    setAmenity(event.target.value);
                    setHotelVisibleCount(8);
                  }}
                  className="field-shell mt-1 h-10"
                  placeholder="e.g. Wi-Fi"
                />
              </label>
            </div>
            <PriceFilters
              prefix={
                hotelPriceBasis === "stay-total"
                  ? "Hotel stay total"
                  : "Hotel nightly rate"
              }
              currencies={allHotelCurrencies}
              currency={hotelCurrency}
              onCurrencyChange={(v) => {
                setHotelCurrency(v);
                setHotelVisibleCount(8);
              }}
              minPrice={hotelMinPrice}
              maxPrice={hotelMaxPrice}
              onMinPriceChange={(v) => {
                setHotelMinPrice(v);
                setHotelVisibleCount(8);
              }}
              onMaxPriceChange={(v) => {
                setHotelMaxPrice(v);
                setHotelVisibleCount(8);
              }}
            />
            {hotelAgent?.status === "FAILED" ? (
              <p className="text-destructive mt-3 text-sm" role="status">
                Hotel search failed:{" "}
                {hotelAgent.error_message ?? "Provider error."}
              </p>
            ) : null}
            {!hotels.length && hotelAgent?.status === "NO_RESULTS" ? (
              <p className="text-muted-foreground mt-3 rounded-xl border border-dashed p-4 text-sm">
                The provider returned no hotel options.
              </p>
            ) : null}
            {!hotels.length && hotelAgent?.status === "COMPLETED" ? (
              <p className="text-muted-foreground mt-3 rounded-xl border border-dashed p-4 text-sm">
                Provider results were returned, but none contained comparable
                hotel fields.
              </p>
            ) : null}
            {hotels.length && !visibleHotels.length ? (
              <p className="text-muted-foreground mt-3 rounded-xl border border-dashed p-4 text-sm">
                No hotel options match these filters.
              </p>
            ) : null}
            <div className="mt-3 space-y-3">
              {visibleHotels.slice(0, hotelVisibleCount).map((hotel) => {
                const selected =
                  selectedHotelIndex === hotel.source_result_index;
                return (
                  <div
                    key={`hotel-${hotel.source_result_index}`}
                    className={`rounded-xl ${selected ? "ring-primary ring-2" : ""}`}
                  >
                    <ProviderResultCard result={hotel} />
                    <Button
                      type="button"
                      variant={selected ? "secondary" : "outline"}
                      className="mt-2 h-9 w-full rounded-lg"
                      disabled={updating || fieldsInvalid}
                      aria-pressed={selected}
                      onClick={() => {
                        const next = selected
                          ? null
                          : hotel.source_result_index;
                        setSelectedHotelIndex(next);
                        void persist(selectedFlightIndex, next);
                      }}
                    >
                      {selected ? (
                        <Check aria-hidden className="size-4" />
                      ) : null}
                      {selected ? "Selected hotel" : "Select hotel"}
                    </Button>
                  </div>
                );
              })}
              {hotelVisibleCount < visibleHotels.length ? (
                <Button
                  type="button"
                  variant="outline"
                  className="w-full rounded-lg"
                  onClick={() => setHotelVisibleCount((n) => n + 8)}
                >
                  Load More Hotels ({visibleHotels.length - hotelVisibleCount}{" "}
                  remaining)
                </Button>
              ) : visibleHotels.length > 0 ? (
                <p className="text-muted-foreground text-xs">
                  You&apos;ve seen all available hotel results (
                  {visibleHotels.length} shown).
                </p>
              ) : null}
            </div>
          </section>
        </div>
        <div
          aria-label="Selected trip options"
          className="border-border mt-5 grid gap-3 border-t pt-4 sm:grid-cols-2"
        >
          <p className="text-sm">
            <span className="text-muted-foreground block text-xs">
              Selected transport
            </span>
            {selectedFlight
              ? `${selectedFlight.airline ?? "Flight"} · ${
                  selectedFlight.fare === null
                    ? "fare not provided"
                    : budgetAmountText(
                        selectedFlight.fare,
                        selectedFlight.currency ?? "currency unavailable",
                      )
                }`
              : "No flight selected"}
          </p>
          <p className="text-sm">
            <span className="text-muted-foreground block text-xs">
              Selected stay
            </span>
            {selectedHotel
              ? `${selectedHotel.name} · ${
                  selectedHotel.total_stay_price === null
                    ? selectedHotel.nightly_price === null
                      ? "price not provided"
                      : `${budgetAmountText(
                          selectedHotel.nightly_price,
                          selectedHotel.currency ?? "currency unavailable",
                        )} per night`
                    : budgetAmountText(
                        selectedHotel.total_stay_price,
                        selectedHotel.currency ?? "currency unavailable",
                      )
                }`
              : "No hotel selected"}
          </p>
        </div>
      </div>

      <div className="border-border bg-card/50 rounded-3xl border p-5 sm:p-6">
        <div className="flex flex-wrap items-start justify-between gap-3">
          <div>
            <p className="text-primary text-xs font-semibold tracking-[0.15em]">
              DETERMINISTIC ESTIMATE
            </p>
            <h3 className="mt-1 text-xl font-semibold">Trip budget</h3>
            <p className="text-muted-foreground mt-1 max-w-2xl text-xs leading-5">
              Provider quotes and your optional estimates are kept distinct.
              Missing inputs stay incomplete; taxes already included in a quote
              are never added again.
            </p>
          </div>
          <label className="text-muted-foreground text-xs">
            Display currency
            <Input
              aria-label="Budget display currency"
              value={targetCurrency}
              maxLength={3}
              onChange={(event) =>
                setTargetCurrency(event.target.value.toUpperCase())
              }
              className="field-shell mt-1 h-10 w-24 uppercase"
            />
          </label>
        </div>

        <div className="mt-5 grid gap-3 md:grid-cols-2 xl:grid-cols-4">
          <label className="text-muted-foreground text-xs">
            Food / person / day
            <Input
              aria-label="Food estimate per person per day"
              type="number"
              min="0"
              step="0.01"
              value={foodAmount}
              onChange={(event) => setFoodAmount(event.target.value)}
              className="field-shell mt-1 h-10"
              placeholder="Not estimated"
            />
            <Input
              aria-label="Food estimate currency"
              value={foodCurrency}
              maxLength={3}
              onChange={(event) =>
                setFoodCurrency(event.target.value.toUpperCase())
              }
              className="field-shell mt-1 h-9 uppercase"
            />
          </label>
          <label className="text-muted-foreground text-xs">
            Local transport / person / day
            <Input
              aria-label="Local transport estimate per person per day"
              type="number"
              min="0"
              step="0.01"
              value={localAmount}
              onChange={(event) => setLocalAmount(event.target.value)}
              className="field-shell mt-1 h-10"
              placeholder="Not estimated"
            />
            <Input
              aria-label="Local transport estimate currency"
              value={localCurrency}
              maxLength={3}
              onChange={(event) =>
                setLocalCurrency(event.target.value.toUpperCase())
              }
              className="field-shell mt-1 h-9 uppercase"
            />
          </label>
          <label className="text-muted-foreground text-xs">
            Activities / person / trip
            <Input
              aria-label="Activities estimate per person per trip"
              type="number"
              min="0"
              step="0.01"
              value={activitiesAmount}
              onChange={(event) => setActivitiesAmount(event.target.value)}
              className="field-shell mt-1 h-10"
              placeholder="Not estimated"
            />
            <Input
              aria-label="Activities estimate currency"
              value={activitiesCurrency}
              maxLength={3}
              onChange={(event) =>
                setActivitiesCurrency(event.target.value.toUpperCase())
              }
              className="field-shell mt-1 h-9 uppercase"
            />
          </label>
          <label className="text-muted-foreground text-xs">
            Trip days (for daily estimates)
            <Input
              aria-label="Trip days for estimates"
              type="number"
              min="1"
              step="1"
              value={tripDays}
              onChange={(event) => setTripDays(event.target.value)}
              className="field-shell mt-1 h-10"
              placeholder="Use dates when available"
            />
          </label>
        </div>
        <Button
          type="button"
          className="mt-4"
          disabled={updating || fieldsInvalid}
          onClick={() => void persist()}
        >
          {updating ? (
            <LoaderCircle aria-hidden className="size-4 animate-spin" />
          ) : null}
          Update budget
        </Button>
        {fieldsInvalid ? (
          <p className="text-destructive mt-2 text-xs" role="alert">
            Use a three-letter currency code, non-negative estimate amounts, and
            a positive whole number of trip days.
          </p>
        ) : null}

        {!comparison ? (
          <p className="text-muted-foreground mt-4 rounded-xl border border-dashed p-4 text-sm">
            Select options or add estimates, then update the budget to save and
            calculate your comparison.
          </p>
        ) : (
          <>
            <div className="mt-5 grid gap-3 sm:grid-cols-2 xl:grid-cols-4">
              <BudgetSummary
                label="Known subtotal"
                value={
                  snapshot?.known_subtotal === null ||
                  snapshot?.known_subtotal === undefined
                    ? "Unavailable"
                    : budgetAmountText(
                        snapshot.known_subtotal,
                        snapshot.target_currency,
                      )
                }
              />
              <BudgetSummary
                label="Estimated total"
                value={
                  snapshot?.total_estimated_cost === null ||
                  snapshot?.total_estimated_cost === undefined
                    ? "Incomplete"
                    : budgetAmountText(
                        snapshot.total_estimated_cost,
                        snapshot.target_currency,
                      )
                }
              />
              <BudgetSummary
                label="Per traveler"
                value={
                  snapshot?.per_person_estimated_cost === null ||
                  snapshot?.per_person_estimated_cost === undefined
                    ? "Incomplete"
                    : budgetAmountText(
                        snapshot.per_person_estimated_cost,
                        snapshot.target_currency,
                      )
                }
              />
              <BudgetSummary
                label="Budget remaining"
                value={
                  snapshot?.budget_remaining === null ||
                  snapshot?.budget_remaining === undefined
                    ? "Unavailable"
                    : budgetAmountText(
                        snapshot.budget_remaining,
                        snapshot.target_currency,
                      )
                }
              />
            </div>
            <p className="text-muted-foreground mt-3 text-xs">
              Estimate status: {snapshot?.status ?? "unavailable"} ·{" "}
              {snapshot?.traveler_count ?? 0} travelers
              {snapshot?.hotel_nights !== null &&
              snapshot?.hotel_nights !== undefined
                ? ` · ${snapshot.hotel_nights} hotel nights`
                : ""}
              {snapshot?.budget_currency
                ? ` · original budget ${snapshot.budget_currency}`
                : ""}
            </p>
            {snapshot?.budget_conversion ? (
              <p className="text-muted-foreground mt-2 text-xs">
                Budget conversion: {snapshot.budget_conversion.provider} rate{" "}
                {snapshot.budget_conversion.exchange_rate} · rate date{" "}
                {snapshot.budget_conversion.rate_date ?? "unavailable"}
                {snapshot.budget_conversion.is_stale ? " · stale" : ""}
              </p>
            ) : null}
            {snapshot?.warnings.length ? (
              <ul className="text-warning mt-3 list-disc space-y-1 pl-5 text-xs">
                {snapshot.warnings.map((warning) => (
                  <li key={warning}>{warning}</li>
                ))}
              </ul>
            ) : null}
            {snapshot?.assumptions.length ? (
              <ul className="text-muted-foreground mt-3 list-disc space-y-1 pl-5 text-xs">
                {snapshot.assumptions.map((assumption) => (
                  <li key={assumption}>{assumption}</li>
                ))}
              </ul>
            ) : null}
            <ul className="border-border mt-4 border-t">
              {snapshot?.line_items.map((line, index) => (
                <BudgetLine key={`${line.category}-${index}`} line={line} />
              ))}
            </ul>
          </>
        )}
      </div>
    </section>
  );
}

function BudgetSummary({ label, value }: { label: string; value: string }) {
  return (
    <div className="border-border bg-background/40 rounded-xl border p-4">
      <p className="text-muted-foreground text-xs">{label}</p>
      <p className="mt-1 text-lg font-semibold">{value}</p>
    </div>
  );
}

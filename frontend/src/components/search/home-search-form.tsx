"use client";

import { useEffect, useState } from "react";
import { useRouter } from "next/navigation";
import {
  ArrowRight,
  Bus,
  CalendarDays,
  Hotel,
  MapPin,
  Plane,
  Users,
} from "lucide-react";
import { BudgetCurrencyInput } from "@/components/currency/budget-currency-input";
import {
  platformApi,
  REGIONAL_CURRENCIES,
  type AirportResolutionResult,
  type PlatformProfile,
  type TravellerProfile,
} from "@/lib/api/platform";
import {
  resolveClientCurrency,
  type ResolvedCurrencyResult,
} from "@/lib/currency";

function datePlusDays(days: number): string {
  const date = new Date();
  date.setDate(date.getDate() + days);
  return date.toISOString().slice(0, 10);
}

export function HomeSearchForm({
  initialDestination = "",
}: {
  initialDestination?: string;
}) {
  const router = useRouter();
  const [profile, setProfile] = useState<PlatformProfile | null>(null);
  const [travellers, setTravellers] = useState<TravellerProfile[]>([]);
  const [selectedTravellers, setSelectedTravellers] = useState<string[]>([]);

  const [origin, setOrigin] = useState("");
  const [destination, setDestination] = useState(initialDestination);
  const [departureDate, setDepartureDate] = useState(() => datePlusDays(14));
  const [returnDate, setReturnDate] = useState(() => datePlusDays(18));
  const [tripType, setTripType] = useState<"round_trip" | "one_way">(
    "round_trip",
  );
  const [adults, setAdults] = useState(1);
  const [children, setChildren] = useState(0);
  const [rooms, setRooms] = useState(1);
  const [travelClass, setTravelClass] = useState<
    "economy" | "premium_economy" | "business" | "first"
  >("economy");
  const [currencyState, setCurrencyState] = useState<ResolvedCurrencyResult>({
    currency: "INR",
    source: "prompt_fallback",
    selectionRequired: false,
  });
  const [currency, setCurrency] = useState("INR");
  const [budgetAmount, setBudgetAmount] = useState("");
  const [modes, setModes] = useState<("flights" | "buses" | "hotels")[]>([
    "flights",
    "buses",
    "hotels",
  ]);
  const [originResolution, setOriginResolution] =
    useState<AirportResolutionResult | null>(null);
  const [formError, setFormError] = useState<string | null>(null);

  useEffect(() => {
    const controller = new AbortController();
    Promise.allSettled([
      platformApi.getProfile(controller.signal),
      platformApi.listTravellers(controller.signal),
    ]).then(([profRes, travRes]) => {
      if (profRes.status === "fulfilled") {
        const p = profRes.value;
        setProfile(p);
        const resolved = resolveClientCurrency({ profile: p });
        setCurrencyState(resolved);
        setCurrency(resolved.currency);
        if (p.default_location) {
          const homeText = [
            p.default_location.city,
            p.default_location.state,
            p.default_location.country,
          ]
            .filter(Boolean)
            .join(", ");
          setOrigin((prev) => prev || homeText || p.default_location!.label);
        }
      } else {
        const resolved = resolveClientCurrency({});
        setCurrencyState(resolved);
        setCurrency(resolved.currency);
      }
      if (travRes.status === "fulfilled") {
        setTravellers(travRes.value);
      }
    });
    return () => controller.abort();
  }, []);

  useEffect(() => {
    if (origin.trim().length < 2) {
      return;
    }
    const timer = window.setTimeout(() => {
      platformApi
        .resolveAirport({
          query: origin.trim(),
          saved_preferred_iata: profile?.preferred_departure_airport ?? null,
          latitude: profile?.default_location?.latitude
            ? Number(profile.default_location.latitude)
            : null,
          longitude: profile?.default_location?.longitude
            ? Number(profile.default_location.longitude)
            : null,
          country: profile?.default_location?.country ?? null,
          country_code: profile?.default_location?.country_code ?? null,
        })
        .then(setOriginResolution)
        .catch(() => undefined);
    }, 350);
    return () => window.clearTimeout(timer);
  }, [origin, profile]);

  const activeOriginResolution =
    origin.trim().length >= 2 ? originResolution : null;

  function toggleMode(mode: "flights" | "buses" | "hotels") {
    setModes((prev) => {
      if (prev.includes(mode)) {
        return prev.length > 1 ? prev.filter((item) => item !== mode) : prev;
      }
      return [...prev, mode];
    });
  }

  function applySavedHome() {
    if (!profile?.default_location) return;
    const loc = profile.default_location;
    setOrigin(
      [loc.city, loc.state, loc.country].filter(Boolean).join(", ") ||
        loc.label,
    );
  }

  function toggleSavedTraveller(id: string) {
    setSelectedTravellers((prev) => {
      const next = prev.includes(id)
        ? prev.filter((item) => item !== id)
        : [...prev, id];
      const chosen = travellers.filter((t) => next.includes(t.id));
      if (chosen.length > 0) {
        const adultCount = chosen.filter(
          (t) => t.age === null || t.age >= 12,
        ).length;
        const childCount = chosen.length - adultCount;
        setAdults(Math.max(1, adultCount));
        setChildren(childCount);
      }
      return next;
    });
  }

  function handleCurrencySelect(nextCurrency: string) {
    setCurrency(nextCurrency);
    setCurrencyState({
      currency: nextCurrency,
      source: "explicit",
      selectionRequired: false,
    });
  }

  function handleSubmit(event: React.FormEvent) {
    event.preventDefault();
    setFormError(null);
    if (origin.trim().length < 2) {
      setFormError("Enter a departure city or airport.");
      return;
    }
    if (destination.trim().length < 2) {
      setFormError("Enter a destination city, region, or airport.");
      return;
    }
    if (!departureDate) {
      setFormError("Choose a departure date.");
      return;
    }
    if (tripType === "round_trip" && returnDate && returnDate < departureDate) {
      setFormError("Return date cannot be earlier than departure date.");
      return;
    }

    const params = new URLSearchParams({
      origin: origin.trim(),
      destination: destination.trim(),
      departure_date: departureDate,
      trip_type: tripType,
      adults: String(adults),
      children: String(children),
      rooms: String(rooms),
      travel_class: travelClass,
      currency,
      modes: modes.join(","),
    });
    if (budgetAmount.trim()) {
      params.set("budget_amount", budgetAmount.trim());
    }
    if (tripType === "round_trip" && returnDate) {
      params.set("return_date", returnDate);
    }
    if (activeOriginResolution?.selected_airport?.iata) {
      params.set("origin_iata", activeOriginResolution.selected_airport.iata);
    }
    router.push(`/search-results?${params.toString()}`);
  }

  return (
    <form
      onSubmit={handleSubmit}
      className="panel-surface space-y-5 p-5 shadow-md sm:p-7"
      noValidate
    >
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="flex flex-wrap items-center gap-2">
          <button
            type="button"
            onClick={() => setTripType("round_trip")}
            className={`rounded-full px-3.5 py-1.5 text-xs font-semibold transition ${
              tripType === "round_trip"
                ? "bg-primary text-primary-foreground"
                : "bg-surface text-foreground hover:bg-secondary"
            }`}
          >
            Round trip
          </button>
          <button
            type="button"
            onClick={() => setTripType("one_way")}
            className={`rounded-full px-3.5 py-1.5 text-xs font-semibold transition ${
              tripType === "one_way"
                ? "bg-primary text-primary-foreground"
                : "bg-surface text-foreground hover:bg-secondary"
            }`}
          >
            One way
          </button>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          {[
            { id: "flights" as const, label: "Flights", icon: Plane },
            { id: "buses" as const, label: "Buses", icon: Bus },
            { id: "hotels" as const, label: "Hotels", icon: Hotel },
          ].map((item) => {
            const Icon = item.icon;
            const active = modes.includes(item.id);
            return (
              <button
                key={item.id}
                type="button"
                aria-pressed={active}
                onClick={() => toggleMode(item.id)}
                className={`inline-flex items-center gap-1.5 rounded-full border px-3 py-1.5 text-xs font-semibold transition ${
                  active
                    ? "border-primary bg-primary/15 text-foreground"
                    : "border-border bg-surface text-muted-foreground hover:text-foreground"
                }`}
              >
                <Icon aria-hidden className="size-3.5" />
                {item.label}
              </button>
            );
          })}
        </div>
      </div>

      <div className="grid gap-4 md:grid-cols-2 lg:grid-cols-4">
        <div className="min-w-0">
          <div className="flex items-center justify-between gap-2">
            <label htmlFor="home-origin" className="field-label">
              From (city or airport)
            </label>
            {profile?.default_location ? (
              <button
                type="button"
                onClick={applySavedHome}
                className="text-primary mb-1.5 shrink-0 text-[11px] font-semibold hover:underline"
              >
                Use Home (
                {profile.default_location.city ??
                  profile.default_location.label}
                )
              </button>
            ) : null}
          </div>
          <div className="border-input bg-card focus-within:border-ring focus-within:ring-ring/25 flex h-11 w-full items-stretch overflow-hidden rounded-xl border shadow-xs transition focus-within:ring-2">
            <span
              aria-hidden
              className="border-border bg-surface text-primary flex shrink-0 items-center border-r px-3"
            >
              <MapPin className="size-4" />
            </span>
            <input
              id="home-origin"
              type="text"
              value={origin}
              onChange={(event) => setOrigin(event.target.value)}
              placeholder="e.g. Ludhiana, New Delhi, Mumbai"
              className="text-foreground placeholder:text-muted-foreground min-w-0 flex-1 bg-transparent px-3 text-sm outline-none"
            />
          </div>
          {activeOriginResolution?.selected_airport ? (
            <p className="text-primary mt-1.5 text-[11px] font-medium">
              Recommended airport:{" "}
              {activeOriginResolution.selected_airport.iata} ·{" "}
              {activeOriginResolution.selected_airport.name} (
              {activeOriginResolution.selected_airport.distance_km} km)
            </p>
          ) : null}
        </div>

        <div className="min-w-0">
          <label htmlFor="home-destination" className="field-label">
            To (destination city)
          </label>
          <div className="border-input bg-card focus-within:border-ring focus-within:ring-ring/25 flex h-11 w-full items-stretch overflow-hidden rounded-xl border shadow-xs transition focus-within:ring-2">
            <span
              aria-hidden
              className="border-border bg-surface text-coral flex shrink-0 items-center border-r px-3"
            >
              <MapPin className="size-4" />
            </span>
            <input
              id="home-destination"
              type="text"
              value={destination}
              onChange={(event) => setDestination(event.target.value)}
              placeholder="e.g. Bengaluru, Leh, London"
              className="text-foreground placeholder:text-muted-foreground min-w-0 flex-1 bg-transparent px-3 text-sm outline-none"
            />
          </div>
        </div>

        <div className="min-w-0">
          <label htmlFor="home-depart" className="field-label">
            Departure date
          </label>
          <div className="border-input bg-card focus-within:border-ring focus-within:ring-ring/25 flex h-11 w-full items-stretch overflow-hidden rounded-xl border shadow-xs transition focus-within:ring-2">
            <span
              aria-hidden
              className="border-border bg-surface text-muted-foreground flex shrink-0 items-center border-r px-3"
            >
              <CalendarDays className="size-4" />
            </span>
            <input
              id="home-depart"
              type="date"
              value={departureDate}
              onChange={(event) => setDepartureDate(event.target.value)}
              className="text-foreground min-w-0 flex-1 bg-transparent px-3 text-sm outline-none"
            />
          </div>
        </div>

        <div className="min-w-0">
          <label htmlFor="home-return" className="field-label">
            Return date
          </label>
          <div className="border-input bg-card focus-within:border-ring focus-within:ring-ring/25 flex h-11 w-full items-stretch overflow-hidden rounded-xl border shadow-xs transition focus-within:ring-2">
            <span
              aria-hidden
              className="border-border bg-surface text-muted-foreground flex shrink-0 items-center border-r px-3"
            >
              <CalendarDays className="size-4" />
            </span>
            <input
              id="home-return"
              type="date"
              disabled={tripType === "one_way"}
              value={tripType === "one_way" ? "" : returnDate}
              onChange={(event) => setReturnDate(event.target.value)}
              className="text-foreground min-w-0 flex-1 bg-transparent px-3 text-sm outline-none disabled:opacity-45"
            />
          </div>
        </div>
      </div>

      <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-6">
        <div className="min-w-0">
          <label htmlFor="home-adults" className="field-label">
            Adults
          </label>
          <div className="border-input bg-card focus-within:border-ring focus-within:ring-ring/25 flex h-11 w-full items-stretch overflow-hidden rounded-xl border shadow-xs transition focus-within:ring-2">
            <span
              aria-hidden
              className="border-border bg-surface text-muted-foreground flex shrink-0 items-center border-r px-3"
            >
              <Users className="size-4" />
            </span>
            <input
              id="home-adults"
              type="number"
              min={1}
              max={9}
              value={adults}
              onChange={(event) =>
                setAdults(Math.max(1, Number(event.target.value) || 1))
              }
              className="text-foreground min-w-0 flex-1 bg-transparent px-3 text-sm outline-none"
            />
          </div>
        </div>

        <div className="min-w-0">
          <label htmlFor="home-children" className="field-label">
            Children
          </label>
          <input
            id="home-children"
            type="number"
            min={0}
            max={8}
            value={children}
            onChange={(event) =>
              setChildren(Math.max(0, Number(event.target.value) || 0))
            }
            className="field-shell h-11"
          />
        </div>

        <div className="min-w-0">
          <label htmlFor="home-rooms" className="field-label">
            Hotel rooms
          </label>
          <input
            id="home-rooms"
            type="number"
            min={1}
            max={8}
            value={rooms}
            onChange={(event) =>
              setRooms(Math.max(1, Number(event.target.value) || 1))
            }
            className="field-shell h-11"
          />
        </div>

        <div className="min-w-0">
          <label htmlFor="home-class" className="field-label">
            Cabin class
          </label>
          <select
            id="home-class"
            value={travelClass}
            onChange={(event) =>
              setTravelClass(
                event.target.value as
                  "economy" | "premium_economy" | "business" | "first",
              )
            }
            className="field-shell h-11"
          >
            <option value="economy">Economy</option>
            <option value="premium_economy">Premium Economy</option>
            <option value="business">Business</option>
            <option value="first">First</option>
          </select>
        </div>

        <div className="min-w-0 sm:col-span-2 lg:col-span-2">
          <BudgetCurrencyInput
            id="home-budget"
            label="Trip budget (optional)"
            amount={budgetAmount}
            currency={currency}
            onAmountChange={setBudgetAmount}
            onCurrencyChange={handleCurrencySelect}
            showPromptNote={currencyState.selectionRequired}
          />
        </div>
      </div>

      {/* Explicit standalone currency control for assistive compatibility */}
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="flex items-center gap-2">
          <label
            htmlFor="home-currency"
            className="text-muted-foreground text-xs font-medium"
          >
            Display prices in
          </label>
          <select
            id="home-currency"
            value={currency}
            onChange={(event) => handleCurrencySelect(event.target.value)}
            className="field-shell h-9 w-auto py-1 text-xs font-semibold"
          >
            {REGIONAL_CURRENCIES.map((item) => (
              <option key={item.code} value={item.code}>
                {item.label}
              </option>
            ))}
          </select>
        </div>
        {profile?.default_location ? (
          <span className="text-muted-foreground text-[11px]">
            Region: {profile.default_location.country} · Currency: {currency}
          </span>
        ) : null}
      </div>

      {travellers.length > 0 ? (
        <div className="border-border flex flex-wrap items-center gap-2 border-t pt-3">
          <span className="text-muted-foreground text-xs font-medium">
            Saved travellers:
          </span>
          {travellers.map((traveller) => {
            const active = selectedTravellers.includes(traveller.id);
            return (
              <button
                key={traveller.id}
                type="button"
                onClick={() => toggleSavedTraveller(traveller.id)}
                className={`rounded-full border px-3 py-1 text-xs font-medium transition ${
                  active
                    ? "border-primary bg-primary/15 text-foreground"
                    : "border-border bg-surface text-muted-foreground hover:text-foreground"
                }`}
              >
                {traveller.full_name}
                {traveller.relationship_label
                  ? ` (${traveller.relationship_label})`
                  : ""}
              </button>
            );
          })}
        </div>
      ) : null}

      {formError ? (
        <p role="alert" className="text-destructive text-xs font-semibold">
          {formError}
        </p>
      ) : null}

      <div className="flex flex-wrap items-center justify-between gap-4">
        <p className="text-muted-foreground text-xs">
          Enter any city name—Ghumakkad automatically ranks major operational
          airports and compares verified flights, buses, and stays.
        </p>
        <button type="submit" className="btn-coral rounded-full px-6 py-3">
          Search verified options
          <ArrowRight aria-hidden className="size-4" />
        </button>
      </div>
    </form>
  );
}

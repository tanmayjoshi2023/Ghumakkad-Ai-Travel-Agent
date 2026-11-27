import { useCallback, useMemo, useState } from "react";
import { useApp, useHostStyles } from "@modelcontextprotocol/ext-apps/react";
import type { McpUiHostCapabilities } from "@modelcontextprotocol/ext-apps";
import type {
  BudgetAssumptions,
  BudgetSnapshot,
  NormalizedFlight,
  NormalizedHotel,
  SavedTripRecord,
  TravelStudioPayload,
  TripSearchParams,
} from "./types";

type TabId = "search" | "places" | "saved";

function addDaysIso(days: number): string {
  const d = new Date();
  d.setDate(d.getDate() + days);
  return d.toISOString().slice(0, 10);
}

const DEFAULT_PARAMS: TripSearchParams = {
  origin: "San Francisco",
  destination: "New York",
  origin_airport: "SFO",
  destination_airport: "JFK",
  departure_date: addDaysIso(14),
  return_date: addDaysIso(18),
  adults: 1,
  children: 0,
  rooms: 1,
  currency: "USD",
  hotel_class: "4",
};

const DEFAULT_ASSUMPTIONS: BudgetAssumptions = {
  food_per_person_per_day: null,
  local_transport_per_person_per_day: null,
  activities_per_person_per_trip: null,
  trip_days: null,
};

function formatPrice(
  value: string | number | null | undefined,
  currency: string | null | undefined,
): string {
  if (value === null || value === undefined || value === "") {
    return "Price unavailable";
  }
  const num = Number(value);
  if (!Number.isFinite(num)) return `${value} ${currency ?? ""}`.trim();
  if (!currency) return String(num);
  try {
    return new Intl.NumberFormat(undefined, {
      style: "currency",
      currency,
      maximumFractionDigits: 2,
    }).format(num);
  } catch {
    return `${num} ${currency}`;
  }
}

function extractStructured(result: unknown): TravelStudioPayload | null {
  if (!result || typeof result !== "object") return null;
  const candidate = result as { structuredContent?: unknown };
  if (
    candidate.structuredContent &&
    typeof candidate.structuredContent === "object"
  ) {
    return candidate.structuredContent as TravelStudioPayload;
  }
  return null;
}

export function App() {
  const [tab, setTab] = useState<TabId>("search");
  const [params, setParams] = useState<TripSearchParams>(DEFAULT_PARAMS);
  const [flights, setFlights] = useState<NormalizedFlight[]>([]);
  const [hotels, setHotels] = useState<NormalizedHotel[]>([]);
  const [flightStatus, setFlightStatus] = useState<string>("idle");
  const [flightMessage, setFlightMessage] = useState<string | null>(null);
  const [hotelStatus, setHotelStatus] = useState<string>("idle");
  const [hotelMessage, setHotelMessage] = useState<string | null>(null);
  const [selectedFlightIdx, setSelectedFlightIdx] = useState<number | null>(
    null,
  );
  const [selectedHotelIdx, setSelectedHotelIdx] = useState<number | null>(
    null,
  );
  const [assumptions, setAssumptions] =
    useState<BudgetAssumptions>(DEFAULT_ASSUMPTIONS);
  const [budget, setBudget] = useState<BudgetSnapshot | null>(null);
  const [savedTrips, setSavedTrips] = useState<SavedTripRecord[]>([]);
  const [placesResult, setPlacesResult] =
    useState<TravelStudioPayload["places"]>(null);
  const [itineraryResult, setItineraryResult] =
    useState<TravelStudioPayload["itinerary"]>(null);
  const [integrations, setIntegrations] =
    useState<TravelStudioPayload["integrations"]>(undefined);
  const [placesLat, setPlacesLat] = useState("40.7128");
  const [placesLon, setPlacesLon] = useState("-74.0060");
  const [placesKind, setPlacesKind] = useState<"restaurant" | "attraction">(
    "attraction",
  );
  const [busy, setBusy] = useState(false);
  const [statusMessage, setStatusMessage] = useState<string | null>(null);
  const [errorMessage, setErrorMessage] = useState<string | null>(null);
  const [visibleFlightCount, setVisibleFlightCount] = useState(5);
  const [visibleHotelCount, setVisibleHotelCount] = useState(8);
  const [hostCaps, setHostCaps] = useState<
    McpUiHostCapabilities | undefined
  >(undefined);

  const applyPayload = useCallback((payload: TravelStudioPayload | null) => {
    if (!payload) return;
    if (payload.params) {
      setParams((prev) => ({ ...prev, ...payload.params }));
    }
    if (payload.flights !== undefined) {
      setFlights(payload.flights);
      setVisibleFlightCount(5);
    }
    if (payload.hotels !== undefined) {
      setHotels(payload.hotels);
      setVisibleHotelCount(8);
    }
    if (payload.flight_status !== undefined) {
      setFlightStatus(payload.flight_status);
    }
    if (payload.flight_message !== undefined) {
      setFlightMessage(payload.flight_message);
    }
    if (payload.hotel_status !== undefined) {
      setHotelStatus(payload.hotel_status);
    }
    if (payload.hotel_message !== undefined) {
      setHotelMessage(payload.hotel_message);
    }
    if (payload.selected_flight_index !== undefined) {
      setSelectedFlightIdx(payload.selected_flight_index);
    }
    if (payload.selected_hotel_index !== undefined) {
      setSelectedHotelIdx(payload.selected_hotel_index);
    }
    if (payload.budget !== undefined) setBudget(payload.budget);
    if (payload.assumptions !== undefined) setAssumptions(payload.assumptions);
    if (payload.saved_trips !== undefined) setSavedTrips(payload.saved_trips);
    if (payload.places !== undefined) setPlacesResult(payload.places);
    if (payload.itinerary !== undefined) setItineraryResult(payload.itinerary);
    if (payload.integrations !== undefined) {
      setIntegrations(payload.integrations);
    }
    if (payload.error) {
      setErrorMessage(payload.error);
    }
    if (payload.view === "saved") {
      setTab("saved");
    } else if (payload.view === "search") {
      setTab("search");
    }
  }, []);

  const { app, isConnected, error } = useApp({
    appInfo: { name: "Northstar Travel Studio", version: "0.1.0" },
    capabilities: {},
    onAppCreated: (createdApp) => {
      createdApp.ontoolinput = ({ arguments: args }) => {
        if (args && typeof args === "object") {
          const input = args as Partial<TripSearchParams>;
          setParams((prev) => ({
            ...prev,
            ...(input.origin ? { origin: input.origin } : {}),
            ...(input.destination ? { destination: input.destination } : {}),
            ...(input.departure_date
              ? { departure_date: input.departure_date }
              : {}),
            ...(input.return_date !== undefined
              ? { return_date: input.return_date }
              : {}),
          }));
        }
        setStatusMessage("Loading travel workspace…");
      };

      createdApp.ontoolresult = (result) => {
        setStatusMessage(null);
        setErrorMessage(null);
        applyPayload(extractStructured(result));
        setHostCaps(createdApp.getHostCapabilities());
      };

      createdApp.ontoolcancelled = (cancelled) => {
        setBusy(false);
        setStatusMessage(
          cancelled.reason
            ? `Search cancelled: ${cancelled.reason}`
            : "Search cancelled.",
        );
      };
    },
  });

  useHostStyles(app, app?.getHostContext());

  const effectiveHostCaps = useMemo(
    () => hostCaps ?? app?.getHostCapabilities(),
    [app, hostCaps],
  );
  const canCallTools = Boolean(effectiveHostCaps?.serverTools ?? app);
  const canMessage = Boolean(effectiveHostCaps?.message);
  const canUpdateContext = Boolean(effectiveHostCaps?.updateModelContext);
  const canOpenLinks = Boolean(effectiveHostCaps?.openLinks);

  async function runSearch(e: React.FormEvent) {
    e.preventDefault();
    if (!app) return;
    setBusy(true);
    setErrorMessage(null);
    setStatusMessage("Searching flights and hotels…");
    try {
      const result = await app.callServerTool({
        name: "app_search_trip",
        arguments: {
          origin: params.origin,
          destination: params.destination,
          origin_airport: params.origin_airport || null,
          destination_airport: params.destination_airport || null,
          departure_date: params.departure_date,
          return_date: params.return_date || null,
          adults: Number(params.adults) || 1,
          children: Number(params.children) || 0,
          rooms: Number(params.rooms) || 1,
          currency: (params.currency || "USD").toUpperCase(),
          hotel_class: params.hotel_class || null,
        },
      });
      applyPayload(extractStructured(result));
      setStatusMessage("Search complete.");
    } catch (err) {
      setErrorMessage(
        err instanceof Error ? err.message : "Trip search failed.",
      );
      setStatusMessage(null);
    } finally {
      setBusy(false);
    }
  }

  async function recalculateBudget(
    nextFlightIdx: number | null,
    nextHotelIdx: number | null,
    nextAssumptions: BudgetAssumptions,
    targetCurrency: string,
  ) {
    setSelectedFlightIdx(nextFlightIdx);
    setSelectedHotelIdx(nextHotelIdx);
    setAssumptions(nextAssumptions);
    if (!app) return;
    const selectedFlight =
      nextFlightIdx !== null
        ? flights.find((f) => f.source_result_index === nextFlightIdx) ?? null
        : null;
    const selectedHotel =
      nextHotelIdx !== null
        ? hotels.find((h) => h.source_result_index === nextHotelIdx) ?? null
        : null;
    try {
      const result = await app.callServerTool({
        name: "app_calculate_budget",
        arguments: {
          params,
          selected_flight: selectedFlight,
          selected_hotel: selectedHotel,
          assumptions: nextAssumptions,
          target_currency: targetCurrency,
        },
      });
      const payload = extractStructured(result);
      if (payload?.budget) setBudget(payload.budget);
    } catch (err) {
      setErrorMessage(
        err instanceof Error ? err.message : "Budget calculation failed.",
      );
    }
  }

  async function saveCurrentTrip() {
    if (!app) return;
    setBusy(true);
    setErrorMessage(null);
    try {
      const result = await app.callServerTool({
        name: "app_save_trip",
        arguments: {
          title: `${params.origin} to ${params.destination}`,
          params,
          selected_flight_index: selectedFlightIdx,
          selected_hotel_index: selectedHotelIdx,
          flights,
          hotels,
          budget,
          assumptions,
        },
      });
      applyPayload(extractStructured(result));
      setStatusMessage("Trip saved.");
    } catch (err) {
      setErrorMessage(
        err instanceof Error ? err.message : "Could not save trip.",
      );
    } finally {
      setBusy(false);
    }
  }

  async function deleteSavedTrip(tripId: string) {
    if (!app) return;
    setBusy(true);
    setErrorMessage(null);
    try {
      const result = await app.callServerTool({
        name: "app_delete_trip",
        arguments: { trip_id: tripId },
      });
      applyPayload(extractStructured(result));
    } catch (err) {
      setErrorMessage(
        err instanceof Error ? err.message : "Could not delete trip.",
      );
    } finally {
      setBusy(false);
    }
  }

  async function searchPlaces() {
    if (!app) return;
    setBusy(true);
    setErrorMessage(null);
    try {
      const result = await app.callServerTool({
        name: "app_search_places",
        arguments: {
          kind: placesKind,
          latitude: Number(placesLat),
          longitude: Number(placesLon),
          radius_meters: 5000,
          limit: 12,
        },
      });
      applyPayload(extractStructured(result));
    } catch (err) {
      setErrorMessage(
        err instanceof Error ? err.message : "Place discovery failed.",
      );
    } finally {
      setBusy(false);
    }
  }

  async function generateItinerary() {
    if (!app) return;
    setBusy(true);
    setErrorMessage(null);
    try {
      const result = await app.callServerTool({
        name: "app_generate_itinerary",
        arguments: {
          params,
          latitude: Number(placesLat),
          longitude: Number(placesLon),
          selected_flight:
            selectedFlightIdx !== null
              ? flights.find(
                  (f) => f.source_result_index === selectedFlightIdx,
                ) ?? null
              : null,
          selected_hotel:
            selectedHotelIdx !== null
              ? hotels.find(
                  (h) => h.source_result_index === selectedHotelIdx,
                ) ?? null
              : null,
          budget,
        },
      });
      applyPayload(extractStructured(result));
    } catch (err) {
      setErrorMessage(
        err instanceof Error ? err.message : "Itinerary generation failed.",
      );
    } finally {
      setBusy(false);
    }
  }

  function buildSummaryText(): string {
    const chosenFlight =
      selectedFlightIdx !== null
        ? flights.find((f) => f.source_result_index === selectedFlightIdx)
        : null;
    const chosenHotel =
      selectedHotelIdx !== null
        ? hotels.find((h) => h.source_result_index === selectedHotelIdx)
        : null;
    const lines = [
      `Trip plan: ${params.origin} -> ${params.destination} (${params.departure_date}${params.return_date ? ` to ${params.return_date}` : ""})`,
      `Party: ${params.adults} adult(s), ${params.children} child(ren), ${params.rooms} room(s)`,
    ];
    if (chosenFlight) {
      lines.push(
        `Selected flight: ${chosenFlight.airline ?? "Flight"} ${chosenFlight.flight_number ?? ""} — ${formatPrice(chosenFlight.fare, chosenFlight.currency)}`,
      );
    }
    if (chosenHotel) {
      lines.push(
        `Selected hotel: ${chosenHotel.name ?? "Hotel"} — ${formatPrice(chosenHotel.total_stay_price ?? chosenHotel.total_rate ?? chosenHotel.nightly_price ?? chosenHotel.nightly_rate, chosenHotel.currency)}`,
      );
    }
    const total = budget?.total_estimated_cost ?? budget?.known_subtotal;
    if (total !== null && total !== undefined) {
      lines.push(
        `Budget total (${budget!.status}): ${formatPrice(total, budget!.target_currency)}`,
      );
    }
    return lines.join("\n");
  }

  async function shareToChat() {
    if (!app || !canMessage) return;
    await app.sendMessage({
      role: "user",
      content: [{ type: "text", text: buildSummaryText() }],
    });
    setStatusMessage("Sent trip summary to conversation.");
  }

  async function attachContext() {
    if (!app || !canUpdateContext) return;
    await app.updateModelContext({
      content: [{ type: "text", text: buildSummaryText() }],
    });
    setStatusMessage("Attached trip context for your next message.");
  }

  function openExternal(url: string) {
    if (app && canOpenLinks) {
      void app.openLink({ url });
    }
  }

  if (error) {
    return (
      <div className="studio">
        <div className="banner error">
          Unable to connect to host: {error.message}
        </div>
      </div>
    );
  }

  if (!isConnected) {
    return (
      <div className="studio">
        <div className="banner">Connecting to Northstar Travel Studio…</div>
      </div>
    );
  }

  return (
    <div className="studio">
      <header className="header">
        <div className="brand">
          <div className="brand-mark">N</div>
          <div>
            <h1 className="brand-title">Northstar Travel Studio</h1>
            <p className="brand-sub">
              Grounded flights, stays, places, and budget estimates
            </p>
          </div>
        </div>
        <div className="tabs" role="tablist" aria-label="Travel Studio sections">
          {(
            [
              ["search", "Plan & Compare"],
              ["places", "Places & Itinerary"],
              ["saved", `Saved (${savedTrips.length})`],
            ] as const
          ).map(([id, label]) => (
            <button
              key={id}
              type="button"
              role="tab"
              aria-selected={tab === id}
              className={`tab-btn ${tab === id ? "active" : ""}`}
              onClick={() => setTab(id)}
            >
              {label}
            </button>
          ))}
        </div>
      </header>

      {integrations ? (
        <div className="pill-row">
          <span className={`pill ${integrations.serpapi ? "ok" : "warn"}`}>
            Flights & Hotels: {integrations.serpapi ? "Configured" : "Not configured"}
          </span>
          <span className={`pill ${integrations.geoapify ? "ok" : "warn"}`}>
            Places: {integrations.geoapify ? "Configured" : "Not configured"}
          </span>
          <span className={`pill ${integrations.gemini ? "ok" : "warn"}`}>
            Itinerary AI: {integrations.gemini ? "Configured" : "Not configured"}
          </span>
        </div>
      ) : null}

      {errorMessage ? <div className="banner error">{errorMessage}</div> : null}
      {statusMessage ? (
        <div className="banner success">{statusMessage}</div>
      ) : null}

      {tab === "search" ? (
        <>
          <form className="panel" onSubmit={(e) => void runSearch(e)}>
            <h2 className="panel-title">Trip Search</h2>
            <div className="form-grid">
              <div className="field">
                <label htmlFor="origin">Origin</label>
                <input
                  id="origin"
                  value={params.origin}
                  onChange={(e) =>
                    setParams({ ...params, origin: e.target.value })
                  }
                  placeholder="San Francisco"
                  required
                />
              </div>
              <div className="field">
                <label htmlFor="origin-iata">Origin IATA</label>
                <input
                  id="origin-iata"
                  maxLength={3}
                  value={params.origin_airport ?? ""}
                  onChange={(e) =>
                    setParams({
                      ...params,
                      origin_airport: e.target.value.toUpperCase(),
                    })
                  }
                  placeholder="SFO"
                />
              </div>
              <div className="field">
                <label htmlFor="destination">Destination</label>
                <input
                  id="destination"
                  value={params.destination}
                  onChange={(e) =>
                    setParams({ ...params, destination: e.target.value })
                  }
                  placeholder="New York"
                  required
                />
              </div>
              <div className="field">
                <label htmlFor="dest-iata">Destination IATA</label>
                <input
                  id="dest-iata"
                  maxLength={3}
                  value={params.destination_airport ?? ""}
                  onChange={(e) =>
                    setParams({
                      ...params,
                      destination_airport: e.target.value.toUpperCase(),
                    })
                  }
                  placeholder="JFK"
                />
              </div>
              <div className="field">
                <label htmlFor="dep-date">Departure</label>
                <input
                  id="dep-date"
                  type="date"
                  value={params.departure_date}
                  onChange={(e) =>
                    setParams({ ...params, departure_date: e.target.value })
                  }
                  required
                />
              </div>
              <div className="field">
                <label htmlFor="ret-date">Return</label>
                <input
                  id="ret-date"
                  type="date"
                  value={params.return_date ?? ""}
                  onChange={(e) =>
                    setParams({
                      ...params,
                      return_date: e.target.value || null,
                    })
                  }
                />
              </div>
              <div className="field">
                <label htmlFor="adults">Adults</label>
                <input
                  id="adults"
                  type="number"
                  min={1}
                  max={9}
                  value={params.adults}
                  onChange={(e) =>
                    setParams({ ...params, adults: Number(e.target.value) })
                  }
                />
              </div>
              <div className="field">
                <label htmlFor="rooms">Rooms</label>
                <input
                  id="rooms"
                  type="number"
                  min={1}
                  max={8}
                  value={params.rooms}
                  onChange={(e) =>
                    setParams({ ...params, rooms: Number(e.target.value) })
                  }
                />
              </div>
              <div className="field">
                <label htmlFor="currency">Currency</label>
                <input
                  id="currency"
                  maxLength={3}
                  value={params.currency}
                  onChange={(e) =>
                    setParams({
                      ...params,
                      currency: e.target.value.toUpperCase(),
                    })
                  }
                />
              </div>
            </div>
            <div className="actions-row">
              <button
                type="submit"
                className="btn btn-primary"
                disabled={busy || !canCallTools}
              >
                {busy ? "Working…" : "Search Flights & Hotels"}
              </button>
              <button
                type="button"
                className="btn"
                disabled={busy || !canCallTools}
                onClick={() => void saveCurrentTrip()}
              >
                Save Trip
              </button>
              {canUpdateContext ? (
                <button
                  type="button"
                  className="btn"
                  onClick={() => void attachContext()}
                >
                  Attach to Next Message
                </button>
              ) : null}
              {canMessage ? (
                <button
                  type="button"
                  className="btn"
                  onClick={() => void shareToChat()}
                >
                  Send to Chat
                </button>
              ) : null}
            </div>
          </form>

          <div className="results-grid">
            <section className="panel">
              <h2 className="panel-title">
                Flights ({flights.length})
                {flightStatus !== "idle" ? ` · ${flightStatus}` : ""}
              </h2>
              {flightMessage ? (
                <p className="muted" style={{ marginTop: 0 }}>
                  {flightMessage}
                </p>
              ) : null}
              <div className="card-list">
                {flights.slice(0, visibleFlightCount).map((flight) => {
                  const selected =
                    selectedFlightIdx === flight.source_result_index;
                  const offerUrl = flight.booking_url ?? flight.booking_link ?? null;
                  return (
                    <article
                      key={`f-${flight.source_result_index}`}
                      className={`option-card ${selected ? "selected" : ""}`}
                    >
                      <div className="option-top">
                        <span className="option-title">
                          {flight.airline ?? "Flight"}{" "}
                          {flight.flight_number
                            ? `· ${flight.flight_number}`
                            : ""}
                        </span>
                        <span className="option-price">
                          {formatPrice(flight.fare, flight.currency)}
                        </span>
                      </div>
                      <div className="option-meta">
                        {flight.departure_time ?? "Time N/A"} →{" "}
                        {flight.arrival_time ?? "Time N/A"}
                        {flight.duration_minutes
                          ? ` · ${Math.floor(flight.duration_minutes / 60)}h ${flight.duration_minutes % 60}m`
                          : ""}
                        {flight.stops !== null
                          ? ` · ${flight.stops === 0 ? "Nonstop" : `${flight.stops} stop(s)`}`
                          : ""}
                      </div>
                      <div className="actions-row" style={{ marginTop: 4 }}>
                        <button
                          type="button"
                          className={`btn ${selected ? "btn-primary" : ""}`}
                          onClick={() =>
                            void recalculateBudget(
                              selected ? null : flight.source_result_index,
                              selectedHotelIdx,
                              assumptions,
                              params.currency,
                            )
                          }
                        >
                          {selected ? "Selected" : "Select Flight"}
                        </button>
                        {offerUrl && canOpenLinks ? (
                          <button
                            type="button"
                            className="btn btn-ghost"
                            onClick={() => openExternal(offerUrl)}
                          >
                            Provider Link
                          </button>
                        ) : null}
                      </div>
                    </article>
                  );
                })}
                {visibleFlightCount < flights.length ? (
                  <button
                    type="button"
                    className="btn"
                    onClick={() => setVisibleFlightCount((n) => n + 5)}
                  >
                    Load More Flights ({flights.length - visibleFlightCount}{" "}
                    remaining)
                  </button>
                ) : null}
                {!flights.length && !flightMessage ? (
                  <p className="muted">
                    Run a search with 3-letter IATA codes (e.g., SFO → JFK) to
                    compare live flight options.
                  </p>
                ) : null}
              </div>
            </section>

            <section className="panel">
              <h2 className="panel-title">
                Hotels ({hotels.length})
                {hotelStatus !== "idle" ? ` · ${hotelStatus}` : ""}
              </h2>
              {hotelMessage ? (
                <p className="muted" style={{ marginTop: 0 }}>
                  {hotelMessage}
                </p>
              ) : null}
              <div className="card-list">
                {hotels.slice(0, visibleHotelCount).map((hotel) => {
                  const selected =
                    selectedHotelIdx === hotel.source_result_index;
                  const nightlyVal =
                    hotel.nightly_price ?? hotel.nightly_rate ?? null;
                  const totalVal =
                    hotel.total_stay_price ?? hotel.total_rate ?? null;
                  const reviewsVal =
                    hotel.review_count ?? hotel.reviews_count ?? null;
                  const bookingHref =
                    hotel.booking_url ?? hotel.booking_link ?? null;
                  return (
                    <article
                      key={`h-${hotel.source_result_index}`}
                      className={`option-card ${selected ? "selected" : ""}`}
                    >
                      <div className="option-top">
                        <span className="option-title">
                          {hotel.name ?? "Hotel"}
                        </span>
                        <span className="option-price">
                          {hotel.total_stay_price_label ??
                            hotel.nightly_price_label ??
                            formatPrice(totalVal ?? nightlyVal, hotel.currency)}
                        </span>
                      </div>
                      <div className="option-meta">
                        {hotel.rating ? `Rating ${hotel.rating}` : "No rating"}
                        {reviewsVal ? ` (${reviewsVal} reviews)` : ""}
                        {hotel.hotel_class ? ` · ${hotel.hotel_class}` : ""}
                        {hotel.address ? ` · ${hotel.address}` : ""}
                        {nightlyVal && totalVal
                          ? ` · Nightly ${formatPrice(nightlyVal, hotel.currency)}`
                          : ""}
                      </div>
                      <div className="actions-row" style={{ marginTop: 4 }}>
                        <button
                          type="button"
                          className={`btn ${selected ? "btn-primary" : ""}`}
                          onClick={() =>
                            void recalculateBudget(
                              selectedFlightIdx,
                              selected ? null : hotel.source_result_index,
                              assumptions,
                              params.currency,
                            )
                          }
                        >
                          {selected ? "Selected" : "Select Hotel"}
                        </button>
                        {bookingHref && canOpenLinks ? (
                          <button
                            type="button"
                            className="btn btn-ghost"
                            onClick={() => openExternal(bookingHref)}
                          >
                            Provider Link
                          </button>
                        ) : null}
                      </div>
                    </article>
                  );
                })}
                {visibleHotelCount < hotels.length ? (
                  <button
                    type="button"
                    className="btn"
                    onClick={() => setVisibleHotelCount((n) => n + 8)}
                  >
                    Load More Hotels ({hotels.length - visibleHotelCount}{" "}
                    remaining)
                  </button>
                ) : null}
                {!hotels.length && !hotelMessage ? (
                  <p className="muted">
                    Run a search to inspect hotel options and rates.
                  </p>
                ) : null}
              </div>
            </section>
          </div>

          <section className="panel">
            <h2 className="panel-title">Deterministic Budget Breakdown</h2>
            <div className="form-grid" style={{ marginBottom: 10 }}>
              <div className="field">
                <label htmlFor="food-est">Food / person / day</label>
                <input
                  id="food-est"
                  type="number"
                  min={0}
                  step="0.01"
                  placeholder="Optional"
                  value={assumptions.food_per_person_per_day ?? ""}
                  onChange={(e) => {
                    const next = {
                      ...assumptions,
                      food_per_person_per_day: e.target.value
                        ? Number(e.target.value)
                        : null,
                    };
                    void recalculateBudget(
                      selectedFlightIdx,
                      selectedHotelIdx,
                      next,
                      params.currency,
                    );
                  }}
                />
              </div>
              <div className="field">
                <label htmlFor="transit-est">Transit / person / day</label>
                <input
                  id="transit-est"
                  type="number"
                  min={0}
                  step="0.01"
                  placeholder="Optional"
                  value={assumptions.local_transport_per_person_per_day ?? ""}
                  onChange={(e) => {
                    const next = {
                      ...assumptions,
                      local_transport_per_person_per_day: e.target.value
                        ? Number(e.target.value)
                        : null,
                    };
                    void recalculateBudget(
                      selectedFlightIdx,
                      selectedHotelIdx,
                      next,
                      params.currency,
                    );
                  }}
                />
              </div>
              <div className="field">
                <label htmlFor="act-est">Activities / person / trip</label>
                <input
                  id="act-est"
                  type="number"
                  min={0}
                  step="0.01"
                  placeholder="Optional"
                  value={assumptions.activities_per_person_per_trip ?? ""}
                  onChange={(e) => {
                    const next = {
                      ...assumptions,
                      activities_per_person_per_trip: e.target.value
                        ? Number(e.target.value)
                        : null,
                    };
                    void recalculateBudget(
                      selectedFlightIdx,
                      selectedHotelIdx,
                      next,
                      params.currency,
                    );
                  }}
                />
              </div>
            </div>
            {budget ? (
              <div className="budget-rows">
                {budget.line_items.map((item) => (
                  <div key={item.category} className="budget-row">
                    <span>
                      <strong style={{ textTransform: "capitalize" }}>
                        {item.category.replace(/_/g, " ")}
                      </strong>{" "}
                      {item.price_basis ? (
                        <span className="muted">({item.price_basis})</span>
                      ) : null}
                    </span>
                    <span>
                      {item.amount_in_target_currency !== null &&
                      item.amount_in_target_currency !== undefined
                        ? formatPrice(
                            item.amount_in_target_currency,
                            item.target_currency,
                          )
                        : item.original_amount !== null &&
                            item.original_amount !== undefined
                          ? formatPrice(
                              item.original_amount,
                              item.original_currency,
                            )
                          : item.status.replace(/_/g, " ")}
                    </span>
                  </div>
                ))}
                <div className="budget-total">
                  <span>
                    {budget.total_estimated_cost !== null &&
                    budget.total_estimated_cost !== undefined
                      ? `Total (${budget.status})`
                      : `Known subtotal (${budget.status})`}
                  </span>
                  <span>
                    {budget.total_estimated_cost !== null &&
                    budget.total_estimated_cost !== undefined
                      ? formatPrice(
                          budget.total_estimated_cost,
                          budget.target_currency,
                        )
                      : budget.known_subtotal !== null &&
                          budget.known_subtotal !== undefined
                        ? formatPrice(
                            budget.known_subtotal,
                            budget.target_currency,
                          )
                        : "Incomplete"}
                  </span>
                </div>
                {budget.warnings.length ? (
                  <p className="muted" style={{ margin: "4px 0 0 0" }}>
                    {budget.warnings.join(" ")}
                  </p>
                ) : null}
              </div>
            ) : (
              <p className="muted">
                Select a flight or hotel option or add daily estimates to compute
                your trip budget.
              </p>
            )}
          </section>
        </>
      ) : null}

      {tab === "places" ? (
        <div className="panel">
          <h2 className="panel-title">Places Discovery & AI Itinerary</h2>
          <div className="form-grid">
            <div className="field">
              <label htmlFor="place-kind">Category</label>
              <select
                id="place-kind"
                value={placesKind}
                onChange={(e) =>
                  setPlacesKind(e.target.value as "restaurant" | "attraction")
                }
              >
                <option value="attraction">Attractions</option>
                <option value="restaurant">Restaurants</option>
              </select>
            </div>
            <div className="field">
              <label htmlFor="place-lat">Latitude</label>
              <input
                id="place-lat"
                value={placesLat}
                onChange={(e) => setPlacesLat(e.target.value)}
              />
            </div>
            <div className="field">
              <label htmlFor="place-lon">Longitude</label>
              <input
                id="place-lon"
                value={placesLon}
                onChange={(e) => setPlacesLon(e.target.value)}
              />
            </div>
          </div>
          <div className="actions-row">
            <button
              type="button"
              className="btn btn-primary"
              disabled={busy || !canCallTools}
              onClick={() => void searchPlaces()}
            >
              Discover Places
            </button>
            <button
              type="button"
              className="btn"
              disabled={busy || !canCallTools}
              onClick={() => void generateItinerary()}
            >
              Generate AI Itinerary
            </button>
          </div>
          {placesResult ? (
            <div style={{ marginTop: 12 }}>
              <p className="muted">
                Status: {placesResult.status} — {placesResult.message}
              </p>
              <div className="card-list">
                {placesResult.results.map((place, index) => (
                  <article
                    key={place.provider_place_id ?? `${place.name}-${index}`}
                    className="option-card"
                  >
                    <div className="option-top">
                      <span className="option-title">{place.name}</span>
                      <span className="pill">{place.kind}</span>
                    </div>
                    <div className="option-meta">
                      {place.address ?? "Address unavailable"}
                      {place.cuisine ? ` · ${place.cuisine}` : ""}
                      {place.opening_hours ? ` · ${place.opening_hours}` : ""}
                    </div>
                  </article>
                ))}
              </div>
            </div>
          ) : null}
          {itineraryResult ? (
            <div style={{ marginTop: 14 }}>
              <h3 className="panel-title">
                {itineraryResult.title ?? "Generated Itinerary"}
              </h3>
              {itineraryResult.message ? (
                <p className="muted">{itineraryResult.message}</p>
              ) : null}
              <div className="card-list">
                {(itineraryResult.days ?? []).map((day, idx) => (
                  <article key={day.date ?? idx} className="option-card">
                    <div className="option-top">
                      <span className="option-title">
                        Day {idx + 1}
                        {day.date ? ` · ${day.date}` : ""}
                      </span>
                      {day.estimated_cost ? (
                        <span className="option-meta">
                          Est. {formatPrice(day.estimated_cost, day.currency)}
                        </span>
                      ) : null}
                    </div>
                    <ul style={{ margin: "4px 0 0 18px", padding: 0 }}>
                      {(day.activities ?? []).map((act, aIdx) => (
                        <li key={aIdx}>
                          <strong>{act.suggested_time ?? "Activity"}:</strong>{" "}
                          {act.title}
                          {act.description ? ` — ${act.description}` : ""}
                        </li>
                      ))}
                    </ul>
                  </article>
                ))}
              </div>
            </div>
          ) : null}
        </div>
      ) : null}

      {tab === "saved" ? (
        <div className="panel">
          <h2 className="panel-title">Saved Trips</h2>
          <div className="card-list">
            {savedTrips.map((trip) => (
              <article key={trip.id} className="option-card">
                <div className="option-top">
                  <span className="option-title">{trip.title}</span>
                  <span className="option-meta">
                    {trip.params.departure_date}
                    {trip.params.return_date
                      ? ` -> ${trip.params.return_date}`
                      : ""}
                  </span>
                </div>
                <div className="option-meta">
                  {trip.flights.length} flights · {trip.hotels.length} hotels
                  {(trip.budget?.total_estimated_cost ??
                    trip.budget?.known_subtotal) !== null &&
                  (trip.budget?.total_estimated_cost ??
                    trip.budget?.known_subtotal) !== undefined
                    ? ` · Total ${formatPrice(
                        trip.budget?.total_estimated_cost ??
                          trip.budget?.known_subtotal,
                        trip.budget?.target_currency,
                      )}`
                    : ""}
                </div>
                <div className="actions-row" style={{ marginTop: 4 }}>
                  <button
                    type="button"
                    className="btn btn-primary"
                    onClick={() => {
                      setParams(trip.params);
                      setFlights(trip.flights);
                      setHotels(trip.hotels);
                      setSelectedFlightIdx(trip.selected_flight_index);
                      setSelectedHotelIdx(trip.selected_hotel_index);
                      setBudget(trip.budget);
                      setAssumptions(trip.assumptions);
                      setTab("search");
                    }}
                  >
                    Open in Studio
                  </button>
                  <button
                    type="button"
                    className="btn btn-danger"
                    disabled={busy}
                    onClick={() => void deleteSavedTrip(trip.id)}
                  >
                    Delete
                  </button>
                </div>
              </article>
            ))}
            {!savedTrips.length ? (
              <p className="muted">
                No saved trips yet. Search for a trip and click Save Trip to
                keep it here.
              </p>
            ) : null}
          </div>
        </div>
      ) : null}
    </div>
  );
}

"use client";

import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import {
  AlertTriangle,
  Bus,
  CheckCircle2,
  ExternalLink,
  Hotel,
  LoaderCircle,
  Plane,
  RefreshCw,
  Scale,
  SlidersHorizontal,
  Sparkles,
} from "lucide-react";
import { HotelDiscoveryCard } from "@/components/hotels/hotel-discovery-card";
import { SiteShell } from "@/components/layout/site-shell";
import { Badge } from "@/components/ui/badge";
import { ApiError } from "@/lib/api/client";
import {
  platformApi,
  StreamUnsupportedError,
  type OrchestratedSearchRequest,
  type OrchestratedSearchResponse,
  type OrchestratedSearchStreamEvent,
  type PlatformHotelResult,
  type SavedFiltersPayload,
  type UserPreferences,
} from "@/lib/api/platform";
import type { NormalizedFlightResult } from "@/lib/api/types";
import { formatMoney, resolveClientCurrency } from "@/lib/currency";
import {
  clearActiveFilters,
  loadActiveFilters,
  loadSearchSession,
  saveActiveFilters,
  saveSearchSession,
} from "@/lib/search-session";

const FLIGHT_BATCH_SIZE = 5;
const HOTEL_BATCH_SIZE = 8;

function flightIdentity(flight: NormalizedFlightResult): string {
  return [
    flight.airline ?? "",
    flight.flight_number ?? "",
    flight.departure_time ?? "",
    flight.arrival_time ?? "",
    String(flight.fare ?? ""),
    flight.currency ?? "",
  ].join("|");
}

function hotelIdentity(hotel: PlatformHotelResult): string {
  return `${(hotel.name ?? "").trim().toLowerCase()}|${(hotel.address ?? "").trim().toLowerCase()}`;
}

function FlightCard({ flight }: { flight: NormalizedFlightResult }) {
  const [logoFailed, setLogoFailed] = useState(false);
  const firstSeg = flight.segments?.[0];
  const lastSeg = flight.segments?.[flight.segments.length - 1];
  const depLabel =
    firstSeg?.departure_airport_code ?? firstSeg?.departure_airport_name ?? "";
  const arrLabel =
    lastSeg?.arrival_airport_code ?? lastSeg?.arrival_airport_name ?? "";

  const fareDisplay =
    flight.fare !== null && flight.fare !== undefined
      ? flight.currency
        ? formatMoney(flight.fare, flight.currency)
        : String(flight.fare)
      : "Fare unavailable";

  return (
    <article className="panel-surface flex min-w-0 flex-col justify-between p-5">
      <div className="flex items-start justify-between gap-3">
        <div className="flex min-w-0 items-start gap-3">
          {flight.airline_logo && !logoFailed ? (
            <img
              src={flight.airline_logo}
              alt={flight.airline ?? "Airline logo"}
              className="border-border bg-card mt-0.5 size-9 shrink-0 rounded-lg border object-contain p-1"
              loading="lazy"
              onError={() => setLogoFailed(true)}
            />
          ) : (
            <span className="border-border bg-surface text-primary mt-0.5 grid size-9 shrink-0 place-items-center rounded-lg border">
              <Plane aria-hidden className="size-4" />
            </span>
          )}
          <div className="min-w-0">
            <h3 className="font-heading text-base leading-snug font-bold break-words">
              {flight.airline ?? "Flight"} {flight.flight_number ?? ""}
            </h3>
            <p className="text-muted-foreground mt-1 text-xs break-words">
              {depLabel ? `${depLabel} ` : ""}
              {flight.departure_time ?? "Departure time N/A"} →{" "}
              {arrLabel ? `${arrLabel} ` : ""}
              {flight.arrival_time ?? "Arrival time N/A"}
            </p>
            {firstSeg?.departure_airport_name ||
            lastSeg?.arrival_airport_name ? (
              <p className="text-muted-foreground mt-0.5 text-[11px] break-words">
                {firstSeg?.departure_airport_name ?? depLabel} →{" "}
                {lastSeg?.arrival_airport_name ?? arrLabel}
              </p>
            ) : null}
            {flight.baggage_information?.length ? (
              <p className="text-muted-foreground mt-1 text-[11px] break-words">
                {flight.baggage_information[0]}
              </p>
            ) : null}
          </div>
        </div>
        <div className="shrink-0 text-right">
          <p className="font-heading text-lg font-bold">{fareDisplay}</p>
          <p className="text-muted-foreground text-xs">
            {flight.stops === 0
              ? "Direct"
              : flight.stops !== null && flight.stops !== undefined
                ? `${flight.stops} stop(s)`
                : "Stops N/A"}
            {flight.duration_minutes
              ? ` · ${Math.floor(flight.duration_minutes / 60)}h ${flight.duration_minutes % 60}m`
              : ""}
          </p>
        </div>
      </div>

      <div className="border-border mt-4 flex flex-wrap items-center justify-between gap-2 border-t pt-3 text-xs">
        <span className="text-muted-foreground">
          Provider: {flight.provider}
        </span>
        {flight.booking_url ? (
          <a
            href={flight.booking_url}
            target="_blank"
            rel="noopener noreferrer"
            className="btn-ocean rounded-lg px-3.5 py-1.5 text-xs"
          >
            View Offer
            <ExternalLink aria-hidden className="size-3.5" />
          </a>
        ) : (
          <span className="border-border bg-muted/60 text-muted-foreground inline-flex cursor-not-allowed items-center rounded-lg border px-3 py-1.5 text-xs font-medium">
            Booking Link Unavailable
          </span>
        )}
      </div>
    </article>
  );
}

export function SearchResultsView() {
  const router = useRouter();
  const searchParams = useSearchParams();
  const [data, setData] = useState<OrchestratedSearchResponse | null>(null);
  const [requestPayload, setRequestPayload] =
    useState<OrchestratedSearchRequest | null>(null);
  const [loading, setLoading] = useState(false);
  const [streamingStatus, setStreamingStatus] = useState<string | null>(null);
  const [authRequired, setAuthRequired] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [prefs, setPrefs] = useState<UserPreferences | null>(null);
  const [activeFilters, setActiveFilters] =
    useState<SavedFiltersPayload | null>(null);
  const [promptDismissed, setPromptDismissed] = useState(false);

  const [flightSort, setFlightSort] = useState<
    "recommended" | "cheapest" | "fastest"
  >("recommended");
  const [stopsQuickFilter, setStopsQuickFilter] = useState<
    "all" | "nonstop" | "one-or-fewer"
  >("all");
  const [hotelSort, setHotelSort] = useState<
    "recommended" | "cheapest" | "highest-rated"
  >("recommended");

  const [visibleFlightCount, setVisibleFlightCount] =
    useState(FLIGHT_BATCH_SIZE);
  const [visibleHotelCount, setVisibleHotelCount] = useState(HOTEL_BATCH_SIZE);

  // Backend pagination state & concurrency / cancellation guards
  const [loadingMoreFlights, setLoadingMoreFlights] = useState(false);
  const [loadingMoreHotels, setLoadingMoreHotels] = useState(false);
  const [flightPageError, setFlightPageError] = useState<string | null>(null);
  const [hotelPageError, setHotelPageError] = useState<string | null>(null);
  const loadingMoreFlightsRef = useRef(false);
  const loadingMoreHotelsRef = useRef(false);
  const searchAbortRef = useRef<AbortController | null>(null);

  const urlRequest = useMemo<OrchestratedSearchRequest | null>(() => {
    const origin = searchParams.get("origin");
    const destination = searchParams.get("destination");
    const departureDate = searchParams.get("departure_date");
    if (!origin || !destination || !departureDate) return null;
    const rawModes = (searchParams.get("modes") ?? "flights,buses,hotels")
      .split(",")
      .filter((m): m is "flights" | "buses" | "hotels" =>
        ["flights", "buses", "hotels"].includes(m),
      );
    return {
      origin,
      destination,
      departure_date: departureDate,
      return_date: searchParams.get("return_date") || null,
      trip_type:
        searchParams.get("trip_type") === "one_way" ? "one_way" : "round_trip",
      adults: Math.max(1, Number(searchParams.get("adults") ?? 1) || 1),
      children: Math.max(0, Number(searchParams.get("children") ?? 0) || 0),
      rooms: Math.max(1, Number(searchParams.get("rooms") ?? 1) || 1),
      travel_class:
        (searchParams.get("travel_class") as
          "economy" | "premium_economy" | "business" | "first") || "economy",
      currency: resolveClientCurrency({
        explicit: searchParams.get("currency"),
      }).currency,
      budget_amount: (() => {
        const raw = searchParams.get("budget_amount");
        if (!raw) return null;
        const parsed = Number(raw);
        return Number.isFinite(parsed) && parsed > 0 ? parsed : null;
      })(),
      modes: rawModes.length ? rawModes : ["flights", "buses", "hotels"],
      departure_airport_override: searchParams.get("origin_iata") || null,
      destination_airport_override: searchParams.get("dest_iata") || null,
    };
  }, [searchParams]);

  const executeSearch = useCallback(async (req: OrchestratedSearchRequest) => {
    searchAbortRef.current?.abort();
    const controller = new AbortController();
    searchAbortRef.current = controller;

    setLoading(true);
    setStreamingStatus("Resolving operational airports...");
    setError(null);
    setFlightPageError(null);
    setHotelPageError(null);
    setAuthRequired(false);
    setRequestPayload(req);
    setVisibleFlightCount(FLIGHT_BATCH_SIZE);
    setVisibleHotelCount(HOTEL_BATCH_SIZE);

    let receivedStreamEvents = false;
    let latestSnapshot: OrchestratedSearchResponse | null = null;

    const applyStreamEvent = (event: OrchestratedSearchStreamEvent) => {
      if (controller.signal.aborted) return;
      receivedStreamEvents = true;
      setData((prev) => {
        const base: OrchestratedSearchResponse = prev ?? {
          execution_id:
            "execution_id" in event.data ? event.data.execution_id : null,
          overall_status: "STREAMING",
          origin_resolution: {
            location: {
              query: req.origin,
              label: req.origin,
              country: "",
              country_code: "",
              state: null,
              city: req.origin,
              latitude: null,
              longitude: null,
              resolution_source: "manual",
              warning: null,
            },
            selected_airport: null,
            alternatives: [],
            selection_mode: "unresolved",
            message: "Resolving departure airport...",
          },
          destination_resolution: {
            location: {
              query: req.destination,
              label: req.destination,
              country: "",
              country_code: "",
              state: null,
              city: req.destination,
              latitude: null,
              longitude: null,
              resolution_source: "manual",
              warning: null,
            },
            selected_airport: null,
            alternatives: [],
            selection_mode: "unresolved",
            message: "Resolving destination airport...",
          },
          flights: null,
          buses: null,
          hotels: null,
          flights_pagination: null,
          hotels_pagination: null,
          comparison: null,
          provider_statuses: [],
        };

        let next = base;
        if (event.type === "execution.started") {
          next = { ...base, execution_id: event.data.execution_id };
          setStreamingStatus("Resolving airports & querying providers...");
        } else if (event.type === "airports.ready") {
          next = {
            ...base,
            execution_id: event.data.execution_id,
            origin_resolution: event.data.origin_resolution,
            destination_resolution: event.data.destination_resolution,
          };
          setStreamingStatus("Fetching live flights, buses & hotels...");
        } else if (event.type === "flights.ready") {
          next = {
            ...base,
            execution_id: event.data.execution_id,
            flights: event.data.flights,
            flights_pagination: event.data.flights_pagination,
          };
          setLoading(false);
          setStreamingStatus(
            base.hotels ? null : "Flights ready — finishing hotel results...",
          );
        } else if (event.type === "hotels.ready") {
          next = {
            ...base,
            execution_id: event.data.execution_id,
            hotels: event.data.hotels,
            hotels_pagination: event.data.hotels_pagination,
          };
          setLoading(false);
          setStreamingStatus(
            base.flights || !req.modes.includes("flights")
              ? null
              : "Hotels ready — finishing flight results...",
          );
        } else if (event.type === "buses.ready") {
          next = {
            ...base,
            execution_id: event.data.execution_id,
            buses: event.data.buses,
          };
        } else if (event.type === "search.completed") {
          next = {
            ...base,
            execution_id: event.data.execution_id,
            overall_status: event.data.overall_status,
            comparison: event.data.comparison,
            trip_recommendations: event.data.trip_recommendations ?? null,
            provider_statuses: event.data.provider_statuses,
          };
          setLoading(false);
          setStreamingStatus(null);
        } else if (event.type === "search.failed") {
          setError(event.data.message);
          setLoading(false);
          setStreamingStatus(null);
        }
        latestSnapshot = next;
        return next;
      });
    };

    try {
      let streamSucceeded = false;
      try {
        await platformApi.streamOrchestratedSearch(req, {
          signal: controller.signal,
          onEvent: applyStreamEvent,
        });
        streamSucceeded = receivedStreamEvents;
      } catch (streamErr) {
        if (controller.signal.aborted) return;
        if (streamErr instanceof StreamUnsupportedError) {
          // Graceful fallback to synchronous POST when SSE streaming is unavailable
          setData(null);
        } else {
          throw streamErr;
        }
      }

      if (!streamSucceeded && !controller.signal.aborted) {
        const response = await platformApi.orchestratedSearch(req, {
          signal: controller.signal,
        });
        if (controller.signal.aborted) return;
        latestSnapshot = response;
        setData(response);
      }

      if (latestSnapshot && !controller.signal.aborted) {
        saveSearchSession({
          request: req,
          response: latestSnapshot,
          executedAt: new Date().toISOString(),
        });
      }
    } catch (err) {
      if (controller.signal.aborted) return;
      if (err instanceof ApiError && err.status === 401) {
        setAuthRequired(true);
      } else {
        setError(
          err instanceof Error
            ? err.message
            : "Search providers could not be reached right now.",
        );
      }
    } finally {
      if (!controller.signal.aborted && searchAbortRef.current === controller) {
        setLoading(false);
        setStreamingStatus(null);
      }
    }
  }, []);

  useEffect(() => {
    let cancelled = false;
    void Promise.resolve().then(() => {
      if (!cancelled) {
        setActiveFilters(loadActiveFilters());
      }
    });
    platformApi
      .getPreferences()
      .then((p) => {
        if (!cancelled) setPrefs(p);
      })
      .catch(() => undefined);
    return () => {
      cancelled = true;
    };
  }, []);

  useEffect(() => {
    let cancelled = false;
    void Promise.resolve().then(() => {
      if (cancelled) return;
      if (urlRequest) {
        void executeSearch(urlRequest);
        return;
      }
      const stored = loadSearchSession();
      if (stored) {
        setRequestPayload(stored.request);
        setData(stored.response);
      }
    });
    return () => {
      cancelled = true;
      searchAbortRef.current?.abort();
    };
  }, [urlRequest, executeSearch]);

  const hasSavedFilters = Boolean(
    prefs?.filter_prompt_enabled &&
    prefs.saved_filters &&
    Object.values(prefs.saved_filters).some((value) =>
      Array.isArray(value)
        ? value.length > 0
        : value !== null && value !== undefined,
    ),
  );

  function applySavedFilterPrompt() {
    if (!prefs?.saved_filters) return;
    setActiveFilters(prefs.saved_filters);
    saveActiveFilters(prefs.saved_filters);
    setVisibleFlightCount(FLIGHT_BATCH_SIZE);
    setVisibleHotelCount(HOTEL_BATCH_SIZE);
    setPromptDismissed(true);
  }

  function clearFiltersHere() {
    setActiveFilters(null);
    clearActiveFilters();
    setStopsQuickFilter("all");
    setVisibleFlightCount(FLIGHT_BATCH_SIZE);
    setVisibleHotelCount(HOTEL_BATCH_SIZE);
  }

  function handleAirportOverride(side: "origin" | "destination", iata: string) {
    if (!requestPayload) return;
    const next: OrchestratedSearchRequest = {
      ...requestPayload,
      departure_airport_override:
        side === "origin" ? iata : requestPayload.departure_airport_override,
      destination_airport_override:
        side === "destination"
          ? iata
          : requestPayload.destination_airport_override,
    };
    void executeSearch(next);
  }

  const processedFlights = useMemo(() => {
    const rawItems = data?.flights?.normalized_results ?? [];
    const seen = new Set<string>();
    const deduped = rawItems.filter((flight) => {
      const key = flightIdentity(flight);
      if (seen.has(key)) return false;
      seen.add(key);
      return true;
    });

    const filtered = deduped.filter((flight) => {
      if (stopsQuickFilter === "nonstop" && flight.stops !== 0) return false;
      if (
        stopsQuickFilter === "one-or-fewer" &&
        flight.stops !== null &&
        flight.stops > 1
      ) {
        return false;
      }
      if (!activeFilters) return true;
      if (
        activeFilters.max_flight_price !== null &&
        activeFilters.max_flight_price !== undefined &&
        flight.fare !== null &&
        Number(flight.fare) > activeFilters.max_flight_price
      ) {
        return false;
      }
      if (
        activeFilters.max_stops !== null &&
        activeFilters.max_stops !== undefined &&
        flight.stops !== null &&
        flight.stops > activeFilters.max_stops
      ) {
        return false;
      }
      if (
        activeFilters.max_duration_minutes !== null &&
        activeFilters.max_duration_minutes !== undefined &&
        flight.duration_minutes !== null &&
        flight.duration_minutes > activeFilters.max_duration_minutes
      ) {
        return false;
      }
      return true;
    });

    if (flightSort === "recommended") {
      const order = data?.trip_recommendations?.recommended_flight_order;
      if (!order?.length) return filtered;
      const rankMap = new Map(order.map((idx, pos) => [idx, pos]));
      return [...filtered].sort(
        (a, b) =>
          (rankMap.get(a.source_result_index) ?? 9999) -
          (rankMap.get(b.source_result_index) ?? 9999),
      );
    }
    return [...filtered].sort((a, b) => {
      if (flightSort === "cheapest") {
        const af = a.fare !== null ? Number(a.fare) : Number.POSITIVE_INFINITY;
        const bf = b.fare !== null ? Number(b.fare) : Number.POSITIVE_INFINITY;
        return af - bf;
      }
      const ad = a.duration_minutes ?? Number.POSITIVE_INFINITY;
      const bd = b.duration_minutes ?? Number.POSITIVE_INFINITY;
      return ad - bd;
    });
  }, [data, activeFilters, stopsQuickFilter, flightSort]);

  const processedHotels = useMemo(() => {
    const rawItems = data?.hotels?.normalized_results ?? [];
    const seen = new Set<string>();
    const deduped = rawItems.filter((hotel) => {
      const key = hotelIdentity(hotel);
      if (seen.has(key)) return false;
      seen.add(key);
      return true;
    });

    const filtered = deduped.filter((hotel) => {
      if (!activeFilters) return true;
      if (
        activeFilters.max_hotel_nightly_price !== null &&
        activeFilters.max_hotel_nightly_price !== undefined &&
        hotel.nightly_price !== null &&
        Number(hotel.nightly_price) > activeFilters.max_hotel_nightly_price
      ) {
        return false;
      }
      if (
        activeFilters.min_hotel_rating !== null &&
        activeFilters.min_hotel_rating !== undefined &&
        (hotel.rating === null ||
          hotel.rating === undefined ||
          Number(hotel.rating) < activeFilters.min_hotel_rating)
      ) {
        return false;
      }
      return true;
    });

    if (hotelSort === "recommended") {
      const order = data?.trip_recommendations?.recommended_hotel_order;
      if (!order?.length) return filtered;
      const rankMap = new Map(order.map((idx, pos) => [idx, pos]));
      return [...filtered].sort(
        (a, b) =>
          (rankMap.get(a.source_result_index) ?? 9999) -
          (rankMap.get(b.source_result_index) ?? 9999),
      );
    }
    return [...filtered].sort((a, b) => {
      if (hotelSort === "cheapest") {
        const ap =
          a.nightly_price !== null
            ? Number(a.nightly_price)
            : Number.POSITIVE_INFINITY;
        const bp =
          b.nightly_price !== null
            ? Number(b.nightly_price)
            : Number.POSITIVE_INFINITY;
        return ap - bp;
      }
      const ar =
        a.rating !== null && a.rating !== undefined ? Number(a.rating) : -1;
      const br =
        b.rating !== null && b.rating !== undefined ? Number(b.rating) : -1;
      return br - ar;
    });
  }, [data, activeFilters, hotelSort]);

  const displayedFlights = processedFlights.slice(0, visibleFlightCount);
  const displayedHotels = processedHotels.slice(0, visibleHotelCount);

  const rawFlightCount = data?.flights?.normalized_results?.length ?? 0;
  const rawHotelCount = data?.hotels?.normalized_results?.length ?? 0;

  const hasMoreFlightsInBuffer = visibleFlightCount < processedFlights.length;
  const hasMoreFlightsOnServer = Boolean(
    data?.execution_id && data?.flights_pagination?.has_more,
  );
  const hasMoreFlights = hasMoreFlightsInBuffer || hasMoreFlightsOnServer;

  const hasMoreHotelsInBuffer = visibleHotelCount < processedHotels.length;
  const hasMoreHotelsOnServer = Boolean(
    data?.execution_id && data?.hotels_pagination?.has_more,
  );
  const hasMoreHotels = hasMoreHotelsInBuffer || hasMoreHotelsOnServer;

  async function handleLoadMoreFlights() {
    if (loadingMoreFlightsRef.current || !data) return;
    setFlightPageError(null);

    // If local filtered/loaded buffer already has more items, reveal them immediately.
    if (
      visibleFlightCount < processedFlights.length &&
      !hasMoreFlightsOnServer
    ) {
      setVisibleFlightCount((count) => count + FLIGHT_BATCH_SIZE);
      return;
    }

    if (visibleFlightCount + FLIGHT_BATCH_SIZE <= processedFlights.length) {
      setVisibleFlightCount((count) => count + FLIGHT_BATCH_SIZE);
      return;
    }

    if (!data.execution_id || !data.flights_pagination?.has_more) {
      setVisibleFlightCount((count) => count + FLIGHT_BATCH_SIZE);
      return;
    }

    loadingMoreFlightsRef.current = true;
    setLoadingMoreFlights(true);
    try {
      const cursor =
        data.flights_pagination.next_cursor ??
        data.flights?.normalized_results.length ??
        0;
      const page = await platformApi.loadMoreSearchResults({
        executionId: data.execution_id,
        category: "flights",
        cursor,
        limit: FLIGHT_BATCH_SIZE,
      });
      const incoming = page.items as NormalizedFlightResult[];
      setData((prev) => {
        if (!prev || !prev.flights) return prev;
        const existingKeys = new Set(
          prev.flights.normalized_results.map(flightIdentity),
        );
        const merged = [
          ...prev.flights.normalized_results,
          ...incoming.filter((item) => !existingKeys.has(flightIdentity(item))),
        ];
        const nextData: OrchestratedSearchResponse = {
          ...prev,
          flights: { ...prev.flights, normalized_results: merged },
          flights_pagination: page.pagination,
        };
        if (requestPayload) {
          saveSearchSession({
            request: requestPayload,
            response: nextData,
            executedAt: new Date().toISOString(),
          });
        }
        return nextData;
      });
      setVisibleFlightCount((count) => count + FLIGHT_BATCH_SIZE);
    } catch (err) {
      setFlightPageError(
        err instanceof Error
          ? err.message
          : "Could not load additional flights. Your loaded results remain intact.",
      );
    } finally {
      loadingMoreFlightsRef.current = false;
      setLoadingMoreFlights(false);
    }
  }

  async function handleLoadMoreHotels() {
    if (loadingMoreHotelsRef.current || !data) return;
    setHotelPageError(null);

    if (visibleHotelCount + HOTEL_BATCH_SIZE <= processedHotels.length) {
      setVisibleHotelCount((count) => count + HOTEL_BATCH_SIZE);
      return;
    }

    if (!data.execution_id || !data.hotels_pagination?.has_more) {
      setVisibleHotelCount((count) => count + HOTEL_BATCH_SIZE);
      return;
    }

    loadingMoreHotelsRef.current = true;
    setLoadingMoreHotels(true);
    try {
      const cursor =
        data.hotels_pagination.next_cursor ??
        data.hotels?.normalized_results.length ??
        0;
      const page = await platformApi.loadMoreSearchResults({
        executionId: data.execution_id,
        category: "hotels",
        cursor,
        limit: HOTEL_BATCH_SIZE,
      });
      const incoming = page.items as PlatformHotelResult[];
      setData((prev) => {
        if (!prev || !prev.hotels) return prev;
        const existingKeys = new Set(
          prev.hotels.normalized_results.map(hotelIdentity),
        );
        const merged = [
          ...prev.hotels.normalized_results,
          ...incoming.filter((item) => !existingKeys.has(hotelIdentity(item))),
        ];
        const nextData: OrchestratedSearchResponse = {
          ...prev,
          hotels: { ...prev.hotels, normalized_results: merged },
          hotels_pagination: page.pagination,
        };
        if (requestPayload) {
          saveSearchSession({
            request: requestPayload,
            response: nextData,
            executedAt: new Date().toISOString(),
          });
        }
        return nextData;
      });
      setVisibleHotelCount((count) => count + HOTEL_BATCH_SIZE);
    } catch (err) {
      setHotelPageError(
        err instanceof Error
          ? err.message
          : "Could not load additional hotels. Your loaded results remain intact.",
      );
    } finally {
      loadingMoreHotelsRef.current = false;
      setLoadingMoreHotels(false);
    }
  }

  const totalKnownFlights = Math.max(
    processedFlights.length,
    data?.flights_pagination?.total_available ?? 0,
  );
  const totalKnownHotels = Math.max(
    processedHotels.length,
    data?.hotels_pagination?.total_available ?? 0,
  );

  return (
    <SiteShell>
      <div className="section-wrap space-y-6 py-8">
        <div className="flex flex-wrap items-end justify-between gap-4">
          <div>
            <p className="text-primary text-xs font-semibold tracking-wider uppercase">
              Orchestrated Search Results
            </p>
            <h1 className="font-heading mt-1 text-2xl font-extrabold sm:text-3xl">
              {requestPayload
                ? `${requestPayload.origin} → ${requestPayload.destination}`
                : "Your multi-modal search workspace"}
            </h1>
            {requestPayload ? (
              <p className="text-muted-foreground mt-1 text-xs">
                {requestPayload.departure_date}
                {requestPayload.return_date
                  ? ` to ${requestPayload.return_date}`
                  : " (One-way)"}{" "}
                · {requestPayload.adults} adult(s)
                {requestPayload.children
                  ? `, ${requestPayload.children} child(ren)`
                  : ""}{" "}
                · Currency: {requestPayload.currency}
              </p>
            ) : null}
          </div>

          <div className="flex flex-wrap items-center gap-2">
            <Link
              href="/filters"
              className="border-border bg-card hover:bg-secondary inline-flex items-center gap-1.5 rounded-xl border px-3.5 py-2 text-xs font-semibold transition"
            >
              <SlidersHorizontal aria-hidden className="size-3.5" />
              Filters & sorting
            </Link>
            <Link
              href="/comparison"
              className="border-border bg-card hover:bg-secondary inline-flex items-center gap-1.5 rounded-xl border px-3.5 py-2 text-xs font-semibold transition"
            >
              <Scale aria-hidden className="size-3.5" />
              Compare flights vs buses
            </Link>
            {requestPayload ? (
              <button
                type="button"
                onClick={() =>
                  void executeSearch({ ...requestPayload, force_refresh: true })
                }
                disabled={loading || Boolean(streamingStatus)}
                className="btn-ocean rounded-xl px-4 py-2 text-xs"
              >
                <RefreshCw
                  aria-hidden
                  className={`size-3.5 ${loading || streamingStatus ? "animate-spin" : ""}`}
                />
                Refresh search
              </button>
            ) : null}
          </div>
        </div>

        {authRequired ? (
          <section className="panel-surface p-6">
            <h2 className="font-heading text-lg font-bold">
              Sign in to run live provider searches
            </h2>
            <p className="text-muted-foreground mt-1.5 text-sm">
              Authenticated accounts protect provider quotas and save your home
              airport, currency, and search history.
            </p>
            <div className="mt-4 flex gap-3">
              <button
                type="button"
                onClick={() =>
                  router.push(
                    `/login?next=${encodeURIComponent(
                      window.location.pathname + window.location.search,
                    )}`,
                  )
                }
                className="btn-ocean text-xs"
              >
                Sign in and continue
              </button>
              <Link
                href="/register"
                className="border-border rounded-xl border px-4 py-2.5 text-xs font-semibold"
              >
                Create free account
              </Link>
            </div>
          </section>
        ) : null}

        {!loading && !data && !authRequired && !error ? (
          <section className="panel-surface p-8 text-center">
            <h2 className="font-heading text-lg font-bold">
              No search selected yet
            </h2>
            <p className="text-muted-foreground mx-auto mt-2 max-w-md text-sm">
              Start on the Home Search page to compare flights, regional buses,
              and verified hotels from your city.
            </p>
            <Link href="/" className="btn-ocean mt-5 inline-flex text-xs">
              Go to Search
            </Link>
          </section>
        ) : null}

        {loading || streamingStatus ? (
          <div
            aria-live="polite"
            className="panel-surface flex flex-wrap items-center justify-between gap-3 p-5 text-sm font-medium"
          >
            <div className="flex items-center gap-3">
              <RefreshCw
                aria-hidden
                className="text-primary size-5 animate-spin"
              />
              {streamingStatus ??
                "Resolving operational airports and querying independent travel providers in parallel..."}
            </div>
            <button
              type="button"
              onClick={() => {
                searchAbortRef.current?.abort();
                searchAbortRef.current = null;
                setLoading(false);
                setStreamingStatus(null);
                setData((prev) =>
                  prev && prev.overall_status === "STREAMING"
                    ? { ...prev, overall_status: "PARTIAL_SUCCESS" }
                    : prev,
                );
              }}
              className="border-border bg-card hover:bg-secondary rounded-lg border px-3 py-1.5 text-xs font-semibold transition"
            >
              Cancel search
            </button>
          </div>
        ) : null}

        {error ? (
          <div
            role="alert"
            className="border-coral/50 bg-coral/10 rounded-2xl border p-5 text-sm"
          >
            <p className="text-destructive font-semibold">{error}</p>
          </div>
        ) : null}

        {hasSavedFilters && !activeFilters && !promptDismissed && data ? (
          <aside className="border-primary/40 bg-secondary flex flex-wrap items-center justify-between gap-4 rounded-2xl border p-4">
            <div className="flex items-start gap-3">
              <Sparkles
                aria-hidden
                className="text-primary mt-0.5 size-5 shrink-0"
              />
              <div>
                <p className="text-sm font-semibold">
                  Based on your previous searches, would you like to apply your
                  preferred filters?
                </p>
                <p className="text-muted-foreground text-xs">
                  Filters are never auto-applied without your permission.
                </p>
              </div>
            </div>
            <div className="flex flex-wrap items-center gap-2">
              <button
                type="button"
                onClick={applySavedFilterPrompt}
                className="btn-ocean rounded-lg px-3.5 py-1.5 text-xs"
              >
                Apply saved filters
              </button>
              <button
                type="button"
                onClick={() => setPromptDismissed(true)}
                className="border-border bg-card rounded-lg border px-3 py-1.5 text-xs font-semibold"
              >
                Ignore
              </button>
              <Link
                href="/filters"
                className="text-primary px-2 py-1.5 text-xs font-semibold hover:underline"
              >
                Customize
              </Link>
            </div>
          </aside>
        ) : null}

        {activeFilters ? (
          <div className="bg-secondary/70 border-border flex flex-wrap items-center justify-between gap-3 rounded-xl border px-4 py-2.5 text-xs">
            <span className="font-semibold">
              Active filters applied to results.
            </span>
            <div className="flex gap-3">
              <Link
                href="/filters"
                className="text-primary font-semibold hover:underline"
              >
                Edit filters
              </Link>
              <button
                type="button"
                onClick={clearFiltersHere}
                className="text-destructive font-semibold hover:underline"
              >
                Clear filters
              </button>
            </div>
          </div>
        ) : null}

        {data ? (
          <>
            {/* Smart Airport Resolution Banner */}
            <section className="grid gap-4 lg:grid-cols-2">
              {[
                {
                  label: "Departure Airport Intelligence",
                  side: "origin" as const,
                  res: data.origin_resolution,
                },
                {
                  label: "Destination Airport Intelligence",
                  side: "destination" as const,
                  res: data.destination_resolution,
                },
              ].map(({ label, side, res }) => {
                const options = [
                  ...(res.selected_airport ? [res.selected_airport] : []),
                  ...res.alternatives.filter(
                    (alt) => alt.iata !== res.selected_airport?.iata,
                  ),
                ];
                return (
                  <div key={label} className="panel-surface p-5">
                    <div className="flex items-start justify-between gap-3">
                      <div>
                        <p className="text-primary text-[11px] font-semibold tracking-wider uppercase">
                          {label}
                        </p>
                        <h2 className="font-heading mt-1 text-base font-bold">
                          {res.location.label}
                          {res.selected_airport
                            ? ` → ${res.selected_airport.iata}`
                            : ""}
                        </h2>
                        <p className="text-muted-foreground mt-1 text-xs">
                          {res.message}
                        </p>
                      </div>
                      <Badge className="bg-secondary text-secondary-foreground shrink-0">
                        {res.selection_mode.replace("_", " ")}
                      </Badge>
                    </div>
                    {options.length > 0 ? (
                      <div className="mt-3">
                        <label className="text-muted-foreground text-[11px] font-medium">
                          Switch {side} airport manually
                          <select
                            value={res.selected_airport?.iata ?? ""}
                            onChange={(event) =>
                              handleAirportOverride(side, event.target.value)
                            }
                            className="field-shell mt-1 h-9 text-xs"
                          >
                            {options.map((airport) => (
                              <option key={airport.iata} value={airport.iata}>
                                {airport.iata} · {airport.name} ({airport.city},{" "}
                                {airport.distance_km} km ·{" "}
                                {airport.operational_status})
                              </option>
                            ))}
                          </select>
                        </label>
                      </div>
                    ) : null}
                  </div>
                );
              })}
            </section>

            {/* Partial Success & Provider Status Strip */}
            <section className="panel-surface p-4">
              <div className="flex flex-wrap items-center justify-between gap-3">
                <div className="flex items-center gap-2">
                  {data.overall_status === "STREAMING" ? (
                    <LoaderCircle
                      aria-hidden
                      className="text-primary size-4 animate-spin"
                    />
                  ) : data.overall_status === "COMPLETED" ? (
                    <CheckCircle2 aria-hidden className="text-primary size-4" />
                  ) : (
                    <AlertTriangle aria-hidden className="text-coral size-4" />
                  )}
                  <span className="text-xs font-bold">
                    {data.overall_status === "STREAMING"
                      ? "Live Stream: Loading remaining providers..."
                      : `Execution Status: ${data.overall_status.replace("_", " ")}`}
                  </span>
                </div>
                <div className="flex flex-wrap gap-2">
                  {data.provider_statuses.map((item) => (
                    <Badge
                      key={item.service}
                      className={
                        item.status === "success" || item.status === "available"
                          ? "bg-primary/15 text-foreground"
                          : "border-coral/50 bg-coral/15 text-foreground border"
                      }
                    >
                      {item.service}: {item.status} ({item.result_count})
                    </Badge>
                  ))}
                </div>
              </div>
            </section>

            {/* Deterministic Multi-Modal Decision Picks (Cheapest vs Best Value vs Most Comfortable) */}
            {data.trip_recommendations?.picks?.length ? (
              <section
                aria-label="Recommended trip options"
                className="space-y-3"
              >
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div>
                    <h2 className="font-heading flex items-center gap-2 text-lg font-bold">
                      <Sparkles aria-hidden className="text-primary size-4" />
                      Decision Picks ({data.trip_recommendations.nights} night
                      {data.trip_recommendations.nights === 1 ? "" : "s"},{" "}
                      {data.trip_recommendations.rooms} room
                      {data.trip_recommendations.rooms === 1 ? "" : "s"})
                    </h2>
                    <p className="text-muted-foreground text-xs">
                      {data.trip_recommendations.methodology}
                    </p>
                  </div>
                </div>
                <div className="grid gap-4 md:grid-cols-3">
                  {data.trip_recommendations.picks.map((pick) => (
                    <article
                      key={pick.category}
                      className="panel-surface flex flex-col justify-between p-4"
                    >
                      <div>
                        <div className="flex items-center justify-between gap-2">
                          <Badge className="bg-primary text-primary-foreground">
                            {pick.label}
                          </Badge>
                          <Badge className="bg-secondary text-secondary-foreground">
                            {pick.budget_fit.replaceAll("_", " ")}
                          </Badge>
                        </div>
                        <h3 className="font-heading mt-3 text-sm font-bold">
                          {pick.summary}
                        </h3>
                        <p className="font-heading text-primary mt-1 text-lg font-extrabold">
                          {pick.total_estimated_cost !== null &&
                          pick.total_estimated_cost !== undefined
                            ? formatMoney(
                                pick.total_estimated_cost,
                                pick.currency,
                              )
                            : "Pricing incomplete"}
                        </p>
                        <p className="text-muted-foreground mt-0.5 text-[11px]">
                          {pick.cost_basis === "flight_plus_hotel"
                            ? "Flight + Hotel quote only (excludes meals & local transit)"
                            : pick.cost_basis === "bus_plus_hotel"
                              ? "Bus + Hotel quote only (excludes meals & local transit)"
                              : pick.cost_basis === "transport_only"
                                ? "Transport quote only (stay not included)"
                                : pick.cost_basis === "hotel_only"
                                  ? "Hotel stay quote only (transport not included)"
                                  : "Incomplete provider pricing"}
                        </p>
                        {pick.tradeoff_note ? (
                          <p className="text-primary mt-1 text-xs font-medium">
                            {pick.tradeoff_note}
                          </p>
                        ) : null}
                        <p className="text-muted-foreground mt-2 text-xs leading-5">
                          {pick.reasoning}
                        </p>
                      </div>
                      <div className="border-border text-muted-foreground mt-3 flex flex-wrap items-center justify-between gap-2 border-t pt-2.5 text-[11px]">
                        <span>
                          Value {pick.score_breakdown.composite_value}/100 ·
                          Comfort {pick.score_breakdown.comfort}/100
                        </span>
                        <span>{pick.freshness_status}</span>
                      </div>
                    </article>
                  ))}
                </div>
              </section>
            ) : null}

            {/* Flights: 5 results initially + Load More with backend pagination */}
            {!data.flights &&
            streamingStatus &&
            requestPayload?.modes.includes("flights") ? (
              <section className="panel-surface flex items-center gap-3 p-5 text-xs font-medium">
                <LoaderCircle
                  aria-hidden
                  className="text-primary size-4 animate-spin"
                />
                Loading verified flight fares...
              </section>
            ) : null}
            {data.flights ? (
              <section className="space-y-3" aria-label="Flight results">
                <div className="flex flex-wrap items-center justify-between gap-3">
                  <div>
                    <h2 className="font-heading flex items-center gap-2 text-xl font-bold">
                      <Plane aria-hidden className="text-primary size-5" />
                      Flights (Showing {displayedFlights.length} of{" "}
                      {totalKnownFlights})
                    </h2>
                    <p className="text-muted-foreground text-xs">
                      {data.flights.freshness_warning ??
                        "Last observed fare — final price may differ. Confirm with the provider."}
                    </p>
                  </div>

                  <div className="flex flex-wrap items-center gap-2">
                    <select
                      aria-label="Filter flights by stops"
                      value={stopsQuickFilter}
                      onChange={(e) => {
                        setStopsQuickFilter(
                          e.target.value as typeof stopsQuickFilter,
                        );
                        setVisibleFlightCount(FLIGHT_BATCH_SIZE);
                      }}
                      className="field-shell h-9 w-auto text-xs"
                    >
                      <option value="all">All stops</option>
                      <option value="nonstop">Non-stop only</option>
                      <option value="one-or-fewer">Up to 1 stop</option>
                    </select>

                    <select
                      aria-label="Sort flight results"
                      value={flightSort}
                      onChange={(e) => {
                        setFlightSort(e.target.value as typeof flightSort);
                        setVisibleFlightCount(FLIGHT_BATCH_SIZE);
                      }}
                      className="field-shell h-9 w-auto text-xs"
                    >
                      <option value="recommended">Provider order</option>
                      <option value="cheapest">Lowest fare</option>
                      <option value="fastest">Shortest duration</option>
                    </select>
                  </div>
                </div>

                {displayedFlights.length > 0 ? (
                  <>
                    <div className="grid gap-3 md:grid-cols-2">
                      {displayedFlights.map((flight) => (
                        <FlightCard
                          key={`${flightIdentity(flight)}-${flight.source_result_index}`}
                          flight={flight}
                        />
                      ))}
                    </div>

                    {flightPageError ? (
                      <div
                        role="alert"
                        className="border-destructive/40 bg-destructive/10 flex flex-wrap items-center justify-between gap-3 rounded-xl border p-3.5 text-xs"
                      >
                        <span className="text-destructive font-semibold">
                          {flightPageError}
                        </span>
                        <button
                          type="button"
                          onClick={() => void handleLoadMoreFlights()}
                          className="border-border bg-card hover:bg-secondary rounded-lg border px-3 py-1 font-semibold"
                        >
                          Retry
                        </button>
                      </div>
                    ) : null}

                    <div className="flex flex-wrap items-center justify-between gap-3 pt-2">
                      {hasMoreFlights ? (
                        <button
                          type="button"
                          disabled={loadingMoreFlights}
                          onClick={() => void handleLoadMoreFlights()}
                          className="border-border bg-card hover:bg-secondary inline-flex items-center gap-2 rounded-xl border px-5 py-2.5 text-xs font-semibold transition disabled:opacity-60"
                        >
                          {loadingMoreFlights ? (
                            <>
                              <LoaderCircle
                                aria-hidden
                                className="size-3.5 animate-spin"
                              />
                              Loading more flights...
                            </>
                          ) : (
                            <>
                              Load More Flights
                              {totalKnownFlights > displayedFlights.length
                                ? ` (${totalKnownFlights - displayedFlights.length} remaining)`
                                : ""}
                            </>
                          )}
                        </button>
                      ) : (
                        <p className="text-muted-foreground text-xs">
                          You&apos;ve seen all available flight results (
                          {processedFlights.length} shown).
                        </p>
                      )}
                    </div>
                  </>
                ) : rawFlightCount > 0 ? (
                  <div className="panel-surface flex flex-wrap items-center justify-between gap-3 p-5 text-xs">
                    <span className="text-muted-foreground font-medium">
                      All {rawFlightCount} flight result(s) were hidden by your
                      current filters.
                    </span>
                    <button
                      type="button"
                      onClick={clearFiltersHere}
                      className="btn-ocean rounded-lg px-3.5 py-1.5 text-xs"
                    >
                      Clear filters to view flights
                    </button>
                  </div>
                ) : (
                  <div className="panel-surface text-muted-foreground p-5 text-xs">
                    {data.flights.message}
                  </div>
                )}
              </section>
            ) : null}

            {/* Buses */}
            {data.buses ? (
              <section className="space-y-3" aria-label="Bus results">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div>
                    <h2 className="font-heading flex items-center gap-2 text-xl font-bold">
                      <Bus aria-hidden className="text-coral size-5" />
                      Buses ({data.buses.results.length})
                    </h2>
                    {data.buses.freshness_warning ? (
                      <p className="text-muted-foreground text-xs">
                        {data.buses.freshness_warning}
                      </p>
                    ) : null}
                  </div>
                  <Badge className="bg-secondary text-secondary-foreground capitalize">
                    {data.buses.freshness_status?.replace("_", " ") ??
                      data.buses.status}
                  </Badge>
                </div>

                {data.buses.results.length > 0 ? (
                  <div className="grid gap-3 md:grid-cols-2">
                    {data.buses.results.map((bus, idx) => (
                      <article
                        key={`${bus.operator}-${bus.departure_time}-${idx}`}
                        className="panel-surface space-y-3 p-5"
                      >
                        <div className="flex justify-between gap-2">
                          <div>
                            <h3 className="font-heading font-bold">
                              {bus.operator ?? "Bus Operator"}
                            </h3>
                            <p className="text-muted-foreground text-xs">
                              {bus.bus_type ?? "Intercity coach"} ·{" "}
                              {bus.boarding_location ?? "Terminal"} →{" "}
                              {bus.dropping_location ?? "Destination"}
                            </p>
                            {bus.seats_available !== null ? (
                              <p className="text-primary mt-1 text-xs font-medium">
                                {bus.seats_available} seat(s) reported available
                              </p>
                            ) : null}
                          </div>
                          <div className="text-right">
                            <p className="font-heading font-bold">
                              {bus.fare !== null
                                ? bus.currency
                                  ? formatMoney(bus.fare, bus.currency)
                                  : String(bus.fare)
                                : "Fare unavailable"}
                            </p>
                            <span className="text-muted-foreground text-[11px] capitalize">
                              {bus.freshness_status?.replace("_", " ") ??
                                "unverified"}
                            </span>
                          </div>
                        </div>

                        {bus.affiliate_disclosure ? (
                          <p className="text-muted-foreground text-[11px]">
                            {bus.affiliate_disclosure}
                          </p>
                        ) : null}

                        <div className="border-border flex items-center justify-between border-t pt-3 text-xs">
                          <span className="text-muted-foreground">
                            Provider: {bus.provider}
                          </span>
                          {bus.booking_url ? (
                            <a
                              href={bus.booking_url}
                              target="_blank"
                              rel="noopener noreferrer"
                              className="btn-ocean rounded-lg px-3.5 py-1.5 text-xs"
                            >
                              {bus.booking_link_kind === "affiliate_search"
                                ? "Check Partner Booking"
                                : "Book Bus"}
                              <ExternalLink aria-hidden className="size-3.5" />
                            </a>
                          ) : (
                            <span className="border-border bg-muted/60 text-muted-foreground inline-flex cursor-not-allowed items-center rounded-lg border px-3 py-1.5 text-xs font-medium">
                              Booking Link Unavailable
                            </span>
                          )}
                        </div>
                      </article>
                    ))}
                  </div>
                ) : (
                  <div className="panel-surface border-coral/40 p-5 text-xs">
                    <p className="font-semibold">{data.buses.message}</p>
                    {data.buses.limitations.length ? (
                      <p className="text-muted-foreground mt-1">
                        {data.buses.limitations.join(" ")}
                      </p>
                    ) : null}
                  </div>
                )}
              </section>
            ) : null}

            {/* Hotels: 8 results initially + Load More with backend pagination */}
            {!data.hotels &&
            streamingStatus &&
            requestPayload?.modes.includes("hotels") ? (
              <section className="panel-surface flex items-center gap-3 p-5 text-xs font-medium">
                <LoaderCircle
                  aria-hidden
                  className="text-primary size-4 animate-spin"
                />
                Loading verified hotel options while your flights are ready
                above...
              </section>
            ) : null}
            {data.hotels ? (
              <section className="space-y-3" aria-label="Hotel results">
                <div className="flex flex-wrap items-center justify-between gap-3">
                  <div>
                    <h2 className="font-heading flex items-center gap-2 text-xl font-bold">
                      <Hotel aria-hidden className="text-primary size-5" />
                      Hotels (Showing {displayedHotels.length} of{" "}
                      {totalKnownHotels}
                      {data.hotels_pagination?.provider_has_more ? "+" : ""})
                    </h2>
                    <p className="text-muted-foreground text-xs">
                      {data.hotels.freshness_warning ??
                        "Last observed fare — final price may differ. Confirm with the provider."}
                    </p>
                  </div>

                  <div className="flex flex-wrap items-center gap-3">
                    <select
                      aria-label="Sort hotel results"
                      value={hotelSort}
                      onChange={(e) => {
                        setHotelSort(e.target.value as typeof hotelSort);
                        setVisibleHotelCount(HOTEL_BATCH_SIZE);
                      }}
                      className="field-shell h-9 w-auto text-xs"
                    >
                      <option value="recommended">Provider order</option>
                      <option value="cheapest">Lowest nightly price</option>
                      <option value="highest-rated">Highest rating</option>
                    </select>
                    <Link
                      href="/hotels"
                      className="text-primary text-xs font-semibold hover:underline"
                    >
                      Open full Hotel Discovery gallery →
                    </Link>
                  </div>
                </div>

                {displayedHotels.length > 0 ? (
                  <>
                    <div className="grid gap-4 md:grid-cols-2 lg:grid-cols-3">
                      {displayedHotels.map((hotel) => (
                        <HotelDiscoveryCard
                          key={`${hotelIdentity(hotel)}-${hotel.source_result_index}`}
                          hotel={hotel}
                          fallbackSearchUrl={data.hotels?.provider_search_url}
                        />
                      ))}
                    </div>

                    {hotelPageError ? (
                      <div
                        role="alert"
                        className="border-destructive/40 bg-destructive/10 flex flex-wrap items-center justify-between gap-3 rounded-xl border p-3.5 text-xs"
                      >
                        <span className="text-destructive font-semibold">
                          {hotelPageError}
                        </span>
                        <button
                          type="button"
                          onClick={() => void handleLoadMoreHotels()}
                          className="border-border bg-card hover:bg-secondary rounded-lg border px-3 py-1 font-semibold"
                        >
                          Retry
                        </button>
                      </div>
                    ) : null}

                    <div className="flex flex-wrap items-center justify-between gap-3 pt-2">
                      {hasMoreHotels ? (
                        <button
                          type="button"
                          disabled={loadingMoreHotels}
                          onClick={() => void handleLoadMoreHotels()}
                          className="border-border bg-card hover:bg-secondary inline-flex items-center gap-2 rounded-xl border px-5 py-2.5 text-xs font-semibold transition disabled:opacity-60"
                        >
                          {loadingMoreHotels ? (
                            <>
                              <LoaderCircle
                                aria-hidden
                                className="size-3.5 animate-spin"
                              />
                              Loading more hotels...
                            </>
                          ) : (
                            <>
                              Load More Hotels
                              {totalKnownHotels > displayedHotels.length
                                ? ` (${totalKnownHotels - displayedHotels.length}${data.hotels_pagination?.provider_has_more ? "+" : ""} remaining)`
                                : ""}
                            </>
                          )}
                        </button>
                      ) : (
                        <p className="text-muted-foreground text-xs">
                          You&apos;ve seen all available hotel results (
                          {processedHotels.length} shown).
                        </p>
                      )}
                    </div>
                  </>
                ) : rawHotelCount > 0 ? (
                  <div className="panel-surface flex flex-wrap items-center justify-between gap-3 p-5 text-xs">
                    <span className="text-muted-foreground font-medium">
                      All {rawHotelCount} hotel result(s) were hidden by your
                      current filters.
                    </span>
                    <button
                      type="button"
                      onClick={clearFiltersHere}
                      className="btn-ocean rounded-lg px-3.5 py-1.5 text-xs"
                    >
                      Clear filters to view hotels
                    </button>
                  </div>
                ) : (
                  <div className="panel-surface text-muted-foreground p-5 text-xs">
                    {data.hotels.message}
                  </div>
                )}
              </section>
            ) : null}
          </>
        ) : null}
      </div>
    </SiteShell>
  );
}

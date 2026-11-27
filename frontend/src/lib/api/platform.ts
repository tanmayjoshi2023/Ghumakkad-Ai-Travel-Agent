import {
  ApiError,
  apiRequest,
  getApiBaseUrl,
  getCsrfToken,
} from "@/lib/api/client";
import type {
  BusSearchResult,
  CurrencyConversion,
  NormalizedFlightResult,
  NormalizedHotelResult,
  Profile,
  SavedItinerary,
  SavedTrip,
} from "@/lib/api/types";

export const TRAVEL_INTERESTS = [
  "mountains",
  "hill_stations",
  "beaches",
  "forests",
  "wildlife",
  "adventure",
  "historical",
  "cultural",
  "snow",
  "nature",
  "luxury",
  "budget",
] as const;

export type TravelInterest = (typeof TRAVEL_INTERESTS)[number];

export type OrchestratedSearchStreamEvent =
  | {
      type: "execution.started";
      data: { execution_id: string; currency: string; modes: string[] };
    }
  | {
      type: "airports.ready";
      data: {
        execution_id: string;
        origin_resolution: AirportResolutionResult;
        destination_resolution: AirportResolutionResult;
      };
    }
  | {
      type: "flights.ready";
      data: {
        execution_id: string;
        flights: FlightServiceResponse;
        flights_pagination: CategoryPagination | null;
      };
    }
  | {
      type: "hotels.ready";
      data: {
        execution_id: string;
        hotels: HotelServiceResponse;
        hotels_pagination: CategoryPagination | null;
      };
    }
  | {
      type: "buses.ready";
      data: { execution_id: string; buses: BusServiceResponse };
    }
  | {
      type: "search.completed";
      data: {
        execution_id: string;
        overall_status: "COMPLETED" | "PARTIAL_SUCCESS" | "FAILED";
        comparison: TravelComparisonReport | null;
        trip_recommendations?: TravelRecommendationReport | null;
        provider_statuses: ProviderStatusSummary[];
        telemetry?: Record<string, unknown> | null;
      };
    }
  | {
      type: "search.failed";
      data: { execution_id: string; message: string };
    };

export class StreamUnsupportedError extends Error {
  constructor(message = "Progressive search stream is unavailable.") {
    super(message);
    this.name = "StreamUnsupportedError";
  }
}

function parseSseFrames(
  buffer: string,
  dispatch: (id: number | null, eventType: string, rawData: string) => void,
): string {
  const normalized = buffer.replace(/\r\n/g, "\n");
  const blocks = normalized.split("\n\n");
  const remainder = blocks.pop() ?? "";
  for (const block of blocks) {
    if (!block.trim() || block.startsWith(":")) continue;
    let eventType = "message";
    let eventId: number | null = null;
    const dataLines: string[] = [];
    for (const line of block.split("\n")) {
      if (line.startsWith("event:")) {
        eventType = line.slice("event:".length).trim();
      } else if (line.startsWith("id:")) {
        const parsed = Number(line.slice("id:".length).trim());
        if (Number.isFinite(parsed)) eventId = parsed;
      } else if (line.startsWith("data:")) {
        dataLines.push(line.slice("data:".length).trim());
      }
    }
    if (dataLines.length > 0) {
      dispatch(eventId, eventType, dataLines.join("\n"));
    }
  }
  return remainder;
}

export const REGIONAL_CURRENCIES = [
  { code: "INR", label: "INR (₹)" },
  { code: "USD", label: "USD ($)" },
  { code: "GBP", label: "GBP (£)" },
  { code: "EUR", label: "EUR (€)" },
  { code: "AED", label: "AED" },
  { code: "JPY", label: "JPY (¥)" },
  { code: "SGD", label: "SGD (S$)" },
  { code: "AUD", label: "AUD (A$)" },
  { code: "CAD", label: "CAD (CA$)" },
  { code: "THB", label: "THB (฿)" },
] as const;

export type FreshnessStatus =
  "live" | "last_observed" | "unverified" | "unavailable";

export type ItineraryStreamEvent =
  | {
      type: "generation.started";
      data: { job_id: string; trip_id: string; mode: string };
    }
  | {
      type: "discovery.ready";
      data: { job_id: string; restaurants: number; attractions: number };
    }
  | {
      type: "ai.generating";
      data: { job_id: string; verified_candidates: number };
    }
  | {
      type: "itinerary.completed";
      data: { job_id: string; itinerary: SavedItinerary };
    }
  | {
      type: "itinerary.failed";
      data: { job_id: string; message: string };
    };

export type PlatformProfile = Profile & {
  preferred_departure_airport?: string | null;
  country_code?: string | null;
  theme_preference?: "light" | "dark" | "system";
};

export type PlatformHotelResult = NormalizedHotelResult & {
  hotel_class?: string | null;
  check_in_time?: string | null;
  check_out_time?: string | null;
  provider_url?: string | null;
  booking_url_kind?: "direct_hotel" | "provider_search" | null;
};

export type RankedAirport = {
  iata: string;
  name: string;
  city: string;
  state: string | null;
  country: string;
  country_code: string;
  latitude: number;
  longitude: number;
  distance_km: number;
  hub_tier: number;
  operational_status: string;
  score: number;
  reason: string;
  recommended: boolean;
};

export type ResolvedLocation = {
  query: string;
  label: string;
  country: string;
  country_code: string;
  state: string | null;
  city: string | null;
  latitude: number | null;
  longitude: number | null;
  resolution_source: "geoapify" | "verified_directory" | "iata_code" | "manual";
  warning: string | null;
};

export type AirportResolutionResult = {
  location: ResolvedLocation;
  selected_airport: RankedAirport | null;
  alternatives: RankedAirport[];
  selection_mode:
    "manual_override" | "saved_preference" | "automatic_ranked" | "unresolved";
  message: string;
};

export type OrchestratedSearchRequest = {
  origin: string;
  destination: string;
  departure_date: string;
  return_date: string | null;
  trip_type: "one_way" | "round_trip";
  adults: number;
  children: number;
  rooms: number;
  travel_class: "economy" | "premium_economy" | "business" | "first";
  currency: string;
  budget_amount?: number | string | null;
  modes: ("flights" | "buses" | "hotels")[];
  departure_airport_override?: string | null;
  destination_airport_override?: string | null;
  hotel_class?: string | null;
  force_refresh?: boolean;
};

export type FlightServiceResponse = {
  status: "success" | "no_results" | "error" | "unavailable";
  provider: string;
  results: Record<string, unknown>[];
  normalized_results: NormalizedFlightResult[];
  request_context: Record<string, unknown>;
  observed_at?: string | null;
  freshness_status?: FreshnessStatus;
  freshness_warning?: string | null;
  message: string;
  error_code: string | null;
};

export type BusOption = BusSearchResult & {
  kind: "bus";
  amenities: string[];
  cancellation_policy: string | null;
  booking_link_kind?: "direct_booking" | "affiliate_search" | "unavailable";
  affiliate_disclosure?: string | null;
  observed_at?: string | null;
  freshness_status?: FreshnessStatus;
  source_result_index: number;
};

export type BusServiceResponse = {
  status: "available" | "unavailable" | "no_results" | "error";
  provider: string | null;
  results: BusOption[];
  message: string;
  freshness_status?: FreshnessStatus;
  observed_at?: string | null;
  freshness_warning?: string | null;
  limitations: string[];
};

export type HotelServiceResponse = {
  status: "success" | "no_results" | "error" | "unavailable";
  provider: string;
  results: Record<string, unknown>[];
  normalized_results: PlatformHotelResult[];
  request_context: Record<string, unknown>;
  provider_search_url: string | null;
  observed_at?: string | null;
  freshness_status?: FreshnessStatus;
  freshness_warning?: string | null;
  message: string;
  error_code: string | null;
};

export type TransportComparisonRow = {
  mode: "flight" | "bus";
  title: string;
  operator_or_airline: string | null;
  departure_time: string | null;
  arrival_time: string | null;
  duration_minutes: number | null;
  estimated_transfer_minutes: number | null;
  total_estimated_duration_minutes: number | null;
  boarding_or_departure_point: string | null;
  dropping_or_arrival_point: string | null;
  original_fare: number | string | null;
  original_currency: string | null;
  converted_fare: number | string | null;
  target_currency: string;
  availability_status: string;
  stops: number | null;
  booking_url: string | null;
  provider: string;
  source_result_index: number;
};

export type ComparisonInsight = {
  category: "cheapest" | "fastest" | "best_value" | "most_convenient";
  mode: "flight" | "bus";
  title: string;
  summary: string;
  reasoning: string;
  source_result_index: number;
};

export type TravelComparisonReport = {
  origin: string;
  destination: string;
  target_currency: string;
  flight_count: number;
  bus_count: number;
  options: TransportComparisonRow[];
  insights: ComparisonInsight[];
  notes: string[];
};

export type ProviderStatusSummary = {
  service: string;
  status: string;
  provider: string | null;
  result_count: number;
  message: string;
};

export type CategoryPagination = {
  total_available: number;
  returned: number;
  has_more: boolean;
  next_cursor: number | null;
  provider_has_more: boolean;
};

export type PaginatedSearchResultsResponse = {
  execution_id: string;
  category: "flights" | "hotels";
  items: NormalizedFlightResult[] | PlatformHotelResult[];
  pagination: CategoryPagination;
  provider_search_url?: string | null;
};

export type TripRecommendationPick = {
  category: "cheapest" | "best_value" | "most_comfortable";
  label: string;
  summary: string;
  reasoning: string;
  tradeoff_note?: string | null;
  transport_mode: "flight" | "bus" | "hotel_only";
  transport_title?: string | null;
  transport_index?: number | null;
  hotel_name?: string | null;
  hotel_index?: number | null;
  total_estimated_cost?: number | string | null;
  currency: string;
  cost_basis:
    | "flight_plus_hotel"
    | "bus_plus_hotel"
    | "transport_only"
    | "hotel_only"
    | "unavailable";
  budget_fit:
    | "within_budget"
    | "over_budget"
    | "budget_unspecified"
    | "incomplete_pricing";
  budget_delta?: number | string | null;
  freshness_status: string;
  booking_urls: string[];
  score_breakdown: {
    affordability: number;
    comfort: number;
    speed_convenience: number;
    composite_value: number;
  };
};

export type TravelRecommendationReport = {
  currency: string;
  budget_amount?: number | string | null;
  budget_currency?: string | null;
  nights: number;
  rooms: number;
  picks: TripRecommendationPick[];
  recommended_flight_order: number[];
  recommended_hotel_order: number[];
  methodology: string;
  limitations: string[];
};

export type OrchestratedSearchResponse = {
  execution_id?: string | null;
  overall_status: "STREAMING" | "COMPLETED" | "PARTIAL_SUCCESS" | "FAILED";
  origin_resolution: AirportResolutionResult;
  destination_resolution: AirportResolutionResult;
  flights: FlightServiceResponse | null;
  buses: BusServiceResponse | null;
  hotels: HotelServiceResponse | null;
  flights_pagination?: CategoryPagination | null;
  hotels_pagination?: CategoryPagination | null;
  comparison: TravelComparisonReport | null;
  trip_recommendations?: TravelRecommendationReport | null;
  provider_statuses: ProviderStatusSummary[];
};

export type TravellerProfile = {
  id: string;
  full_name: string;
  date_of_birth: string | null;
  age: number | null;
  gender: "female" | "male" | "non_binary" | "prefer_not_to_say" | null;
  relationship_label: string | null;
  created_at: string;
  updated_at: string;
};

export type TravellerCreateRequest = {
  full_name: string;
  date_of_birth?: string | null;
  age?: number | null;
  gender?: "female" | "male" | "non_binary" | "prefer_not_to_say" | null;
  relationship_label?: string | null;
};

export type SavedFiltersPayload = {
  max_flight_price?: number | null;
  max_hotel_nightly_price?: number | null;
  min_hotel_rating?: number | null;
  max_stops?: number | null;
  max_duration_minutes?: number | null;
  preferred_travel_class?:
    "economy" | "premium_economy" | "business" | "first" | null;
  hotel_amenities?: string[];
};

export type UserPreferences = {
  travel_styles: string[];
  dietary_preferences: string[];
  accessibility_needs: string[];
  travel_interests: string[];
  inferred_interests: string[];
  saved_filters: SavedFiltersPayload;
  filter_prompt_enabled: boolean;
  additional_preferences: Record<string, unknown>;
};

export type RecommendationCard = {
  slug: string;
  name: string;
  country: string;
  region: string;
  airport_iata: string | null;
  description: string;
  best_time_to_visit: string | null;
  matched_interests: string[];
  interests: string[];
  major_attractions: string[];
  highlights: string[];
  supported_transport: string[];
  image_url: string | null;
  website: string | null;
  booking_url: string | null;
  latitude: number | null;
  longitude: number | null;
  rating: number | null;
  review_count: number | null;
  provider: string;
  freshness_status?: string;
  observed_at?: string | null;
  budget_note: string;
  match_reason: string;
};

export type DiscoverFeedResponse = {
  status: "personalized" | "query_based" | "needs_context" | "unavailable";
  context_destinations: string[];
  context_region: string | null;
  message: string;
  recommendations: RecommendationCard[];
};

export type LivePlaceCard = {
  kind: "restaurant" | "cafe" | "hotel" | "attraction";
  name: string;
  category_label: string;
  address: string | null;
  latitude: number | null;
  longitude: number | null;
  rating: number | null;
  review_count: number | null;
  rating_source: string | null;
  image_url: string | null;
  opening_hours: string | null;
  price_category: string | null;
  highlights: string[];
  provider: string;
  website: string | null;
  booking_url: string | null;
  maps_url: string | null;
};

export type LiveDiscoveryResponse = {
  query: string;
  kind: "restaurant" | "cafe" | "hotel" | "attraction";
  overall_status: "available" | "partial" | "unavailable";
  provider_statuses: {
    provider: string;
    status: "available" | "unavailable" | "error";
    result_count: number;
    message: string;
  }[];
  places: LivePlaceCard[];
  message: string;
};

export type CurrencyConvertResponse = {
  available: boolean;
  amount: number | string;
  source_currency: string;
  target_currency: string;
  conversion: CurrencyConversion | null;
  message: string;
};

export const platformApi = {
  getProfile: (signal?: AbortSignal) =>
    apiRequest<PlatformProfile>("/users/me/profile", { signal }),

  updateProfile: (body: {
    full_name?: string;
    preferred_currency?: string;
    preferred_departure_airport?: string | null;
    country_code?: string | null;
    theme_preference?: "light" | "dark" | "system";
    locale?: string;
    timezone_name?: string | null;
  }) =>
    apiRequest<PlatformProfile>("/users/me/profile", {
      method: "PATCH",
      body: JSON.stringify(body),
    }),

  listTravellers: (signal?: AbortSignal) =>
    apiRequest<TravellerProfile[]>("/users/me/travellers", { signal }),

  createTraveller: (body: TravellerCreateRequest) =>
    apiRequest<TravellerProfile>("/users/me/travellers", {
      method: "POST",
      body: JSON.stringify(body),
    }),

  updateTraveller: (id: string, body: Partial<TravellerCreateRequest>) =>
    apiRequest<TravellerProfile>(`/users/me/travellers/${id}`, {
      method: "PATCH",
      body: JSON.stringify(body),
    }),

  deleteTraveller: (id: string) =>
    apiRequest<void>(`/users/me/travellers/${id}`, { method: "DELETE" }),

  getPreferences: (signal?: AbortSignal) =>
    apiRequest<UserPreferences>("/users/me/preferences", { signal }),

  updatePreferences: (body: {
    travel_styles?: string[];
    dietary_preferences?: string[];
    accessibility_needs?: string[];
    travel_interests?: string[];
    inferred_interests?: string[];
    saved_filters?: SavedFiltersPayload;
    filter_prompt_enabled?: boolean;
    additional_preferences?: Record<string, unknown>;
  }) =>
    apiRequest<UserPreferences>("/users/me/preferences", {
      method: "PATCH",
      body: JSON.stringify(body),
    }),

  recordFilterUsage: (body: SavedFiltersPayload) =>
    apiRequest<{ repeated: boolean; promoted_saved_filters: boolean }>(
      "/users/me/preferences/record-filter-usage",
      {
        method: "POST",
        body: JSON.stringify(body),
      },
    ),

  resolveAirport: (body: {
    query: string;
    explicit_iata?: string | null;
    saved_preferred_iata?: string | null;
    latitude?: number | null;
    longitude?: number | null;
    country?: string | null;
    country_code?: string | null;
  }) =>
    apiRequest<AirportResolutionResult>("/airports/resolve", {
      method: "POST",
      body: JSON.stringify(body),
    }),

  nearbyAirports: (params: {
    latitude: number;
    longitude: number;
    country_code?: string | null;
    limit?: number;
  }) => {
    const qs = new URLSearchParams({
      latitude: String(params.latitude),
      longitude: String(params.longitude),
      limit: String(params.limit ?? 5),
    });
    if (params.country_code) qs.set("country_code", params.country_code);
    return apiRequest<RankedAirport[]>(`/airports/nearby?${qs.toString()}`);
  },

  orchestratedSearch: (
    body: OrchestratedSearchRequest,
    options?: { signal?: AbortSignal },
  ) =>
    apiRequest<OrchestratedSearchResponse>("/orchestrated-search", {
      method: "POST",
      body: JSON.stringify(body),
      signal: options?.signal,
    }),

  streamOrchestratedSearch: async (
    body: OrchestratedSearchRequest,
    options: {
      signal?: AbortSignal;
      onEvent: (event: OrchestratedSearchStreamEvent) => void;
    },
  ): Promise<void> => {
    if (typeof fetch !== "function") {
      throw new StreamUnsupportedError();
    }
    const headers: Record<string, string> = {
      "Content-Type": "application/json",
      Accept: "text/event-stream",
    };
    const token = getCsrfToken();
    if (token) headers["X-CSRF-Token"] = token;

    let response: Response;
    try {
      response = await fetch(`${getApiBaseUrl()}/orchestrated-search/stream`, {
        method: "POST",
        headers,
        body: JSON.stringify(body),
        credentials: "include",
        signal: options.signal,
      });
    } catch (error) {
      if (options.signal?.aborted) throw error;
      throw new StreamUnsupportedError();
    }

    if (!response.ok) {
      let detail = `Search stream failed (${response.status}).`;
      try {
        const payload = (await response.json()) as { detail?: unknown };
        if (typeof payload.detail === "string" && payload.detail.trim()) {
          detail = payload.detail;
        }
      } catch {
        // Ignore parse failure
      }
      if (response.status === 404 || response.status === 405) {
        throw new StreamUnsupportedError(detail);
      }
      throw new ApiError(detail, response.status);
    }

    if (!response.body || typeof response.body.getReader !== "function") {
      throw new StreamUnsupportedError();
    }

    let executionId: string | null = response.headers.get(
      "X-Search-Execution-Id",
    );
    let lastEventId = 0;
    let sawTerminal = false;
    const decoder = new TextDecoder();

    const dispatchRaw = (
      id: number | null,
      eventType: string,
      rawData: string,
    ) => {
      if (id !== null && id > lastEventId) lastEventId = id;
      let parsed: Record<string, unknown>;
      try {
        parsed = JSON.parse(rawData) as Record<string, unknown>;
      } catch {
        return;
      }
      if (typeof parsed.execution_id === "string") {
        executionId = parsed.execution_id;
      }
      if (
        eventType === "execution.started" ||
        eventType === "airports.ready" ||
        eventType === "flights.ready" ||
        eventType === "hotels.ready" ||
        eventType === "buses.ready" ||
        eventType === "search.completed" ||
        eventType === "search.failed"
      ) {
        if (eventType === "search.completed" || eventType === "search.failed") {
          sawTerminal = true;
        }
        options.onEvent({
          type: eventType,
          data: parsed,
        } as OrchestratedSearchStreamEvent);
      }
    };

    const consumeStream = async (res: Response) => {
      const reader = res.body?.getReader();
      if (!reader) return;
      let buffer = "";
      try {
        while (!options.signal?.aborted) {
          const { done, value } = await reader.read();
          if (done) break;
          buffer += decoder.decode(value, { stream: true });
          buffer = parseSseFrames(buffer, dispatchRaw);
        }
        if (buffer.trim()) {
          parseSseFrames(`${buffer}\n\n`, dispatchRaw);
        }
      } finally {
        reader.releaseLock();
      }
    };

    await consumeStream(response);

    // Seamless one-shot reconnect replay if stream closed unexpectedly before terminal event.
    if (!sawTerminal && !options.signal?.aborted && executionId) {
      try {
        const replayRes = await fetch(
          `${getApiBaseUrl()}/orchestrated-search/${encodeURIComponent(executionId)}/stream?last_event_id=${lastEventId}`,
          {
            method: "GET",
            headers: {
              Accept: "text/event-stream",
              ...(lastEventId > 0
                ? { "Last-Event-ID": String(lastEventId) }
                : {}),
            },
            credentials: "include",
            signal: options.signal,
          },
        );
        if (replayRes.ok) {
          await consumeStream(replayRes);
        }
      } catch (error) {
        if (options.signal?.aborted) throw error;
      }
    }
  },

  loadMoreSearchResults: (params: {
    executionId: string;
    category: "flights" | "hotels";
    cursor: number;
    limit?: number;
    signal?: AbortSignal;
  }) => {
    const qs = new URLSearchParams({
      category: params.category,
      cursor: String(params.cursor),
    });
    if (params.limit !== undefined) qs.set("limit", String(params.limit));
    return apiRequest<PaginatedSearchResultsResponse>(
      `/orchestrated-search/${encodeURIComponent(params.executionId)}/results?${qs.toString()}`,
      { signal: params.signal },
    );
  },

  analyzeComparison: (body: {
    origin: string;
    destination: string;
    target_currency: string;
    flights: NormalizedFlightResult[];
    buses: BusOption[];
    departure_airport_distance_km?: number | null;
  }) =>
    apiRequest<TravelComparisonReport>("/comparison/analyze", {
      method: "POST",
      body: JSON.stringify(body),
    }),

  liveDiscovery: (params: {
    query: string;
    kind?: "restaurant" | "cafe" | "hotel" | "attraction";
    latitude?: number | null;
    longitude?: number | null;
    limit?: number;
  }) => {
    const qs = new URLSearchParams({
      query: params.query,
      kind: params.kind ?? "restaurant",
      limit: String(params.limit ?? 12),
    });
    if (params.latitude != null) qs.set("latitude", String(params.latitude));
    if (params.longitude != null) qs.set("longitude", String(params.longitude));
    return apiRequest<LiveDiscoveryResponse>(
      `/discovery/live?${qs.toString()}`,
    );
  },

  getRecommendations: (
    params?:
      | string
      | null
      | { q?: string | null; interest?: string | null; limit?: number },
    limitArg = 12,
  ) => {
    const opts =
      typeof params === "object" && params !== null
        ? params
        : { interest: params, limit: limitArg };
    const qs = new URLSearchParams({ limit: String(opts.limit ?? 12) });
    if (opts.interest) qs.set("interest", opts.interest);
    if (opts.q) qs.set("q", opts.q);
    return apiRequest<DiscoverFeedResponse>(
      `/recommendations?${qs.toString()}`,
    );
  },

  convertCurrency: (params: {
    amount: number | string;
    source: string;
    target: string;
  }) => {
    const qs = new URLSearchParams({
      amount: String(params.amount),
      source: params.source,
      target: params.target,
    });
    return apiRequest<CurrencyConvertResponse>(
      `/currency/convert?${qs.toString()}`,
    );
  },

  updateSavedTrip: (
    tripId: string,
    body: {
      title?: string;
      status?: string;
      budget_amount?: number | null;
      budget_currency?: string;
    },
  ) =>
    apiRequest<SavedTrip>(`/trips/${tripId}`, {
      method: "PATCH",
      body: JSON.stringify(body),
    }),

  deleteSearchHistory: (historyId: string) =>
    apiRequest<void>(`/trips/search-history/${historyId}`, {
      method: "DELETE",
    }),

  deleteItinerary: (tripId: string, itineraryId: string) =>
    apiRequest<void>(`/trips/${tripId}/itineraries/${itineraryId}`, {
      method: "DELETE",
    }),

  generateVerifiedPlacesItinerary: (tripId: string) =>
    apiRequest<SavedItinerary>(`/trips/${tripId}/itineraries`, {
      method: "POST",
      body: JSON.stringify({ mode: "verified_places" }),
    }),

  streamGenerateItinerary: async (
    tripId: string,
    body: {
      radius_meters?: number;
      place_limit?: number;
      mode?: "ai" | "verified_places";
      force_refresh?: boolean;
    },
    options: {
      signal?: AbortSignal;
      onEvent: (event: ItineraryStreamEvent) => void;
    },
  ): Promise<void> => {
    if (typeof fetch !== "function") {
      throw new StreamUnsupportedError();
    }
    const headers: Record<string, string> = {
      "Content-Type": "application/json",
      Accept: "text/event-stream",
    };
    const token = getCsrfToken();
    if (token) headers["X-CSRF-Token"] = token;

    let response: Response;
    try {
      response = await fetch(
        `${getApiBaseUrl()}/trips/${encodeURIComponent(tripId)}/itineraries/stream`,
        {
          method: "POST",
          headers,
          body: JSON.stringify(body),
          credentials: "include",
          signal: options.signal,
        },
      );
    } catch (error) {
      if (options.signal?.aborted) throw error;
      throw new StreamUnsupportedError();
    }

    if (!response.ok) {
      let detail = `Itinerary stream failed (${response.status}).`;
      try {
        const payload = (await response.json()) as { detail?: unknown };
        if (typeof payload.detail === "string" && payload.detail.trim()) {
          detail = payload.detail;
        }
      } catch {
        // Ignore parse failure
      }
      if (response.status === 404 || response.status === 405) {
        throw new StreamUnsupportedError(detail);
      }
      throw new ApiError(detail, response.status);
    }
    if (!response.body || typeof response.body.getReader !== "function") {
      throw new StreamUnsupportedError();
    }

    let jobId: string | null = response.headers.get("X-Itinerary-Job-Id");
    let lastEventId = 0;
    let sawTerminal = false;
    const decoder = new TextDecoder();

    const dispatchRaw = (
      id: number | null,
      eventType: string,
      rawData: string,
    ) => {
      if (id !== null && id > lastEventId) lastEventId = id;
      let parsed: Record<string, unknown>;
      try {
        parsed = JSON.parse(rawData) as Record<string, unknown>;
      } catch {
        return;
      }
      if (typeof parsed.job_id === "string") {
        jobId = parsed.job_id;
      }
      if (
        eventType === "generation.started" ||
        eventType === "discovery.ready" ||
        eventType === "ai.generating" ||
        eventType === "itinerary.completed" ||
        eventType === "itinerary.failed"
      ) {
        if (
          eventType === "itinerary.completed" ||
          eventType === "itinerary.failed"
        ) {
          sawTerminal = true;
        }
        options.onEvent({
          type: eventType,
          data: parsed,
        } as ItineraryStreamEvent);
      }
    };

    const consume = async (res: Response) => {
      const reader = res.body?.getReader();
      if (!reader) return;
      let buffer = "";
      try {
        while (!options.signal?.aborted) {
          const { done, value } = await reader.read();
          if (done) break;
          buffer += decoder.decode(value, { stream: true });
          buffer = parseSseFrames(buffer, dispatchRaw);
        }
        if (buffer.trim()) {
          parseSseFrames(`${buffer}\n\n`, dispatchRaw);
        }
      } finally {
        reader.releaseLock();
      }
    };

    await consume(response);

    if (!sawTerminal && !options.signal?.aborted && jobId) {
      try {
        const replay = await fetch(
          `${getApiBaseUrl()}/trips/${encodeURIComponent(tripId)}/itineraries/stream/${encodeURIComponent(jobId)}?last_event_id=${lastEventId}`,
          {
            method: "GET",
            headers: {
              Accept: "text/event-stream",
              ...(lastEventId > 0
                ? { "Last-Event-ID": String(lastEventId) }
                : {}),
            },
            credentials: "include",
            signal: options.signal,
          },
        );
        if (replay.ok) {
          await consume(replay);
        }
      } catch (error) {
        if (options.signal?.aborted) throw error;
      }
    }
  },
};

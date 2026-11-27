import type {
  AuthUser,
  BusSearchResponse,
  Location,
  LocationCreate,
  LocationSearchResponse,
  LocationUpdate,
  MessageResponse,
  Profile,
  PlaceSearchRequest,
  PlacesSearchResponse,
  SavedItinerary,
  SavedTrip,
  SavedTripComparison,
  SavedTripComparisonUpdate,
  SavedTripDetail,
  SearchHistory,
  TripSearchEvent,
  TripSearchExecution,
  TripSearchComparisonUpdate,
  TripPlanRequest,
  TripPlanResponse,
} from "@/lib/api/types";

const API_BASE_URL = (
  process.env.NEXT_PUBLIC_API_BASE_URL?.trim() || "/api/v1"
).replace(/\/$/, "");

export function getApiBaseUrl(): string {
  return API_BASE_URL;
}

export class ApiError extends Error {
  readonly status: number;

  constructor(message: string, status: number) {
    super(message);
    this.name = "ApiError";
    this.status = status;
  }
}

export type TripSearchStreamCallbacks = {
  onEvent: (event: TripSearchEvent) => void;
  onConnectionChange?: (state: "connected" | "reconnecting" | "closed") => void;
  onError?: (error: Error) => void;
};

export function getCsrfToken(): string | null {
  if (typeof document === "undefined") return null;
  const token = document.cookie
    .split("; ")
    .find((cookie) => cookie.startsWith("csrf_token="))
    ?.slice("csrf_token=".length);
  return token ? decodeURIComponent(token) : null;
}

function csrfToken(): string | null {
  return getCsrfToken();
}

function messageFromDetail(detail: unknown, fallback: string): string {
  if (typeof detail === "string" && detail.trim()) return detail;
  if (Array.isArray(detail)) {
    const messages = detail
      .map((item) => {
        if (typeof item === "object" && item !== null && "msg" in item) {
          return String(item.msg);
        }
        return null;
      })
      .filter((message): message is string => message !== null);
    if (messages.length) return messages.join(" ");
  }
  return fallback;
}

export async function apiRequest<T>(
  path: string,
  init: RequestInit = {},
): Promise<T> {
  const headers = new Headers(init.headers);
  const method = (init.method ?? "GET").toUpperCase();
  if (init.body && !headers.has("Content-Type")) {
    headers.set("Content-Type", "application/json");
  }
  if (!["GET", "HEAD", "OPTIONS"].includes(method)) {
    const token = csrfToken();
    if (token) headers.set("X-CSRF-Token", token);
  }

  const response = await fetch(`${API_BASE_URL}${path}`, {
    ...init,
    method,
    headers,
    credentials: "include",
  });
  if (!response.ok) {
    let detail: unknown;
    try {
      detail = (await response.json()) as { detail?: unknown };
      detail = (detail as { detail?: unknown }).detail;
    } catch {
      detail = undefined;
    }
    throw new ApiError(
      messageFromDetail(detail, `Request failed (${response.status}).`),
      response.status,
    );
  }
  if (response.status === 204) return undefined as T;
  return (await response.json()) as T;
}

function jsonRequest(
  method: string,
  body: unknown,
  signal?: AbortSignal,
): RequestInit {
  return { method, body: JSON.stringify(body), signal };
}

export const api = {
  register: (
    body: { full_name: string; email: string; password: string },
    signal?: AbortSignal,
  ) =>
    apiRequest<MessageResponse>(
      "/auth/register",
      jsonRequest("POST", body, signal),
    ),
  verifyEmail: (body: { email: string; code: string }, signal?: AbortSignal) =>
    apiRequest<MessageResponse>(
      "/auth/verify-email",
      jsonRequest("POST", body, signal),
    ),
  resendVerification: (email: string, signal?: AbortSignal) =>
    apiRequest<MessageResponse>(
      "/auth/resend-verification",
      jsonRequest("POST", { email }, signal),
    ),
  login: (body: { email: string; password: string }, signal?: AbortSignal) =>
    apiRequest<{ user: AuthUser; expires_at: string }>(
      "/auth/login",
      jsonRequest("POST", body, signal),
    ),
  logout: (signal?: AbortSignal) =>
    apiRequest<MessageResponse>(
      "/auth/logout",
      jsonRequest("POST", {}, signal),
    ),
  currentUser: (signal?: AbortSignal) =>
    apiRequest<AuthUser>("/auth/me", { signal }),
  requestPasswordReset: (email: string, signal?: AbortSignal) =>
    apiRequest<MessageResponse>(
      "/auth/password-reset/request",
      jsonRequest("POST", { email }, signal),
    ),
  confirmPasswordReset: (
    body: { email: string; code: string; new_password: string },
    signal?: AbortSignal,
  ) =>
    apiRequest<MessageResponse>(
      "/auth/password-reset/confirm",
      jsonRequest("POST", body, signal),
    ),
  getProfile: (signal?: AbortSignal) =>
    apiRequest<Profile>("/users/me/profile", { signal }),
  getLocations: (signal?: AbortSignal) =>
    apiRequest<Location[]>("/users/me/locations", { signal }),
  createLocation: (body: LocationCreate, signal?: AbortSignal) =>
    apiRequest<Location>(
      "/users/me/locations",
      jsonRequest("POST", body, signal),
    ),
  updateLocation: (
    locationId: string,
    body: LocationUpdate,
    signal?: AbortSignal,
  ) =>
    apiRequest<Location>(
      `/users/me/locations/${encodeURIComponent(locationId)}`,
      jsonRequest("PATCH", body, signal),
    ),
  setDefaultLocation: (locationId: string, signal?: AbortSignal) =>
    apiRequest<Location>(
      `/users/me/locations/${encodeURIComponent(locationId)}/default`,
      { method: "PUT", signal },
    ),
  deleteLocation: (locationId: string, signal?: AbortSignal) =>
    apiRequest<void>(`/users/me/locations/${encodeURIComponent(locationId)}`, {
      method: "DELETE",
      signal,
    }),
  searchLocations: (query: string, signal?: AbortSignal) =>
    apiRequest<LocationSearchResponse>(
      "/locations/search",
      jsonRequest("POST", { query, limit: 5 }, signal),
    ),
  planTrip: (body: TripPlanRequest, signal?: AbortSignal) =>
    apiRequest<TripPlanResponse>(
      "/trips/plan",
      jsonRequest("POST", body, signal),
    ),
  createTripSearch: (
    body: TripPlanRequest,
    idempotencyKey: string,
    signal?: AbortSignal,
  ) =>
    apiRequest<TripSearchExecution>("/trips/searches", {
      ...jsonRequest("POST", body, signal),
      headers: { "Idempotency-Key": idempotencyKey },
    }),
  getTripSearch: (executionId: string, signal?: AbortSignal) =>
    apiRequest<TripSearchExecution>(
      `/trips/searches/${encodeURIComponent(executionId)}`,
      { signal },
    ),
  updateTripSearchComparison: (
    executionId: string,
    body: TripSearchComparisonUpdate,
    signal?: AbortSignal,
  ) =>
    apiRequest<TripSearchExecution>(
      `/trips/searches/${encodeURIComponent(executionId)}/comparison`,
      jsonRequest("PUT", body, signal),
    ),
  cancelTripSearch: (executionId: string, signal?: AbortSignal) =>
    apiRequest<TripSearchExecution>(
      `/trips/searches/${encodeURIComponent(executionId)}/cancel`,
      { method: "POST", body: "{}", signal },
    ),
  subscribeToTripSearch(
    executionId: string,
    callbacks: TripSearchStreamCallbacks,
  ): EventSource {
    if (typeof EventSource === "undefined") {
      throw new Error("Server-Sent Events are not available in this browser.");
    }
    const source = new EventSource(
      `${API_BASE_URL}/trips/searches/${encodeURIComponent(executionId)}/events`,
      { withCredentials: true },
    );
    const eventTypes = [
      "execution.queued",
      "execution.validating",
      "execution.recovered",
      "execution.searching",
      "execution.cancel_requested",
      "execution.completed",
      "execution.partial_success",
      "execution.failed",
      "execution.cancelled",
      "agent.requeued",
      "agent.started",
      "agent.completed",
      "agent.failed",
      "agent.cancelled",
    ];
    for (const eventType of eventTypes) {
      source.addEventListener(eventType, (event) => {
        try {
          callbacks.onEvent({
            event_type: eventType,
            payload: JSON.parse((event as MessageEvent<string>).data) as Record<
              string,
              unknown
            >,
          });
        } catch (error) {
          source.close();
          callbacks.onConnectionChange?.("closed");
          callbacks.onError?.(
            error instanceof Error
              ? error
              : new Error("A trip search event could not be decoded."),
          );
        }
      });
    }
    source.onopen = () => callbacks.onConnectionChange?.("connected");
    source.onerror = () => {
      callbacks.onConnectionChange?.(
        source.readyState === EventSource.CLOSED ? "closed" : "reconnecting",
      );
    };
    return source;
  },
  saveTrip: (
    body: TripPlanRequest & {
      title?: string;
      destination_latitude?: number | null;
      destination_longitude?: number | null;
    },
    signal?: AbortSignal,
  ) => apiRequest<SavedTrip>("/trips", jsonRequest("POST", body, signal)),
  getSavedTrips: (signal?: AbortSignal) =>
    apiRequest<SavedTrip[]>("/trips", { signal }),
  getSavedTrip: (tripId: string, signal?: AbortSignal) =>
    apiRequest<SavedTripDetail>(`/trips/${encodeURIComponent(tripId)}`, {
      signal,
    }),
  updateSavedTripComparison: (
    tripId: string,
    body: SavedTripComparisonUpdate,
    signal?: AbortSignal,
  ) =>
    apiRequest<SavedTripComparison>(
      `/trips/${encodeURIComponent(tripId)}/comparison`,
      jsonRequest("PUT", body, signal),
    ),
  searchTripBuses: (tripId: string, signal?: AbortSignal) =>
    apiRequest<BusSearchResponse>(
      `/trips/${encodeURIComponent(tripId)}/buses/search`,
      jsonRequest("POST", {}, signal),
    ),
  searchTripPlaces: (
    tripId: string,
    body: PlaceSearchRequest,
    signal?: AbortSignal,
  ) =>
    apiRequest<PlacesSearchResponse>(
      `/trips/${encodeURIComponent(tripId)}/places/search`,
      jsonRequest("POST", body, signal),
    ),
  listItineraries: (tripId: string, signal?: AbortSignal) =>
    apiRequest<SavedItinerary[]>(
      `/trips/${encodeURIComponent(tripId)}/itineraries`,
      { signal },
    ),
  generateItinerary: (
    tripId: string,
    body: { radius_meters?: number; place_limit?: number },
    signal?: AbortSignal,
  ) =>
    apiRequest<SavedItinerary>(
      `/trips/${encodeURIComponent(tripId)}/itineraries`,
      jsonRequest("POST", body, signal),
    ),
  updateItinerary: (
    tripId: string,
    itineraryId: string,
    body: {
      expected_version: number;
      days: SavedItinerary["itinerary_data"]["days"];
    },
    signal?: AbortSignal,
  ) =>
    apiRequest<SavedItinerary>(
      `/trips/${encodeURIComponent(tripId)}/itineraries/${encodeURIComponent(itineraryId)}`,
      jsonRequest("PUT", body, signal),
    ),
  regenerateItineraryDay: (
    tripId: string,
    itineraryId: string,
    dayIndex: number,
    expectedVersion: number,
    signal?: AbortSignal,
  ) =>
    apiRequest<SavedItinerary>(
      `/trips/${encodeURIComponent(tripId)}/itineraries/${encodeURIComponent(itineraryId)}/days/${dayIndex}/regenerate`,
      jsonRequest("POST", { expected_version: expectedVersion }, signal),
    ),
  downloadItineraryPdf: async (
    tripId: string,
    itineraryId: string,
    signal?: AbortSignal,
  ): Promise<Blob> => {
    const response = await fetch(
      `${API_BASE_URL}/trips/${encodeURIComponent(tripId)}/itineraries/${encodeURIComponent(itineraryId)}/pdf`,
      { credentials: "include", signal },
    );
    if (!response.ok) {
      throw new ApiError(
        `Itinerary export failed (${response.status}).`,
        response.status,
      );
    }
    return response.blob();
  },
  deleteSavedTrip: (tripId: string, signal?: AbortSignal) =>
    apiRequest<void>(`/trips/${encodeURIComponent(tripId)}`, {
      method: "DELETE",
      signal,
    }),
  getSearchHistory: (signal?: AbortSignal) =>
    apiRequest<SearchHistory[]>("/trips/search-history", { signal }),
};

import {
  cleanup,
  fireEvent,
  render,
  screen,
  waitFor,
} from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { SearchResultsView } from "@/components/search/search-results-view";
import type {
  OrchestratedSearchResponse,
  PlatformHotelResult,
} from "@/lib/api/platform";
import type { NormalizedFlightResult } from "@/lib/api/types";

function makeFlight(
  i: number,
  overrides: Partial<NormalizedFlightResult> = {},
): NormalizedFlightResult {
  return {
    kind: "flight",
    airline: `IndiGo ${i}`,
    airline_logo: null,
    flight_number: `6E ${100 + i}`,
    departure_time: `2027-01-15 0${(i % 8) + 1}:00`,
    arrival_time: `2027-01-15 1${i % 9}:15`,
    duration_minutes: 135,
    stops: 0,
    fare: 4500 + i * 100,
    currency: "INR",
    currency_source: "provider_result",
    segments: [
      {
        airline: `IndiGo ${i}`,
        flight_number: `6E ${100 + i}`,
        departure_airport_name: "Indira Gandhi International Airport",
        departure_airport_code: "DEL",
        departure_time: `2027-01-15 0${(i % 8) + 1}:00`,
        arrival_airport_name: "Goa Dabolim Airport",
        arrival_airport_code: "GOI",
        arrival_time: `2027-01-15 1${i % 9}:15`,
        duration_minutes: 135,
      },
    ],
    baggage_information: ["Cabin 7 kg"],
    booking_url: "https://example.test/flight",
    provider: "serpapi",
    observed_at: "2026-11-27T00:00:00Z",
    source_result_index: i,
    ...overrides,
  };
}

function makeHotel(
  i: number,
  overrides: Partial<PlatformHotelResult> = {},
): PlatformHotelResult {
  return {
    kind: "hotel",
    name: `Radisson Resort Goa Baga ${i}`,
    address: `Baga Beach Road ${i}, Goa`,
    rating: i % 2 === 0 ? 4.4 : null,
    review_count: i % 2 === 0 ? 210 : null,
    nightly_price: 5200 + i * 250,
    nightly_price_label: null,
    nightly_price_before_taxes: null,
    total_stay_price: (5200 + i * 250) * 3,
    total_stay_price_label: null,
    total_stay_price_before_taxes: null,
    currency: "INR",
    currency_source: "provider_result",
    image_urls: [],
    amenities: ["Wi-Fi", "Pool"],
    cancellation_policy: null,
    free_cancellation: null,
    booking_url: null,
    latitude: null,
    longitude: null,
    provider: "serpapi",
    observed_at: "2026-11-27T00:00:00Z",
    source_result_index: i,
    ...overrides,
  };
}

const mockOrchestratedSearch = vi.fn();
const mockLoadMore = vi.fn();
const mockGetPreferences = vi.fn();
const stableSearchParams = new URLSearchParams(
  "origin=Delhi&destination=Goa&departure_date=2027-01-15&currency=INR",
);

vi.mock("next/navigation", () => ({
  useRouter: () => ({ push: vi.fn(), replace: vi.fn() }),
  usePathname: () => "/search-results",
  useSearchParams: () => stableSearchParams,
}));

vi.mock("@/lib/api/platform", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/lib/api/platform")>();
  return {
    ...actual,
    platformApi: {
      ...actual.platformApi,
      orchestratedSearch: (...args: unknown[]) =>
        mockOrchestratedSearch(...args),
      loadMoreSearchResults: (...args: unknown[]) => mockLoadMore(...args),
      getPreferences: (...args: unknown[]) => mockGetPreferences(...args),
    },
  };
});

function buildInitialResponse(
  flights: NormalizedFlightResult[],
  hotels: PlatformHotelResult[],
): OrchestratedSearchResponse {
  return {
    execution_id: "exec-123",
    overall_status: "COMPLETED",
    origin_resolution: {
      location: {
        query: "Delhi",
        label: "Delhi, India",
        country: "India",
        country_code: "IN",
        state: "Delhi",
        city: "Delhi",
        latitude: 28.61,
        longitude: 77.2,
        resolution_source: "verified_directory",
        warning: null,
      },
      selected_airport: {
        iata: "DEL",
        name: "Indira Gandhi International Airport",
        city: "New Delhi",
        state: "Delhi",
        country: "India",
        country_code: "IN",
        latitude: 28.55,
        longitude: 77.1,
        distance_km: 12,
        hub_tier: 1,
        operational_status: "operational",
        score: 210,
        reason: "Primary hub",
        recommended: true,
      },
      alternatives: [],
      selection_mode: "automatic_ranked",
      message: "OK",
    },
    destination_resolution: {
      location: {
        query: "Goa",
        label: "Goa, India",
        country: "India",
        country_code: "IN",
        state: "Goa",
        city: "Goa",
        latitude: 15.49,
        longitude: 73.82,
        resolution_source: "verified_directory",
        warning: null,
      },
      selected_airport: {
        iata: "GOI",
        name: "Dabolim Airport",
        city: "Goa",
        state: "Goa",
        country: "India",
        country_code: "IN",
        latitude: 15.38,
        longitude: 73.83,
        distance_km: 14,
        hub_tier: 2,
        operational_status: "operational",
        score: 180,
        reason: "Goa airport",
        recommended: true,
      },
      alternatives: [],
      selection_mode: "automatic_ranked",
      message: "OK",
    },
    flights: {
      status: flights.length ? "success" : "no_results",
      provider: "serpapi",
      results: [],
      normalized_results: flights.slice(0, 5),
      request_context: { currency: "INR" },
      message: flights.length
        ? "Found flights."
        : "No flights returned for this route.",
      error_code: null,
    },
    buses: null,
    hotels: {
      status: hotels.length ? "success" : "no_results",
      provider: "serpapi",
      results: [],
      normalized_results: hotels.slice(0, 8),
      request_context: { currency: "INR" },
      provider_search_url: null,
      message: hotels.length ? "Found hotels." : "No hotels returned.",
      error_code: null,
    },
    flights_pagination: {
      total_available: flights.length,
      returned: Math.min(5, flights.length),
      has_more: flights.length > 5,
      next_cursor: flights.length > 5 ? 5 : null,
      provider_has_more: false,
    },
    hotels_pagination: {
      total_available: hotels.length,
      returned: Math.min(8, hotels.length),
      has_more: hotels.length > 8,
      next_cursor: hotels.length > 8 ? 8 : null,
      provider_has_more: false,
    },
    comparison: null,
    provider_statuses: [],
  };
}

describe("Ghumakkad search results rendering & backend Load More pagination", () => {
  afterEach(() => {
    cleanup();
  });

  beforeEach(() => {
    window.sessionStorage.clear();
    mockOrchestratedSearch.mockReset();
    mockLoadMore.mockReset();
    mockGetPreferences.mockResolvedValue({
      travel_styles: [],
      dietary_preferences: [],
      accessibility_needs: [],
      travel_interests: [],
      inferred_interests: [],
      saved_filters: {},
      filter_prompt_enabled: false,
      additional_preferences: {},
    });
  });

  it("displays 5 initial flights and 8 initial hotels with full names, INR prices, and Load More pagination", async () => {
    const flights = Array.from({ length: 8 }, (_, i) => makeFlight(i));
    const hotels = Array.from({ length: 11 }, (_, i) => makeHotel(i));
    mockOrchestratedSearch.mockResolvedValue(
      buildInitialResponse(flights, hotels),
    );

    mockLoadMore.mockImplementation(
      async ({ category }: { category: "flights" | "hotels" }) => {
        if (category === "flights") {
          // Include an intentional duplicate (index 0) plus new flights 5..7
          return {
            execution_id: "exec-123",
            category: "flights",
            items: [flights[0], flights[5], flights[6], flights[7]],
            pagination: {
              total_available: 8,
              returned: 3,
              has_more: false,
              next_cursor: null,
              provider_has_more: false,
            },
          };
        }
        return {
          execution_id: "exec-123",
          category: "hotels",
          items: hotels.slice(8, 11),
          pagination: {
            total_available: 11,
            returned: 3,
            has_more: false,
            next_cursor: null,
            provider_has_more: false,
          },
        };
      },
    );

    render(<SearchResultsView />);

    // First 5 flights & full airport + INR rendering
    expect(await screen.findByText("IndiGo 0 6E 100")).toBeInTheDocument();
    expect(screen.getByText("IndiGo 4 6E 104")).toBeInTheDocument();
    expect(screen.queryByText("IndiGo 5 6E 105")).not.toBeInTheDocument();
    expect(screen.getByText("₹4,500")).toBeInTheDocument();

    // First 8 hotels & FULL hotel names (never truncated to "R")
    expect(screen.getByText("Radisson Resort Goa Baga 0")).toBeInTheDocument();
    expect(screen.getByText("Radisson Resort Goa Baga 7")).toBeInTheDocument();
    expect(
      screen.queryByText("Radisson Resort Goa Baga 8"),
    ).not.toBeInTheDocument();
    expect(screen.getByText("₹5,200")).toBeInTheDocument();

    // Click Load More Flights -> appends new without removing existing or duplicating flight 0
    fireEvent.click(screen.getByRole("button", { name: /load more flights/i }));
    await waitFor(() => {
      expect(screen.getByText("IndiGo 7 6E 107")).toBeInTheDocument();
    });
    expect(screen.getByText("IndiGo 0 6E 100")).toBeInTheDocument();
    expect(screen.getAllByText("IndiGo 0 6E 100")).toHaveLength(1);
    expect(
      screen.queryByRole("button", { name: /load more flights/i }),
    ).not.toBeInTheDocument();
    expect(
      screen.getByText(/You've seen all available flight results/i),
    ).toBeInTheDocument();

    // Click Load More Hotels -> appends 8..10 and hides button cleanly
    fireEvent.click(screen.getByRole("button", { name: /load more hotels/i }));
    await waitFor(() => {
      expect(
        screen.getByText("Radisson Resort Goa Baga 10"),
      ).toBeInTheDocument();
    });
    expect(
      screen.queryByRole("button", { name: /load more hotels/i }),
    ).not.toBeInTheDocument();
    expect(
      screen.getByText(/You've seen all available hotel results/i),
    ).toBeInTheDocument();
  });

  it("prevents duplicate concurrent Load More requests and preserves results with retry on error", async () => {
    const flights = Array.from({ length: 10 }, (_, i) => makeFlight(i));
    mockOrchestratedSearch.mockResolvedValue(buildInitialResponse(flights, []));

    let rejectPage!: (err: Error) => void;
    mockLoadMore.mockImplementationOnce(
      () =>
        new Promise((_, reject) => {
          rejectPage = reject;
        }),
    );

    render(<SearchResultsView />);
    const btn = await screen.findByRole("button", {
      name: /load more flights/i,
    });

    // Rapid double click triggers only 1 concurrent API request & shows loading state
    fireEvent.click(btn);
    fireEvent.click(btn);
    expect(mockLoadMore).toHaveBeenCalledTimes(1);
    expect(screen.getByText(/loading more flights/i)).toBeInTheDocument();

    // Pagination failure keeps initial 5 flights & shows Retry button
    rejectPage(new Error("Temporary network error"));
    expect(await screen.findByRole("alert")).toHaveTextContent(
      /Temporary network error/i,
    );
    expect(screen.getByText("IndiGo 0 6E 100")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /retry/i })).toBeInTheDocument();
  });

  it("renders honest empty states and handles missing optional fields gracefully", async () => {
    const sparseFlight = makeFlight(0, {
      airline: null,
      flight_number: null,
      fare: null,
      stops: null,
      duration_minutes: null,
      booking_url: null,
      baggage_information: [],
    });
    mockOrchestratedSearch.mockResolvedValue(
      buildInitialResponse([sparseFlight], []),
    );

    render(<SearchResultsView />);
    expect(await screen.findByText("Fare unavailable")).toBeInTheDocument();
    expect(screen.getByText("No hotels returned.")).toBeInTheDocument();
  });
});

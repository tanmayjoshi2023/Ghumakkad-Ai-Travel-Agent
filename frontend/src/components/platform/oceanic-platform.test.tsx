import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { HotelDiscoveryCard } from "@/components/hotels/hotel-discovery-card";
import { SiteShell } from "@/components/layout/site-shell";
import { SearchResultsView } from "@/components/search/search-results-view";
import { ThemeProvider, ThemeToggle } from "@/components/theme/theme-provider";
import type {
  OrchestratedSearchResponse,
  PlatformHotelResult,
} from "@/lib/api/platform";
import { buildGoogleMapsUrl } from "@/lib/maps";

const mockSearchResponse = vi.hoisted((): OrchestratedSearchResponse => {
  const flights = Array.from({ length: 7 }, (_, idx) => ({
    kind: "flight" as const,
    airline: `AirTest ${idx + 1}`,
    flight_number: `AT ${100 + idx}`,
    departure_time: `0${idx}:00`,
    arrival_time: `1${idx}:00`,
    duration_minutes: 120 + idx * 15,
    stops: idx === 0 ? 0 : 1,
    fare: 5000 + idx * 1000,
    currency: "INR",
    currency_source: "provider_result" as const,
    segments: [],
    baggage_information: [],
    booking_url: idx === 0 ? "https://flights.example.test/offer" : null,
    provider: "serpapi",
    observed_at: "2026-11-27T00:00:00Z",
    source_result_index: idx,
  }));

  const hotels = Array.from({ length: 10 }, (_, idx) => ({
    kind: "hotel" as const,
    name: `Cedar Stay ${idx + 1}`,
    address: `Mall Road #${idx + 1}, Shimla`,
    rating: 4.5,
    review_count: 100 + idx,
    nightly_price: 3000 + idx * 500,
    nightly_price_label: `INR ${3000 + idx * 500}`,
    nightly_price_before_taxes: null,
    total_stay_price: null,
    total_stay_price_label: null,
    total_stay_price_before_taxes: null,
    currency: "INR",
    currency_source: "provider_result" as const,
    image_urls: ["https://example.com/hotel.jpg"],
    amenities: ["Wi-Fi"],
    cancellation_policy: null,
    free_cancellation: true,
    booking_url: idx === 0 ? "https://hotel.example.test/stay" : null,
    provider_url: null,
    booking_url_kind: idx === 0 ? ("direct_hotel" as const) : null,
    hotel_class: "4-star hotel",
    check_in_time: "2:00 PM",
    check_out_time: "11:00 AM",
    latitude: 31.1 + idx * 0.001,
    longitude: 77.17 + idx * 0.001,
    provider: "serpapi",
    observed_at: "2026-11-27T00:00:00Z",
    source_result_index: idx,
  }));

  return {
    overall_status: "PARTIAL_SUCCESS",
    origin_resolution: {
      location: {
        query: "Ludhiana",
        label: "Ludhiana, Punjab, India",
        country: "India",
        country_code: "IN",
        state: "Punjab",
        city: "Ludhiana",
        latitude: 30.9,
        longitude: 75.85,
        resolution_source: "verified_directory",
        warning: null,
      },
      selected_airport: {
        iata: "IXC",
        name: "Shaheed Bhagat Singh International Airport",
        city: "Chandigarh",
        state: "Chandigarh",
        country: "India",
        country_code: "IN",
        latitude: 30.67,
        longitude: 76.78,
        distance_km: 93,
        hub_tier: 2,
        operational_status: "operational",
        score: 120,
        reason: "Operational hub with regular commercial flights",
        recommended: true,
      },
      alternatives: [],
      selection_mode: "automatic_ranked",
      message: "Selected IXC automatically.",
    },
    destination_resolution: {
      location: {
        query: "Shimla",
        label: "Shimla, Himachal Pradesh, India",
        country: "India",
        country_code: "IN",
        state: "Himachal Pradesh",
        city: "Shimla",
        latitude: 31.1,
        longitude: 77.17,
        resolution_source: "verified_directory",
        warning: null,
      },
      selected_airport: null,
      alternatives: [],
      selection_mode: "automatic_ranked",
      message: "Resolved Shimla.",
    },
    flights: {
      status: "success",
      provider: "serpapi",
      results: [],
      normalized_results: flights,
      request_context: {},
      freshness_status: "live",
      freshness_warning:
        "Last observed fare — final price may differ. Confirm with the provider.",
      message: "7 verified flights.",
      error_code: null,
    },
    buses: {
      status: "unavailable",
      provider: null,
      results: [],
      message: "Live intercity bus provider is not configured.",
      limitations: ["Only flights and hotels are shown."],
    },
    hotels: {
      status: "success",
      provider: "serpapi",
      results: [],
      normalized_results: hotels,
      request_context: {},
      provider_search_url: null,
      freshness_status: "live",
      freshness_warning:
        "Last observed fare — final price may differ. Confirm with the provider.",
      message: "10 verified hotels.",
      error_code: null,
    },
    comparison: null,
    provider_statuses: [
      {
        service: "flights",
        status: "success",
        provider: "serpapi",
        result_count: 7,
        message: "OK",
      },
      {
        service: "hotels",
        status: "success",
        provider: "serpapi",
        result_count: 10,
        message: "OK",
      },
    ],
  };
});

vi.mock("next/navigation", () => ({
  useRouter: () => ({ push: vi.fn(), replace: vi.fn() }),
  usePathname: () => "/search-results",
  useSearchParams: () =>
    new URLSearchParams(
      "origin=Ludhiana&destination=Shimla&departure_date=2027-01-15",
    ),
}));

vi.mock("@/lib/api/platform", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/lib/api/platform")>();
  return {
    ...actual,
    platformApi: {
      ...actual.platformApi,
      orchestratedSearch: vi.fn().mockResolvedValue(mockSearchResponse),
      getPreferences: vi.fn().mockResolvedValue({
        travel_styles: [],
        dietary_preferences: [],
        accessibility_needs: [],
        travel_interests: ["mountains"],
        inferred_interests: [],
        saved_filters: { max_flight_price: 8000 },
        filter_prompt_enabled: true,
        additional_preferences: {},
      }),
    },
  };
});

describe("Oceanic Journey platform components", () => {
  beforeEach(() => {
    window.localStorage.clear();
    window.sessionStorage.clear();
  });

  it("constructs accurate Google Maps URLs without inventing coordinates", () => {
    expect(
      buildGoogleMapsUrl({
        latitude: 31.1048,
        longitude: 77.1734,
        name: "Cafe Shimla",
      }),
    ).toBe("https://www.google.com/maps/search/?api=1&query=31.1048,77.1734");

    expect(
      buildGoogleMapsUrl({
        name: "Mall Road Bistro",
        address: "Shimla, India",
      }),
    ).toBe(
      "https://www.google.com/maps/search/?api=1&query=Mall%20Road%20Bistro%2C%20Shimla%2C%20India",
    );

    expect(buildGoogleMapsUrl({})).toBeNull();
  });

  it("toggles between light and dark mode and persists the choice", () => {
    render(
      <ThemeProvider>
        <ThemeToggle />
      </ThemeProvider>,
    );

    fireEvent.click(
      screen.getByRole("button", { name: /switch to dark mode/i }),
    );
    expect(document.documentElement.classList.contains("dark")).toBe(true);
    expect(window.localStorage.getItem("ghumakkad-theme")).toBe("dark");
  });

  it("renders persistent authenticated navigation across workspace routes", () => {
    render(
      <SiteShell
        user={{
          id: "u1",
          full_name: "Alex Morgan",
          email: "alex@example.com",
          created_at: "2026-01-01T00:00:00Z",
        }}
      >
        <div>Content</div>
      </SiteShell>,
    );

    expect(
      screen.getAllByRole("link", { name: "Live Discovery" }).length,
    ).toBeGreaterThanOrEqual(1);
    expect(screen.getByRole("link", { name: "Overview" })).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Discover" })).toBeInTheDocument();
    expect(
      screen.getByRole("link", { name: "Plan a Trip" }),
    ).toBeInTheDocument();
    expect(
      screen.getAllByRole("link", { name: "My Trips" }).length,
    ).toBeGreaterThanOrEqual(1);

    fireEvent.click(screen.getByRole("button", { name: /alex/i }));
    expect(
      screen.getByRole("menuitem", { name: "Settings" }),
    ).toBeInTheDocument();
    expect(
      screen.getByRole("menuitem", { name: "Sign out" }),
    ).toBeInTheDocument();
  });

  it("renders unified hotel info, separate Open in Maps, and Rating Unavailable when null", () => {
    const hotel: PlatformHotelResult = {
      kind: "hotel",
      name: "Ocean Breeze Suites",
      address: "MG Road, Bengaluru",
      rating: null,
      review_count: null,
      nightly_price: 5400,
      nightly_price_label: "₹5,400",
      nightly_price_before_taxes: 4800,
      total_stay_price: 10800,
      total_stay_price_label: "₹10,800",
      total_stay_price_before_taxes: 9600,
      currency: "INR",
      currency_source: "provider_result",
      image_urls: ["https://example.com/hotel.jpg"],
      amenities: ["Free Wi-Fi", "Breakfast included"],
      cancellation_policy: null,
      free_cancellation: true,
      booking_url: null,
      provider_url: null,
      booking_url_kind: null,
      hotel_class: "4-star hotel",
      check_in_time: "2:00 PM",
      check_out_time: "11:00 AM",
      latitude: 12.97,
      longitude: 77.59,
      provider: "serpapi",
      observed_at: "2026-11-26T00:00:00Z",
      source_result_index: 0,
    };

    render(<HotelDiscoveryCard hotel={hotel} />);

    expect(screen.getByText("Rating Unavailable")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: /open in maps/i })).toHaveAttribute(
      "href",
      "https://www.google.com/maps/search/?api=1&query=12.97,77.59",
    );
    expect(screen.getByText("Booking Link Unavailable")).toBeInTheDocument();
  });

  it("shows 5 initial flights and 8 initial hotels with Load More and filter reset", async () => {
    render(<SearchResultsView />);

    expect(await screen.findByText("AirTest 1 AT 100")).toBeInTheDocument();
    expect(screen.getByText("AirTest 5 AT 104")).toBeInTheDocument();
    expect(screen.queryByText("AirTest 6 AT 105")).not.toBeInTheDocument();

    expect(screen.getByText("Cedar Stay 1")).toBeInTheDocument();
    expect(screen.getByText("Cedar Stay 8")).toBeInTheDocument();
    expect(screen.queryByText("Cedar Stay 9")).not.toBeInTheDocument();

    // Load more flights & hotels
    fireEvent.click(screen.getByRole("button", { name: /load more flights/i }));
    expect(screen.getByText("AirTest 7 AT 106")).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: /load more hotels/i }));
    expect(screen.getByText("Cedar Stay 10")).toBeInTheDocument();

    // Changing sort resets hotel pagination cleanly back to 8
    fireEvent.change(screen.getByLabelText("Sort hotel results"), {
      target: { value: "cheapest" },
    });
    expect(screen.queryByText("Cedar Stay 9")).not.toBeInTheDocument();

    // Opt-in filter banner applies explicitly without auto-filtering
    fireEvent.click(
      screen.getByRole("button", { name: /apply saved filters/i }),
    );
    await waitFor(() => {
      expect(screen.queryByText("AirTest 6 AT 105")).not.toBeInTheDocument();
    });
  });
});

import { cleanup, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { SearchResultsView } from "@/components/search/search-results-view";
import type { OrchestratedSearchStreamEvent } from "@/lib/api/platform";

const mockStreamOrchestratedSearch = vi.fn();
const mockOrchestratedSearch = vi.fn();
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
      streamOrchestratedSearch: (...args: unknown[]) =>
        mockStreamOrchestratedSearch(...args),
      orchestratedSearch: (...args: unknown[]) =>
        mockOrchestratedSearch(...args),
      getPreferences: (...args: unknown[]) => mockGetPreferences(...args),
    },
  };
});

describe("Progressive SSE search streaming & cancellation", () => {
  beforeEach(() => {
    window.sessionStorage.clear();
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

  afterEach(() => {
    cleanup();
    vi.clearAllMocks();
  });

  it("renders flights immediately when flights.ready arrives while hotels still load, and aborts on unmount", async () => {
    let capturedSignal: AbortSignal | undefined;

    mockStreamOrchestratedSearch.mockImplementation(
      async (
        _req: unknown,
        options: {
          signal?: AbortSignal;
          onEvent: (ev: OrchestratedSearchStreamEvent) => void;
        },
      ) => {
        capturedSignal = options.signal;
        options.onEvent({
          type: "execution.started",
          data: {
            execution_id: "stream-exec-1",
            currency: "INR",
            modes: ["flights", "hotels"],
          },
        });
        options.onEvent({
          type: "flights.ready",
          data: {
            execution_id: "stream-exec-1",
            flights: {
              status: "success",
              provider: "serpapi",
              results: [],
              normalized_results: [
                {
                  kind: "flight",
                  airline: "IndiGo Fast",
                  airline_logo: null,
                  flight_number: "6E 901",
                  departure_time: "2027-01-15 08:00",
                  arrival_time: "2027-01-15 10:30",
                  duration_minutes: 150,
                  stops: 0,
                  fare: 4800,
                  currency: "INR",
                  currency_source: "provider_result",
                  segments: [],
                  baggage_information: [],
                  booking_url: "https://example.test/flight",
                  provider: "serpapi",
                  observed_at: "2026-11-27T00:00:00Z",
                  source_result_index: 0,
                },
              ],
              request_context: {},
              observed_at: "2026-11-27T00:00:00Z",
              freshness_status: "live",
              freshness_warning: "Live verified offer",
              message: "Found 1 flight.",
              error_code: null,
            },
            flights_pagination: {
              total_available: 1,
              returned: 1,
              has_more: false,
              next_cursor: null,
              provider_has_more: false,
            },
          },
        });

        await waitFor(() => {});
        // Keep promise open slightly so intermediate hotel skeleton renders
        await new Promise<void>((resolve) => {
          setTimeout(() => {
            if (options.signal?.aborted) {
              resolve();
              return;
            }
            options.onEvent({
              type: "hotels.ready",
              data: {
                execution_id: "stream-exec-1",
                hotels: {
                  status: "success",
                  provider: "serpapi",
                  results: [],
                  normalized_results: [
                    {
                      kind: "hotel",
                      name: "Progressive Coastal Villa",
                      address: "Goa",
                      rating: 4.7,
                      review_count: 140,
                      nightly_price: 5500,
                      nightly_price_label: null,
                      nightly_price_before_taxes: null,
                      total_stay_price: 16500,
                      total_stay_price_label: null,
                      total_stay_price_before_taxes: null,
                      currency: "INR",
                      currency_source: "provider_result",
                      image_urls: [],
                      amenities: ["Pool"],
                      cancellation_policy: null,
                      free_cancellation: null,
                      booking_url: null,
                      latitude: null,
                      longitude: null,
                      provider: "serpapi",
                      observed_at: "2026-11-27T00:00:00Z",
                      source_result_index: 0,
                    },
                  ],
                  request_context: {},
                  provider_search_url: null,
                  observed_at: "2026-11-27T00:00:00Z",
                  freshness_status: "live",
                  freshness_warning: null,
                  message: "Found 1 hotel.",
                  error_code: null,
                },
                hotels_pagination: {
                  total_available: 1,
                  returned: 1,
                  has_more: false,
                  next_cursor: null,
                  provider_has_more: false,
                },
              },
            });
            options.onEvent({
              type: "search.completed",
              data: {
                execution_id: "stream-exec-1",
                overall_status: "COMPLETED" as const,
                comparison: null,
                provider_statuses: [],
              },
            });
            resolve();
          }, 40);
        });
      },
    );

    const { unmount } = render(<SearchResultsView />);

    await waitFor(() => {
      expect(screen.getByText(/IndiGo Fast 6E 901/i)).toBeTruthy();
      expect(
        screen.getByText(/Live Stream: Loading remaining providers/i),
      ).toBeTruthy();
      expect(
        screen.queryByText(/Execution Status: PARTIAL SUCCESS/i),
      ).toBeNull();
      expect(
        screen.getByRole("button", { name: /Cancel search/i }),
      ).toBeTruthy();
      expect(
        screen.getByText(
          /Loading verified hotel options while your flights are ready/i,
        ),
      ).toBeTruthy();
    });

    await waitFor(() => {
      expect(screen.getByText("Progressive Coastal Villa")).toBeTruthy();
      expect(screen.getByText(/Execution Status: COMPLETED/i)).toBeTruthy();
    });

    expect(mockOrchestratedSearch).not.toHaveBeenCalled();
    expect(capturedSignal?.aborted).toBe(false);
    unmount();
    expect(capturedSignal?.aborted).toBe(true);
  });
});

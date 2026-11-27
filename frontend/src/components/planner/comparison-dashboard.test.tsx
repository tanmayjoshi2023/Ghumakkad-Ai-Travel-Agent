import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { ComparisonDashboard } from "@/components/planner/comparison-dashboard";
import type { TripSearchExecution } from "@/lib/api/types";

const execution: TripSearchExecution = {
  id: "search-1",
  status: "COMPLETED",
  cancel_requested: false,
  error_code: null,
  created_at: "2026-07-01T10:00:00Z",
  started_at: "2026-07-01T10:00:00Z",
  completed_at: "2026-07-01T10:01:00Z",
  comparison: null,
  agents: [
    {
      category: "flights",
      provider: "test-provider",
      status: "COMPLETED",
      result_count: 1,
      results: [],
      provider_request_data: {},
      normalized_results: [
        {
          kind: "flight",
          airline: "Example Air",
          flight_number: "EA 1",
          departure_time: "2026-08-01T08:00:00",
          arrival_time: "2026-08-01T10:00:00",
          duration_minutes: 120,
          stops: 0,
          fare: 100,
          currency: "USD",
          currency_source: "provider_result",
          segments: [],
          baggage_information: [],
          booking_url: null,
          provider: "test-provider",
          observed_at: "2026-07-01T10:00:00Z",
          source_result_index: 0,
        },
      ],
      answer: null,
      error_code: null,
      error_message: null,
      started_at: null,
      completed_at: null,
    },
    {
      category: "hotels",
      provider: "test-provider",
      status: "NO_RESULTS",
      result_count: 0,
      results: [],
      provider_request_data: {},
      normalized_results: [],
      answer: null,
      error_code: null,
      error_message: null,
      started_at: null,
      completed_at: null,
    },
  ],
};

describe("ComparisonDashboard", () => {
  it("persists a selected flight with explicit, empty estimates", async () => {
    const onUpdate = vi.fn().mockResolvedValue(undefined);
    render(
      <ComparisonDashboard
        execution={execution}
        defaultCurrency="USD"
        onUpdate={onUpdate}
        updating={false}
      />,
    );

    fireEvent.click(screen.getByRole("button", { name: "Select flight" }));

    await waitFor(() => {
      expect(onUpdate).toHaveBeenCalledWith({
        selected_flight_result_index: 0,
        selected_hotel_result_index: null,
        target_currency: "USD",
        budget_assumptions: {
          food_per_person_per_day: null,
          local_transport_per_person_per_day: null,
          activities_per_person_per_trip: null,
          trip_days: null,
        },
      });
    });
    expect(
      screen.getByRole("button", { name: "Selected flight" }),
    ).toHaveAttribute("aria-pressed", "true");
    expect(
      screen.getByText("The provider returned no hotel options."),
    ).toBeInTheDocument();
  });
});

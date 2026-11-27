import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { SavedTripDetail } from "@/components/workspace/saved-trip-detail";
import type {
  SavedItinerary,
  SavedTripDetail as SavedTripDetailData,
} from "@/lib/api/types";

const mocks = vi.hoisted(() => ({
  getSavedTrip: vi.fn(),
  listItineraries: vi.fn(),
  updateItinerary: vi.fn(),
}));

vi.mock("next/navigation", () => ({
  useParams: () => ({ tripId: "trip-1" }),
}));

vi.mock("@/lib/api/client", () => ({
  api: {
    getSavedTrip: mocks.getSavedTrip,
    listItineraries: mocks.listItineraries,
    updateItinerary: mocks.updateItinerary,
    searchTripBuses: vi.fn(),
    searchTripPlaces: vi.fn(),
    generateItinerary: vi.fn(),
    regenerateItineraryDay: vi.fn(),
    downloadItineraryPdf: vi.fn(),
  },
}));

const savedTrip: SavedTripDetailData = {
  trip: {
    id: "trip-1",
    title: "City break",
    origin: "Origin",
    destination: "Destination",
    departure_date: "2027-01-01",
    return_date: "2027-01-02",
    trip_type: "round_trip",
    adults: 1,
    children: 0,
    rooms: 1,
    budget_amount: null,
    budget_currency: "USD",
    destination_latitude: 40,
    destination_longitude: -70,
    status: "saved",
    created_at: "2026-11-27T00:00:00Z",
    updated_at: "2026-11-27T00:00:00Z",
  },
  comparison: null,
};

const itinerary: SavedItinerary = {
  id: "itinerary-1",
  trip_id: "trip-1",
  title: "City break itinerary",
  status: "generated",
  version: 1,
  itinerary_data: {
    days: [
      {
        date: "2027-01-01",
        activities: [
          {
            id: "activity-1",
            position: 0,
            kind: "activity",
            title: "Explore",
            description: "A flexible suggestion",
            place_id: null,
            source: "ai_suggestion",
            suggested_time: null,
          },
        ],
        estimated_cost: null,
        currency: "USD",
      },
      {
        date: "2027-01-02",
        activities: [],
        estimated_cost: null,
        currency: "USD",
      },
    ],
    discovery: {
      provider: "geoapify",
      attribution_url: null,
      restaurant_status: "unavailable",
      attraction_status: "unavailable",
      restaurants: [],
      attractions: [],
    },
    budget: {
      status: "unavailable",
      target_currency: "USD",
      line_items: [],
      traveler_count: 1,
      trip_days: 2,
      hotel_nights: 1,
      known_subtotal: null,
      total_estimated_cost: null,
      per_person_estimated_cost: null,
      budget_amount: null,
      budget_currency: "USD",
      budget_amount_in_target_currency: null,
      budget_conversion: null,
      budget_remaining: null,
      assumptions: [],
      warnings: [],
    },
    estimated_overall_cost: null,
    overall_cost_status: "unavailable",
    target_currency: "USD",
    selected_options: {},
    assumptions: [],
  },
  created_at: "2026-11-27T00:00:00Z",
  updated_at: "2026-11-27T00:00:00Z",
};

describe("SavedTripDetail", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    mocks.getSavedTrip.mockResolvedValue(savedTrip);
    mocks.listItineraries.mockResolvedValue([itinerary]);
    mocks.updateItinerary.mockImplementation(
      async (
        _tripId: string,
        _itineraryId: string,
        body: { days: unknown[] },
      ) => ({
        ...itinerary,
        version: 2,
        itinerary_data: { ...itinerary.itinerary_data, days: body.days },
      }),
    );
  });

  it("restores a saved itinerary and persists edited activity details", async () => {
    render(<SavedTripDetail />);
    expect(
      await screen.findByRole("button", { name: "Edit" }),
    ).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: "Edit" }));
    fireEvent.change(
      screen.getByRole("textbox", { name: "Activity title on day 1" }),
      { target: { value: "Visit the waterfront" } },
    );
    fireEvent.click(screen.getByRole("button", { name: "Save changes" }));

    await waitFor(() => {
      expect(mocks.updateItinerary).toHaveBeenCalledWith(
        "trip-1",
        "itinerary-1",
        expect.objectContaining({
          expected_version: 1,
          days: expect.arrayContaining([
            expect.objectContaining({
              activities: expect.arrayContaining([
                expect.objectContaining({ title: "Visit the waterfront" }),
              ]),
            }),
          ]),
        }),
      );
    });
    expect(await screen.findByText("Visit the waterfront")).toBeInTheDocument();
  });
});

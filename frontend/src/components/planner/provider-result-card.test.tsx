import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { ProviderResultCard } from "@/components/planner/provider-result-card";
import type {
  NormalizedFlightResult,
  NormalizedHotelResult,
} from "@/lib/api/types";

describe("ProviderResultCard", () => {
  it("renders provider flight data and does not invent a booking link", () => {
    const result: NormalizedFlightResult = {
      kind: "flight",
      airline: "Example Air",
      flight_number: "EX 42",
      departure_time: "2026-08-03 08:00",
      arrival_time: "2026-08-03 12:00",
      duration_minutes: 240,
      stops: 0,
      fare: 250,
      currency: "USD",
      currency_source: "provider_result",
      segments: [],
      baggage_information: ["Checked baggage for a fee"],
      booking_url: null,
      provider: "serpapi",
      observed_at: "2026-07-01T10:00:00Z",
      source_result_index: 0,
    };

    render(<ProviderResultCard result={result} />);

    expect(screen.getByText("Example Air · EX 42")).toBeInTheDocument();
    expect(screen.getByText("Fare: 250 USD")).toBeInTheDocument();
    expect(
      screen.getByText("Baggage: Checked baggage for a fee"),
    ).toBeInTheDocument();
    expect(
      screen.queryByRole("link", { name: "View booking option" }),
    ).not.toBeInTheDocument();
  });

  it("renders hotel price provenance and a validated provider URL", () => {
    const result: NormalizedHotelResult = {
      kind: "hotel",
      name: "Verified Hotel",
      address: "1 Example Street",
      rating: 4.5,
      review_count: 120,
      nightly_price: 80,
      nightly_price_label: "$80",
      nightly_price_before_taxes: 70,
      total_stay_price: 240,
      total_stay_price_label: "$240",
      total_stay_price_before_taxes: 210,
      currency: null,
      currency_source: null,
      image_urls: [],
      amenities: ["Wi-Fi"],
      cancellation_policy: null,
      free_cancellation: true,
      booking_url: "https://booking.example.test/hotel",
      latitude: null,
      longitude: null,
      provider: "serpapi",
      observed_at: "2026-07-01T10:00:00Z",
      source_result_index: 1,
    };

    render(<ProviderResultCard result={result} />);

    expect(screen.getByText("Verified Hotel")).toBeInTheDocument();
    expect(screen.getByText("Nightly: $80")).toBeInTheDocument();
    expect(screen.getByText("Total stay: $240")).toBeInTheDocument();
    expect(screen.getByText("Free cancellation reported")).toBeInTheDocument();
    expect(
      screen.getByRole("link", { name: "View booking option" }),
    ).toHaveAttribute("href", "https://booking.example.test/hotel");
  });
});

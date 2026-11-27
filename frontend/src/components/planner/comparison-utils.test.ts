import { describe, expect, it } from "vitest";
import {
  filterFlights,
  filterHotels,
  sortFlights,
  sortHotels,
} from "@/components/planner/comparison-utils";
import type {
  NormalizedFlightResult,
  NormalizedHotelResult,
} from "@/lib/api/types";

const flight = (
  source_result_index: number,
  fields: Partial<NormalizedFlightResult> = {},
): NormalizedFlightResult => ({
  kind: "flight",
  airline: "Example Air",
  flight_number: null,
  departure_time: null,
  arrival_time: null,
  duration_minutes: 120,
  stops: 0,
  fare: 100,
  currency: "USD",
  currency_source: "provider_result",
  segments: [],
  baggage_information: [],
  booking_url: null,
  provider: "test",
  observed_at: null,
  source_result_index,
  ...fields,
});

const hotel = (
  source_result_index: number,
  fields: Partial<NormalizedHotelResult> = {},
): NormalizedHotelResult => ({
  kind: "hotel",
  name: `Hotel ${source_result_index}`,
  address: null,
  rating: 4,
  review_count: null,
  nightly_price: 80,
  nightly_price_label: null,
  nightly_price_before_taxes: null,
  total_stay_price: 240,
  total_stay_price_label: null,
  total_stay_price_before_taxes: null,
  currency: "USD",
  currency_source: "provider_result",
  image_urls: [],
  amenities: ["Wi-Fi"],
  cancellation_policy: null,
  free_cancellation: null,
  booking_url: null,
  latitude: null,
  longitude: null,
  provider: "test",
  observed_at: null,
  source_result_index,
  ...fields,
});

describe("comparison result helpers", () => {
  it("sorts fares within currency groups without comparing unlike currencies", () => {
    const results = [
      flight(0, { fare: 20, currency: "EUR" }),
      flight(1, { fare: 100, currency: "USD" }),
      flight(2, { fare: 10, currency: "USD" }),
    ];
    expect(
      sortFlights(results, "cheapest").map((item) => item.source_result_index),
    ).toEqual([0, 2, 1]);
  });

  it("filters flights by airline, stops, currency, and currency-scoped range", () => {
    const results = [
      flight(0, { airline: "North Air", fare: 100 }),
      flight(1, { airline: "South Air", stops: 1, fare: 80 }),
      flight(2, { airline: "North Air", fare: 500, currency: "EUR" }),
    ];
    expect(
      filterFlights(results, {
        airline: "north",
        stops: "nonstop",
        currency: "USD",
        minPrice: "90",
        maxPrice: "200",
      }).map((item) => item.source_result_index),
    ).toEqual([0]);
    expect(
      filterFlights(results, {
        airline: "",
        stops: "all",
        currency: "",
        minPrice: "90",
        maxPrice: "",
      }),
    ).toHaveLength(3);
  });

  it("filters and sorts hotels by rating, amenity, and quoted stay total", () => {
    const results = [
      hotel(0, { rating: 3.5, total_stay_price: 150 }),
      hotel(1, {
        rating: 4.8,
        amenities: ["Pool", "Wi-Fi"],
        total_stay_price: 300,
      }),
      hotel(2, { rating: null, amenities: ["Wi-Fi"], total_stay_price: 100 }),
    ];
    expect(
      filterHotels(results, {
        minRating: "4",
        amenity: "pool",
        priceBasis: "stay-total",
        currency: "USD",
        minPrice: "",
        maxPrice: "",
      }).map((item) => item.source_result_index),
    ).toEqual([1]);
    expect(
      sortHotels(results, "cheapest").map((item) => item.source_result_index),
    ).toEqual([2, 0, 1]);
    expect(sortHotels(results, "highest-rated")[0].source_result_index).toBe(1);
  });

  it("does not compare hotel nightly rates with full-stay totals", () => {
    const results = [
      hotel(0, { total_stay_price: 500, nightly_price: 100 }),
      hotel(1, { total_stay_price: null, nightly_price: 10 }),
      hotel(2, { total_stay_price: 250, nightly_price: 70 }),
    ];
    expect(
      sortHotels(results, "cheapest", "stay-total").map(
        (item) => item.source_result_index,
      ),
    ).toEqual([2, 0, 1]);
    expect(
      sortHotels(results, "cheapest", "nightly-rate").map(
        (item) => item.source_result_index,
      ),
    ).toEqual([1, 2, 0]);
  });
});

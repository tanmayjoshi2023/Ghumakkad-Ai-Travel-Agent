import type {
  NormalizedFlightResult,
  NormalizedHotelResult,
} from "@/lib/api/types";

export type FlightFilters = {
  airline: string;
  stops: "all" | "nonstop" | "with-stops";
  currency: string;
  minPrice: string;
  maxPrice: string;
};

export type HotelFilters = {
  minRating: string;
  amenity: string;
  priceBasis: "stay-total" | "nightly-rate";
  currency: string;
  minPrice: string;
  maxPrice: string;
};

function hotelPrice(
  hotel: NormalizedHotelResult,
  priceBasis: "stay-total" | "nightly-rate",
) {
  return priceBasis === "stay-total"
    ? hotel.total_stay_price
    : hotel.nightly_price;
}

function priceInRange(
  amount: number | string | null,
  currency: string | null,
  selectedCurrency: string,
  minPrice: string,
  maxPrice: string,
) {
  if ((minPrice || maxPrice) && !selectedCurrency) return true;
  if (selectedCurrency && currency !== selectedCurrency) return false;
  if (amount === null) return !minPrice && !maxPrice;
  const price = Number(amount);
  if (!Number.isFinite(price)) return false;
  return (
    (!minPrice || price >= Number(minPrice)) &&
    (!maxPrice || price <= Number(maxPrice))
  );
}

function priceSort(
  leftAmount: number | string | null,
  leftCurrency: string | null,
  rightAmount: number | string | null,
  rightCurrency: string | null,
) {
  if (leftAmount === null) return rightAmount === null ? 0 : 1;
  if (rightAmount === null) return -1;
  if (leftCurrency !== rightCurrency) {
    return (leftCurrency ?? "").localeCompare(rightCurrency ?? "");
  }
  return Number(leftAmount) - Number(rightAmount);
}

export function filterFlights(
  flights: NormalizedFlightResult[],
  filters: FlightFilters,
): NormalizedFlightResult[] {
  const airlineQuery = filters.airline.toLocaleLowerCase();
  return flights.filter((flight) => {
    if (
      airlineQuery &&
      !flight.airline?.toLocaleLowerCase().includes(airlineQuery)
    ) {
      return false;
    }
    if (filters.stops === "nonstop" && flight.stops !== 0) return false;
    if (
      filters.stops === "with-stops" &&
      (flight.stops === null || flight.stops === 0)
    ) {
      return false;
    }
    if (filters.currency && flight.currency !== filters.currency) return false;
    return priceInRange(
      flight.fare,
      flight.currency,
      filters.currency,
      filters.minPrice,
      filters.maxPrice,
    );
  });
}

export function sortFlights(
  flights: NormalizedFlightResult[],
  sortBy: "recommended" | "cheapest" | "fastest",
): NormalizedFlightResult[] {
  return [...flights].sort((left, right) => {
    if (sortBy === "fastest") {
      return (
        (left.duration_minutes ?? Number.MAX_SAFE_INTEGER) -
        (right.duration_minutes ?? Number.MAX_SAFE_INTEGER)
      );
    }
    if (sortBy === "cheapest") {
      return priceSort(left.fare, left.currency, right.fare, right.currency);
    }
    return left.source_result_index - right.source_result_index;
  });
}

export function filterHotels(
  hotels: NormalizedHotelResult[],
  filters: HotelFilters,
): NormalizedHotelResult[] {
  const amenityQuery = filters.amenity.trim().toLocaleLowerCase();
  return hotels.filter((hotel) => {
    if (
      filters.minRating &&
      (hotel.rating === null ||
        Number(hotel.rating) < Number(filters.minRating))
    ) {
      return false;
    }
    if (
      amenityQuery &&
      !hotel.amenities.some((amenity) =>
        amenity.toLocaleLowerCase().includes(amenityQuery),
      )
    ) {
      return false;
    }
    if (filters.currency && hotel.currency !== filters.currency) return false;
    const price = hotelPrice(hotel, filters.priceBasis);
    return priceInRange(
      price,
      hotel.currency,
      filters.currency,
      filters.minPrice,
      filters.maxPrice,
    );
  });
}

export function sortHotels(
  hotels: NormalizedHotelResult[],
  sortBy: "recommended" | "cheapest" | "highest-rated",
  priceBasis: "stay-total" | "nightly-rate" = "stay-total",
): NormalizedHotelResult[] {
  return [...hotels].sort((left, right) => {
    if (sortBy === "highest-rated") {
      return (
        (right.rating === null ? -1 : Number(right.rating)) -
        (left.rating === null ? -1 : Number(left.rating))
      );
    }
    if (sortBy === "cheapest") {
      return priceSort(
        hotelPrice(left, priceBasis),
        left.currency,
        hotelPrice(right, priceBasis),
        right.currency,
      );
    }
    return left.source_result_index - right.source_result_index;
  });
}

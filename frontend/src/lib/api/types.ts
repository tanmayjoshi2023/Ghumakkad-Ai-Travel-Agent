export type MessageResponse = {
  message: string;
};

export type AuthUser = {
  id: string;
  full_name: string;
  email: string;
  created_at: string;
};

export type Location = {
  id: string;
  label: string;
  country: string;
  country_code: string;
  state: string | null;
  district: string | null;
  city: string | null;
  locality: string | null;
  postal_code: string | null;
  latitude: string | number | null;
  longitude: string | number | null;
  source: string;
  coordinates_consented_at: string | null;
  created_at: string;
  updated_at: string;
};

export type Profile = {
  id: string;
  full_name: string;
  email: string;
  preferred_currency: string;
  resolved_currency?: string | null;
  currency_source?: string | null;
  currency_selection_required?: boolean;
  currency_overridden?: boolean;
  preferred_departure_airport?: string | null;
  country_code?: string | null;
  theme_preference?: "light" | "dark" | "system";
  locale: string;
  timezone_name: string;
  default_location: Location | null;
};

export type LocationSuggestion = {
  id: string;
  label: string;
  country: string;
  country_code: string;
  state: string | null;
  district: string | null;
  city: string | null;
  locality: string | null;
  postal_code: string | null;
  latitude: string | number;
  longitude: string | number;
  provider: string;
  attribution_url: string;
};

export type LocationSearchResponse = {
  results: LocationSuggestion[];
  attribution: string;
};

export type LocationCreate = {
  label: string;
  country: string;
  country_code: string;
  state?: string | null;
  district?: string | null;
  city?: string | null;
  locality?: string | null;
  postal_code?: string | null;
  latitude?: number;
  longitude?: number;
  source: "manual" | "geocoding" | "browser_geolocation";
  coordinates_storage_consent: boolean;
};

export type LocationUpdate = Omit<LocationCreate, "source">;

export type TripPlanRequest = {
  origin: string;
  destination: string;
  departure_date: string;
  return_date: string | null;
  trip_type: "one_way" | "round_trip";
  adults: number;
  children: number;
  rooms: number;
  travel_class: "economy" | "premium_economy" | "business" | "first";
  budget_amount: number | null;
  budget_currency: string;
  requested_categories: ("flights" | "hotels")[];
  travel_styles: (
    | "budget"
    | "luxury"
    | "family"
    | "solo"
    | "business"
    | "adventure"
    | "history"
    | "food"
  )[];
  additional_instructions: string;
};

export type SearchOutcome = {
  category: "flights" | "hotels";
  provider: "serpapi";
  status: "success" | "no_results" | "error";
  result_count: number;
  results: Record<string, unknown>[];
  error: string | null;
};

export type TripPlanResponse = {
  answer: string;
  search_outcomes: SearchOutcome[];
  generated_at: string;
};

export type NormalizedFlightSegment = {
  airline: string | null;
  flight_number: string | null;
  departure_airport_name: string | null;
  departure_airport_code: string | null;
  departure_time: string | null;
  arrival_airport_name: string | null;
  arrival_airport_code: string | null;
  arrival_time: string | null;
  duration_minutes: number | null;
};

export type NormalizedFlightResult = {
  kind: "flight";
  airline: string | null;
  airline_logo?: string | null;
  flight_number: string | null;
  departure_time: string | null;
  arrival_time: string | null;
  duration_minutes: number | null;
  stops: number | null;
  fare: number | string | null;
  currency: string | null;
  currency_source: "provider_result" | "search_request" | null;
  segments: NormalizedFlightSegment[];
  baggage_information: string[];
  booking_url: string | null;
  provider: string;
  observed_at: string | null;
  source_result_index: number;
};

export type NormalizedHotelResult = {
  kind: "hotel";
  name: string;
  address: string | null;
  rating: number | string | null;
  review_count: number | null;
  nightly_price: number | string | null;
  nightly_price_label: string | null;
  nightly_price_before_taxes: number | string | null;
  total_stay_price: number | string | null;
  total_stay_price_label: string | null;
  total_stay_price_before_taxes: number | string | null;
  currency: string | null;
  currency_source: "provider_result" | "search_request" | null;
  image_urls: string[];
  amenities: string[];
  cancellation_policy: string | null;
  free_cancellation: boolean | null;
  booking_url: string | null;
  latitude: number | string | null;
  longitude: number | string | null;
  provider: string;
  observed_at: string | null;
  source_result_index: number;
};

export type NormalizedTripSearchResult =
  NormalizedFlightResult | NormalizedHotelResult;

export type TripSearchAgent = {
  category: "flights" | "hotels";
  provider: string;
  status:
    "PENDING" | "RUNNING" | "COMPLETED" | "NO_RESULTS" | "FAILED" | "CANCELLED";
  result_count: number;
  results: Record<string, unknown>[];
  provider_request_data: Record<string, unknown>;
  normalized_results: NormalizedTripSearchResult[];
  answer: string | null;
  error_code: string | null;
  error_message: string | null;
  started_at: string | null;
  completed_at: string | null;
};

export type TripSearchExecution = {
  id: string;
  status:
    | "PENDING"
    | "VALIDATING"
    | "SEARCHING"
    | "COMPLETED"
    | "PARTIAL_SUCCESS"
    | "FAILED"
    | "CANCELLED";
  cancel_requested: boolean;
  error_code: string | null;
  created_at: string;
  started_at: string | null;
  completed_at: string | null;
  agents: TripSearchAgent[];
  comparison: TripSearchComparison | null;
};

export type TripSearchEvent = {
  event_type: string;
  payload: Record<string, unknown>;
};

export type CurrencyConversion = {
  original_amount: number | string;
  original_currency: string;
  converted_amount: number | string;
  target_currency: string;
  exchange_rate: number | string;
  provider: string;
  rate_date: string | null;
  fetched_at: string;
  converted_at: string;
  is_stale: boolean;
  is_estimated: boolean;
};

export type BudgetEstimateInput = {
  amount: number | string;
  currency: string;
};

export type TripBudgetAssumptions = {
  food_per_person_per_day: BudgetEstimateInput | null;
  local_transport_per_person_per_day: BudgetEstimateInput | null;
  activities_per_person_per_trip: BudgetEstimateInput | null;
  trip_days: number | null;
};

export type TripBudgetLineItem = {
  category:
    | "transport"
    | "accommodation"
    | "food"
    | "local_transport"
    | "activities"
    | "taxes_and_fees";
  status:
    | "quoted"
    | "estimated"
    | "included"
    | "not_supplied"
    | "not_selected"
    | "not_requested"
    | "not_calculable"
    | "conversion_unavailable";
  source_kind: "provider_quote" | "user_estimate" | "provider_component" | null;
  original_amount: number | string | null;
  original_currency: string | null;
  unit_amount: number | string | null;
  quantity: number | string | null;
  amount_in_target_currency: number | string | null;
  target_currency: string;
  price_basis: string | null;
  included_in_parent: boolean;
  conversion: CurrencyConversion | null;
  note: string | null;
};

export type TripBudgetSnapshot = {
  status: "complete" | "partial" | "unavailable";
  target_currency: string;
  line_items: TripBudgetLineItem[];
  traveler_count: number;
  trip_days: number | null;
  hotel_nights: number | null;
  known_subtotal: number | string | null;
  total_estimated_cost: number | string | null;
  per_person_estimated_cost: number | string | null;
  budget_amount: number | string | null;
  budget_currency: string;
  budget_amount_in_target_currency: number | string | null;
  budget_conversion: CurrencyConversion | null;
  budget_remaining: number | string | null;
  assumptions: string[];
  warnings: string[];
};

export type TripSearchComparison = {
  id: string;
  execution_id: string;
  selected_flight_result_index: number | null;
  selected_hotel_result_index: number | null;
  target_currency: string;
  budget_assumptions: TripBudgetAssumptions;
  budget_snapshot: TripBudgetSnapshot;
};

export type TripSearchComparisonUpdate = {
  selected_flight_result_index: number | null;
  selected_hotel_result_index: number | null;
  target_currency: string;
  budget_assumptions: TripBudgetAssumptions;
};

export type SavedTrip = {
  id: string;
  title: string;
  origin: string;
  destination: string;
  departure_date: string;
  return_date: string | null;
  trip_type: "one_way" | "round_trip";
  adults: number;
  children: number;
  rooms: number;
  budget_amount: number | string | null;
  budget_currency: string;
  destination_latitude: number | string | null;
  destination_longitude: number | string | null;
  status: string;
  created_at: string;
  updated_at: string;
};

export type SavedTripComparison = {
  id: string;
  saved_trip_id: string;
  source_execution_id: string | null;
  source_search_available: boolean;
  historical_snapshot: boolean;
  selected_flight_result_index: number | null;
  selected_hotel_result_index: number | null;
  flight_result: {
    normalized: NormalizedFlightResult;
    provider_result: Record<string, unknown>;
  } | null;
  hotel_result: {
    normalized: NormalizedHotelResult;
    provider_result: Record<string, unknown>;
  } | null;
  flight_context: Record<string, unknown>;
  hotel_context: Record<string, unknown>;
  request_data: Record<string, unknown>;
  target_currency: string;
  budget_assumptions: TripBudgetAssumptions;
  budget_snapshot: TripBudgetSnapshot;
  version: number;
  updated_at: string;
};

export type SavedTripDetail = {
  trip: SavedTrip;
  comparison: SavedTripComparison | null;
};

export type SavedTripComparisonUpdate = TripSearchComparisonUpdate & {
  execution_id: string;
  expected_version: number;
};

export type BusSearchResult = {
  operator: string | null;
  bus_type: string | null;
  air_conditioned: boolean | null;
  sleeper: boolean | null;
  departure_time: string | null;
  arrival_time: string | null;
  duration_minutes: number | null;
  boarding_location: string | null;
  dropping_location: string | null;
  fare: number | string | null;
  currency: string | null;
  seats_available: number | null;
  booking_url: string | null;
  provider: string;
};

export type BusSearchResponse = {
  status: "available" | "unavailable" | "error";
  provider: string | null;
  results: BusSearchResult[];
  message: string;
};

export type PlaceSearchRequest = {
  kind: "restaurant" | "attraction";
  latitude: number;
  longitude: number;
  radius_meters?: number;
  limit?: number;
};

export type PlaceResult = {
  kind: "restaurant" | "attraction";
  provider: "geoapify";
  provider_place_id: string | null;
  name: string;
  cuisine: string | null;
  address: string | null;
  latitude: number | string;
  longitude: number | string;
  rating: number | string | null;
  review_count: number | null;
  price_category: string | null;
  opening_hours: string | null;
  distance_meters: number | string | null;
  website: string | null;
  provider_categories: string[];
};

export type PlacesSearchResponse = {
  status: "available" | "unavailable" | "error";
  kind: "restaurant" | "attraction";
  provider: string | null;
  results: PlaceResult[];
  attribution_url: string | null;
  message: string;
};

export type ItineraryActivity = {
  id: string;
  position: number;
  kind: "activity" | "restaurant" | "attraction";
  title: string;
  description: string;
  place_id: string | null;
  source: "provider_verified" | "ai_suggestion" | "user_added";
  suggested_time: string | null;
  address?: string | null;
  opening_hours?: string | null;
  opening_hours_note?: string | null;
};

export type ItineraryDay = {
  date: string;
  activities: ItineraryActivity[];
  estimated_cost: number | string | null;
  currency: string | null;
};

export type SavedItinerary = {
  id: string;
  trip_id: string;
  title: string;
  status: string;
  version: number;
  itinerary_data: {
    days: ItineraryDay[];
    discovery: {
      provider: string;
      attribution_url: string | null;
      restaurant_status: string;
      attraction_status: string;
      restaurants: PlaceResult[];
      attractions: PlaceResult[];
    };
    budget: TripBudgetSnapshot;
    estimated_overall_cost: number | string | null;
    overall_cost_status: string;
    target_currency: string;
    selected_options: Record<string, unknown>;
    assumptions: string[];
  };
  created_at: string;
  updated_at: string;
};

export type SearchHistory = {
  id: string;
  provider: string;
  category: string;
  status: string;
  result_count: number;
  created_at: string;
};

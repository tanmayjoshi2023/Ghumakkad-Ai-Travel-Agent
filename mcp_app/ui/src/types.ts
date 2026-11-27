export interface FlightSegment {
  airline: string | null;
  flight_number: string | null;
  departure_airport: string | null;
  departure_time: string | null;
  arrival_airport: string | null;
  arrival_time: string | null;
  duration_minutes: number | null;
}

export interface NormalizedFlight {
  kind: "flight";
  provider: string;
  source_result_index: number;
  airline: string | null;
  airline_logo?: string | null;
  flight_number: string | null;
  departure_time: string | null;
  arrival_time: string | null;
  duration_minutes: number | null;
  stops: number | null;
  fare: string | number | null;
  currency: string | null;
  currency_source: string | null;
  price_basis?: string;
  booking_link?: string | null;
  booking_url?: string | null;
  segments: FlightSegment[];
}

export interface NormalizedHotel {
  kind: "hotel";
  provider: string;
  source_result_index: number;
  name: string | null;
  address?: string | null;
  rating: string | number | null;
  reviews_count?: number | null;
  review_count?: number | null;
  hotel_class: string | null;
  nightly_rate?: string | number | null;
  nightly_price?: string | number | null;
  nightly_price_label?: string | null;
  total_rate?: string | number | null;
  total_stay_price?: string | number | null;
  total_stay_price_label?: string | null;
  currency: string | null;
  currency_source: string | null;
  price_basis?: string;
  booking_link?: string | null;
  booking_url?: string | null;
  amenities: string[];
}

export interface BudgetLineItem {
  category: string;
  status: string;
  source_kind: string | null;
  original_amount: string | number | null;
  original_currency: string | null;
  amount_in_target_currency: string | number | null;
  target_currency: string;
  price_basis: string | null;
  included_in_parent?: boolean;
  note: string | null;
}

export interface BudgetSnapshot {
  status: "complete" | "partial" | "unavailable" | string;
  target_currency: string;
  line_items: BudgetLineItem[];
  traveler_count: number;
  trip_days: number | null;
  hotel_nights: number | null;
  known_subtotal: string | number | null;
  total_estimated_cost: string | number | null;
  per_person_estimated_cost: string | number | null;
  warnings: string[];
}

export interface BudgetAssumptions {
  food_per_person_per_day: number | null;
  local_transport_per_person_per_day: number | null;
  activities_per_person_per_trip: number | null;
  trip_days: number | null;
}

export interface TripSearchParams {
  origin: string;
  destination: string;
  origin_airport?: string | null;
  destination_airport?: string | null;
  departure_date: string;
  return_date?: string | null;
  adults: number;
  children: number;
  rooms: number;
  currency: string;
  hotel_class?: string | null;
}

export interface PlaceResult {
  kind: "restaurant" | "attraction";
  provider: string;
  provider_place_id: string | null;
  name: string;
  cuisine: string | null;
  address: string | null;
  latitude: string | number;
  longitude: string | number;
  rating: string | number | null;
  price_category: string | null;
  opening_hours: string | null;
  website: string | null;
}

export interface SavedTripRecord {
  id: string;
  title: string;
  created_at: string;
  params: TripSearchParams;
  selected_flight_index: number | null;
  selected_hotel_index: number | null;
  flights: NormalizedFlight[];
  hotels: NormalizedHotel[];
  budget: BudgetSnapshot | null;
  assumptions: BudgetAssumptions;
  notes?: string;
}

export interface IntegrationStatus {
  gemini: boolean;
  serpapi: boolean;
  geoapify: boolean;
  database: boolean;
}

export interface TravelStudioPayload {
  view?: "studio" | "search" | "saved";
  params?: Partial<TripSearchParams>;
  flights?: NormalizedFlight[];
  hotels?: NormalizedHotel[];
  flight_status?: string;
  flight_message?: string | null;
  hotel_status?: string;
  hotel_message?: string | null;
  selected_flight_index?: number | null;
  selected_hotel_index?: number | null;
  budget?: BudgetSnapshot | null;
  assumptions?: BudgetAssumptions;
  saved_trips?: SavedTripRecord[];
  places?: {
    status: string;
    message: string;
    attribution_url?: string | null;
    results: PlaceResult[];
  } | null;
  itinerary?: {
    title?: string;
    days?: Array<{
      date?: string;
      estimated_cost?: string | null;
      currency?: string | null;
      activities?: Array<{
        suggested_time?: string | null;
        title: string;
        kind?: string;
        description?: string;
        source?: string;
      }>;
    }>;
    message?: string;
  } | null;
  integrations?: IntegrationStatus;
  error?: string | null;
}

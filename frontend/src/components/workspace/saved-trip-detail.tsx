"use client";

import Link from "next/link";
import { useCallback, useEffect, useRef, useState } from "react";
import { useParams } from "next/navigation";
import {
  ArrowDown,
  ArrowLeft,
  ArrowUp,
  Bus,
  Download,
  MapPin,
  Pencil,
  Plane,
  Plus,
  RefreshCw,
  Save,
  Trash2,
  WandSparkles,
} from "lucide-react";
import { ErrorState, LoadingState } from "@/components/common/page-state";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { ApiError, api } from "@/lib/api/client";
import { platformApi, StreamUnsupportedError } from "@/lib/api/platform";
import { formatMoney } from "@/lib/currency";
import { buildGoogleMapsUrl } from "@/lib/maps";
import type {
  BusSearchResponse,
  ItineraryActivity,
  ItineraryDay,
  PlacesSearchResponse,
  SavedItinerary,
  SavedTripDetail,
} from "@/lib/api/types";

function amount(value: number | string | null, currency: string) {
  if (value === null) return "Not available";
  return formatMoney(value, currency);
}

export function SavedTripDetail() {
  const { tripId } = useParams<{ tripId: string }>();
  const [detail, setDetail] = useState<SavedTripDetail | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [busSearch, setBusSearch] = useState<BusSearchResponse | null>(null);
  const [places, setPlaces] = useState<PlacesSearchResponse[]>([]);
  const [discoveryError, setDiscoveryError] = useState<string | null>(null);
  const [searching, setSearching] = useState(false);
  const [itineraries, setItineraries] = useState<SavedItinerary[]>([]);
  const [selectedItineraryId, setSelectedItineraryId] = useState<string | null>(
    null,
  );
  const [itineraryError, setItineraryError] = useState<string | null>(null);
  const [itineraryBusy, setItineraryBusy] = useState(false);
  const [itineraryStage, setItineraryStage] = useState<string | null>(null);
  const itineraryAbortRef = useRef<AbortController | null>(null);
  const [editingDays, setEditingDays] = useState<ItineraryDay[] | null>(null);
  const [newActivityTitle, setNewActivityTitle] = useState("");

  const fetchSavedData = useCallback(
    async (signal?: AbortSignal) => {
      const saved = await api.getSavedTrip(tripId, signal);
      let savedItineraries: SavedItinerary[] = [];
      let listError: string | null = null;
      try {
        savedItineraries = await api.listItineraries(tripId, signal);
      } catch (requestError) {
        listError =
          requestError instanceof Error
            ? requestError.message
            : "Saved itineraries could not be loaded.";
      }
      return { saved, savedItineraries, listError };
    },
    [tripId],
  );

  useEffect(() => {
    const controller = new AbortController();
    fetchSavedData(controller.signal)
      .then(({ saved, savedItineraries, listError }) => {
        if (controller.signal.aborted) return;
        setDetail(saved);
        setItineraries(savedItineraries);
        setSelectedItineraryId(savedItineraries[0]?.id ?? null);
        setItineraryError(listError);
      })
      .catch((requestError: unknown) => {
        if (!controller.signal.aborted) {
          setError(
            requestError instanceof Error
              ? requestError.message
              : "This saved trip could not be loaded.",
          );
        }
      })
      .finally(() => {
        if (!controller.signal.aborted) setLoading(false);
      });
    return () => controller.abort();
  }, [fetchSavedData]);

  function refresh() {
    setLoading(true);
    setError(null);
    fetchSavedData()
      .then(({ saved, savedItineraries, listError }) => {
        setDetail(saved);
        setItineraries(savedItineraries);
        setSelectedItineraryId(savedItineraries[0]?.id ?? null);
        setItineraryError(listError);
      })
      .catch((requestError: unknown) => {
        setError(
          requestError instanceof Error
            ? requestError.message
            : "This saved trip could not be loaded.",
        );
      })
      .finally(() => setLoading(false));
  }

  async function searchProviders() {
    if (!detail) return;
    setSearching(true);
    setDiscoveryError(null);
    try {
      const hasCoords =
        detail.trip.destination_latitude !== null &&
        detail.trip.destination_longitude !== null;
      const coordinates = hasCoords
        ? {
            latitude: Number(detail.trip.destination_latitude),
            longitude: Number(detail.trip.destination_longitude),
            radius_meters: 5000,
            limit: 12,
          }
        : null;

      const [buses, ...placeResults] = await Promise.all([
        api.searchTripBuses(detail.trip.id),
        ...(coordinates
          ? [
              api.searchTripPlaces(detail.trip.id, {
                ...coordinates,
                kind: "restaurant",
              }),
              api.searchTripPlaces(detail.trip.id, {
                ...coordinates,
                kind: "attraction",
              }),
            ]
          : []),
      ]);
      setBusSearch(buses);
      if (!hasCoords) {
        setDiscoveryError(
          "Place discovery needs the destination coordinates selected when saving this trip.",
        );
        setPlaces([]);
        return;
      }
      setPlaces(placeResults);
    } catch (requestError) {
      setDiscoveryError(
        requestError instanceof Error
          ? requestError.message
          : "Provider discovery could not be completed.",
      );
    } finally {
      setSearching(false);
    }
  }

  if (loading) {
    return (
      <div className="section-wrap py-8">
        <LoadingState label="Restoring your saved trip" />
      </div>
    );
  }
  if (error || !detail) {
    return (
      <div className="section-wrap py-10">
        <ErrorState
          message={error ?? "This saved trip is unavailable."}
          onRetry={refresh}
        />
      </div>
    );
  }

  const { trip, comparison } = detail;
  const snapshot = comparison?.budget_snapshot;
  const selectedItinerary =
    itineraries.find((item) => item.id === selectedItineraryId) ?? null;
  const visibleDays =
    editingDays ?? selectedItinerary?.itinerary_data.days ?? [];

  async function generateItinerary() {
    if (!detail) return;
    itineraryAbortRef.current?.abort();
    const controller = new AbortController();
    itineraryAbortRef.current = controller;

    setItineraryBusy(true);
    setItineraryError(null);
    setItineraryStage("Finding verified local restaurants and attractions...");
    let receivedCompleted = false;

    try {
      let useSyncFallback = false;
      try {
        await platformApi.streamGenerateItinerary(
          detail.trip.id,
          {},
          {
            signal: controller.signal,
            onEvent: (event) => {
              if (controller.signal.aborted) return;
              if (event.type === "discovery.ready") {
                setItineraryStage(
                  `Found ${event.data.restaurants} restaurants & ${event.data.attractions} attractions — drafting itinerary...`,
                );
              } else if (event.type === "ai.generating") {
                setItineraryStage(
                  `Generating day-by-day schedule from ${event.data.verified_candidates} verified candidates...`,
                );
              } else if (event.type === "itinerary.completed") {
                receivedCompleted = true;
                const generated = event.data.itinerary;
                setItineraries((current) => [generated, ...current]);
                setSelectedItineraryId(generated.id);
                setEditingDays(null);
                setItineraryStage(null);
              } else if (event.type === "itinerary.failed") {
                setItineraryError(event.data.message);
                setItineraryStage(null);
              }
            },
          },
        );
      } catch (streamErr) {
        if (controller.signal.aborted) return;
        if (streamErr instanceof StreamUnsupportedError) {
          useSyncFallback = true;
        } else {
          throw streamErr;
        }
      }

      if (useSyncFallback && !receivedCompleted && !controller.signal.aborted) {
        const generated = await api.generateItinerary(detail.trip.id, {});
        if (controller.signal.aborted) return;
        setItineraries((current) => [generated, ...current]);
        setSelectedItineraryId(generated.id);
        setEditingDays(null);
      }
    } catch (requestError) {
      if (controller.signal.aborted) return;
      if (requestError instanceof ApiError && requestError.status === 401) {
        setItineraryError("Your session expired. Sign in again.");
      } else {
        setItineraryError(
          requestError instanceof Error
            ? requestError.message
            : "The itinerary could not be generated.",
        );
      }
    } finally {
      if (
        !controller.signal.aborted &&
        itineraryAbortRef.current === controller
      ) {
        setItineraryBusy(false);
        setItineraryStage(null);
      }
    }
  }

  async function generateVerifiedItinerary() {
    if (!detail) return;
    setItineraryBusy(true);
    setItineraryError(null);
    try {
      const saved = await platformApi.generateVerifiedPlacesItinerary(
        detail.trip.id,
      );
      setItineraries((current) => [saved, ...current]);
      setSelectedItineraryId(saved.id);
      setEditingDays(null);
    } catch (requestError) {
      setItineraryError(
        requestError instanceof Error
          ? requestError.message
          : "Could not save itinerary from verified places.",
      );
    } finally {
      setItineraryBusy(false);
    }
  }

  async function deleteSelectedItinerary() {
    if (!detail || !selectedItinerary) return;
    setItineraryBusy(true);
    setItineraryError(null);
    try {
      await platformApi.deleteItinerary(detail.trip.id, selectedItinerary.id);
      const next = itineraries.filter((i) => i.id !== selectedItinerary.id);
      setItineraries(next);
      setSelectedItineraryId(next[0]?.id ?? null);
      setEditingDays(null);
    } catch (requestError) {
      setItineraryError(
        requestError instanceof Error
          ? requestError.message
          : "The itinerary could not be deleted.",
      );
    } finally {
      setItineraryBusy(false);
    }
  }

  async function saveItinerary() {
    if (!detail || !selectedItinerary || !editingDays) return;
    setItineraryBusy(true);
    setItineraryError(null);
    try {
      const updated = await api.updateItinerary(
        detail.trip.id,
        selectedItinerary.id,
        {
          expected_version: selectedItinerary.version,
          days: editingDays,
        },
      );
      setItineraries((current) =>
        current.map((item) => (item.id === updated.id ? updated : item)),
      );
      setEditingDays(null);
    } catch (requestError) {
      setItineraryError(
        requestError instanceof Error
          ? requestError.message
          : "The itinerary changes could not be saved.",
      );
    } finally {
      setItineraryBusy(false);
    }
  }

  async function regenerateDay(dayIndex: number) {
    if (!detail || !selectedItinerary) return;
    setItineraryBusy(true);
    setItineraryError(null);
    try {
      const updated = await api.regenerateItineraryDay(
        detail.trip.id,
        selectedItinerary.id,
        dayIndex,
        selectedItinerary.version,
      );
      setItineraries((current) =>
        current.map((item) => (item.id === updated.id ? updated : item)),
      );
      setEditingDays(null);
    } catch (requestError) {
      setItineraryError(
        requestError instanceof Error
          ? requestError.message
          : "This day could not be regenerated.",
      );
    } finally {
      setItineraryBusy(false);
    }
  }

  async function exportItinerary() {
    if (!detail || !selectedItinerary) return;
    setItineraryError(null);
    try {
      const file = await api.downloadItineraryPdf(
        detail.trip.id,
        selectedItinerary.id,
      );
      const url = URL.createObjectURL(file);
      const anchor = document.createElement("a");
      anchor.href = url;
      anchor.download = `itinerary-${selectedItinerary.id}.pdf`;
      anchor.click();
      URL.revokeObjectURL(url);
    } catch (requestError) {
      setItineraryError(
        requestError instanceof Error
          ? requestError.message
          : "The PDF could not be downloaded.",
      );
    }
  }

  function updateActivity(
    dayIndex: number,
    activityId: string,
    update: Partial<ItineraryActivity>,
  ) {
    setEditingDays(
      (current) =>
        current?.map((day, index) =>
          index === dayIndex
            ? {
                ...day,
                activities: day.activities.map((activity) =>
                  activity.id === activityId
                    ? { ...activity, ...update }
                    : activity,
                ),
              }
            : day,
        ) ?? null,
    );
  }

  function moveActivity(
    dayIndex: number,
    activityIndex: number,
    direction: -1 | 1,
  ) {
    setEditingDays(
      (current) =>
        current?.map((day, index) => {
          if (index !== dayIndex) return day;
          const destination = activityIndex + direction;
          if (destination < 0 || destination >= day.activities.length)
            return day;
          const activities = [...day.activities];
          [activities[activityIndex], activities[destination]] = [
            activities[destination],
            activities[activityIndex],
          ];
          return {
            ...day,
            activities: activities.map((activity, position) => ({
              ...activity,
              position,
            })),
          };
        }) ?? null,
    );
  }

  function addActivity(dayIndex: number) {
    const title = newActivityTitle.trim();
    if (!title) return;
    setEditingDays(
      (current) =>
        current?.map((day, index) =>
          index === dayIndex
            ? {
                ...day,
                activities: [
                  ...day.activities,
                  {
                    id: crypto.randomUUID(),
                    position: day.activities.length,
                    kind: "activity",
                    title,
                    description: "",
                    place_id: null,
                    source: "user_added",
                    suggested_time: null,
                  },
                ],
              }
            : day,
        ) ?? null,
    );
    setNewActivityTitle("");
  }

  return (
    <main className="section-wrap max-w-[1100px] py-8 sm:py-10">
      <Link
        href="/dashboard#saved-trips"
        className="text-muted-foreground hover:text-foreground inline-flex items-center gap-2 text-sm"
      >
        <ArrowLeft aria-hidden className="size-4" />
        Saved trips
      </Link>
      <header className="border-border bg-card/60 mt-5 rounded-3xl border p-6 sm:p-8">
        <p className="text-primary text-xs font-semibold tracking-[0.16em]">
          SAVED TRIP
        </p>
        <h1 className="mt-2 text-3xl font-semibold tracking-tight">
          {trip.title}
        </h1>
        <p className="text-muted-foreground mt-3 flex flex-wrap items-center gap-2 text-sm">
          <MapPin aria-hidden className="size-4" />
          {trip.origin} <span className="text-primary">→</span>{" "}
          {trip.destination}
          <span>·</span>
          {trip.departure_date}
          {trip.return_date ? ` – ${trip.return_date}` : " · One way"}
        </p>
        <p className="text-muted-foreground mt-2 text-sm">
          {trip.adults + trip.children} traveller
          {trip.adults + trip.children === 1 ? "" : "s"} · {trip.rooms} room
          {trip.rooms === 1 ? "" : "s"}
        </p>
      </header>

      <div className="mt-6 grid gap-5 lg:grid-cols-2">
        <section className="border-border bg-card/50 rounded-2xl border p-5">
          <div className="flex items-center gap-2">
            <Plane aria-hidden className="text-primary size-4" />
            <h2 className="font-semibold">Selected transport</h2>
          </div>
          {comparison?.flight_result ? (
            <div className="mt-4">
              <p className="font-medium">
                {comparison.flight_result.normalized.airline ?? "Flight option"}
              </p>
              <p className="text-muted-foreground mt-1 text-sm">
                {comparison.flight_result.normalized.departure_time ??
                  "Time unavailable"}
                {" → "}
                {comparison.flight_result.normalized.arrival_time ??
                  "Time unavailable"}
                {" · "}
                {comparison.flight_result.normalized.fare === null
                  ? "Fare unavailable"
                  : amount(
                      comparison.flight_result.normalized.fare,
                      comparison.flight_result.normalized.currency ?? "XXX",
                    )}
              </p>
              {comparison.flight_result.normalized.booking_url ? (
                <a
                  href={comparison.flight_result.normalized.booking_url}
                  target="_blank"
                  rel="noreferrer"
                  className="text-primary mt-2 inline-block text-xs underline"
                >
                  Open provider link
                </a>
              ) : null}
            </div>
          ) : (
            <p className="text-muted-foreground mt-3 text-sm">
              No flight selection was saved.
            </p>
          )}
        </section>

        <section className="border-border bg-card/50 rounded-2xl border p-5">
          <div className="flex items-center gap-2">
            <MapPin aria-hidden className="text-primary size-4" />
            <h2 className="font-semibold">Selected stay</h2>
          </div>
          {comparison?.hotel_result ? (
            <div className="mt-4">
              <p className="font-medium">
                {comparison.hotel_result.normalized.name}
              </p>
              <p className="text-muted-foreground mt-1 text-sm">
                {comparison.hotel_result.normalized.address ??
                  "Address unavailable"}
                {" · "}
                {comparison.hotel_result.normalized.total_stay_price === null
                  ? "Stay price unavailable"
                  : amount(
                      comparison.hotel_result.normalized.total_stay_price,
                      comparison.hotel_result.normalized.currency ?? "XXX",
                    )}
              </p>
              {comparison.hotel_result.normalized.booking_url ? (
                <a
                  href={comparison.hotel_result.normalized.booking_url}
                  target="_blank"
                  rel="noreferrer"
                  className="text-primary mt-2 inline-block text-xs underline"
                >
                  Open provider link
                </a>
              ) : null}
            </div>
          ) : (
            <p className="text-muted-foreground mt-3 text-sm">
              No hotel selection was saved.
            </p>
          )}
          {comparison?.historical_snapshot ? (
            <p className="text-warning mt-3 text-xs">
              The source search is no longer available. This saved snapshot is
              historical.
            </p>
          ) : null}
        </section>
      </div>

      <section className="border-border bg-card/50 mt-5 rounded-2xl border p-5">
        <h2 className="font-semibold">Saved budget snapshot</h2>
        {snapshot ? (
          <>
            <div className="mt-4 grid gap-3 sm:grid-cols-3">
              <p className="text-sm">
                <span className="text-muted-foreground block text-xs">
                  Estimated total
                </span>
                <strong>
                  {amount(
                    snapshot.total_estimated_cost,
                    snapshot.target_currency,
                  )}
                </strong>
              </p>
              <p className="text-sm">
                <span className="text-muted-foreground block text-xs">
                  Per person
                </span>
                <strong>
                  {amount(
                    snapshot.per_person_estimated_cost,
                    snapshot.target_currency,
                  )}
                </strong>
              </p>
              <p className="text-sm">
                <span className="text-muted-foreground block text-xs">
                  Budget remaining
                </span>
                <strong>
                  {amount(snapshot.budget_remaining, snapshot.target_currency)}
                </strong>
              </p>
            </div>
            <ul className="border-border mt-4 divide-y border-t">
              {snapshot.line_items.map((line) => (
                <li
                  key={`${line.category}-${line.price_basis ?? line.status}`}
                  className="flex justify-between gap-4 py-3 text-sm"
                >
                  <span>
                    <span className="block capitalize">
                      {line.category.replaceAll("_", " ")}
                    </span>
                    <span className="text-muted-foreground text-xs">
                      {line.note ??
                        line.price_basis ??
                        line.status.replaceAll("_", " ")}
                    </span>
                  </span>
                  <span className="text-right">
                    {line.amount_in_target_currency === null
                      ? line.original_amount === null
                        ? "Not provided"
                        : amount(
                            line.original_amount,
                            line.original_currency ?? "N/A",
                          )
                      : amount(
                          line.amount_in_target_currency,
                          snapshot.target_currency,
                        )}
                    <span className="text-muted-foreground block text-xs">
                      {line.status.replaceAll("_", " ")}
                    </span>
                  </span>
                </li>
              ))}
            </ul>
            {snapshot.warnings.map((warning) => (
              <p key={warning} className="text-warning mt-2 text-xs">
                {warning}
              </p>
            ))}
          </>
        ) : (
          <p className="text-muted-foreground mt-2 text-sm">
            No option or budget snapshot was saved with this trip.
          </p>
        )}
      </section>

      <section className="border-border bg-card/50 mt-5 rounded-2xl border p-5">
        <div className="flex flex-wrap items-center justify-between gap-4">
          <div>
            <h2 className="font-semibold">Live discovery</h2>
            <p className="text-muted-foreground mt-1 text-sm">
              Restaurant and attraction details come from Geoapify when
              available.
            </p>
          </div>
          <Button
            type="button"
            onClick={() => void searchProviders()}
            disabled={searching}
          >
            {searching ? (
              <RefreshCw aria-hidden className="size-4 animate-spin" />
            ) : (
              <Bus aria-hidden className="size-4" />
            )}
            {searching ? "Searching…" : "Search buses and places"}
          </Button>
        </div>
        {discoveryError ? (
          <p role="alert" className="text-warning mt-4 text-sm">
            {discoveryError}
          </p>
        ) : null}
        {busSearch ? (
          <p className="text-muted-foreground mt-4 text-sm">
            {busSearch.message}
          </p>
        ) : null}
        {places.map((group) => (
          <div key={group.kind} className="mt-5">
            <div className="flex items-center justify-between gap-3">
              <h3 className="font-medium capitalize">{group.kind}s</h3>
              <span className="text-muted-foreground text-xs">
                {group.provider ?? "No provider"}
              </span>
            </div>
            <p className="text-muted-foreground mt-1 text-xs">
              {group.message}
            </p>
            {group.results.length ? (
              <div className="mt-3 grid gap-3 sm:grid-cols-2">
                {group.results.map((place, index) => {
                  const mapsUrl = buildGoogleMapsUrl({
                    latitude: place.latitude,
                    longitude: place.longitude,
                    name: place.name,
                    address: place.address,
                  });
                  return (
                    <article
                      key={place.provider_place_id ?? `${place.name}-${index}`}
                      className="border-border rounded-xl border p-4"
                    >
                      <p className="font-medium">{place.name}</p>
                      <p className="text-muted-foreground mt-1 text-xs">
                        {place.address ?? "Address unavailable"}
                      </p>
                      <p className="text-muted-foreground mt-2 text-xs">
                        {place.kind === "restaurant" && place.cuisine
                          ? `Cuisine: ${place.cuisine} · `
                          : ""}
                        {place.rating !== null
                          ? `Rating: ${place.rating}${place.review_count ? ` (${place.review_count})` : ""}`
                          : "Rating Unavailable"}
                        {place.price_category
                          ? ` · Price: ${place.price_category}`
                          : ""}
                      </p>
                      {place.opening_hours ? (
                        <p className="text-muted-foreground mt-2 text-xs">
                          Hours: {place.opening_hours}
                        </p>
                      ) : null}
                      <div className="mt-3 flex flex-wrap gap-2">
                        {mapsUrl ? (
                          <a
                            href={mapsUrl}
                            target="_blank"
                            rel="noreferrer"
                            className="border-border bg-secondary hover:bg-secondary/80 rounded-lg border px-2.5 py-1 text-xs font-medium"
                          >
                            Open in Maps
                          </a>
                        ) : null}
                        {place.website ? (
                          <a
                            href={place.website}
                            target="_blank"
                            rel="noreferrer"
                            className="text-primary border-border rounded-lg border px-2.5 py-1 text-xs font-medium underline"
                          >
                            Visit Website
                          </a>
                        ) : (
                          <span className="border-border text-muted-foreground cursor-not-allowed rounded-lg border px-2.5 py-1 text-xs">
                            Booking Link Unavailable
                          </span>
                        )}
                      </div>
                    </article>
                  );
                })}
              </div>
            ) : null}
            {group.attribution_url ? (
              <a
                href={group.attribution_url}
                target="_blank"
                rel="noreferrer"
                className="text-primary mt-3 inline-block text-xs underline"
              >
                Geoapify attribution
              </a>
            ) : null}
          </div>
        ))}
      </section>

      <section className="border-border bg-card/50 mt-5 rounded-2xl border p-5">
        <div className="flex flex-wrap items-center justify-between gap-4">
          <div>
            <h2 className="font-semibold">Saved itinerary</h2>
            <p className="text-muted-foreground mt-1 text-sm">
              AI suggestions are distinct from Geoapify-verified place data. No
              bookings are made.
            </p>
            {itineraryStage ? (
              <p
                aria-live="polite"
                className="text-primary mt-2 flex items-center gap-2 text-xs font-medium"
              >
                <RefreshCw aria-hidden className="size-3.5 animate-spin" />
                {itineraryStage}
              </p>
            ) : null}
          </div>
          <div className="flex flex-wrap gap-2">
            <Button
              type="button"
              onClick={() => void generateItinerary()}
              disabled={
                itineraryBusy ||
                detail.trip.destination_latitude === null ||
                detail.trip.destination_longitude === null
              }
            >
              {itineraryBusy ? (
                <RefreshCw aria-hidden className="size-4 animate-spin" />
              ) : (
                <WandSparkles aria-hidden className="size-4" />
              )}
              {itineraries.length ? "Generate another" : "Generate itinerary"}
            </Button>
            {itineraryBusy ? (
              <Button
                type="button"
                variant="outline"
                onClick={() => {
                  itineraryAbortRef.current?.abort();
                  itineraryAbortRef.current = null;
                  setItineraryBusy(false);
                  setItineraryStage(null);
                }}
              >
                Cancel
              </Button>
            ) : null}
            <Button
              type="button"
              variant="outline"
              onClick={() => void generateVerifiedItinerary()}
              disabled={
                itineraryBusy ||
                detail.trip.destination_latitude === null ||
                detail.trip.destination_longitude === null
              }
            >
              <Save aria-hidden className="size-4" />
              Save from verified places
            </Button>
            {selectedItinerary ? (
              <>
                <Button
                  type="button"
                  variant="outline"
                  onClick={() =>
                    setEditingDays(
                      selectedItinerary.itinerary_data.days.map((day) => ({
                        ...day,
                        activities: day.activities.map((activity) => ({
                          ...activity,
                        })),
                      })),
                    )
                  }
                  disabled={itineraryBusy || editingDays !== null}
                >
                  <Pencil aria-hidden className="size-4" />
                  Edit
                </Button>
                <Button
                  type="button"
                  variant="outline"
                  onClick={() => void exportItinerary()}
                  disabled={itineraryBusy}
                >
                  <Download aria-hidden className="size-4" />
                  PDF
                </Button>
                <Button
                  type="button"
                  variant="outline"
                  onClick={() => void deleteSelectedItinerary()}
                  disabled={itineraryBusy}
                >
                  <Trash2 aria-hidden className="size-4" />
                  Delete
                </Button>
              </>
            ) : null}
          </div>
        </div>
        {detail.trip.destination_latitude === null ||
        detail.trip.destination_longitude === null ? (
          <p className="text-warning mt-3 text-xs">
            This trip has no saved destination coordinates. Start a new planner
            search and select a destination suggestion to enable discovery and
            itinerary generation.
          </p>
        ) : null}
        {itineraryError ? (
          <p role="alert" className="text-warning mt-4 text-sm">
            {itineraryError}
          </p>
        ) : null}
        {itineraries.length ? (
          <label className="text-muted-foreground mt-4 block text-xs">
            Choose a saved itinerary
            <select
              aria-label="Choose a saved itinerary"
              className="field-shell mt-1 h-10 w-full sm:max-w-sm"
              value={selectedItineraryId ?? ""}
              onChange={(event) => {
                setSelectedItineraryId(event.target.value);
                setEditingDays(null);
                setItineraryError(null);
              }}
            >
              {itineraries.map((item) => (
                <option key={item.id} value={item.id}>
                  {item.title} · version {item.version}
                </option>
              ))}
            </select>
          </label>
        ) : null}
        {selectedItinerary ? (
          <>
            <div className="border-border mt-5 flex flex-wrap items-center justify-between gap-3 border-t pt-4 text-sm">
              <span>
                <span className="text-muted-foreground">
                  Overall known/estimated cost:{" "}
                </span>
                <strong>
                  {amount(
                    selectedItinerary.itinerary_data.estimated_overall_cost,
                    selectedItinerary.itinerary_data.target_currency,
                  )}{" "}
                  {selectedItinerary.itinerary_data.target_currency}
                </strong>
                <span className="text-muted-foreground ml-2 text-xs">
                  (
                  {(
                    selectedItinerary.itinerary_data.overall_cost_status ??
                    "unavailable"
                  ).replaceAll("_", " ")}
                  )
                </span>
              </span>
              {editingDays ? (
                <div className="flex gap-2">
                  <Button
                    type="button"
                    variant="outline"
                    onClick={() => setEditingDays(null)}
                    disabled={itineraryBusy}
                  >
                    Cancel
                  </Button>
                  <Button
                    type="button"
                    onClick={() => void saveItinerary()}
                    disabled={itineraryBusy}
                  >
                    <Save aria-hidden className="size-4" />
                    Save changes
                  </Button>
                </div>
              ) : null}
            </div>
            <div className="mt-4 space-y-4">
              {visibleDays.map((day, dayIndex) => (
                <article
                  key={day.date}
                  className="border-border bg-background/40 rounded-xl border p-4"
                >
                  <div className="flex flex-wrap items-center justify-between gap-3">
                    <div>
                      <h3 className="font-medium">
                        Day {dayIndex + 1} ·{" "}
                        {new Intl.DateTimeFormat(undefined, {
                          dateStyle: "long",
                        }).format(new Date(`${day.date}T00:00:00`))}
                      </h3>
                      <p className="text-muted-foreground mt-1 text-xs">
                        Daily known estimate:{" "}
                        {amount(day.estimated_cost, day.currency ?? "N/A")}{" "}
                        {day.currency ?? ""}
                      </p>
                    </div>
                    {editingDays ? (
                      <Button
                        type="button"
                        variant="outline"
                        size="sm"
                        onClick={() => void regenerateDay(dayIndex)}
                        disabled={itineraryBusy}
                      >
                        <WandSparkles aria-hidden className="size-4" />
                        Regenerate day
                      </Button>
                    ) : null}
                  </div>
                  <ol className="mt-3 space-y-3">
                    {day.activities.map((activity, activityIndex) => (
                      <li
                        key={activity.id}
                        className="border-border flex flex-wrap items-start gap-3 border-t pt-3"
                      >
                        <div className="min-w-0 flex-1">
                          {editingDays ? (
                            <>
                              <Input
                                aria-label={`Activity title on day ${dayIndex + 1}`}
                                className="field-shell h-9"
                                value={activity.title}
                                onChange={(event) =>
                                  updateActivity(dayIndex, activity.id, {
                                    title: event.target.value,
                                  })
                                }
                              />
                              <Input
                                aria-label={`Activity details on day ${dayIndex + 1}`}
                                className="field-shell mt-2 h-9"
                                value={activity.description}
                                onChange={(event) =>
                                  updateActivity(dayIndex, activity.id, {
                                    description: event.target.value,
                                  })
                                }
                              />
                            </>
                          ) : (
                            <>
                              <p className="font-medium">{activity.title}</p>
                              {activity.description ? (
                                <p className="text-muted-foreground mt-1 text-sm">
                                  {activity.description}
                                </p>
                              ) : null}
                            </>
                          )}
                          <span className="text-muted-foreground mt-1 inline-block text-[11px] capitalize">
                            {activity.source.replaceAll("_", " ")}
                            {activity.suggested_time
                              ? ` · suggested ${activity.suggested_time}`
                              : ""}
                            {activity.opening_hours
                              ? ` · Hours: ${activity.opening_hours}`
                              : activity.opening_hours_note
                                ? ` · ${activity.opening_hours_note}`
                                : ""}
                          </span>
                        </div>
                        {editingDays ? (
                          <div className="flex shrink-0 gap-1">
                            <Button
                              type="button"
                              variant="ghost"
                              size="icon-sm"
                              aria-label="Move activity up"
                              onClick={() =>
                                moveActivity(dayIndex, activityIndex, -1)
                              }
                              disabled={activityIndex === 0}
                            >
                              <ArrowUp aria-hidden className="size-4" />
                            </Button>
                            <Button
                              type="button"
                              variant="ghost"
                              size="icon-sm"
                              aria-label="Move activity down"
                              onClick={() =>
                                moveActivity(dayIndex, activityIndex, 1)
                              }
                              disabled={
                                activityIndex === day.activities.length - 1
                              }
                            >
                              <ArrowDown aria-hidden className="size-4" />
                            </Button>
                            <Button
                              type="button"
                              variant="ghost"
                              size="icon-sm"
                              aria-label="Remove activity"
                              onClick={() =>
                                setEditingDays(
                                  (current) =>
                                    current?.map((item, index) =>
                                      index === dayIndex
                                        ? {
                                            ...item,
                                            activities: item.activities
                                              .filter(
                                                (entry) =>
                                                  entry.id !== activity.id,
                                              )
                                              .map((entry, position) => ({
                                                ...entry,
                                                position,
                                              })),
                                          }
                                        : item,
                                    ) ?? null,
                                )
                              }
                            >
                              <Trash2 aria-hidden className="size-4" />
                            </Button>
                          </div>
                        ) : null}
                      </li>
                    ))}
                  </ol>
                  {editingDays ? (
                    <form
                      className="mt-4 flex gap-2"
                      onSubmit={(event) => {
                        event.preventDefault();
                        addActivity(dayIndex);
                      }}
                    >
                      <Input
                        aria-label={`New activity for day ${dayIndex + 1}`}
                        className="field-shell h-9"
                        placeholder="Add a personal activity"
                        value={newActivityTitle}
                        onChange={(event) =>
                          setNewActivityTitle(event.target.value)
                        }
                      />
                      <Button
                        type="submit"
                        variant="outline"
                        size="icon"
                        aria-label="Add activity"
                      >
                        <Plus aria-hidden className="size-4" />
                      </Button>
                    </form>
                  ) : null}
                </article>
              ))}
            </div>
            {selectedItinerary.itinerary_data.discovery?.attribution_url ? (
              <a
                href={
                  selectedItinerary.itinerary_data.discovery.attribution_url
                }
                target="_blank"
                rel="noreferrer"
                className="text-primary mt-4 inline-block text-xs underline"
              >
                Place discovery attribution
              </a>
            ) : null}
          </>
        ) : (
          <p className="text-muted-foreground mt-4 text-sm">
            Generate an itinerary to save verified discoveries and day-wise
            recommendations here.
          </p>
        )}
      </section>

      <Link href="/planner" className="text-primary mt-6 inline-flex text-sm">
        Return to planner
      </Link>
    </main>
  );
}

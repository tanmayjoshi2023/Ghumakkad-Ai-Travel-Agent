"use client";

import Link from "next/link";
import { useEffect, useMemo, useRef, useState } from "react";
import { Hotel, LoaderCircle, Search } from "lucide-react";
import { HotelDiscoveryCard } from "@/components/hotels/hotel-discovery-card";
import { SiteShell } from "@/components/layout/site-shell";
import {
  platformApi,
  type CategoryPagination,
  type HotelServiceResponse,
  type PlatformHotelResult,
} from "@/lib/api/platform";
import { resolveClientCurrency } from "@/lib/currency";
import { loadSearchSession } from "@/lib/search-session";

const HOTEL_BATCH_SIZE = 8;

function hotelIdentity(hotel: PlatformHotelResult): string {
  return `${(hotel.name ?? "").trim().toLowerCase()}|${(hotel.address ?? "").trim().toLowerCase()}`;
}

export default function HotelsPage() {
  const [hotels, setHotels] = useState<PlatformHotelResult[]>([]);
  const [executionId, setExecutionId] = useState<string | null>(null);
  const [pagination, setPagination] = useState<CategoryPagination | null>(null);
  const [providerUrl, setProviderUrl] = useState<string | null>(null);
  const [destination, setDestination] = useState("");
  const [currency, setCurrency] = useState(
    () => resolveClientCurrency({}).currency,
  );
  const [checkIn, setCheckIn] = useState(() => {
    const d = new Date();
    d.setDate(d.getDate() + 14);
    return d.toISOString().slice(0, 10);
  });
  const [checkOut, setCheckOut] = useState(() => {
    const d = new Date();
    d.setDate(d.getDate() + 17);
    return d.toISOString().slice(0, 10);
  });
  const [sortOrder, setSortOrder] = useState<
    "recommended" | "cheapest" | "highest-rated"
  >("recommended");
  const [visibleCount, setVisibleCount] = useState(HOTEL_BATCH_SIZE);
  const [loading, setLoading] = useState(false);
  const [loadingMore, setLoadingMore] = useState(false);
  const [pageError, setPageError] = useState<string | null>(null);
  const [message, setMessage] = useState<string | null>(null);
  const loadingMoreRef = useRef(false);

  useEffect(() => {
    let cancelled = false;
    void Promise.resolve().then(() => {
      if (cancelled) return;
      const stored = loadSearchSession();
      if (stored?.request.currency) {
        setCurrency(stored.request.currency);
      }
      if (stored?.response.hotels) {
        setHotels(stored.response.hotels.normalized_results);
        setExecutionId(stored.response.execution_id ?? null);
        setPagination(stored.response.hotels_pagination ?? null);
        setProviderUrl(stored.response.hotels.provider_search_url);
        setDestination(stored.request.destination);
        setMessage(stored.response.hotels.message);
      }
    });
    platformApi
      .getProfile()
      .then((prof) => {
        if (!cancelled) {
          setCurrency(resolveClientCurrency({ profile: prof }).currency);
        }
      })
      .catch(() => undefined);
    return () => {
      cancelled = true;
    };
  }, []);

  async function searchHotelsHere(event: React.FormEvent) {
    event.preventDefault();
    if (destination.trim().length < 2) return;
    setLoading(true);
    setMessage(null);
    setPageError(null);
    setVisibleCount(HOTEL_BATCH_SIZE);
    try {
      const response = await platformApi.orchestratedSearch({
        origin: destination.trim(),
        destination: destination.trim(),
        departure_date: checkIn,
        return_date: checkOut,
        trip_type: "round_trip",
        adults: 2,
        children: 0,
        rooms: 1,
        travel_class: "economy",
        currency,
        modes: ["hotels"],
      });
      const hotelRes: HotelServiceResponse | null = response.hotels;
      setHotels(hotelRes?.normalized_results ?? []);
      setExecutionId(response.execution_id ?? null);
      setPagination(response.hotels_pagination ?? null);
      setProviderUrl(hotelRes?.provider_search_url ?? null);
      setMessage(hotelRes?.message ?? "No hotel results returned.");
    } catch (err) {
      setMessage(
        err instanceof Error ? err.message : "Could not load hotel listings.",
      );
    } finally {
      setLoading(false);
    }
  }

  const orderedHotels = useMemo(() => {
    const seen = new Set<string>();
    const deduped = hotels.filter((hotel) => {
      const key = hotelIdentity(hotel);
      if (seen.has(key)) return false;
      seen.add(key);
      return true;
    });
    if (sortOrder === "recommended") return deduped;
    return [...deduped].sort((a, b) => {
      if (sortOrder === "cheapest") {
        const ap =
          a.nightly_price !== null
            ? Number(a.nightly_price)
            : Number.POSITIVE_INFINITY;
        const bp =
          b.nightly_price !== null
            ? Number(b.nightly_price)
            : Number.POSITIVE_INFINITY;
        return ap - bp;
      }
      return (
        (b.rating !== null && b.rating !== undefined ? Number(b.rating) : -1) -
        (a.rating !== null && a.rating !== undefined ? Number(a.rating) : -1)
      );
    });
  }, [hotels, sortOrder]);

  const displayed = orderedHotels.slice(0, visibleCount);
  const hasMoreInBuffer = visibleCount < orderedHotels.length;
  const hasMoreOnServer = Boolean(executionId && pagination?.has_more);
  const hasMore = hasMoreInBuffer || hasMoreOnServer;

  async function handleLoadMore() {
    if (loadingMoreRef.current) return;
    setPageError(null);

    if (visibleCount + HOTEL_BATCH_SIZE <= orderedHotels.length) {
      setVisibleCount((c) => c + HOTEL_BATCH_SIZE);
      return;
    }

    if (!executionId || !pagination?.has_more) {
      setVisibleCount((c) => c + HOTEL_BATCH_SIZE);
      return;
    }

    loadingMoreRef.current = true;
    setLoadingMore(true);
    try {
      const page = await platformApi.loadMoreSearchResults({
        executionId,
        category: "hotels",
        cursor: pagination.next_cursor ?? hotels.length,
        limit: HOTEL_BATCH_SIZE,
      });
      const incoming = page.items as PlatformHotelResult[];
      setHotels((prev) => {
        const seen = new Set(prev.map(hotelIdentity));
        return [
          ...prev,
          ...incoming.filter((h) => !seen.has(hotelIdentity(h))),
        ];
      });
      setPagination(page.pagination);
      setVisibleCount((c) => c + HOTEL_BATCH_SIZE);
    } catch (err) {
      setPageError(
        err instanceof Error
          ? err.message
          : "Could not load more stays right now.",
      );
    } finally {
      loadingMoreRef.current = false;
      setLoadingMore(false);
    }
  }

  return (
    <SiteShell>
      <div className="section-wrap space-y-6 py-8">
        <div className="flex flex-wrap items-end justify-between gap-4">
          <div>
            <p className="text-primary text-xs font-semibold tracking-wider uppercase">
              Hotel Discovery Service
            </p>
            <h1 className="font-heading mt-1 flex items-center gap-2 text-2xl font-extrabold sm:text-3xl">
              <Hotel aria-hidden className="text-primary size-6" />
              Verified Stays & Property Details
            </h1>
            <p className="text-muted-foreground mt-1 text-sm">
              Showing up to 8 stays initially with Load More pagination,
              verified property photographs, ratings, and Google Maps links.
            </p>
          </div>
          <Link
            href="/search-results"
            className="text-primary text-xs font-semibold hover:underline"
          >
            View full search results →
          </Link>
        </div>

        <form
          onSubmit={searchHotelsHere}
          className="panel-surface grid gap-4 p-5 sm:grid-cols-5"
        >
          <div className="sm:col-span-2">
            <label htmlFor="hotel-dest" className="field-label">
              Destination city
            </label>
            <input
              id="hotel-dest"
              type="text"
              value={destination}
              onChange={(e) => setDestination(e.target.value)}
              placeholder="e.g. Shimla, Bengaluru, Goa"
              className="field-shell h-11"
            />
          </div>
          <div>
            <label htmlFor="hotel-in" className="field-label">
              Check-in
            </label>
            <input
              id="hotel-in"
              type="date"
              value={checkIn}
              onChange={(e) => setCheckIn(e.target.value)}
              className="field-shell h-11"
            />
          </div>
          <div>
            <label htmlFor="hotel-out" className="field-label">
              Check-out
            </label>
            <input
              id="hotel-out"
              type="date"
              value={checkOut}
              onChange={(e) => setCheckOut(e.target.value)}
              className="field-shell h-11"
            />
          </div>
          <div className="flex items-end">
            <button
              type="submit"
              disabled={loading}
              className="btn-ocean h-11 w-full text-xs"
            >
              <Search aria-hidden className="size-4" />
              {loading ? "Searching stays..." : "Discover hotels"}
            </button>
          </div>
        </form>

        <div className="flex flex-wrap items-center justify-between gap-3">
          {message ? (
            <p className="text-muted-foreground text-xs">{message}</p>
          ) : (
            <span />
          )}
          {orderedHotels.length > 0 ? (
            <div className="flex items-center gap-3 text-xs">
              <span className="text-muted-foreground">
                Showing {displayed.length} of{" "}
                {Math.max(
                  orderedHotels.length,
                  pagination?.total_available ?? 0,
                )}
                {pagination?.provider_has_more ? "+" : ""}
              </span>
              <select
                aria-label="Sort hotels"
                value={sortOrder}
                onChange={(e) => {
                  setSortOrder(e.target.value as typeof sortOrder);
                  setVisibleCount(HOTEL_BATCH_SIZE);
                }}
                className="field-shell h-9 w-auto text-xs"
              >
                <option value="recommended">Provider order</option>
                <option value="cheapest">Lowest nightly price</option>
                <option value="highest-rated">Highest rating</option>
              </select>
            </div>
          ) : null}
        </div>

        {displayed.length > 0 ? (
          <>
            <div className="grid gap-5 md:grid-cols-2 lg:grid-cols-3">
              {displayed.map((hotel) => (
                <HotelDiscoveryCard
                  key={`${hotelIdentity(hotel)}-${hotel.source_result_index}`}
                  hotel={hotel}
                  fallbackSearchUrl={providerUrl}
                />
              ))}
            </div>
            {pageError ? (
              <div
                role="alert"
                className="border-destructive/40 bg-destructive/10 flex flex-wrap items-center justify-between gap-3 rounded-xl border p-3.5 text-xs"
              >
                <span className="text-destructive font-semibold">
                  {pageError}
                </span>
                <button
                  type="button"
                  onClick={() => void handleLoadMore()}
                  className="border-border bg-card hover:bg-secondary rounded-lg border px-3 py-1 font-semibold"
                >
                  Retry
                </button>
              </div>
            ) : null}
            <div className="pt-2">
              {hasMore ? (
                <button
                  type="button"
                  disabled={loadingMore}
                  onClick={() => void handleLoadMore()}
                  className="border-border bg-card hover:bg-secondary inline-flex items-center gap-2 rounded-xl border px-5 py-2.5 text-xs font-semibold transition disabled:opacity-60"
                >
                  {loadingMore ? (
                    <>
                      <LoaderCircle
                        aria-hidden
                        className="size-3.5 animate-spin"
                      />
                      Loading more hotels...
                    </>
                  ) : (
                    `Load More Hotels (${Math.max(orderedHotels.length, pagination?.total_available ?? 0) - displayed.length}${pagination?.provider_has_more ? "+" : ""} remaining)`
                  )}
                </button>
              ) : (
                <p className="text-muted-foreground text-xs">
                  You&apos;ve seen all available hotel results (
                  {orderedHotels.length} shown).
                </p>
              )}
            </div>
          </>
        ) : (
          <section className="panel-surface p-8 text-center">
            <p className="text-muted-foreground text-sm">
              Enter a destination above or run a Home Search to browse full
              hotel photo cards and booking details.
            </p>
          </section>
        )}
      </div>
    </SiteShell>
  );
}

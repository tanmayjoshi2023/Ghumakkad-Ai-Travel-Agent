"use client";

import { useSearchParams } from "next/navigation";
import { Suspense, useCallback, useEffect, useState } from "react";
import {
  Coffee,
  Compass,
  ExternalLink,
  Hotel,
  MapPin,
  MapPinned,
  Navigation,
  RefreshCw,
  Star,
  Utensils,
} from "lucide-react";
import { SiteShell } from "@/components/layout/site-shell";
import { Badge } from "@/components/ui/badge";
import {
  platformApi,
  type LiveDiscoveryResponse,
  type LivePlaceCard,
} from "@/lib/api/platform";

const CATEGORIES: {
  id: "restaurant" | "cafe" | "hotel" | "attraction";
  label: string;
  icon: typeof Utensils;
}[] = [
  { id: "restaurant", label: "Restaurants", icon: Utensils },
  { id: "cafe", label: "Cafes", icon: Coffee },
  { id: "hotel", label: "Hotels", icon: Hotel },
  { id: "attraction", label: "Attractions", icon: Compass },
];

function PlaceCardItem({ place }: { place: LivePlaceCard }) {
  const [imgFailed, setImgFailed] = useState(false);

  return (
    <article className="panel-surface flex flex-col overflow-hidden">
      {place.image_url && !imgFailed ? (
        <div className="bg-surface aspect-[16/10] w-full overflow-hidden">
          <img
            src={place.image_url}
            alt={place.name}
            className="size-full object-cover"
            loading="lazy"
            onError={() => setImgFailed(true)}
          />
        </div>
      ) : (
        <div className="bg-secondary/50 text-primary flex aspect-[16/10] w-full flex-col items-center justify-center gap-1.5 px-4 text-center">
          <MapPinned aria-hidden className="size-7" />
          <span className="text-xs font-medium">
            {imgFailed
              ? "Place image failed to load"
              : "No place photo provided by source"}
          </span>
        </div>
      )}

      <div className="flex flex-1 flex-col justify-between p-5">
        <div>
          <div className="flex items-start justify-between gap-2">
            <div>
              <span className="text-primary text-[11px] font-semibold tracking-wide uppercase">
                {place.category_label}
              </span>
              <h2 className="font-heading mt-0.5 text-base leading-snug font-bold">
                {place.name}
              </h2>
            </div>

            {place.rating !== null ? (
              <span className="bg-secondary text-foreground inline-flex shrink-0 items-center gap-1 rounded-full px-2.5 py-1 text-xs font-semibold">
                <Star
                  aria-hidden
                  className="text-coral size-3.5 fill-current"
                />
                {place.rating}
                {place.review_count ? ` (${place.review_count})` : ""}
              </span>
            ) : (
              <span className="border-border text-muted-foreground shrink-0 rounded-full border px-2.5 py-1 text-[11px] font-medium">
                Rating Unavailable
              </span>
            )}
          </div>

          <p className="text-muted-foreground mt-2 flex items-start gap-1.5 text-xs">
            <MapPin
              aria-hidden
              className="text-primary mt-0.5 size-3.5 shrink-0"
            />
            <span>{place.address ?? "Address unavailable"}</span>
          </p>

          {place.opening_hours ? (
            <p className="text-muted-foreground mt-1.5 text-xs">
              Hours: {place.opening_hours}
            </p>
          ) : null}

          {place.highlights.length > 0 ? (
            <div className="mt-3 flex flex-wrap gap-1.5">
              {place.highlights.map((item) => (
                <span
                  key={item}
                  className="border-border bg-background/70 text-muted-foreground rounded-full border px-2.5 py-0.5 text-[11px]"
                >
                  {item}
                </span>
              ))}
            </div>
          ) : null}
        </div>

        <div className="border-border mt-4 space-y-2.5 border-t pt-3">
          <p className="text-muted-foreground text-[11px]">
            Source: {place.provider}
            {place.rating_source ? ` · ${place.rating_source}` : ""}
          </p>

          <div className="flex flex-wrap gap-2">
            {place.maps_url ? (
              <a
                href={place.maps_url}
                target="_blank"
                rel="noopener noreferrer"
                className="border-border bg-secondary text-foreground hover:bg-secondary/80 inline-flex items-center gap-1.5 rounded-lg border px-3 py-2 text-xs font-semibold transition"
              >
                <Navigation aria-hidden className="text-primary size-3.5" />
                Open in Maps
              </a>
            ) : null}

            {place.booking_url ? (
              <a
                href={place.booking_url}
                target="_blank"
                rel="noopener noreferrer"
                className="btn-ocean rounded-lg px-3.5 py-2 text-xs"
              >
                View Booking
                <ExternalLink aria-hidden className="size-3.5" />
              </a>
            ) : place.website ? (
              <a
                href={place.website}
                target="_blank"
                rel="noopener noreferrer"
                className="btn-ocean rounded-lg px-3.5 py-2 text-xs"
              >
                Visit Website
                <ExternalLink aria-hidden className="size-3.5" />
              </a>
            ) : (
              <span className="border-border bg-muted/60 text-muted-foreground inline-flex cursor-not-allowed items-center rounded-lg border px-3 py-2 text-xs font-medium">
                Booking Link Unavailable
              </span>
            )}
          </div>
        </div>
      </div>
    </article>
  );
}

function LiveDiscoveryInner() {
  const searchParams = useSearchParams();
  const initialQuery = searchParams.get("query") ?? "";
  const [query, setQuery] = useState(initialQuery);
  const [kind, setKind] = useState<
    "restaurant" | "cafe" | "hotel" | "attraction"
  >("restaurant");
  const [response, setResponse] = useState<LiveDiscoveryResponse | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const runSearch = useCallback(
    async (
      targetQuery: string,
      targetKind: "restaurant" | "cafe" | "hotel" | "attraction",
    ) => {
      if (targetQuery.trim().length < 2) return;
      setLoading(true);
      setError(null);
      try {
        const res = await platformApi.liveDiscovery({
          query: targetQuery.trim(),
          kind: targetKind,
          limit: 16,
        });
        setResponse(res);
      } catch (err) {
        setError(
          err instanceof Error
            ? err.message
            : "Live place discovery is temporarily unavailable.",
        );
      } finally {
        setLoading(false);
      }
    },
    [],
  );

  useEffect(() => {
    if (!initialQuery.trim()) return;
    let cancelled = false;
    void Promise.resolve().then(() => {
      if (!cancelled) void runSearch(initialQuery, kind);
    });
    return () => {
      cancelled = true;
    };
  }, [initialQuery, kind, runSearch]);

  return (
    <SiteShell>
      <div className="section-wrap space-y-6 py-8">
        <div>
          <p className="text-primary text-xs font-semibold tracking-wider uppercase">
            Verified Local Businesses & POIs
          </p>
          <h1 className="font-heading mt-1 flex items-center gap-2 text-2xl font-extrabold sm:text-3xl">
            <MapPinned aria-hidden className="text-primary size-6" />
            Live Discovery
          </h1>
          <p className="text-muted-foreground mt-1 text-sm">
            Explore real restaurants, cafes, hotels, and attractions with exact
            Google Maps coordinates, verified websites, and provider-sourced
            ratings.
          </p>
        </div>

        <form
          onSubmit={(event) => {
            event.preventDefault();
            void runSearch(query, kind);
          }}
          className="panel-surface space-y-4 p-5"
        >
          <div className="grid gap-4 sm:grid-cols-[1fr_auto]">
            <div>
              <label htmlFor="live-disc-query" className="field-label">
                City, town, or neighborhood
              </label>
              <input
                id="live-disc-query"
                type="text"
                value={query}
                onChange={(e) => setQuery(e.target.value)}
                placeholder="e.g. Shimla, Mall Road Shimla, Panjim Goa"
                className="field-shell h-11"
              />
            </div>
            <div className="flex items-end">
              <button
                type="submit"
                disabled={loading || query.trim().length < 2}
                className="btn-ocean h-11 px-6 text-xs"
              >
                <RefreshCw
                  aria-hidden
                  className={`size-4 ${loading ? "animate-spin" : ""}`}
                />
                {loading ? "Discovering places…" : "Discover live places"}
              </button>
            </div>
          </div>

          <div className="flex flex-wrap gap-2">
            {CATEGORIES.map((cat) => {
              const Icon = cat.icon;
              const active = kind === cat.id;
              return (
                <button
                  key={cat.id}
                  type="button"
                  onClick={() => {
                    setKind(cat.id);
                    if (query.trim().length >= 2) {
                      void runSearch(query, cat.id);
                    }
                  }}
                  className={`inline-flex items-center gap-1.5 rounded-full border px-3.5 py-1.5 text-xs font-semibold transition ${
                    active
                      ? "border-primary bg-primary text-primary-foreground"
                      : "border-border bg-background hover:bg-secondary"
                  }`}
                >
                  <Icon aria-hidden className="size-3.5" />
                  {cat.label}
                </button>
              );
            })}
          </div>
        </form>

        {error ? (
          <p role="alert" className="text-destructive text-sm font-semibold">
            {error}
          </p>
        ) : null}

        {response ? (
          <>
            <div className="panel-surface flex flex-wrap items-center justify-between gap-3 p-4">
              <span className="text-xs font-semibold">{response.message}</span>
              <div className="flex flex-wrap gap-2">
                {response.provider_statuses.map((st) => (
                  <Badge
                    key={st.provider}
                    className={
                      st.status === "available"
                        ? "bg-primary/15 text-foreground"
                        : "border-coral/50 bg-coral/15 text-foreground border"
                    }
                  >
                    {st.provider}: {st.status} ({st.result_count})
                  </Badge>
                ))}
              </div>
            </div>

            {response.places.length > 0 ? (
              <div className="grid gap-5 md:grid-cols-2 lg:grid-cols-3">
                {response.places.map((place, index) => (
                  <PlaceCardItem
                    key={`${place.name}-${place.latitude ?? ""}-${index}`}
                    place={place}
                  />
                ))}
              </div>
            ) : (
              <section className="panel-surface p-8 text-center">
                <p className="text-muted-foreground text-sm">
                  No verified places were returned for this search. Try another
                  city or place category.
                </p>
              </section>
            )}
          </>
        ) : (
          <section className="panel-surface p-8 text-center">
            <p className="text-muted-foreground text-sm">
              Enter a city or destination above to inspect live restaurants,
              cafes, hotels, and attractions with Google Maps links.
            </p>
          </section>
        )}
      </div>
    </SiteShell>
  );
}

export default function LiveDiscoveryPage() {
  return (
    <Suspense
      fallback={
        <div className="section-wrap py-10 text-sm">
          Loading Live Discovery...
        </div>
      }
    >
      <LiveDiscoveryInner />
    </Suspense>
  );
}

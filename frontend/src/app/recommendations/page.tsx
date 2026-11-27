"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import {
  ArrowRight,
  ExternalLink,
  MapPin,
  MapPinned,
  Search,
  Sparkles,
  Star,
} from "lucide-react";
import { SiteShell } from "@/components/layout/site-shell";
import { Badge } from "@/components/ui/badge";
import {
  platformApi,
  TRAVEL_INTERESTS,
  type DiscoverFeedResponse,
} from "@/lib/api/platform";

export default function RecommendationsPage() {
  const [selectedInterest, setSelectedInterest] = useState<string>("");
  const [regionQuery, setRegionQuery] = useState<string>("");
  const [submittedQuery, setSubmittedQuery] = useState<string>("");
  const [feed, setFeed] = useState<DiscoverFeedResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [defaultDepartureDate] = useState(() =>
    new Date(Date.now() + 14 * 86400000).toISOString().slice(0, 10),
  );

  function selectInterest(next: string) {
    setSelectedInterest(next);
    setLoading(true);
    setError(null);
  }

  function submitRegionSearch(event: React.FormEvent) {
    event.preventDefault();
    setSubmittedQuery(regionQuery.trim());
    setLoading(true);
    setError(null);
  }

  useEffect(() => {
    let cancelled = false;
    platformApi
      .getRecommendations({
        q: submittedQuery || null,
        interest: selectedInterest || null,
        limit: 12,
      })
      .then((res) => {
        if (!cancelled) setFeed(res);
      })
      .catch((err: unknown) => {
        if (!cancelled) {
          setError(
            err instanceof Error
              ? err.message
              : "Could not load personalized destination recommendations.",
          );
        }
      })
      .finally(() => {
        if (!cancelled) setLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, [selectedInterest, submittedQuery]);

  const cards = feed?.recommendations ?? [];

  return (
    <SiteShell>
      <div className="section-wrap space-y-6 py-8">
        <div className="flex flex-wrap items-end justify-between gap-4">
          <div>
            <p className="text-primary text-xs font-semibold tracking-wider uppercase">
              Personalized Travel Inspiration
            </p>
            <h1 className="font-heading mt-1 flex items-center gap-2 text-2xl font-extrabold sm:text-3xl">
              <Sparkles aria-hidden className="text-coral size-6" />
              Discover Next Destinations
            </h1>
            <p className="text-muted-foreground mt-1 text-sm">
              Dynamically generated from your actual search history, geographic
              context, and travel interests via Geoapify & live place APIs.
            </p>
          </div>
          <Link
            href="/preferences"
            className="text-primary text-xs font-semibold hover:underline"
          >
            Manage interests & personalization privacy →
          </Link>
        </div>

        <form
          onSubmit={submitRegionSearch}
          className="panel-surface flex flex-wrap items-end gap-3 p-4"
        >
          <div className="min-w-60 flex-1">
            <label htmlFor="discover-region" className="field-label">
              Explore around a destination or state (optional override)
            </label>
            <input
              id="discover-region"
              type="text"
              value={regionQuery}
              onChange={(e) => setRegionQuery(e.target.value)}
              placeholder="e.g. Shimla, Goa, Rajasthan, Kerala"
              className="field-shell h-10"
            />
          </div>
          <button type="submit" className="btn-ocean h-10 px-5 text-xs">
            <Search aria-hidden className="size-3.5" />
            Discover region
          </button>
          {submittedQuery ? (
            <button
              type="button"
              onClick={() => {
                setRegionQuery("");
                setSubmittedQuery("");
                setLoading(true);
              }}
              className="border-border h-10 rounded-xl border px-3 text-xs font-semibold"
            >
              Use my search history
            </button>
          ) : null}
        </form>

        <div className="flex flex-wrap gap-2">
          <button
            type="button"
            onClick={() => selectInterest("")}
            className={`rounded-full px-3.5 py-1.5 text-xs font-semibold transition ${
              selectedInterest === ""
                ? "bg-primary text-primary-foreground"
                : "border-border bg-card hover:bg-secondary border"
            }`}
          >
            All / Context match
          </button>
          {TRAVEL_INTERESTS.map((interest) => (
            <button
              key={interest}
              type="button"
              onClick={() => selectInterest(interest)}
              className={`rounded-full px-3.5 py-1.5 text-xs font-semibold capitalize transition ${
                selectedInterest === interest
                  ? "bg-primary text-primary-foreground"
                  : "border-border bg-card hover:bg-secondary border"
              }`}
            >
              {interest.replace("_", " ")}
            </button>
          ))}
        </div>

        {loading ? (
          <p className="text-muted-foreground text-sm">
            Resolving your travel context and fetching live destinations...
          </p>
        ) : null}

        {error ? (
          <p role="alert" className="text-destructive text-sm font-semibold">
            {error}
          </p>
        ) : null}

        {feed && !loading ? (
          <div className="panel-surface flex flex-wrap items-center justify-between gap-2 px-4 py-3 text-xs">
            <span className="font-semibold">{feed.message}</span>
            {feed.context_destinations.length > 0 ? (
              <span className="text-muted-foreground">
                Recent searches: {feed.context_destinations.join(", ")}
              </span>
            ) : null}
          </div>
        ) : null}

        {!loading && cards.length === 0 && feed ? (
          <section className="panel-surface p-8 text-center">
            <h2 className="font-heading text-lg font-bold">
              {feed.status === "needs_context"
                ? "Search a destination first to unlock personalized suggestions"
                : "No live destination suggestions available"}
            </h2>
            <p className="text-muted-foreground mx-auto mt-2 max-w-md text-sm">
              {feed.message}
            </p>
            <div className="mt-5 flex justify-center gap-3">
              <Link href="/" className="btn-ocean text-xs">
                Search trips from Home
              </Link>
              <Link
                href="/live-discovery"
                className="border-border rounded-xl border px-4 py-2.5 text-xs font-semibold"
              >
                Open Live Discovery
              </Link>
            </div>
          </section>
        ) : null}

        <div className="grid gap-5 md:grid-cols-2 lg:grid-cols-3">
          {cards.map((card) => (
            <article
              key={`${card.slug}-${card.name}`}
              className="panel-surface flex flex-col overflow-hidden"
            >
              {card.image_url ? (
                <div className="bg-surface relative aspect-[16/10] overflow-hidden">
                  <img
                    src={card.image_url}
                    alt={card.name}
                    className="size-full object-cover"
                    loading="lazy"
                  />
                  {card.airport_iata ? (
                    <Badge className="bg-background/90 text-foreground border-border absolute top-3 left-3 border">
                      Nearest airport: {card.airport_iata}
                    </Badge>
                  ) : null}
                </div>
              ) : null}

              <div className="flex flex-1 flex-col justify-between p-5">
                <div>
                  <div className="flex items-start justify-between gap-2">
                    <div>
                      <h2 className="font-heading text-lg font-bold">
                        {card.name}
                      </h2>
                      <p className="text-muted-foreground flex items-center gap-1 text-xs">
                        <MapPin aria-hidden className="size-3.5" />
                        {card.region}
                        {card.country ? `, ${card.country}` : ""}
                      </p>
                    </div>
                    {card.rating !== null ? (
                      <span className="bg-secondary text-foreground inline-flex shrink-0 items-center gap-1 rounded-full px-2.5 py-1 text-xs font-semibold">
                        <Star
                          aria-hidden
                          className="text-coral size-3.5 fill-current"
                        />
                        {card.rating}
                        {card.review_count ? ` (${card.review_count})` : ""}
                      </span>
                    ) : null}
                  </div>

                  <p className="text-primary mt-3 text-xs font-semibold">
                    {card.match_reason}
                  </p>
                  <p className="text-muted-foreground mt-2 text-xs leading-5">
                    {card.description}
                  </p>

                  {card.major_attractions.length > 0 ? (
                    <div className="mt-3 flex flex-wrap gap-1">
                      {card.major_attractions.slice(0, 3).map((spot) => (
                        <span
                          key={spot}
                          className="border-border bg-background/60 text-muted-foreground rounded-full border px-2 py-0.5 text-[11px]"
                        >
                          {spot}
                        </span>
                      ))}
                    </div>
                  ) : null}
                </div>

                <div className="border-border mt-5 space-y-2.5 border-t pt-4">
                  <p className="text-muted-foreground text-[11px]">
                    Source: {card.provider}
                    {card.freshness_status ? ` · ${card.freshness_status}` : ""}
                  </p>
                  <div className="flex flex-wrap gap-2">
                    <Link
                      href={`/live-discovery?query=${encodeURIComponent(card.name)}`}
                      className="border-border bg-secondary text-foreground hover:bg-secondary/80 inline-flex items-center gap-1.5 rounded-lg border px-3 py-2 text-xs font-semibold transition"
                    >
                      <MapPinned aria-hidden className="size-3.5" />
                      Explore Destination
                    </Link>

                    <Link
                      href={`/search-results?origin=${encodeURIComponent("New Delhi")}&destination=${encodeURIComponent(card.name)}&departure_date=${defaultDepartureDate}${card.airport_iata ? `&dest_iata=${card.airport_iata}` : ""}`}
                      className="btn-ocean rounded-lg px-3.5 py-2 text-xs"
                    >
                      Plan This Trip
                      <ArrowRight aria-hidden className="size-3.5" />
                    </Link>

                    {card.website ? (
                      <a
                        href={card.website}
                        target="_blank"
                        rel="noopener noreferrer"
                        className="border-border bg-background hover:bg-secondary inline-flex items-center gap-1 rounded-lg border px-3 py-2 text-xs font-semibold"
                      >
                        Visit Website
                        <ExternalLink aria-hidden className="size-3" />
                      </a>
                    ) : !card.booking_url ? (
                      <span className="border-border bg-muted/60 text-muted-foreground inline-flex cursor-not-allowed items-center rounded-lg border px-3 py-2 text-xs font-medium">
                        Booking Link Unavailable
                      </span>
                    ) : null}
                  </div>
                </div>
              </div>
            </article>
          ))}
        </div>
      </div>
    </SiteShell>
  );
}

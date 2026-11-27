"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import {
  ArrowRight,
  CalendarDays,
  CheckCircle2,
  CircleAlert,
  Clock3,
  Compass,
  MapPin,
  Plane,
  Trash2,
} from "lucide-react";
import { useAuth } from "@/components/auth/auth-provider";
import {
  EmptyState,
  ErrorState,
  LoadingState,
} from "@/components/common/page-state";
import { Button } from "@/components/ui/button";
import { api } from "@/lib/api/client";
import type { Profile, SavedTrip, SearchHistory } from "@/lib/api/types";

const travelIdeas = [
  { place: "Copenhagen, Denmark", note: "Design, canals, and long evenings" },
  { place: "Vancouver, Canada", note: "A city framed by mountains" },
  { place: "Seville, Spain", note: "Courtyards, color, and late dinners" },
];

function localDateKey() {
  const now = new Date();
  return `${now.getFullYear()}-${String(now.getMonth() + 1).padStart(2, "0")}-${String(now.getDate()).padStart(2, "0")}`;
}

function displayDate(value: string) {
  return new Intl.DateTimeFormat(undefined, {
    month: "short",
    day: "numeric",
    year: "numeric",
  }).format(new Date(`${value}T00:00:00`));
}

function SavedTripCard({
  trip,
  onDelete,
  deleting,
}: {
  trip: SavedTrip;
  onDelete: (tripId: string) => void;
  deleting: boolean;
}) {
  return (
    <article className="border-border bg-card/60 hover:bg-card rounded-2xl border p-4 transition sm:p-5">
      <div className="flex items-start justify-between gap-4">
        <div className="min-w-0">
          <p className="truncate text-base font-semibold">{trip.title}</p>
          <p className="text-muted-foreground mt-1 flex items-center gap-1.5 text-xs">
            <CalendarDays aria-hidden className="size-3.5" />
            {displayDate(trip.departure_date)}
            {trip.return_date
              ? ` — ${displayDate(trip.return_date)}`
              : " · One way"}
          </p>
        </div>
        <div className="flex shrink-0 items-center gap-1">
          <Link
            href={`/trips/${encodeURIComponent(trip.id)}`}
            aria-label={`Open saved trip ${trip.title}`}
            className="text-primary hover:bg-primary/10 grid size-8 place-items-center rounded-lg"
          >
            <ArrowRight aria-hidden className="size-4" />
          </Link>
          <Button
            type="button"
            variant="ghost"
            size="icon-sm"
            aria-label={`Delete saved trip ${trip.title}`}
            disabled={deleting}
            onClick={() => onDelete(trip.id)}
            className="text-muted-foreground hover:text-destructive"
          >
            <Trash2 aria-hidden className="size-4" />
          </Button>
        </div>
      </div>
      <div className="mt-5 flex items-center gap-3 text-sm">
        <span className="max-w-[40%] truncate font-medium">{trip.origin}</span>
        <span className="border-border h-px flex-1 border-t border-dashed" />
        <Plane
          aria-hidden
          className="text-primary size-4 shrink-0 -rotate-12"
        />
        <span className="border-border h-px flex-1 border-t border-dashed" />
        <span className="max-w-[40%] truncate font-medium">
          {trip.destination}
        </span>
      </div>
      <p className="text-muted-foreground mt-4 text-xs">
        {trip.adults} adult{trip.adults === 1 ? "" : "s"}
        {trip.children > 0
          ? ` · ${trip.children} child${trip.children === 1 ? "" : "ren"}`
          : ""}
        {trip.budget_amount
          ? ` · Budget ${new Intl.NumberFormat(undefined, { style: "currency", currency: trip.budget_currency, maximumFractionDigits: 0 }).format(Number(trip.budget_amount))}`
          : ""}
      </p>
    </article>
  );
}

export function Dashboard() {
  const { user } = useAuth();
  const [profile, setProfile] = useState<Profile | null>(null);
  const [trips, setTrips] = useState<SavedTrip[]>([]);
  const [searches, setSearches] = useState<SearchHistory[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [deletingId, setDeletingId] = useState<string | null>(null);

  useEffect(() => {
    const controller = new AbortController();
    Promise.all([
      api.getProfile(controller.signal),
      api.getSavedTrips(controller.signal),
      api.getSearchHistory(controller.signal),
    ])
      .then(([currentProfile, savedTrips, recentSearches]) => {
        if (controller.signal.aborted) return;
        setProfile(currentProfile);
        setTrips(savedTrips);
        setSearches(recentSearches);
      })
      .catch((requestError: unknown) => {
        if (!controller.signal.aborted) {
          setError(
            requestError instanceof Error
              ? requestError.message
              : "Your dashboard could not be loaded.",
          );
        }
      })
      .finally(() => {
        if (!controller.signal.aborted) setLoading(false);
      });
    return () => controller.abort();
  }, []);

  function refresh() {
    setLoading(true);
    setError(null);
    const controller = new AbortController();
    Promise.all([
      api.getProfile(controller.signal),
      api.getSavedTrips(controller.signal),
      api.getSearchHistory(controller.signal),
    ])
      .then(([currentProfile, savedTrips, recentSearches]) => {
        setProfile(currentProfile);
        setTrips(savedTrips);
        setSearches(recentSearches);
      })
      .catch((requestError: unknown) => {
        setError(
          requestError instanceof Error
            ? requestError.message
            : "Your dashboard could not be loaded.",
        );
      })
      .finally(() => setLoading(false));
  }

  async function deleteTrip(tripId: string) {
    setDeletingId(tripId);
    setError(null);
    try {
      await api.deleteSavedTrip(tripId);
      setTrips((current) => current.filter((trip) => trip.id !== tripId));
    } catch (requestError) {
      setError(
        requestError instanceof Error
          ? requestError.message
          : "The saved trip could not be removed.",
      );
    } finally {
      setDeletingId(null);
    }
  }

  if (loading)
    return (
      <div className="section-wrap py-8">
        <LoadingState label="Gathering your travel plans" />
      </div>
    );
  if (error && !profile)
    return (
      <div className="section-wrap py-10">
        <ErrorState message={error} onRetry={refresh} />
      </div>
    );
  if (!profile) return null;

  const today = localDateKey();
  const upcoming = trips.filter((trip) => trip.departure_date >= today);
  const defaultLocation = profile.default_location;

  return (
    <div className="section-wrap max-w-[1440px] py-8 sm:py-10">
      <div className="flex flex-col justify-between gap-6 sm:flex-row sm:items-end">
        <div>
          <p className="text-primary text-xs font-semibold tracking-[0.18em]">
            YOUR TRAVEL STUDIO
          </p>
          <h1 className="mt-2 text-3xl font-semibold tracking-tight sm:text-4xl">
            Good to see you, {user.full_name.split(" ")[0]}.
          </h1>
          <p className="text-muted-foreground mt-2 text-sm">
            A little more room for the journeys you’re dreaming about.
          </p>
        </div>
        <Link
          href="/planner"
          className="bg-primary text-primary-foreground shadow-primary/15 hover:bg-primary-hover inline-flex h-12 items-center justify-center gap-2 rounded-full px-6 text-sm font-semibold shadow-lg transition"
        >
          <Compass aria-hidden className="size-4" />
          Plan a trip
          <ArrowRight aria-hidden className="size-4" />
        </Link>
      </div>

      {error ? (
        <div className="mt-6">
          <ErrorState message={error} onRetry={refresh} />
        </div>
      ) : null}

      <div className="mt-8 grid gap-4 xl:grid-cols-[1.65fr_0.85fr]">
        <section className="border-primary/20 bg-surface-raised relative overflow-hidden rounded-3xl border p-6 sm:p-8">
          <div className="bg-primary/10 absolute -top-20 -right-10 size-72 rounded-full blur-3xl" />
          <div className="relative">
            <div className="flex flex-wrap items-center justify-between gap-4">
              <div>
                <p className="text-primary text-xs font-semibold tracking-[0.16em]">
                  YOUR NEXT DEPARTURE
                </p>
                <h2 className="mt-2 text-xl font-semibold tracking-tight">
                  {upcoming.length
                    ? "A journey is on your mind."
                    : "Make space for somewhere new."}
                </h2>
              </div>
              <span className="border-border bg-background/40 text-primary grid size-12 place-items-center rounded-2xl border">
                <Plane aria-hidden className="size-5 -rotate-12" />
              </span>
            </div>
            {upcoming[0] ? (
              <div className="border-border bg-background/45 mt-7 flex flex-col gap-5 rounded-2xl border p-5 sm:flex-row sm:items-center sm:justify-between">
                <div>
                  <p className="text-muted-foreground text-xs">
                    Saved plan · {displayDate(upcoming[0].departure_date)}
                  </p>
                  <p className="mt-2 text-lg font-semibold">
                    {upcoming[0].origin} <span className="text-primary">→</span>{" "}
                    {upcoming[0].destination}
                  </p>
                </div>
                <Link
                  href="/planner"
                  className="text-primary inline-flex items-center gap-2 text-sm font-medium hover:underline"
                >
                  Continue planning{" "}
                  <ArrowRight aria-hidden className="size-4" />
                </Link>
              </div>
            ) : (
              <p className="text-muted-foreground mt-3 max-w-lg text-sm leading-6">
                Your saved travel requests will appear here. Start with a
                destination and a few dates; nothing is booked automatically.
              </p>
            )}
          </div>
        </section>

        <section
          id="profile"
          className="border-border bg-card/65 rounded-3xl border p-6"
        >
          <div className="flex items-start justify-between gap-3">
            <div>
              <p className="text-muted-foreground text-xs font-semibold tracking-[0.16em]">
                YOUR HOME BASE
              </p>
              <h2 className="mt-2 text-lg font-semibold">Default origin</h2>
            </div>
            <span className="bg-primary/10 text-primary grid size-10 place-items-center rounded-xl">
              <MapPin aria-hidden className="size-5" />
            </span>
          </div>
          {defaultLocation ? (
            <div className="mt-5">
              <p className="font-medium">{defaultLocation.label}</p>
              <p className="text-muted-foreground mt-1 text-sm leading-6">
                {[
                  defaultLocation.city,
                  defaultLocation.district,
                  defaultLocation.state,
                  defaultLocation.country,
                ]
                  .filter(Boolean)
                  .join(", ")}
              </p>
            </div>
          ) : (
            <p className="text-muted-foreground mt-5 text-sm leading-6">
              Add a saved location to use it as your trip origin.
            </p>
          )}
          <Link
            href={defaultLocation ? "/onboarding?edit=1" : "/onboarding"}
            className="text-primary mt-5 inline-flex items-center gap-2 text-sm font-medium hover:underline"
          >
            {defaultLocation ? "Manage saved locations" : "Set a home base"}
            <ArrowRight aria-hidden className="size-4" />
          </Link>
        </section>
      </div>

      <div className="mt-10 grid gap-8 xl:grid-cols-[1.35fr_0.85fr]">
        <section id="saved-trips">
          <div className="mb-4 flex items-end justify-between gap-4">
            <div>
              <p className="text-muted-foreground text-xs font-semibold tracking-[0.16em]">
                KEPT CLOSE
              </p>
              <h2 className="mt-1 text-xl font-semibold">Saved trip briefs</h2>
            </div>
            <span className="border-border bg-card text-muted-foreground rounded-full border px-3 py-1 text-xs">
              {trips.length} saved
            </span>
          </div>
          {trips.length ? (
            <div className="grid gap-3">
              {trips.slice(0, 4).map((trip) => (
                <SavedTripCard
                  key={trip.id}
                  trip={trip}
                  deleting={deletingId === trip.id}
                  onDelete={(id) => void deleteTrip(id)}
                />
              ))}
            </div>
          ) : (
            <EmptyState
              title="Nothing saved just yet"
              description="When you save a trip brief from the planner, it will be waiting here."
              action={
                <Link
                  href="/planner"
                  className="text-primary text-sm font-medium hover:underline"
                >
                  Start a trip brief{" "}
                  <ArrowRight aria-hidden className="inline size-4" />
                </Link>
              }
            />
          )}
          {trips.length > 4 ? (
            <p className="text-muted-foreground mt-3 text-xs">
              Showing the four most relevant saved briefs.
            </p>
          ) : null}
        </section>

        <section>
          <div className="mb-4 flex items-end justify-between gap-4">
            <div>
              <p className="text-muted-foreground text-xs font-semibold tracking-[0.16em]">
                RECENT ACTIVITY
              </p>
              <h2 className="mt-1 text-xl font-semibold">Search history</h2>
            </div>
            <Clock3 aria-hidden className="text-muted-foreground size-5" />
          </div>
          {searches.length ? (
            <div className="divide-border border-border bg-card/50 divide-y rounded-2xl border px-4">
              {searches.slice(0, 6).map((search) => (
                <div key={search.id} className="flex items-center gap-3 py-4">
                  <span
                    className={`grid size-9 shrink-0 place-items-center rounded-xl ${
                      search.status === "success"
                        ? "bg-success/10 text-success"
                        : "bg-warning/10 text-warning"
                    }`}
                  >
                    {search.status === "success" ? (
                      <CheckCircle2 aria-hidden className="size-4" />
                    ) : (
                      <CircleAlert aria-hidden className="size-4" />
                    )}
                  </span>
                  <span className="min-w-0 flex-1">
                    <span className="block truncate text-sm font-medium capitalize">
                      {search.category} search
                    </span>
                    <span className="text-muted-foreground mt-1 block text-xs">
                      {search.result_count} result
                      {search.result_count === 1 ? "" : "s"} ·{" "}
                      {displayDate(search.created_at.slice(0, 10))}
                    </span>
                  </span>
                </div>
              ))}
            </div>
          ) : (
            <EmptyState
              title="Your searches will show up here"
              description="This list reflects completed provider searches from your trip-planning requests."
            />
          )}
        </section>
      </div>

      <section className="mt-12">
        <div className="mb-4 flex flex-wrap items-end justify-between gap-3">
          <div>
            <p className="text-muted-foreground text-xs font-semibold tracking-[0.16em]">
              A FEW IDEAS
            </p>
            <h2 className="mt-1 text-xl font-semibold">Where could you go?</h2>
          </div>
          <p className="text-muted-foreground text-xs">
            Inspiration only · no fares or availability implied
          </p>
        </div>
        <div className="grid gap-3 md:grid-cols-3">
          {travelIdeas.map((idea) => (
            <Link
              key={idea.place}
              href="/planner"
              className="group border-border bg-card/45 hover:bg-card rounded-2xl border p-4 transition"
            >
              <div className="flex items-center justify-between gap-4">
                <span>
                  <span className="block text-sm font-semibold">
                    {idea.place}
                  </span>
                  <span className="text-muted-foreground mt-1 block text-xs">
                    {idea.note}
                  </span>
                </span>
                <span className="bg-primary/10 text-primary group-hover:bg-primary group-hover:text-primary-foreground grid size-9 place-items-center rounded-xl transition">
                  <ArrowRight aria-hidden className="size-4" />
                </span>
              </div>
            </Link>
          ))}
        </div>
      </section>
    </div>
  );
}

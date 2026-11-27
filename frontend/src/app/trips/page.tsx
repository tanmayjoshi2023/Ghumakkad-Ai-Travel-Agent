"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import { ArrowRight, Luggage, Pencil, Trash2 } from "lucide-react";
import { SiteShell } from "@/components/layout/site-shell";
import { Badge } from "@/components/ui/badge";
import { ApiError, api } from "@/lib/api/client";
import { platformApi } from "@/lib/api/platform";
import type { SavedTrip } from "@/lib/api/types";

export default function TripsPage() {
  const [trips, setTrips] = useState<SavedTrip[]>([]);
  const [loading, setLoading] = useState(true);
  const [authError, setAuthError] = useState(false);
  const [editingId, setEditingId] = useState<string | null>(null);
  const [editTitle, setEditTitle] = useState("");
  const [editStatus, setEditStatus] = useState("saved");
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let cancelled = false;
    api
      .getSavedTrips()
      .then((list) => {
        if (!cancelled) setTrips(list);
      })
      .catch((err: unknown) => {
        if (cancelled) return;
        if (err instanceof ApiError && err.status === 401) {
          setAuthError(true);
        } else {
          setError(
            err instanceof Error ? err.message : "Could not load saved trips.",
          );
        }
      })
      .finally(() => {
        if (!cancelled) setLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, []);

  async function saveEdit(id: string) {
    if (!editTitle.trim()) return;
    try {
      const updated = await platformApi.updateSavedTrip(id, {
        title: editTitle.trim(),
        status: editStatus,
      });
      setTrips((prev) => prev.map((t) => (t.id === id ? updated : t)));
      setEditingId(null);
    } catch (err) {
      setError(
        err instanceof Error ? err.message : "Could not update saved trip.",
      );
    }
  }

  async function deleteTrip(id: string) {
    try {
      await api.deleteSavedTrip(id);
      setTrips((prev) => prev.filter((t) => t.id !== id));
    } catch (err) {
      setError(
        err instanceof Error ? err.message : "Could not delete saved trip.",
      );
    }
  }

  return (
    <SiteShell>
      <div className="section-wrap max-w-5xl space-y-6 py-8">
        <div className="flex flex-wrap items-end justify-between gap-4">
          <div>
            <p className="text-primary text-xs font-semibold tracking-wider uppercase">
              Saved Plans
            </p>
            <h1 className="font-heading mt-1 flex items-center gap-2 text-2xl font-extrabold sm:text-3xl">
              <Luggage aria-hidden className="text-primary size-6" />
              Saved Trips
            </h1>
          </div>
          <Link href="/planner" className="btn-ocean text-xs">
            Create or plan new trip
            <ArrowRight aria-hidden className="size-3.5" />
          </Link>
        </div>

        {authError ? (
          <section className="panel-surface p-6">
            <p className="text-sm font-semibold">
              Sign in to view and manage your saved trips.
            </p>
            <Link
              href="/login?next=/trips"
              className="btn-ocean mt-4 inline-flex text-xs"
            >
              Sign in
            </Link>
          </section>
        ) : loading ? (
          <p className="text-muted-foreground text-sm">
            Loading saved trips...
          </p>
        ) : trips.length === 0 ? (
          <section className="panel-surface p-8 text-center">
            <p className="text-muted-foreground text-sm">
              You have no saved trips yet. Open the AI planner or run a search
              to save your first journey.
            </p>
            <Link
              href="/planner"
              className="btn-ocean mt-4 inline-flex text-xs"
            >
              Open planner
            </Link>
          </section>
        ) : (
          <div className="grid gap-4 md:grid-cols-2">
            {trips.map((trip) => (
              <article key={trip.id} className="panel-surface p-5">
                {editingId === trip.id ? (
                  <div className="space-y-3">
                    <input
                      type="text"
                      value={editTitle}
                      onChange={(e) => setEditTitle(e.target.value)}
                      className="field-shell h-10"
                    />
                    <select
                      value={editStatus}
                      onChange={(e) => setEditStatus(e.target.value)}
                      className="field-shell h-10"
                    >
                      <option value="saved">saved</option>
                      <option value="planning">planning</option>
                      <option value="booked">booked</option>
                      <option value="completed">completed</option>
                    </select>
                    <div className="flex gap-2">
                      <button
                        type="button"
                        onClick={() => saveEdit(trip.id)}
                        className="btn-ocean rounded-lg px-3 py-1.5 text-xs"
                      >
                        Save
                      </button>
                      <button
                        type="button"
                        onClick={() => setEditingId(null)}
                        className="border-border rounded-lg border px-3 py-1.5 text-xs"
                      >
                        Cancel
                      </button>
                    </div>
                  </div>
                ) : (
                  <>
                    <div className="flex items-start justify-between gap-2">
                      <div>
                        <h2 className="font-heading text-lg font-bold">
                          {trip.title}
                        </h2>
                        <p className="text-muted-foreground text-xs">
                          {trip.origin} → {trip.destination} ·{" "}
                          {trip.departure_date}
                          {trip.return_date ? ` – ${trip.return_date}` : ""}
                        </p>
                      </div>
                      <Badge className="bg-secondary text-secondary-foreground capitalize">
                        {trip.status}
                      </Badge>
                    </div>

                    <div className="mt-4 flex flex-wrap items-center justify-between gap-2">
                      <Link
                        href={`/trips/${trip.id}`}
                        className="text-primary text-xs font-semibold hover:underline"
                      >
                        Open itinerary & budget workspace →
                      </Link>
                      <div className="flex gap-1.5">
                        <button
                          type="button"
                          onClick={() => {
                            setEditingId(trip.id);
                            setEditTitle(trip.title);
                            setEditStatus(trip.status);
                          }}
                          aria-label={`Edit ${trip.title}`}
                          className="border-border hover:bg-secondary rounded-lg border p-2"
                        >
                          <Pencil aria-hidden className="size-3.5" />
                        </button>
                        <button
                          type="button"
                          onClick={() => deleteTrip(trip.id)}
                          aria-label={`Delete ${trip.title}`}
                          className="border-border text-destructive hover:bg-coral/20 rounded-lg border p-2"
                        >
                          <Trash2 aria-hidden className="size-3.5" />
                        </button>
                      </div>
                    </div>
                  </>
                )}
              </article>
            ))}
          </div>
        )}

        {error ? (
          <p role="alert" className="text-destructive text-xs font-semibold">
            {error}
          </p>
        ) : null}
      </div>
    </SiteShell>
  );
}

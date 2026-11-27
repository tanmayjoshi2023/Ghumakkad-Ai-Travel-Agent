"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect, useState } from "react";
import { Check, RotateCcw, Save, SlidersHorizontal } from "lucide-react";
import { SiteShell } from "@/components/layout/site-shell";
import { platformApi, type SavedFiltersPayload } from "@/lib/api/platform";
import {
  clearActiveFilters,
  loadActiveFilters,
  saveActiveFilters,
} from "@/lib/search-session";

const AMENITY_OPTIONS = [
  "Free Wi-Fi",
  "Breakfast included",
  "Pool",
  "Parking",
  "Air conditioning",
  "Spa",
];

export default function FiltersPage() {
  const router = useRouter();
  const [maxFlightPrice, setMaxFlightPrice] = useState("");
  const [maxHotelPrice, setMaxHotelPrice] = useState("");
  const [minRating, setMinRating] = useState("");
  const [maxStops, setMaxStops] = useState("");
  const [maxDurationHours, setMaxDurationHours] = useState("");
  const [preferredClass, setPreferredClass] = useState<string>("");
  const [amenities, setAmenities] = useState<string[]>([]);
  const [promptEnabled, setPromptEnabled] = useState(true);
  const [statusMessage, setStatusMessage] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);

  useEffect(() => {
    let cancelled = false;
    const active = loadActiveFilters();
    void Promise.resolve().then(() => {
      if (cancelled || !active) return;
      if (active.max_flight_price != null)
        setMaxFlightPrice(String(active.max_flight_price));
      if (active.max_hotel_nightly_price != null)
        setMaxHotelPrice(String(active.max_hotel_nightly_price));
      if (active.min_hotel_rating != null)
        setMinRating(String(active.min_hotel_rating));
      if (active.max_stops != null) setMaxStops(String(active.max_stops));
      if (active.max_duration_minutes != null)
        setMaxDurationHours(
          String(Math.round(active.max_duration_minutes / 60)),
        );
      if (active.preferred_travel_class)
        setPreferredClass(active.preferred_travel_class);
      if (active.hotel_amenities) setAmenities(active.hotel_amenities);
    });

    platformApi
      .getPreferences()
      .then((prefs) => {
        if (cancelled) return;
        setPromptEnabled(prefs.filter_prompt_enabled);
        if (!active && prefs.saved_filters) {
          const sf = prefs.saved_filters;
          if (sf.max_flight_price != null)
            setMaxFlightPrice(String(sf.max_flight_price));
          if (sf.max_hotel_nightly_price != null)
            setMaxHotelPrice(String(sf.max_hotel_nightly_price));
          if (sf.min_hotel_rating != null)
            setMinRating(String(sf.min_hotel_rating));
          if (sf.max_stops != null) setMaxStops(String(sf.max_stops));
          if (sf.max_duration_minutes != null)
            setMaxDurationHours(
              String(Math.round(sf.max_duration_minutes / 60)),
            );
          if (sf.preferred_travel_class)
            setPreferredClass(sf.preferred_travel_class);
          if (sf.hotel_amenities) setAmenities(sf.hotel_amenities);
        }
      })
      .catch(() => undefined);
    return () => {
      cancelled = true;
    };
  }, []);

  function buildPayload(): SavedFiltersPayload {
    return {
      max_flight_price: maxFlightPrice ? Number(maxFlightPrice) : null,
      max_hotel_nightly_price: maxHotelPrice ? Number(maxHotelPrice) : null,
      min_hotel_rating: minRating ? Number(minRating) : null,
      max_stops: maxStops !== "" ? Number(maxStops) : null,
      max_duration_minutes: maxDurationHours
        ? Number(maxDurationHours) * 60
        : null,
      preferred_travel_class: preferredClass
        ? (preferredClass as SavedFiltersPayload["preferred_travel_class"])
        : null,
      hotel_amenities: amenities,
    };
  }

  function toggleAmenity(item: string) {
    setAmenities((prev) =>
      prev.includes(item) ? prev.filter((x) => x !== item) : [...prev, item],
    );
  }

  async function applyToCurrentSearch() {
    const payload = buildPayload();
    saveActiveFilters(payload);
    try {
      await platformApi.recordFilterUsage(payload);
    } catch {
      // Ignore if anonymous; session filter still applies.
    }
    router.push("/search-results");
  }

  async function savePreferredFilters() {
    setSaving(true);
    setStatusMessage(null);
    try {
      const payload = buildPayload();
      await platformApi.updatePreferences({
        saved_filters: payload,
        filter_prompt_enabled: promptEnabled,
      });
      setStatusMessage(
        "Preferred filters saved to your account. Future searches will ask before applying them.",
      );
    } catch (err) {
      setStatusMessage(
        err instanceof Error
          ? err.message
          : "Sign in to save preferred filters across sessions.",
      );
    } finally {
      setSaving(false);
    }
  }

  function resetAll() {
    setMaxFlightPrice("");
    setMaxHotelPrice("");
    setMinRating("");
    setMaxStops("");
    setMaxDurationHours("");
    setPreferredClass("");
    setAmenities([]);
    clearActiveFilters();
    setStatusMessage("Active filters cleared.");
  }

  return (
    <SiteShell>
      <div className="section-wrap max-w-4xl space-y-6 py-8">
        <div className="flex flex-wrap items-end justify-between gap-4">
          <div>
            <p className="text-primary text-xs font-semibold tracking-wider uppercase">
              Dedicated Filter Controls
            </p>
            <h1 className="font-heading mt-1 flex items-center gap-2 text-2xl font-extrabold sm:text-3xl">
              <SlidersHorizontal aria-hidden className="text-primary size-6" />
              Filters & Opt-In Preferences
            </h1>
            <p className="text-muted-foreground mt-1 text-sm">
              Set price ceilings, stops, duration, ratings, and amenities. Saved
              filters always prompt before modifying your search results.
            </p>
          </div>
          <Link
            href="/search-results"
            className="text-primary text-xs font-semibold hover:underline"
          >
            Back to Search Results →
          </Link>
        </div>

        <section className="panel-surface space-y-6 p-6">
          <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
            <div>
              <label htmlFor="f-max-flight" className="field-label">
                Max flight fare
              </label>
              <input
                id="f-max-flight"
                type="number"
                min={0}
                value={maxFlightPrice}
                onChange={(e) => setMaxFlightPrice(e.target.value)}
                placeholder="No limit"
                className="field-shell h-11"
              />
            </div>

            <div>
              <label htmlFor="f-max-hotel" className="field-label">
                Max hotel nightly price
              </label>
              <input
                id="f-max-hotel"
                type="number"
                min={0}
                value={maxHotelPrice}
                onChange={(e) => setMaxHotelPrice(e.target.value)}
                placeholder="No limit"
                className="field-shell h-11"
              />
            </div>

            <div>
              <label htmlFor="f-rating" className="field-label">
                Minimum hotel rating (0–5)
              </label>
              <input
                id="f-rating"
                type="number"
                min={0}
                max={5}
                step={0.1}
                value={minRating}
                onChange={(e) => setMinRating(e.target.value)}
                placeholder="Any rating"
                className="field-shell h-11"
              />
            </div>

            <div>
              <label htmlFor="f-stops" className="field-label">
                Maximum flight stops
              </label>
              <select
                id="f-stops"
                value={maxStops}
                onChange={(e) => setMaxStops(e.target.value)}
                className="field-shell h-11"
              >
                <option value="">Any stops</option>
                <option value="0">Non-stop only (0)</option>
                <option value="1">Up to 1 stop</option>
                <option value="2">Up to 2 stops</option>
              </select>
            </div>

            <div>
              <label htmlFor="f-duration" className="field-label">
                Maximum duration (hours)
              </label>
              <input
                id="f-duration"
                type="number"
                min={1}
                max={48}
                value={maxDurationHours}
                onChange={(e) => setMaxDurationHours(e.target.value)}
                placeholder="Any duration"
                className="field-shell h-11"
              />
            </div>

            <div>
              <label htmlFor="f-class" className="field-label">
                Preferred cabin class
              </label>
              <select
                id="f-class"
                value={preferredClass}
                onChange={(e) => setPreferredClass(e.target.value)}
                className="field-shell h-11"
              >
                <option value="">Any class</option>
                <option value="economy">Economy</option>
                <option value="premium_economy">Premium Economy</option>
                <option value="business">Business</option>
                <option value="first">First</option>
              </select>
            </div>
          </div>

          <div>
            <p className="field-label">Hotel amenities</p>
            <div className="flex flex-wrap gap-2">
              {AMENITY_OPTIONS.map((item) => {
                const active = amenities.includes(item);
                return (
                  <button
                    key={item}
                    type="button"
                    aria-pressed={active}
                    onClick={() => toggleAmenity(item)}
                    className={`rounded-full border px-3.5 py-1.5 text-xs font-semibold transition ${
                      active
                        ? "border-primary bg-primary text-primary-foreground"
                        : "border-border bg-background hover:bg-secondary"
                    }`}
                  >
                    {item}
                  </button>
                );
              })}
            </div>
          </div>

          <label className="border-border bg-background/60 flex items-center gap-3 rounded-xl border p-3.5 text-xs">
            <input
              type="checkbox"
              checked={promptEnabled}
              onChange={(e) => setPromptEnabled(e.target.checked)}
              className="size-4 accent-[#0B6E75]"
            />
            <span>
              Ask me before applying saved filters on future search results
              (opt-in only)
            </span>
          </label>

          {statusMessage ? (
            <p className="text-primary text-xs font-semibold">
              {statusMessage}
            </p>
          ) : null}

          <div className="flex flex-wrap items-center gap-3">
            <button
              type="button"
              onClick={applyToCurrentSearch}
              className="btn-ocean text-xs"
            >
              <Check aria-hidden className="size-4" />
              Apply to current results
            </button>
            <button
              type="button"
              disabled={saving}
              onClick={savePreferredFilters}
              className="btn-coral text-xs"
            >
              <Save aria-hidden className="size-4" />
              Save as preferred filters
            </button>
            <button
              type="button"
              onClick={resetAll}
              className="border-border bg-background hover:bg-secondary inline-flex items-center gap-1.5 rounded-xl border px-4 py-2.5 text-xs font-semibold transition"
            >
              <RotateCcw aria-hidden className="size-3.5" />
              Reset / Clear
            </button>
          </div>
        </section>
      </div>
    </SiteShell>
  );
}

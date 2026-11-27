"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import {
  Check,
  Coins,
  LocateFixed,
  MapPin,
  Plane,
  SlidersHorizontal,
  Sparkles,
} from "lucide-react";
import { SiteShell } from "@/components/layout/site-shell";
import { ThemeToggle, useTheme } from "@/components/theme/theme-provider";
import { ApiError, api } from "@/lib/api/client";
import {
  platformApi,
  REGIONAL_CURRENCIES,
  TRAVEL_INTERESTS,
  type CurrencyConvertResponse,
  type PlatformProfile,
  type RankedAirport,
  type UserPreferences,
} from "@/lib/api/platform";
import { resolveClientCurrency } from "@/lib/currency";

export default function PreferencesPage() {
  const { theme, setTheme } = useTheme();
  const [profile, setProfile] = useState<PlatformProfile | null>(null);
  const [prefs, setPrefs] = useState<UserPreferences | null>(null);
  const [authError, setAuthError] = useState(false);
  const [loading, setLoading] = useState(true);
  const [notice, setNotice] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  const [city, setCity] = useState("");
  const [stateName, setStateName] = useState("");
  const [country, setCountry] = useState("");
  const [countryCode, setCountryCode] = useState("IN");
  const [currency, setCurrency] = useState(
    () => resolveClientCurrency({}).currency,
  );
  const [preferredAirport, setPreferredAirport] = useState("");
  const [nearbyAirports, setNearbyAirports] = useState<RankedAirport[]>([]);
  const [interests, setInterests] = useState<string[]>([]);
  const [ratePreview, setRatePreview] =
    useState<CurrencyConvertResponse | null>(null);
  const [gpsStatus, setGpsStatus] = useState<string | null>(null);

  useEffect(() => {
    Promise.all([platformApi.getProfile(), platformApi.getPreferences()])
      .then(([prof, prefData]) => {
        setProfile(prof);
        setPrefs(prefData);
        setCurrency(resolveClientCurrency({ profile: prof }).currency);
        setPreferredAirport(prof.preferred_departure_airport ?? "");
        setInterests(prefData.travel_interests ?? []);
        if (
          prof.theme_preference === "dark" ||
          prof.theme_preference === "light"
        ) {
          setTheme(prof.theme_preference);
        }
        const loc = prof.default_location;
        if (loc) {
          setCity(loc.city ?? "");
          setStateName(loc.state ?? "");
          setCountry(loc.country ?? "");
          setCountryCode(loc.country_code || "IN");
          if (loc.latitude && loc.longitude) {
            void platformApi
              .nearbyAirports({
                latitude: Number(loc.latitude),
                longitude: Number(loc.longitude),
                country_code: loc.country_code,
              })
              .then(setNearbyAirports)
              .catch(() => undefined);
          } else if (loc.city) {
            void platformApi
              .resolveAirport({
                query: loc.city,
                country_code: loc.country_code,
              })
              .then((res) =>
                setNearbyAirports(
                  res.selected_airport
                    ? [res.selected_airport, ...res.alternatives]
                    : res.alternatives,
                ),
              )
              .catch(() => undefined);
          }
        }
      })
      .catch((err) => {
        if (err instanceof ApiError && err.status === 401) {
          setAuthError(true);
        } else {
          setError(
            err instanceof Error ? err.message : "Could not load preferences.",
          );
        }
      })
      .finally(() => setLoading(false));
  }, [setTheme]);

  useEffect(() => {
    if (!currency) return;
    platformApi
      .convertCurrency({ amount: 100, source: "USD", target: currency })
      .then(setRatePreview)
      .catch(() => undefined);
  }, [currency]);

  async function saveHomeAndAirports(event: React.FormEvent) {
    event.preventDefault();
    setNotice(null);
    setError(null);
    try {
      if (city.trim() && country.trim() && countryCode.trim().length === 2) {
        const res = await platformApi.resolveAirport({
          query: `${city.trim()}, ${country.trim()}`,
          country_code: countryCode.trim().toUpperCase(),
        });
        const lat = res.location.latitude ?? undefined;
        const lon = res.location.longitude ?? undefined;
        const existingId = profile?.default_location?.id;
        if (existingId) {
          await api.updateLocation(existingId, {
            label: "Home",
            city: city.trim(),
            state: stateName.trim() || null,
            country: country.trim(),
            country_code: countryCode.trim().toUpperCase(),
            latitude: lat,
            longitude: lon,
            coordinates_storage_consent: false,
          });
        } else {
          const created = await api.createLocation({
            label: "Home",
            source: "manual",
            city: city.trim(),
            state: stateName.trim() || null,
            country: country.trim(),
            country_code: countryCode.trim().toUpperCase(),
            district: null,
            locality: null,
            postal_code: null,
            latitude: lat,
            longitude: lon,
            coordinates_storage_consent: false,
          });
          await api.setDefaultLocation(created.id);
        }
        setNearbyAirports(
          res.selected_airport
            ? [res.selected_airport, ...res.alternatives]
            : res.alternatives,
        );
      }

      const updatedProfile = await platformApi.updateProfile({
        preferred_currency: currency,
        preferred_departure_airport: preferredAirport.trim()
          ? preferredAirport.trim().toUpperCase()
          : null,
        country_code: countryCode.trim().toUpperCase(),
        theme_preference: theme,
      });
      setProfile(updatedProfile);
      setNotice(
        "Home location, airport preference, and regional currency saved.",
      );
    } catch (err) {
      setError(
        err instanceof Error ? err.message : "Could not update preferences.",
      );
    }
  }

  function requestGpsNearby() {
    if (typeof navigator === "undefined" || !navigator.geolocation) {
      setGpsStatus("Browser geolocation is unavailable in this environment.");
      return;
    }
    setGpsStatus("Requesting browser permission for current coordinates...");
    navigator.geolocation.getCurrentPosition(
      (position) => {
        const { latitude, longitude } = position.coords;
        setGpsStatus(
          `Detected GPS coordinates (${latitude.toFixed(3)}, ${longitude.toFixed(3)}). Select a nearby airport below without overwriting your saved Home city unless you edit and save it.`,
        );
        void platformApi
          .nearbyAirports({ latitude, longitude })
          .then(setNearbyAirports)
          .catch(() => undefined);
      },
      () => {
        setGpsStatus(
          "GPS permission denied or unavailable. Enter your city manually above.",
        );
      },
    );
  }

  function toggleInterest(item: string) {
    setInterests((prev) =>
      prev.includes(item) ? prev.filter((x) => x !== item) : [...prev, item],
    );
  }

  async function saveInterests() {
    setError(null);
    setNotice(null);
    try {
      const updated = await platformApi.updatePreferences({
        travel_interests: interests,
      });
      setPrefs(updated);
      setNotice("Travel interests updated for personalized recommendations.");
    } catch (err) {
      setError(
        err instanceof Error ? err.message : "Could not save interests.",
      );
    }
  }

  return (
    <SiteShell>
      <div className="section-wrap max-w-4xl space-y-6 py-8">
        <div className="flex flex-wrap items-center justify-between gap-4">
          <div>
            <p className="text-primary text-xs font-semibold tracking-wider uppercase">
              Personalization & Smart Defaults
            </p>
            <h1 className="font-heading mt-1 flex items-center gap-2 text-2xl font-extrabold sm:text-3xl">
              <SlidersHorizontal aria-hidden className="text-primary size-6" />
              My Preferences
            </h1>
          </div>
          <ThemeToggle />
        </div>

        {authError ? (
          <section className="panel-surface p-6">
            <p className="text-sm font-semibold">
              Sign in to customize your home location, airport hub, currency,
              and travel interests.
            </p>
            <Link
              href="/login?next=/preferences"
              className="btn-ocean mt-4 inline-flex text-xs"
            >
              Sign in
            </Link>
          </section>
        ) : loading ? (
          <p className="text-muted-foreground text-sm">
            Loading preferences...
          </p>
        ) : (
          <>
            {notice ? (
              <p className="border-primary/40 bg-secondary text-primary rounded-xl border p-3.5 text-xs font-semibold">
                {notice}
              </p>
            ) : null}
            {error ? (
              <p
                role="alert"
                className="border-coral/50 bg-coral/15 text-destructive rounded-xl border p-3.5 text-xs font-semibold"
              >
                {error}
              </p>
            ) : null}

            <form
              onSubmit={saveHomeAndAirports}
              className="panel-surface space-y-5 p-6"
            >
              <div className="flex flex-wrap items-center justify-between gap-3">
                <h2 className="font-heading flex items-center gap-2 text-lg font-bold">
                  <MapPin aria-hidden className="text-primary size-5" />
                  Default Home Location & Departure Airport
                </h2>
                <button
                  type="button"
                  onClick={requestGpsNearby}
                  className="border-border hover:bg-secondary inline-flex items-center gap-1.5 rounded-xl border px-3 py-1.5 text-xs font-semibold transition"
                >
                  <LocateFixed aria-hidden className="size-3.5" />
                  Find nearby airports via GPS
                </button>
              </div>

              {gpsStatus ? (
                <p className="text-muted-foreground text-xs">{gpsStatus}</p>
              ) : null}

              <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
                <div>
                  <label htmlFor="pref-city" className="field-label">
                    Home city
                  </label>
                  <input
                    id="pref-city"
                    type="text"
                    value={city}
                    onChange={(e) => setCity(e.target.value)}
                    placeholder="e.g. Ludhiana"
                    className="field-shell h-10"
                  />
                </div>
                <div>
                  <label htmlFor="pref-state" className="field-label">
                    State / Province
                  </label>
                  <input
                    id="pref-state"
                    type="text"
                    value={stateName}
                    onChange={(e) => setStateName(e.target.value)}
                    placeholder="e.g. Punjab"
                    className="field-shell h-10"
                  />
                </div>
                <div>
                  <label htmlFor="pref-country" className="field-label">
                    Country
                  </label>
                  <input
                    id="pref-country"
                    type="text"
                    value={country}
                    onChange={(e) => setCountry(e.target.value)}
                    placeholder="e.g. India"
                    className="field-shell h-10"
                  />
                </div>
                <div>
                  <label htmlFor="pref-cc" className="field-label">
                    Country code (ISO-2)
                  </label>
                  <input
                    id="pref-cc"
                    type="text"
                    maxLength={2}
                    value={countryCode}
                    onChange={(e) =>
                      setCountryCode(e.target.value.toUpperCase())
                    }
                    className="field-shell h-10"
                  />
                </div>
              </div>

              <div className="grid gap-4 sm:grid-cols-2">
                <div>
                  <label htmlFor="pref-airport" className="field-label">
                    Preferred departure airport (IATA)
                  </label>
                  <div className="relative">
                    <Plane
                      aria-hidden
                      className="text-primary pointer-events-none absolute top-3 left-3 size-4"
                    />
                    <input
                      id="pref-airport"
                      type="text"
                      maxLength={3}
                      value={preferredAirport}
                      onChange={(e) =>
                        setPreferredAirport(e.target.value.toUpperCase())
                      }
                      placeholder="Auto-select best nearby hub (e.g. IXC, DEL)"
                      className="field-shell h-10 pl-9"
                    />
                  </div>
                </div>

                <div>
                  <label htmlFor="pref-currency" className="field-label">
                    Regional display currency
                  </label>
                  <div className="border-input bg-card focus-within:border-ring focus-within:ring-ring/25 flex h-10 w-full items-stretch overflow-hidden rounded-xl border shadow-xs focus-within:ring-2">
                    <span
                      aria-hidden
                      className="border-border bg-surface text-coral flex shrink-0 items-center border-r px-3"
                    >
                      <Coins className="size-4" />
                    </span>
                    <select
                      id="pref-currency"
                      value={currency}
                      onChange={(e) => setCurrency(e.target.value)}
                      className="text-foreground min-w-0 flex-1 bg-transparent px-3 text-sm outline-none"
                    >
                      {REGIONAL_CURRENCIES.map((item) => (
                        <option key={item.code} value={item.code}>
                          {item.label}
                        </option>
                      ))}
                    </select>
                  </div>
                  {ratePreview ? (
                    <p className="text-muted-foreground mt-1 text-[11px]">
                      {ratePreview.available && ratePreview.conversion
                        ? `100 USD ≈ ${ratePreview.conversion.converted_amount} ${ratePreview.target_currency} (${ratePreview.conversion.provider})`
                        : ratePreview.message}
                    </p>
                  ) : null}
                </div>
              </div>

              {nearbyAirports.length > 0 ? (
                <div>
                  <p className="field-label">Ranked regional airport hubs</p>
                  <div className="grid gap-2 sm:grid-cols-2">
                    {nearbyAirports.map((airport) => (
                      <button
                        key={airport.iata}
                        type="button"
                        onClick={() => setPreferredAirport(airport.iata)}
                        className={`rounded-xl border p-3 text-left text-xs transition ${
                          preferredAirport === airport.iata
                            ? "border-primary bg-primary/15"
                            : "border-border bg-background/60 hover:bg-secondary"
                        }`}
                      >
                        <div className="flex items-center justify-between font-bold">
                          <span>
                            {airport.iata} · {airport.name}
                          </span>
                          <span>{airport.distance_km} km</span>
                        </div>
                        <p className="text-muted-foreground mt-1">
                          {airport.reason}
                        </p>
                      </button>
                    ))}
                  </div>
                </div>
              ) : null}

              <button type="submit" className="btn-ocean text-xs">
                <Check aria-hidden className="size-4" />
                Save home, airport & currency
              </button>
            </form>

            <section className="panel-surface space-y-4 p-6">
              <h2 className="font-heading flex items-center gap-2 text-lg font-bold">
                <Sparkles aria-hidden className="text-coral size-5" />
                Travel Interests
              </h2>
              <p className="text-muted-foreground text-xs">
                Select categories to personalize{" "}
                <Link
                  href="/recommendations"
                  className="text-primary font-semibold hover:underline"
                >
                  Travel Recommendations
                </Link>
                .
              </p>
              <div className="flex flex-wrap gap-2">
                {TRAVEL_INTERESTS.map((item) => {
                  const active = interests.includes(item);
                  return (
                    <button
                      key={item}
                      type="button"
                      onClick={() => toggleInterest(item)}
                      className={`rounded-full border px-3.5 py-1.5 text-xs font-semibold capitalize transition ${
                        active
                          ? "border-primary bg-primary text-primary-foreground"
                          : "border-border bg-background hover:bg-secondary"
                      }`}
                    >
                      {item.replace("_", " ")}
                    </button>
                  );
                })}
              </div>

              {prefs?.inferred_interests.length ? (
                <p className="text-muted-foreground text-xs">
                  Inferred from searches: {prefs.inferred_interests.join(", ")}
                </p>
              ) : null}

              <button
                type="button"
                onClick={saveInterests}
                className="btn-coral text-xs"
              >
                Save travel interests
              </button>
            </section>
          </>
        )}
      </div>
    </SiteShell>
  );
}

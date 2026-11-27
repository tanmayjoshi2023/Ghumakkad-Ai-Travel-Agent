"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import {
  Bell,
  Check,
  Coins,
  Compass,
  Globe2,
  Lock,
  Palette,
  Settings,
  ShieldCheck,
  UserCheck,
} from "lucide-react";
import { SiteShell } from "@/components/layout/site-shell";
import { ThemeToggle, useTheme } from "@/components/theme/theme-provider";
import { ApiError } from "@/lib/api/client";
import {
  platformApi,
  REGIONAL_CURRENCIES,
  TRAVEL_INTERESTS,
  type PlatformProfile,
  type UserPreferences,
} from "@/lib/api/platform";
import { COUNTRY_OPTIONS, resolveClientCurrency } from "@/lib/currency";

type NotificationPrefs = {
  trip_updates: boolean;
  fare_alerts: boolean;
  itinerary_reminders: boolean;
  email_summaries: boolean;
};

const DEFAULT_NOTIFICATIONS: NotificationPrefs = {
  trip_updates: true,
  fare_alerts: true,
  itinerary_reminders: true,
  email_summaries: false,
};

export default function SettingsPage() {
  const { theme, setTheme } = useTheme();
  const [profile, setProfile] = useState<PlatformProfile | null>(null);
  const [prefs, setPrefs] = useState<UserPreferences | null>(null);

  // Account
  const [fullName, setFullName] = useState("");

  // Regional Preferences
  const [countryCode, setCountryCode] = useState("IN");
  const [currency, setCurrency] = useState(
    () => resolveClientCurrency({}).currency,
  );
  const [locale, setLocale] = useState("en-IN");
  const [timezoneName, setTimezoneName] = useState("Asia/Kolkata");

  // Travel Preferences summary
  const [preferredAirport, setPreferredAirport] = useState("");
  const [travelInterests, setTravelInterests] = useState<string[]>([]);

  // Notification toggles persisted in preferences.additional_preferences.notifications
  const [notifications, setNotifications] = useState<NotificationPrefs>(
    DEFAULT_NOTIFICATIONS,
  );

  const [authError, setAuthError] = useState(false);
  const [loading, setLoading] = useState(true);
  const [savingSection, setSavingSection] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    Promise.all([platformApi.getProfile(), platformApi.getPreferences()])
      .then(([prof, prefData]) => {
        setProfile(prof);
        setPrefs(prefData);
        setFullName(prof.full_name);

        const resolvedCountry =
          prof.country_code || prof.default_location?.country_code || "IN";
        setCountryCode(resolvedCountry);
        const resolved = resolveClientCurrency({ profile: prof });
        setCurrency(resolved.currency);
        setLocale(prof.locale || "en-IN");
        setTimezoneName(prof.timezone_name || "Asia/Kolkata");
        setPreferredAirport(prof.preferred_departure_airport ?? "");
        setTravelInterests(prefData.travel_interests ?? []);

        const storedNotifs = (prefData.additional_preferences?.notifications ??
          {}) as Partial<NotificationPrefs>;
        setNotifications({
          trip_updates:
            typeof storedNotifs.trip_updates === "boolean"
              ? storedNotifs.trip_updates
              : DEFAULT_NOTIFICATIONS.trip_updates,
          fare_alerts:
            typeof storedNotifs.fare_alerts === "boolean"
              ? storedNotifs.fare_alerts
              : DEFAULT_NOTIFICATIONS.fare_alerts,
          itinerary_reminders:
            typeof storedNotifs.itinerary_reminders === "boolean"
              ? storedNotifs.itinerary_reminders
              : DEFAULT_NOTIFICATIONS.itinerary_reminders,
          email_summaries:
            typeof storedNotifs.email_summaries === "boolean"
              ? storedNotifs.email_summaries
              : DEFAULT_NOTIFICATIONS.email_summaries,
        });

        if (
          prof.theme_preference === "dark" ||
          prof.theme_preference === "light"
        ) {
          setTheme(prof.theme_preference);
        }
      })
      .catch((err) => {
        if (err instanceof ApiError && err.status === 401) {
          setAuthError(true);
        } else {
          setError(
            err instanceof Error ? err.message : "Could not load settings.",
          );
        }
      })
      .finally(() => setLoading(false));
  }, [setTheme]);

  function handleCountrySelect(nextCode: string) {
    setCountryCode(nextCode);
    const match = COUNTRY_OPTIONS.find((item) => item.code === nextCode);
    if (match) {
      // Automatically suggest country's currency/locale unless user changes currency next
      setCurrency(match.currency);
      setLocale(match.locale);
      setTimezoneName(match.timezone);
    }
  }

  async function saveAccount(event: React.FormEvent) {
    event.preventDefault();
    setNotice(null);
    setError(null);
    setSavingSection("account");
    try {
      const updated = await platformApi.updateProfile({
        full_name: fullName.trim(),
      });
      setProfile(updated);
      setNotice("Account profile updated.");
    } catch (err) {
      setError(
        err instanceof Error ? err.message : "Could not save account details.",
      );
    } finally {
      setSavingSection(null);
    }
  }

  async function saveRegional(event: React.FormEvent) {
    event.preventDefault();
    setNotice(null);
    setError(null);
    setSavingSection("regional");
    try {
      const updated = await platformApi.updateProfile({
        country_code: countryCode,
        preferred_currency: currency,
        locale: locale.trim() || "en-IN",
        timezone_name: timezoneName.trim() || "Asia/Kolkata",
      });
      setProfile(updated);
      setNotice(
        `Regional preferences saved (${updated.preferred_currency}). Historical saved trips keep their original currency.`,
      );
    } catch (err) {
      setError(
        err instanceof Error
          ? err.message
          : "Could not save regional settings.",
      );
    } finally {
      setSavingSection(null);
    }
  }

  async function saveTravelPreferences(event: React.FormEvent) {
    event.preventDefault();
    setNotice(null);
    setError(null);
    setSavingSection("travel");
    try {
      const [updatedProfile, updatedPrefs] = await Promise.all([
        platformApi.updateProfile({
          preferred_departure_airport:
            preferredAirport.trim().toUpperCase() || null,
        }),
        platformApi.updatePreferences({
          travel_interests: travelInterests,
        }),
      ]);
      setProfile(updatedProfile);
      setPrefs(updatedPrefs);
      setNotice("Travel preferences saved.");
    } catch (err) {
      setError(
        err instanceof Error
          ? err.message
          : "Could not save travel preferences.",
      );
    } finally {
      setSavingSection(null);
    }
  }

  async function saveAppearance(nextMode: "light" | "dark") {
    setTheme(nextMode);
    setNotice(null);
    setError(null);
    try {
      const updated = await platformApi.updateProfile({
        theme_preference: nextMode,
      });
      setProfile(updated);
      setNotice(`Appearance updated to ${nextMode} mode.`);
    } catch (err) {
      setError(
        err instanceof Error ? err.message : "Could not persist theme mode.",
      );
    }
  }

  async function saveNotifications(nextNotifs: NotificationPrefs) {
    setNotifications(nextNotifs);
    setNotice(null);
    setError(null);
    try {
      const updated = await platformApi.updatePreferences({
        additional_preferences: {
          ...(prefs?.additional_preferences ?? {}),
          notifications: nextNotifs,
        },
      });
      setPrefs(updated);
      setNotice("Notification preferences updated.");
    } catch (err) {
      setError(
        err instanceof Error
          ? err.message
          : "Could not save notification preferences.",
      );
    }
  }

  function toggleInterest(tag: string) {
    setTravelInterests((prev) =>
      prev.includes(tag) ? prev.filter((item) => item !== tag) : [...prev, tag],
    );
  }

  return (
    <SiteShell>
      <div className="section-wrap max-w-4xl space-y-6 py-8">
        <div className="flex flex-wrap items-center justify-between gap-4">
          <div>
            <p className="text-primary text-xs font-semibold tracking-wider uppercase">
              Ghumakkad Account Workspace
            </p>
            <h1 className="font-heading mt-1 flex items-center gap-2 text-2xl font-extrabold sm:text-3xl">
              <Settings aria-hidden className="text-primary size-6" />
              Settings
            </h1>
            <p className="text-muted-foreground mt-1 text-xs">
              Manage your profile, home currency, travel interests, theme, and
              privacy controls.
            </p>
          </div>
          <ThemeToggle />
        </div>

        {authError ? (
          <section className="panel-surface p-6">
            <p className="text-sm font-semibold">
              Sign in to update your account, currency, and workspace settings.
            </p>
            <Link
              href="/login?next=/settings"
              className="btn-adventure mt-4 inline-flex text-xs"
            >
              Sign in
            </Link>
          </section>
        ) : loading ? (
          <p className="text-muted-foreground text-sm">Loading settings...</p>
        ) : (
          <>
            {notice ? (
              <p
                role="status"
                className="border-primary/40 bg-secondary text-foreground rounded-xl border p-3.5 text-xs font-semibold"
              >
                {notice}
              </p>
            ) : null}
            {error ? (
              <p
                role="alert"
                className="border-destructive/40 bg-destructive/10 text-destructive rounded-xl border p-3.5 text-xs font-semibold"
              >
                {error}
              </p>
            ) : null}

            {/* 1. Account */}
            <form
              id="account"
              onSubmit={saveAccount}
              className="panel-surface space-y-4 p-6"
            >
              <div className="flex items-center justify-between gap-3">
                <h2 className="font-heading flex items-center gap-2 text-lg font-bold">
                  <UserCheck aria-hidden className="text-primary size-4" />
                  1. Account
                </h2>
                <span className="border-border bg-surface text-muted-foreground rounded-full border px-2.5 py-0.5 text-[11px] font-medium">
                  Verified account
                </span>
              </div>

              <div className="grid gap-4 sm:grid-cols-2">
                <div>
                  <label htmlFor="set-name" className="field-label">
                    Full name
                  </label>
                  <input
                    id="set-name"
                    type="text"
                    value={fullName}
                    onChange={(e) => setFullName(e.target.value)}
                    className="field-shell h-11"
                  />
                </div>
                <div>
                  <label htmlFor="set-email" className="field-label">
                    Account email
                  </label>
                  <input
                    id="set-email"
                    type="email"
                    value={profile?.email ?? ""}
                    disabled
                    className="field-shell bg-surface text-muted-foreground h-11"
                  />
                </div>
              </div>

              <button
                type="submit"
                disabled={savingSection === "account"}
                className="btn-adventure text-xs"
              >
                <Check aria-hidden className="size-4" />
                Save account
              </button>
            </form>

            {/* 2. Regional Preferences */}
            <form
              id="regional"
              onSubmit={saveRegional}
              className="panel-surface space-y-4 p-6"
            >
              <div>
                <h2 className="font-heading flex items-center gap-2 text-lg font-bold">
                  <Globe2 aria-hidden className="text-primary size-4" />
                  2. Regional Preferences
                </h2>
                <p className="text-muted-foreground mt-1 text-xs">
                  Country selection sets your default regional currency cleanly
                  ( e.g. India → INR ₹). You can override currency anytime
                  without changing saved trip currencies.
                </p>
              </div>

              <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
                <div>
                  <label htmlFor="set-country" className="field-label">
                    Country / Region
                  </label>
                  <select
                    id="set-country"
                    value={countryCode}
                    onChange={(e) => handleCountrySelect(e.target.value)}
                    className="field-shell h-11"
                  >
                    {COUNTRY_OPTIONS.map((c) => (
                      <option key={c.code} value={c.code}>
                        {c.name} ({c.code})
                      </option>
                    ))}
                  </select>
                </div>

                <div>
                  <label htmlFor="set-currency" className="field-label">
                    Preferred Currency
                  </label>
                  <div className="border-input bg-card focus-within:border-ring focus-within:ring-ring/25 flex h-11 w-full items-stretch overflow-hidden rounded-xl border shadow-xs focus-within:ring-2">
                    <span
                      aria-hidden
                      className="border-border bg-surface text-primary flex shrink-0 items-center border-r px-3"
                    >
                      <Coins className="size-4" />
                    </span>
                    <select
                      id="set-currency"
                      value={currency}
                      onChange={(e) => setCurrency(e.target.value)}
                      className="text-foreground min-w-0 flex-1 bg-transparent px-3 text-sm font-semibold outline-none"
                    >
                      {REGIONAL_CURRENCIES.map((item) => (
                        <option key={item.code} value={item.code}>
                          {item.label}
                        </option>
                      ))}
                    </select>
                  </div>
                </div>

                <div>
                  <label htmlFor="set-locale" className="field-label">
                    Language / Number Locale
                  </label>
                  <input
                    id="set-locale"
                    type="text"
                    value={locale}
                    onChange={(e) => setLocale(e.target.value)}
                    placeholder="e.g. en-IN, en-US"
                    className="field-shell h-11"
                  />
                </div>

                <div>
                  <label htmlFor="set-tz" className="field-label">
                    Timezone
                  </label>
                  <input
                    id="set-tz"
                    type="text"
                    value={timezoneName}
                    onChange={(e) => setTimezoneName(e.target.value)}
                    placeholder="e.g. Asia/Kolkata"
                    className="field-shell h-11"
                  />
                </div>
              </div>

              <button
                type="submit"
                disabled={savingSection === "regional"}
                className="btn-adventure text-xs"
              >
                <Check aria-hidden className="size-4" />
                Save regional preferences
              </button>
            </form>

            {/* 3. Travel Preferences */}
            <form
              id="travel"
              onSubmit={saveTravelPreferences}
              className="panel-surface space-y-4 p-6"
            >
              <div className="flex flex-wrap items-center justify-between gap-2">
                <h2 className="font-heading flex items-center gap-2 text-lg font-bold">
                  <Compass aria-hidden className="text-primary size-4" />
                  3. Travel Preferences
                </h2>
                <Link
                  href="/preferences"
                  className="text-primary text-xs font-semibold hover:underline"
                >
                  Open full Home Hub & Airport Rankings →
                </Link>
              </div>

              <div className="grid gap-4 sm:grid-cols-2">
                <div>
                  <label htmlFor="set-airport" className="field-label">
                    Preferred departure airport (IATA code)
                  </label>
                  <input
                    id="set-airport"
                    type="text"
                    maxLength={3}
                    value={preferredAirport}
                    onChange={(e) =>
                      setPreferredAirport(e.target.value.toUpperCase())
                    }
                    placeholder="e.g. DEL, BOM, ATQ"
                    className="field-shell h-11 uppercase"
                  />
                </div>
                <div>
                  <p className="field-label">Home Location</p>
                  <div className="border-border bg-surface flex h-11 items-center justify-between rounded-xl border px-3 text-xs">
                    <span className="truncate font-medium">
                      {profile?.default_location
                        ? `${profile.default_location.city ?? profile.default_location.label}, ${profile.default_location.country}`
                        : "Not set yet"}
                    </span>
                    <Link
                      href="/onboarding"
                      className="text-primary ml-2 shrink-0 font-semibold hover:underline"
                    >
                      Change
                    </Link>
                  </div>
                </div>
              </div>

              <div>
                <p className="field-label">Exploration Interests</p>
                <div className="flex flex-wrap gap-2">
                  {TRAVEL_INTERESTS.map((tag) => {
                    const active = travelInterests.includes(tag);
                    return (
                      <button
                        key={tag}
                        type="button"
                        onClick={() => toggleInterest(tag)}
                        aria-pressed={active}
                        className={`rounded-full border px-3 py-1 text-xs font-medium capitalize transition ${
                          active
                            ? "border-primary bg-primary text-primary-foreground"
                            : "border-border bg-surface text-foreground hover:bg-secondary"
                        }`}
                      >
                        {tag.replace("_", " ")}
                      </button>
                    );
                  })}
                </div>
              </div>

              <button
                type="submit"
                disabled={savingSection === "travel"}
                className="btn-adventure text-xs"
              >
                <Check aria-hidden className="size-4" />
                Save travel preferences
              </button>
            </form>

            {/* 4. Appearance */}
            <section id="appearance" className="panel-surface space-y-4 p-6">
              <h2 className="font-heading flex items-center gap-2 text-lg font-bold">
                <Palette aria-hidden className="text-primary size-4" />
                4. Appearance
              </h2>
              <p className="text-muted-foreground text-xs">
                Switch cleanly between Daylight Off-White and Midnight Navy dark
                mode across the platform.
              </p>
              <div className="grid gap-3 sm:grid-cols-2">
                <button
                  type="button"
                  onClick={() => saveAppearance("light")}
                  className={`flex items-center justify-between rounded-xl border p-4 text-left text-xs transition ${
                    theme === "light"
                      ? "border-primary bg-secondary ring-primary/30 ring-1"
                      : "border-border bg-surface hover:bg-secondary/50"
                  }`}
                >
                  <div>
                    <p className="font-bold">Light Mode (Off-White & Navy)</p>
                    <p className="text-muted-foreground mt-0.5">
                      Clean daylight contrast for route comparison
                    </p>
                  </div>
                  <span className="size-5 rounded-full border border-[#101C2C]/20 bg-[#F8FAFC]" />
                </button>
                <button
                  type="button"
                  onClick={() => saveAppearance("dark")}
                  className={`flex items-center justify-between rounded-xl border p-4 text-left text-xs transition ${
                    theme === "dark"
                      ? "border-primary bg-secondary ring-primary/30 ring-1"
                      : "border-border bg-surface hover:bg-secondary/50"
                  }`}
                >
                  <div>
                    <p className="font-bold">Dark Mode (Midnight Navy)</p>
                    <p className="text-muted-foreground mt-0.5">
                      Low-glare evening planning with Sunset Amber highlights
                    </p>
                  </div>
                  <span className="size-5 rounded-full border border-[#FF7A36]/50 bg-[#101C2C]" />
                </button>
              </div>
            </section>

            {/* 5. Notifications */}
            <section id="notifications" className="panel-surface space-y-4 p-6">
              <h2 className="font-heading flex items-center gap-2 text-lg font-bold">
                <Bell aria-hidden className="text-primary size-4" />
                5. Notifications
              </h2>
              <div className="grid gap-3 sm:grid-cols-2">
                {(
                  [
                    [
                      "trip_updates",
                      "Saved trip updates",
                      "Status changes on queued multi-modal searches",
                    ],
                    [
                      "fare_alerts",
                      "Currency & fare change notes",
                      "Highlights when observed fares shift noticeably",
                    ],
                    [
                      "itinerary_reminders",
                      "Itinerary readiness prompts",
                      "Reminders when generated itineraries await review",
                    ],
                    [
                      "email_summaries",
                      "Email summary delivery",
                      "Send trip plans to your verified account address",
                    ],
                  ] as const
                ).map(([key, title, desc]) => (
                  <label
                    key={key}
                    className="border-border bg-surface flex cursor-pointer items-start justify-between gap-3 rounded-xl border p-3.5 text-xs"
                  >
                    <div>
                      <p className="font-semibold">{title}</p>
                      <p className="text-muted-foreground mt-0.5 text-[11px]">
                        {desc}
                      </p>
                    </div>
                    <input
                      type="checkbox"
                      checked={notifications[key]}
                      onChange={(e) =>
                        saveNotifications({
                          ...notifications,
                          [key]: e.target.checked,
                        })
                      }
                      className="accent-primary mt-0.5 size-4 shrink-0"
                    />
                  </label>
                ))}
              </div>
            </section>

            {/* 6. Privacy & Security */}
            <section id="privacy" className="grid gap-4 sm:grid-cols-2">
              <div className="panel-surface p-5">
                <h2 className="font-heading flex items-center gap-2 text-base font-bold">
                  <Lock aria-hidden className="text-primary size-4" />
                  6. Password & Security
                </h2>
                <p className="text-muted-foreground mt-1.5 text-xs leading-5">
                  Update your password securely anytime using email verification
                  codes.
                </p>
                <Link
                  href="/forgot-password"
                  className="text-primary mt-3 inline-block text-xs font-semibold hover:underline"
                >
                  Reset password →
                </Link>
              </div>

              <div className="panel-surface p-5">
                <h2 className="font-heading flex items-center gap-2 text-base font-bold">
                  <ShieldCheck aria-hidden className="text-coral size-4" />
                  Location & Data Privacy
                </h2>
                <p className="text-muted-foreground mt-1.5 text-xs leading-5">
                  GPS coordinates are never stored on your Home profile unless
                  explicitly consented.
                </p>
                <Link
                  href="/onboarding"
                  className="text-primary mt-3 inline-block text-xs font-semibold hover:underline"
                >
                  Manage saved locations →
                </Link>
              </div>
            </section>
          </>
        )}
      </div>
    </SiteShell>
  );
}

"use client";

import Link from "next/link";
import { useCallback, useEffect, useState } from "react";
import { useRouter } from "next/navigation";
import { zodResolver } from "@hookform/resolvers/zod";
import { useForm } from "react-hook-form";
import { z } from "zod";
import {
  ArrowRight,
  Check,
  Compass,
  Home,
  LoaderCircle,
  LocateFixed,
  MapPin,
  Pencil,
  Plus,
  Trash2,
} from "lucide-react";
import { FormMessage } from "@/components/auth/form-message";
import { ErrorState, LoadingState } from "@/components/common/page-state";
import { LocationAutocomplete } from "@/components/locations/location-autocomplete";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { api } from "@/lib/api/client";
import type {
  Location,
  LocationCreate,
  LocationSuggestion,
  LocationUpdate,
  Profile,
} from "@/lib/api/types";

const locationSchema = z.object({
  label: z.string().trim().min(1, "Give this place a name.").max(80),
  country: z.string().trim().min(1, "Country is required.").max(100),
  country_code: z
    .string()
    .trim()
    .regex(/^[A-Za-z]{2}$/, "Enter the 2-letter country code."),
  state: z.string().max(100),
  district: z.string().max(100),
  city: z.string().max(100),
  locality: z.string().max(160),
  postal_code: z.string().max(24),
});

type LocationFields = z.infer<typeof locationSchema>;

function locationDefaults(location?: Location | null): LocationFields {
  return {
    label: location?.label ?? "Home",
    country: location?.country ?? "",
    country_code: location?.country_code ?? "",
    state: location?.state ?? "",
    district: location?.district ?? "",
    city: location?.city ?? "",
    locality: location?.locality ?? "",
    postal_code: location?.postal_code ?? "",
  };
}

function optionalText(value: string): string | null {
  const normalized = value.trim();
  return normalized || null;
}

export function LocationOnboarding() {
  const router = useRouter();
  const [profile, setProfile] = useState<Profile | null>(null);
  const [locations, setLocations] = useState<Location[]>([]);
  const [loading, setLoading] = useState(true);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [saveError, setSaveError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);
  const [searchValue, setSearchValue] = useState("");
  const [selectedSuggestion, setSelectedSuggestion] =
    useState<LocationSuggestion | null>(null);
  const [coordinates, setCoordinates] = useState<{
    latitude: number;
    longitude: number;
  } | null>(null);
  const [coordinateConsent, setCoordinateConsent] = useState(false);
  const [editingLocationId, setEditingLocationId] = useState<string | null>(
    null,
  );
  const [editing, setEditing] = useState(false);
  const [pendingDefaultId, setPendingDefaultId] = useState<string | null>(null);
  const [deletingId, setDeletingId] = useState<string | null>(null);
  const form = useForm<LocationFields>({
    resolver: zodResolver(locationSchema),
    defaultValues: locationDefaults(),
  });
  const { reset } = form;

  const loadLocationData = useCallback(async (signal?: AbortSignal) => {
    return Promise.all([api.getProfile(signal), api.getLocations(signal)]);
  }, []);

  const applyLocationData = useCallback(
    ([currentProfile, savedLocations]: Awaited<
      ReturnType<typeof loadLocationData>
    >) => {
      setProfile(currentProfile);
      setLocations(savedLocations);
      const editMode =
        new URLSearchParams(window.location.search).get("edit") === "1";
      setEditing(editMode);
      if (currentProfile.default_location) {
        if (!editMode) {
          router.replace("/dashboard");
          return;
        }
        const home = currentProfile.default_location;
        setEditingLocationId(home.id);
        reset(locationDefaults(home));
        setSearchValue(home.label);
        setCoordinates(
          home.latitude !== null && home.longitude !== null
            ? {
                latitude: Number(home.latitude),
                longitude: Number(home.longitude),
              }
            : null,
        );
        setCoordinateConsent(home.coordinates_consented_at !== null);
      }
    },
    [reset, router],
  );

  useEffect(() => {
    const controller = new AbortController();
    loadLocationData(controller.signal)
      .then((data) => {
        if (!controller.signal.aborted) applyLocationData(data);
      })
      .catch((requestError: unknown) => {
        if (!controller.signal.aborted) {
          setLoadError(
            requestError instanceof Error
              ? requestError.message
              : "Your location settings could not be loaded.",
          );
        }
      })
      .finally(() => {
        if (!controller.signal.aborted) setLoading(false);
      });
    return () => controller.abort();
  }, [applyLocationData, loadLocationData]);

  function retryLoad() {
    setLoading(true);
    setLoadError(null);
    loadLocationData()
      .then(applyLocationData)
      .catch((requestError: unknown) => {
        setLoadError(
          requestError instanceof Error
            ? requestError.message
            : "Your location settings could not be loaded.",
        );
      })
      .finally(() => setLoading(false));
  }

  function applySuggestion(suggestion: LocationSuggestion) {
    setSelectedSuggestion(suggestion);
    setCoordinates({
      latitude: Number(suggestion.latitude),
      longitude: Number(suggestion.longitude),
    });
    form.setValue("country", suggestion.country, { shouldValidate: true });
    form.setValue("country_code", suggestion.country_code, {
      shouldValidate: true,
    });
    form.setValue("state", suggestion.state ?? "");
    form.setValue("district", suggestion.district ?? "");
    form.setValue("city", suggestion.city ?? "");
    form.setValue("locality", suggestion.locality ?? "");
    form.setValue("postal_code", suggestion.postal_code ?? "");
  }

  function requestBrowserLocation() {
    setSaveError(null);
    setNotice(null);
    if (!navigator.geolocation) {
      setSaveError("Browser location is not available in this browser.");
      return;
    }
    navigator.geolocation.getCurrentPosition(
      (position) => {
        setSelectedSuggestion(null);
        setCoordinates({
          latitude: position.coords.latitude,
          longitude: position.coords.longitude,
        });
        setNotice(
          "Location captured. Add the address details below before saving.",
        );
      },
      (error) => {
        setSaveError(
          error.code === error.PERMISSION_DENIED
            ? "Location access was not granted. You can enter your location manually."
            : "The browser could not determine your location. You can enter it manually.",
        );
      },
      { enableHighAccuracy: false, timeout: 10000, maximumAge: 60000 },
    );
  }

  async function setAsDefault(locationId: string) {
    setPendingDefaultId(locationId);
    setSaveError(null);
    try {
      await api.setDefaultLocation(locationId);
      router.replace("/dashboard");
    } catch (requestError) {
      setSaveError(
        requestError instanceof Error
          ? requestError.message
          : "This location could not be set as your home base.",
      );
    } finally {
      setPendingDefaultId(null);
    }
  }

  function editLocation(location: Location) {
    setEditingLocationId(location.id);
    form.reset(locationDefaults(location));
    setSearchValue(location.label);
    setSelectedSuggestion(null);
    setCoordinates(
      location.latitude !== null && location.longitude !== null
        ? {
            latitude: Number(location.latitude),
            longitude: Number(location.longitude),
          }
        : null,
    );
    setCoordinateConsent(location.coordinates_consented_at !== null);
    setSaveError(null);
    setNotice(null);
  }

  function startNewLocation() {
    setEditingLocationId(null);
    form.reset(locationDefaults());
    setSearchValue("");
    setSelectedSuggestion(null);
    setCoordinates(null);
    setCoordinateConsent(false);
    setSaveError(null);
    setNotice(null);
  }

  async function deleteLocation(locationId: string) {
    setDeletingId(locationId);
    setSaveError(null);
    try {
      await api.deleteLocation(locationId);
      setLocations((existing) =>
        existing.filter((location) => location.id !== locationId),
      );
      if (editingLocationId === locationId) startNewLocation();
    } catch (requestError) {
      setSaveError(
        requestError instanceof Error
          ? requestError.message
          : "This saved location could not be removed.",
      );
    } finally {
      setDeletingId(null);
    }
  }

  async function saveLocation(values: LocationFields) {
    setSaving(true);
    setSaveError(null);
    setNotice(null);
    const saveCoordinates = coordinateConsent && coordinates !== null;
    const textFields = {
      label: values.label.trim(),
      country: values.country.trim(),
      country_code: values.country_code.trim().toUpperCase(),
      state: optionalText(values.state),
      district: optionalText(values.district),
      city: optionalText(values.city),
      locality: optionalText(values.locality),
      postal_code: optionalText(values.postal_code),
      ...(saveCoordinates
        ? {
            latitude: coordinates.latitude,
            longitude: coordinates.longitude,
          }
        : {}),
    };

    try {
      let saved: Location;
      if (editingLocationId) {
        const update: LocationUpdate = {
          ...textFields,
          coordinates_storage_consent: saveCoordinates,
        };
        saved = await api.updateLocation(editingLocationId, update);
      } else {
        const create: LocationCreate = {
          ...textFields,
          source:
            saveCoordinates && !selectedSuggestion
              ? "browser_geolocation"
              : selectedSuggestion
                ? "geocoding"
                : "manual",
          coordinates_storage_consent: saveCoordinates,
        };
        saved = await api.createLocation(create);
      }
      setEditingLocationId(saved.id);
      setLocations((existing) => [
        saved,
        ...existing.filter((location) => location.id !== saved.id),
      ]);
      try {
        await api.setDefaultLocation(saved.id);
      } catch (requestError) {
        setSaveError(
          requestError instanceof Error
            ? `Location saved, but it could not be set as your home base: ${requestError.message}`
            : "Location saved, but it could not be set as your home base.",
        );
        return;
      }
      router.replace("/dashboard");
    } catch (requestError) {
      setSaveError(
        requestError instanceof Error
          ? requestError.message
          : "Your location could not be saved.",
      );
    } finally {
      setSaving(false);
    }
  }

  if (loading) return <LoadingState label="Preparing your home base" />;
  if (loadError)
    return (
      <div className="section-wrap py-12">
        <ErrorState message={loadError} onRetry={retryLoad} />
      </div>
    );

  return (
    <div className="section-wrap max-w-5xl py-8 sm:py-12">
      <div className="mb-8 flex items-center justify-between gap-4">
        <Link
          href="/dashboard"
          className="text-muted-foreground hover:text-foreground inline-flex items-center gap-2 text-sm transition"
        >
          <ArrowRight aria-hidden className="size-4 rotate-180" />
          Back to workspace
        </Link>
        <span className="border-border bg-card/60 text-muted-foreground inline-flex items-center gap-2 rounded-full border px-3 py-1.5 text-xs">
          <span className="bg-success size-1.5 rounded-full" />
          Step 1 of 1 · Your home base
        </span>
      </div>

      <div className="grid gap-8 lg:grid-cols-[0.8fr_1.2fr] lg:gap-12">
        <div className="lg:pt-4">
          <span className="bg-primary/10 text-primary grid size-12 place-items-center rounded-2xl">
            <Home aria-hidden className="size-6" />
          </span>
          <p className="text-primary mt-7 text-xs font-semibold tracking-[0.2em]">
            {editing ? "YOUR TRAVEL PROFILE" : "A GOOD PLACE TO BEGIN"}
          </p>
          <h1 className="mt-3 text-3xl leading-tight font-semibold tracking-tight sm:text-4xl">
            {editing ? "Your home base." : "Where does your journey begin?"}
          </h1>
          <p className="text-muted-foreground mt-4 text-sm leading-7">
            {editing
              ? "Update your default origin or add another place to your saved locations."
              : "Add a starting point for future plans. You can change it or add more places any time."}
          </p>
          <div className="border-border bg-card/50 mt-8 rounded-2xl border p-5">
            <div className="flex items-start gap-3">
              <span className="text-primary mt-0.5">
                <Compass aria-hidden className="size-4" />
              </span>
              <p className="text-muted-foreground text-xs leading-5">
                Search suggestions are provided by Geoapify. You can also enter
                every field manually; precise coordinates are optional.
              </p>
            </div>
          </div>
          {locations.length ? (
            <div className="mt-6">
              <p className="text-muted-foreground mb-3 text-xs font-semibold tracking-[0.15em]">
                SAVED LOCATIONS
              </p>
              <div className="space-y-2">
                {locations.map((location) => (
                  <div
                    key={location.id}
                    className="border-border bg-card/50 flex items-center justify-between gap-3 rounded-xl border p-3"
                  >
                    <span className="flex min-w-0 items-center gap-3">
                      <MapPin
                        aria-hidden
                        className="text-primary size-4 shrink-0"
                      />
                      <span className="min-w-0">
                        <span className="block truncate text-sm font-medium">
                          {location.label}
                        </span>
                        <span className="text-muted-foreground block truncate text-xs">
                          {[location.city, location.state, location.country]
                            .filter(Boolean)
                            .join(", ")}
                        </span>
                      </span>
                    </span>
                    <div className="flex shrink-0 items-center gap-1">
                      {profile?.default_location?.id === location.id ? (
                        <span className="text-success mr-1 inline-flex items-center gap-1 text-[11px]">
                          <Check aria-hidden className="size-3.5" /> Default
                        </span>
                      ) : (
                        <Button
                          type="button"
                          variant="ghost"
                          size="sm"
                          disabled={pendingDefaultId === location.id}
                          onClick={() => void setAsDefault(location.id)}
                        >
                          {pendingDefaultId === location.id
                            ? "Saving…"
                            : "Set default"}
                        </Button>
                      )}
                      <Button
                        type="button"
                        variant="ghost"
                        size="icon-sm"
                        aria-label={`Edit ${location.label}`}
                        onClick={() => editLocation(location)}
                      >
                        <Pencil aria-hidden className="size-3.5" />
                      </Button>
                      {profile?.default_location?.id !== location.id ? (
                        <Button
                          type="button"
                          variant="ghost"
                          size="icon-sm"
                          aria-label={`Delete ${location.label}`}
                          disabled={deletingId === location.id}
                          onClick={() => void deleteLocation(location.id)}
                        >
                          {deletingId === location.id ? (
                            <LoaderCircle
                              aria-hidden
                              className="size-3.5 animate-spin"
                            />
                          ) : (
                            <Trash2 aria-hidden className="size-3.5" />
                          )}
                        </Button>
                      ) : null}
                    </div>
                  </div>
                ))}
              </div>
            </div>
          ) : null}
        </div>

        <section className="glass-panel rounded-3xl p-5 sm:p-8">
          <div className="mb-5 flex items-center justify-between gap-3">
            <p className="text-sm font-semibold">
              {editingLocationId ? "Edit saved location" : "Add a location"}
            </p>
            {editingLocationId ? (
              <Button
                type="button"
                variant="outline"
                size="sm"
                onClick={startNewLocation}
              >
                <Plus aria-hidden className="size-3.5" />
                Add another
              </Button>
            ) : null}
          </div>
          <form
            className="space-y-5"
            onSubmit={form.handleSubmit(saveLocation)}
            noValidate
          >
            <LocationAutocomplete
              value={searchValue}
              onChange={(value) => {
                setSearchValue(value);
                setSelectedSuggestion(null);
              }}
              onSelect={applySuggestion}
              label="Find your address"
              placeholder="Search a city, district, or postal code"
            />
            <div className="grid gap-4 sm:grid-cols-2">
              <div className="sm:col-span-2">
                <label htmlFor="location-label" className="field-label">
                  Name this place
                </label>
                <Input
                  id="location-label"
                  placeholder="Home, work, family…"
                  className="bg-background/70 h-12 rounded-xl px-4"
                  {...form.register("label")}
                />
                {form.formState.errors.label ? (
                  <p role="alert" className="text-destructive mt-1.5 text-xs">
                    {form.formState.errors.label.message}
                  </p>
                ) : null}
              </div>
              <div>
                <label htmlFor="location-country" className="field-label">
                  Country
                </label>
                <Input
                  id="location-country"
                  autoComplete="country-name"
                  placeholder="Country"
                  className="bg-background/70 h-12 rounded-xl px-4"
                  {...form.register("country")}
                />
                {form.formState.errors.country ? (
                  <p role="alert" className="text-destructive mt-1.5 text-xs">
                    {form.formState.errors.country.message}
                  </p>
                ) : null}
              </div>
              <div>
                <label htmlFor="location-country-code" className="field-label">
                  Country code
                </label>
                <Input
                  id="location-country-code"
                  autoComplete="off"
                  maxLength={2}
                  placeholder="Two letters, e.g. US"
                  className="bg-background/70 h-12 rounded-xl px-4 uppercase"
                  {...form.register("country_code")}
                />
                {form.formState.errors.country_code ? (
                  <p role="alert" className="text-destructive mt-1.5 text-xs">
                    {form.formState.errors.country_code.message}
                  </p>
                ) : null}
              </div>
              {(
                [
                  ["state", "State / province"],
                  ["district", "District / county"],
                  ["city", "City"],
                  ["locality", "Locality / neighborhood"],
                  ["postal_code", "PIN / postal code"],
                ] as const
              ).map(([field, label]) => (
                <div key={field}>
                  <label htmlFor={`location-${field}`} className="field-label">
                    {label}
                  </label>
                  <Input
                    id={`location-${field}`}
                    autoComplete={
                      field === "postal_code" ? "postal-code" : "off"
                    }
                    className="bg-background/70 h-12 rounded-xl px-4"
                    {...form.register(field)}
                  />
                  {form.formState.errors[field] ? (
                    <p role="alert" className="text-destructive mt-1.5 text-xs">
                      {form.formState.errors[field]?.message}
                    </p>
                  ) : null}
                </div>
              ))}
            </div>

            <div className="border-border bg-background/40 rounded-2xl border p-4">
              <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
                <div>
                  <p className="text-sm font-medium">
                    Use your current location
                  </p>
                  <p className="text-muted-foreground mt-1 text-xs leading-5">
                    Your browser will ask permission. Coordinates are not saved
                    unless you opt in below.
                  </p>
                </div>
                <Button
                  type="button"
                  variant="outline"
                  className="shrink-0 gap-2"
                  onClick={requestBrowserLocation}
                >
                  <LocateFixed aria-hidden className="size-4" />
                  Use my location
                </Button>
              </div>
              {coordinates ? (
                <label className="border-border text-muted-foreground mt-4 flex cursor-pointer items-start gap-3 border-t pt-4 text-xs leading-5">
                  <input
                    type="checkbox"
                    checked={coordinateConsent}
                    onChange={(event) =>
                      setCoordinateConsent(event.target.checked)
                    }
                    className="accent-primary mt-1 size-4"
                  />
                  <span>
                    I agree to store these precise coordinates with this saved
                    location. You can leave this unchecked to save the address
                    only.
                  </span>
                </label>
              ) : null}
            </div>

            {saveError ? <FormMessage>{saveError}</FormMessage> : null}
            {notice ? <FormMessage tone="success">{notice}</FormMessage> : null}
            <Button
              type="submit"
              className="h-12 w-full rounded-xl"
              disabled={saving}
            >
              {saving ? (
                <LoaderCircle aria-hidden className="size-4 animate-spin" />
              ) : null}
              {saving
                ? "Saving your home base…"
                : "Save as my default location"}
              {!saving ? (
                <ArrowRight aria-hidden className="ml-auto size-4" />
              ) : null}
            </Button>
            <p className="text-muted-foreground text-center text-[11px] leading-5">
              {editing
                ? "You can change your default location any time."
                : "This is your choice. Ghumakkad never assumes a location or currency without your region context."}
            </p>
          </form>
        </section>
      </div>
    </div>
  );
}

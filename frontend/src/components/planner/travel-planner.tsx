"use client";

import Link from "next/link";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { useRouter } from "next/navigation";
import { zodResolver } from "@hookform/resolvers/zod";
import { useForm, useWatch } from "react-hook-form";
import { z } from "zod";
import {
  AlertCircle,
  ArrowRight,
  CalendarDays,
  Check,
  CheckCircle2,
  CircleHelp,
  Clock3,
  Compass,
  LoaderCircle,
  MapPin,
  Plane,
  Save,
  Sparkles,
  Users,
  X,
} from "lucide-react";
import { FormMessage } from "@/components/auth/form-message";
import { ErrorState, LoadingState } from "@/components/common/page-state";
import { LocationAutocomplete } from "@/components/locations/location-autocomplete";
import { ComparisonDashboard } from "@/components/planner/comparison-dashboard";
import { ProviderResultCard } from "@/components/planner/provider-result-card";
import { BudgetCurrencyInput } from "@/components/currency/budget-currency-input";
import { Button } from "@/components/ui/button";
import { resolveClientCurrency } from "@/lib/currency";
import { Input } from "@/components/ui/input";
import { Textarea } from "@/components/ui/textarea";
import { useAuth } from "@/components/auth/auth-provider";
import { api } from "@/lib/api/client";
import type {
  LocationSuggestion,
  Profile,
  TripSearchAgent,
  TripSearchExecution,
  TripSearchComparisonUpdate,
  TripPlanRequest,
} from "@/lib/api/types";

const today = new Date();
const localToday = `${today.getFullYear()}-${String(today.getMonth() + 1).padStart(2, "0")}-${String(today.getDate()).padStart(2, "0")}`;

function dateOffset(days: number) {
  const date = new Date();
  date.setDate(date.getDate() + days);
  return `${date.getFullYear()}-${String(date.getMonth() + 1).padStart(2, "0")}-${String(date.getDate()).padStart(2, "0")}`;
}

const plannerSchema = z
  .object({
    destination: z.string().trim().min(2, "Add a destination.").max(160),
    departure_date: z.string().min(1, "Choose a departure date."),
    return_date: z.string(),
    trip_type: z.enum(["one_way", "round_trip"]),
    adults: z.coerce.number().int().min(1).max(9),
    children: z.coerce.number().int().min(0).max(8),
    rooms: z.coerce.number().int().min(1).max(8),
    travel_class: z.enum(["economy", "premium_economy", "business", "first"]),
    budget_amount: z
      .string()
      .refine(
        (value) =>
          value === "" || (Number.isFinite(Number(value)) && Number(value) > 0),
        {
          message: "Enter a budget greater than zero.",
        },
      ),
    requested_categories: z
      .array(z.enum(["flights", "hotels"]))
      .min(1, "Choose at least one search category."),
    travel_styles: z.array(
      z.enum([
        "budget",
        "luxury",
        "family",
        "solo",
        "business",
        "adventure",
        "history",
        "food",
      ]),
    ),
    additional_instructions: z
      .string()
      .max(1500, "Keep your notes under 1,500 characters."),
  })
  .superRefine((value, context) => {
    if (value.departure_date < localToday) {
      context.addIssue({
        code: "custom",
        path: ["departure_date"],
        message: "Choose today or a future date.",
      });
    }
    if (value.trip_type === "round_trip" && !value.return_date) {
      context.addIssue({
        code: "custom",
        path: ["return_date"],
        message: "Choose a return date for a round trip.",
      });
    }
    if (value.return_date && value.return_date < value.departure_date) {
      context.addIssue({
        code: "custom",
        path: ["return_date"],
        message: "Return date must be on or after departure.",
      });
    }
  });

type PlannerInput = z.input<typeof plannerSchema>;
type PlannerFields = z.output<typeof plannerSchema>;

const travelStyles = [
  ["budget", "Thoughtful budget"],
  ["luxury", "Comfort first"],
  ["family", "Family friendly"],
  ["solo", "Solo travel"],
  ["business", "Business"],
  ["adventure", "Adventure"],
  ["history", "History & culture"],
  ["food", "Food & dining"],
] as const;

function placeName(location: Profile["default_location"]) {
  if (!location) return "";
  return [
    location.locality,
    location.city,
    location.district,
    location.state,
    location.country,
  ]
    .filter(Boolean)
    .join(", ");
}

function AgentCard({ agent }: { agent: TripSearchAgent }) {
  const batchSize = agent.category === "hotels" ? 8 : 5;
  const [visibleCount, setVisibleCount] = useState(batchSize);
  const successful = agent.status === "COMPLETED";
  const noResults = agent.status === "NO_RESULTS";
  const running = agent.status === "RUNNING";
  const Icon = running
    ? LoaderCircle
    : successful
      ? CheckCircle2
      : noResults
        ? CircleHelp
        : AlertCircle;
  const tone = successful
    ? "text-success bg-success/10"
    : noResults
      ? "text-warning bg-warning/10"
      : agent.status === "FAILED"
        ? "text-destructive bg-destructive/10"
        : "text-primary bg-primary/10";
  const summary =
    agent.status === "COMPLETED"
      ? `${agent.result_count} result${agent.result_count === 1 ? "" : "s"} returned by ${agent.provider}.`
      : agent.status === "NO_RESULTS"
        ? `The ${agent.provider} provider returned no matching results.`
        : agent.status === "FAILED"
          ? agent.error_message || "No verified results were returned."
          : agent.status === "CANCELLED"
            ? "This search was cancelled before it started."
            : "Waiting for the backend search worker.";
  return (
    <article className="border-border bg-background/45 rounded-xl border p-4">
      <div className="flex items-start gap-3">
        <span
          className={`mt-0.5 grid size-8 shrink-0 place-items-center rounded-lg ${tone}`}
        >
          <Icon
            aria-hidden
            className={`size-4 ${running ? "animate-spin" : ""}`}
          />
        </span>
        <span className="min-w-0">
          <span className="block text-sm font-medium capitalize">
            {agent.category} search ·{" "}
            {agent.status.toLowerCase().replace("_", " ")}
          </span>
          <span className="text-muted-foreground mt-1 block text-xs leading-5">
            {summary}
          </span>
        </span>
      </div>
      {agent.answer ? (
        <pre className="text-foreground/80 border-border mt-3 overflow-x-auto border-t pt-3 font-sans text-xs leading-5 break-words whitespace-pre-wrap">
          {agent.answer}
        </pre>
      ) : null}
      {agent.normalized_results.length ? (
        <div className="mt-3 space-y-3">
          {agent.normalized_results.slice(0, visibleCount).map((result) => (
            <ProviderResultCard
              key={`${result.kind}-${result.source_result_index}`}
              result={result}
            />
          ))}
          {visibleCount < agent.normalized_results.length ? (
            <Button
              type="button"
              variant="outline"
              className="w-full rounded-lg"
              onClick={() => setVisibleCount((c) => c + batchSize)}
            >
              Load More {agent.category === "hotels" ? "Hotels" : "Flights"} (
              {agent.normalized_results.length - visibleCount} remaining)
            </Button>
          ) : null}
        </div>
      ) : null}
      {agent.results.length ? (
        <details className="text-muted-foreground mt-3 text-xs">
          <summary className="hover:text-foreground cursor-pointer">
            View {agent.result_count} provider result
            {agent.result_count === 1 ? "" : "s"}
          </summary>
          <pre className="border-border mt-2 max-h-80 overflow-auto rounded-lg border p-3 font-mono text-[11px] leading-5 whitespace-pre-wrap">
            {JSON.stringify(agent.results, null, 2)}
          </pre>
        </details>
      ) : null}
    </article>
  );
}

const terminalSearchStatuses = new Set([
  "COMPLETED",
  "PARTIAL_SUCCESS",
  "FAILED",
  "CANCELLED",
]);

export function TravelPlanner() {
  const router = useRouter();
  const { user } = useAuth();
  const [profile, setProfile] = useState<Profile | null>(null);
  const [profileLoading, setProfileLoading] = useState(true);
  const [profileError, setProfileError] = useState<string | null>(null);
  const [destination, setDestination] = useState("");
  const [selectedDestination, setSelectedDestination] =
    useState<LocationSuggestion | null>(null);
  const [startingSearch, setStartingSearch] = useState(false);
  const [updatingComparison, setUpdatingComparison] = useState(false);
  const [execution, setExecution] = useState<TripSearchExecution | null>(null);
  const [streamConnection, setStreamConnection] = useState<
    "connected" | "reconnecting" | "closed" | null
  >(null);
  const [submittedRequest, setSubmittedRequest] =
    useState<TripPlanRequest | null>(null);
  const [requestError, setRequestError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);
  const [saved, setSaved] = useState(false);
  const [savedId, setSavedId] = useState<string | null>(null);
  const eventSourceRef = useRef<EventSource | null>(null);
  const [idempotency, setIdempotency] = useState<{
    key: string;
    request: string;
  } | null>(null);
  const planning =
    startingSearch ||
    Boolean(execution && !terminalSearchStatuses.has(execution.status));
  const executionId = execution?.id;
  const executionStatus = execution?.status;

  const form = useForm<PlannerInput, unknown, PlannerFields>({
    resolver: zodResolver(plannerSchema),
    defaultValues: {
      destination: "",
      departure_date: dateOffset(14),
      return_date: dateOffset(18),
      trip_type: "round_trip",
      adults: 1,
      children: 0,
      rooms: 1,
      travel_class: "economy",
      budget_amount: "",
      requested_categories: ["flights", "hotels"],
      travel_styles: [],
      additional_instructions: "",
    },
  });
  const tripType = useWatch({ control: form.control, name: "trip_type" });
  const departureDate = useWatch({
    control: form.control,
    name: "departure_date",
  });
  const returnDate = useWatch({ control: form.control, name: "return_date" });
  const selectedStyles = useWatch({
    control: form.control,
    name: "travel_styles",
  });
  const budgetAmount = useWatch({
    control: form.control,
    name: "budget_amount",
  });
  const [currencyOverride, setCurrencyOverride] = useState<string | null>(null);
  const resolvedCurrency = resolveClientCurrency({
    explicit: currencyOverride,
    profile,
  });
  const currency = resolvedCurrency.currency;

  const fetchProfile = useCallback(
    (signal?: AbortSignal) => api.getProfile(signal),
    [],
  );

  useEffect(() => {
    const controller = new AbortController();
    fetchProfile(controller.signal)
      .then((currentProfile) => {
        if (controller.signal.aborted) return;
        if (!currentProfile.default_location) {
          router.replace("/onboarding");
          return;
        }
        setProfile(currentProfile);
      })
      .catch((requestError: unknown) => {
        if (!controller.signal.aborted) {
          setProfileError(
            requestError instanceof Error
              ? requestError.message
              : "Your travel profile could not be loaded.",
          );
        }
      })
      .finally(() => {
        if (!controller.signal.aborted) setProfileLoading(false);
      });
    return () => {
      controller.abort();
    };
  }, [fetchProfile, router]);

  useEffect(() => {
    if (!executionId) return;
    let active = true;
    const refreshExecution = async () => {
      try {
        const latest = await api.getTripSearch(executionId);
        if (active) setExecution(latest);
      } catch (error) {
        if (active) {
          setRequestError(
            error instanceof Error
              ? error.message
              : "Trip search status could not be refreshed.",
          );
        }
      }
    };
    const eventSource = api.subscribeToTripSearch(executionId, {
      onEvent: () => void refreshExecution(),
      onConnectionChange: setStreamConnection,
      onError: (error) => setRequestError(error.message),
    });
    eventSourceRef.current = eventSource;
    return () => {
      active = false;
      eventSource.close();
      if (eventSourceRef.current === eventSource) eventSourceRef.current = null;
    };
  }, [executionId]);

  useEffect(() => {
    if (executionStatus && terminalSearchStatuses.has(executionStatus)) {
      eventSourceRef.current?.close();
      eventSourceRef.current = null;
    }
  }, [executionId, executionStatus]);

  function retryProfile() {
    setProfileLoading(true);
    setProfileError(null);
    fetchProfile()
      .then((currentProfile) => {
        if (!currentProfile.default_location) {
          router.replace("/onboarding");
          return;
        }
        setProfile(currentProfile);
      })
      .catch((requestError: unknown) => {
        setProfileError(
          requestError instanceof Error
            ? requestError.message
            : "Your travel profile could not be loaded.",
        );
      })
      .finally(() => setProfileLoading(false));
  }

  const requestPreview = useMemo(() => {
    const origin = placeName(profile?.default_location ?? null);
    const currentDestination = destination.trim() || "your chosen destination";
    const dateRange =
      tripType === "round_trip"
        ? `from ${departureDate || "your departure date"} to ${returnDate || "your return date"}`
        : `departing ${departureDate || "on your chosen date"}`;
    return `Plan a ${tripType.replace("_", " ")} trip from ${origin || "your home base"} to ${currentDestination} ${dateRange}.`;
  }, [departureDate, destination, profile, returnDate, tripType]);

  function makeRequest(values: PlannerFields): TripPlanRequest {
    const origin = placeName(profile?.default_location ?? null);
    if (!origin)
      throw new Error("Set a default location before planning a trip.");
    const budget = values.budget_amount.trim();
    return {
      origin,
      destination: values.destination.trim(),
      departure_date: values.departure_date,
      return_date:
        values.trip_type === "round_trip" ? values.return_date : null,
      trip_type: values.trip_type,
      adults: values.adults,
      children: values.children,
      rooms: values.rooms,
      travel_class: values.travel_class,
      budget_amount: budget ? Number(budget) : null,
      budget_currency: currency,
      requested_categories: values.requested_categories,
      travel_styles: values.travel_styles,
      additional_instructions: values.additional_instructions.trim(),
    };
  }

  async function submit(values: PlannerFields) {
    setRequestError(null);
    setNotice(null);
    setExecution(null);
    setStreamConnection(null);
    setSaved(false);
    setSavedId(null);
    let requestBody: TripPlanRequest;
    try {
      requestBody = makeRequest(values);
    } catch (error) {
      setRequestError(
        error instanceof Error
          ? error.message
          : "The request could not be prepared.",
      );
      return;
    }
    setSubmittedRequest(requestBody);
    setStartingSearch(true);
    const requestFingerprint = JSON.stringify(requestBody);
    const submission =
      idempotency?.request === requestFingerprint
        ? idempotency
        : { key: crypto.randomUUID(), request: requestFingerprint };
    setIdempotency(submission);
    try {
      const result = await api.createTripSearch(requestBody, submission.key);
      setIdempotency(null);
      setExecution(result);
    } catch (requestError) {
      setRequestError(
        requestError instanceof Error
          ? requestError.message
          : "The travel request could not be queued.",
      );
    } finally {
      setStartingSearch(false);
    }
  }

  async function cancelSearch() {
    if (!execution || execution.cancel_requested) return;
    setRequestError(null);
    try {
      setExecution(await api.cancelTripSearch(execution.id));
      setNotice(
        "Cancellation requested. Active provider calls will finish safely before the search stops.",
      );
    } catch (cancelError) {
      setRequestError(
        cancelError instanceof Error
          ? cancelError.message
          : "The search could not be cancelled.",
      );
    }
  }

  async function updateComparison(body: TripSearchComparisonUpdate) {
    if (!execution) return;
    setRequestError(null);
    setUpdatingComparison(true);
    try {
      setExecution(await api.updateTripSearchComparison(execution.id, body));
    } catch (comparisonError) {
      setRequestError(
        comparisonError instanceof Error
          ? comparisonError.message
          : "The comparison could not be saved.",
      );
    } finally {
      setUpdatingComparison(false);
    }
  }

  async function savePlan() {
    if (!submittedRequest) return;
    setSaving(true);
    setRequestError(null);
    setNotice(null);
    try {
      const trip = await api.saveTrip({
        ...submittedRequest,
        title: `${submittedRequest.origin} to ${submittedRequest.destination}`,
        destination_latitude: selectedDestination
          ? Number(selectedDestination.latitude)
          : null,
        destination_longitude: selectedDestination
          ? Number(selectedDestination.longitude)
          : null,
      });
      setSaved(true);
      setSavedId(trip.id);
      if (execution?.comparison) {
        try {
          await api.updateSavedTripComparison(trip.id, {
            execution_id: execution.id,
            expected_version: 0,
            selected_flight_result_index:
              execution.comparison.selected_flight_result_index,
            selected_hotel_result_index:
              execution.comparison.selected_hotel_result_index,
            target_currency: execution.comparison.target_currency,
            budget_assumptions: execution.comparison.budget_assumptions,
          });
          setNotice(
            "Your trip and selected options are saved to your workspace.",
          );
        } catch {
          setNotice(
            "Your trip brief is saved, but its selected options could not be linked. Open the saved trip to review it.",
          );
        }
      } else {
        setNotice("Your trip brief is saved to your workspace.");
      }
    } catch (saveError) {
      setRequestError(
        saveError instanceof Error
          ? saveError.message
          : "This trip brief could not be saved.",
      );
    } finally {
      setSaving(false);
    }
  }

  if (profileLoading) {
    return (
      <div className="section-wrap py-8">
        <LoadingState label="Loading your home base" />
      </div>
    );
  }
  if (profileError) {
    return (
      <div className="section-wrap py-10">
        <ErrorState message={profileError} onRetry={retryProfile} />
      </div>
    );
  }
  if (!profile?.default_location) return null;

  return (
    <div className="section-wrap max-w-[1500px] py-7 sm:py-10">
      <div className="mb-7 flex flex-wrap items-end justify-between gap-4">
        <div>
          <Link
            href="/dashboard"
            className="text-muted-foreground hover:text-foreground mb-3 inline-flex items-center gap-2 text-xs transition"
          >
            <ArrowRight aria-hidden className="size-3.5 rotate-180" />
            Your workspace
          </Link>
          <p className="text-primary text-xs font-semibold tracking-[0.18em]">
            THE TRIP PLANNER
          </p>
          <h1 className="mt-2 text-3xl font-semibold tracking-tight sm:text-4xl">
            Let’s plan somewhere, {user.full_name.split(" ")[0]}.
          </h1>
          <p className="text-muted-foreground mt-2 text-sm">
            A few details in. A clearer picture of what’s possible.
          </p>
        </div>
        <div className="border-border bg-card/60 text-muted-foreground inline-flex items-center gap-2 rounded-full border px-3 py-2 text-xs">
          <span className="bg-success size-1.5 rounded-full" />
          Your home base is ready
        </div>
      </div>

      <div className="grid items-start gap-6 xl:grid-cols-[minmax(350px,0.82fr)_minmax(0,1.18fr)]">
        <section className="glass-panel rounded-3xl p-5 sm:p-7 xl:sticky xl:top-[88px]">
          <div className="mb-6 flex items-start justify-between gap-3">
            <div>
              <p className="text-primary text-xs font-semibold tracking-[0.16em]">
                YOUR TRIP BRIEF
              </p>
              <h2 className="mt-2 text-xl font-semibold">The details</h2>
            </div>
            <span className="bg-primary/10 text-primary grid size-10 place-items-center rounded-xl">
              <Compass aria-hidden className="size-5" />
            </span>
          </div>

          <form
            className="space-y-5"
            onSubmit={form.handleSubmit(submit)}
            noValidate
          >
            <div>
              <label className="field-label">From</label>
              <div className="border-border bg-background/45 flex min-h-12 items-center gap-3 rounded-xl border px-4 py-2.5">
                <MapPin aria-hidden className="text-success size-4 shrink-0" />
                <span className="min-w-0">
                  <span className="block truncate text-sm font-medium">
                    {profile.default_location.label}
                  </span>
                  <span className="text-muted-foreground block truncate text-xs">
                    {placeName(profile.default_location)}
                  </span>
                </span>
                <Link
                  href="/onboarding?edit=1"
                  className="text-primary ml-auto shrink-0 text-xs font-medium hover:underline"
                >
                  Change
                </Link>
              </div>
            </div>

            <div>
              <LocationAutocomplete
                value={destination}
                onChange={(value) => {
                  setDestination(value);
                  setSelectedDestination(null);
                  form.setValue("destination", value, { shouldValidate: true });
                }}
                onSelect={(suggestion) => {
                  setSelectedDestination(suggestion);
                  form.setValue("destination", suggestion.label, {
                    shouldValidate: true,
                  });
                }}
                label="To"
                placeholder="Search a destination"
              />
              {form.formState.errors.destination ? (
                <p className="text-destructive mt-1.5 text-xs" role="alert">
                  {form.formState.errors.destination.message}
                </p>
              ) : null}
            </div>

            <fieldset>
              <legend className="field-label">Journey type</legend>
              <div
                role="radiogroup"
                aria-label="Journey type"
                className="border-border bg-background/40 grid grid-cols-2 rounded-xl border p-1"
              >
                {(
                  [
                    ["round_trip", "Round trip"],
                    ["one_way", "One way"],
                  ] as const
                ).map(([value, label]) => (
                  <button
                    key={value}
                    type="button"
                    role="radio"
                    aria-checked={tripType === value}
                    onClick={() =>
                      form.setValue("trip_type", value, {
                        shouldValidate: true,
                      })
                    }
                    className={`h-10 rounded-lg text-sm transition ${
                      tripType === value
                        ? "bg-primary text-primary-foreground shadow-sm"
                        : "text-muted-foreground hover:text-foreground"
                    }`}
                  >
                    {label}
                  </button>
                ))}
              </div>
            </fieldset>

            <div
              className={`grid gap-3 ${tripType === "round_trip" ? "grid-cols-2" : "grid-cols-1"}`}
            >
              <div>
                <label htmlFor="departure-date" className="field-label">
                  <CalendarDays
                    aria-hidden
                    className="text-primary mr-1.5 inline size-3.5"
                  />
                  Departure
                </label>
                <Input
                  id="departure-date"
                  type="date"
                  min={localToday}
                  aria-invalid={Boolean(form.formState.errors.departure_date)}
                  className="field-shell h-12"
                  {...form.register("departure_date")}
                />
                {form.formState.errors.departure_date ? (
                  <p role="alert" className="text-destructive mt-1 text-[11px]">
                    {form.formState.errors.departure_date.message}
                  </p>
                ) : null}
              </div>
              {tripType === "round_trip" ? (
                <div>
                  <label htmlFor="return-date" className="field-label">
                    <CalendarDays
                      aria-hidden
                      className="text-primary mr-1.5 inline size-3.5"
                    />
                    Return
                  </label>
                  <Input
                    id="return-date"
                    type="date"
                    min={departureDate || localToday}
                    aria-invalid={Boolean(form.formState.errors.return_date)}
                    className="field-shell h-12"
                    {...form.register("return_date")}
                  />
                  {form.formState.errors.return_date ? (
                    <p
                      role="alert"
                      className="text-destructive mt-1 text-[11px]"
                    >
                      {form.formState.errors.return_date.message}
                    </p>
                  ) : null}
                </div>
              ) : null}
            </div>

            <fieldset>
              <legend className="field-label">
                <Users
                  aria-hidden
                  className="text-primary mr-1.5 inline size-3.5"
                />
                Travelers & rooms
              </legend>
              <div className="grid grid-cols-3 gap-2">
                {(
                  [
                    ["adults", "Adults", 1, 9],
                    ["children", "Children", 0, 8],
                    ["rooms", "Rooms", 1, 8],
                  ] as const
                ).map(([field, label, min, max]) => (
                  <div key={field}>
                    <label
                      htmlFor={`planner-${field}`}
                      className="text-muted-foreground mb-1.5 block text-[11px]"
                    >
                      {label}
                    </label>
                    <Input
                      id={`planner-${field}`}
                      type="number"
                      min={min}
                      max={max}
                      aria-invalid={Boolean(form.formState.errors[field])}
                      className="bg-background/70 h-11 rounded-xl px-3"
                      {...form.register(field, { valueAsNumber: true })}
                    />
                    {form.formState.errors[field] ? (
                      <p
                        role="alert"
                        className="text-destructive mt-1 text-[10px]"
                      >
                        Check value
                      </p>
                    ) : null}
                  </div>
                ))}
              </div>
            </fieldset>

            <div>
              <BudgetCurrencyInput
                id="travel-budget"
                label="Budget (optional)"
                amount={budgetAmount ?? ""}
                currency={currency}
                onAmountChange={(next) =>
                  form.setValue("budget_amount", next, {
                    shouldDirty: true,
                    shouldValidate: true,
                  })
                }
                onCurrencyChange={(nextCode) => setCurrencyOverride(nextCode)}
                showPromptNote={resolvedCurrency.selectionRequired}
                error={form.formState.errors.budget_amount?.message}
              />
            </div>

            <div>
              <label htmlFor="travel-class" className="field-label">
                Travel class
              </label>
              <select
                id="travel-class"
                className="field-shell"
                {...form.register("travel_class")}
              >
                <option value="economy">Economy</option>
                <option value="premium_economy">Premium economy</option>
                <option value="business">Business</option>
                <option value="first">First</option>
              </select>
            </div>

            <fieldset>
              <legend className="field-label">Search for</legend>
              <div className="grid grid-cols-2 gap-2">
                {(
                  [
                    ["flights", "Flights"],
                    ["hotels", "Hotels"],
                  ] as const
                ).map(([value, label]) => (
                  <label
                    key={value}
                    className="border-border bg-background/35 hover:bg-background/70 flex cursor-pointer items-center gap-2.5 rounded-xl border px-3 py-3 text-sm transition"
                  >
                    <input
                      type="checkbox"
                      value={value}
                      className="accent-primary size-4"
                      {...form.register("requested_categories")}
                    />
                    {label}
                  </label>
                ))}
              </div>
              {form.formState.errors.requested_categories ? (
                <p role="alert" className="text-destructive mt-1.5 text-xs">
                  {form.formState.errors.requested_categories.message}
                </p>
              ) : null}
            </fieldset>

            <fieldset>
              <legend className="field-label">Travel preferences</legend>
              <div className="flex flex-wrap gap-2">
                {travelStyles.map(([value, label]) => (
                  <label
                    key={value}
                    className="border-border bg-background/35 text-muted-foreground has-[:checked]:border-primary/60 has-[:checked]:bg-primary/10 has-[:checked]:text-foreground inline-flex cursor-pointer items-center gap-1.5 rounded-full border px-3 py-2 text-xs transition"
                  >
                    <input
                      type="checkbox"
                      value={value}
                      className="sr-only"
                      {...form.register("travel_styles")}
                    />
                    {selectedStyles.includes(value) ? (
                      <Check aria-hidden className="text-primary size-3" />
                    ) : null}
                    {label}
                  </label>
                ))}
              </div>
            </fieldset>

            <div>
              <label htmlFor="planner-instructions" className="field-label">
                Anything else we should know?
              </label>
              <Textarea
                id="planner-instructions"
                rows={3}
                maxLength={1500}
                placeholder="A slower pace, a neighborhood you love, a must-see…"
                className="bg-background/70 min-h-24 rounded-xl px-4 py-3"
                {...form.register("additional_instructions")}
              />
              {form.formState.errors.additional_instructions ? (
                <p role="alert" className="text-destructive mt-1 text-xs">
                  {form.formState.errors.additional_instructions.message}
                </p>
              ) : null}
            </div>

            {requestError ? <FormMessage>{requestError}</FormMessage> : null}
            {notice ? <FormMessage tone="success">{notice}</FormMessage> : null}

            <div className="border-border bg-background/40 rounded-xl border p-3.5">
              <p className="text-muted-foreground text-[10px] font-semibold tracking-[0.16em]">
                YOUR REQUEST
              </p>
              <p
                className="text-foreground/80 mt-2 text-xs leading-5"
                aria-live="polite"
              >
                {requestPreview}
              </p>
            </div>

            <Button
              type="submit"
              className="h-12 w-full rounded-xl text-sm"
              disabled={planning}
            >
              {planning ? (
                <LoaderCircle aria-hidden className="size-4 animate-spin" />
              ) : (
                <Sparkles aria-hidden className="size-4" />
              )}
              {planning ? "Starting your searches…" : "Plan my trip"}
              {!planning ? (
                <ArrowRight aria-hidden className="ml-auto size-4" />
              ) : null}
            </Button>
            {planning && execution ? (
              <Button
                type="button"
                variant="outline"
                className="h-10 w-full rounded-xl"
                onClick={() => void cancelSearch()}
                disabled={execution.cancel_requested}
              >
                {execution.cancel_requested ? (
                  <LoaderCircle aria-hidden className="size-4 animate-spin" />
                ) : (
                  <X aria-hidden className="size-4" />
                )}
                {execution.cancel_requested ? "Cancelling…" : "Cancel search"}
              </Button>
            ) : null}
            <p className="text-muted-foreground text-center text-[11px] leading-5">
              Searches use configured providers. No booking is made.
            </p>
          </form>
        </section>

        <section aria-label="Trip planning response" className="min-h-[520px]">
          {!execution && !planning ? (
            <div className="border-border bg-card/25 flex min-h-[520px] flex-col items-center justify-center rounded-3xl border border-dashed px-8 py-12 text-center">
              <span className="border-border bg-card text-primary grid size-14 place-items-center rounded-2xl border">
                <Plane aria-hidden className="size-6 -rotate-12" />
              </span>
              <h2 className="mt-5 text-xl font-semibold">
                Your planning canvas
              </h2>
              <p className="text-muted-foreground mt-2 max-w-md text-sm leading-6">
                Add a destination and your travel details. The backend will run
                the configured flight and hotel searches independently, then
                keep their confirmed results here.
              </p>
              <div className="text-muted-foreground mt-7 flex flex-wrap justify-center gap-2 text-xs">
                <span className="border-border bg-card rounded-full border px-3 py-1.5">
                  Flights
                </span>
                <span className="border-border bg-card rounded-full border px-3 py-1.5">
                  Hotels
                </span>
                <span className="border-border bg-card rounded-full border px-3 py-1.5">
                  Your preferences
                </span>
              </div>
            </div>
          ) : null}

          {planning ? (
            <div
              role="status"
              className="border-border bg-card/35 min-h-[520px] rounded-3xl border px-5 py-7 sm:px-8 sm:py-10"
            >
              <div className="flex items-start gap-3">
                <span className="bg-primary/10 text-primary grid size-11 shrink-0 place-items-center rounded-xl">
                  <LoaderCircle aria-hidden className="size-5 animate-spin" />
                </span>
                <div>
                  <p className="text-primary text-xs font-semibold tracking-[0.15em]">
                    {execution?.status ?? "PENDING"}
                  </p>
                  <h2 className="mt-1 text-xl font-semibold">
                    {execution
                      ? "Your searches are underway"
                      : "Submitting your travel brief"}
                  </h2>
                  <p className="text-muted-foreground mt-1 text-sm leading-6">
                    Flight and hotel agents run independently. Updates below
                    come from the backend execution stream.
                  </p>
                </div>
              </div>
              {streamConnection === "reconnecting" ? (
                <p className="text-warning mt-4 text-xs" role="status">
                  Reconnecting to saved progress events. The backend search
                  continues while the connection recovers.
                </p>
              ) : null}
              <div className="mt-6 space-y-3">
                {execution?.agents.length ? (
                  execution.agents.map((agent) => (
                    <AgentCard key={agent.category} agent={agent} />
                  ))
                ) : (
                  <div className="border-border bg-background/45 text-muted-foreground flex items-center gap-2 rounded-xl border p-4 text-sm">
                    <Clock3 aria-hidden className="text-primary size-4" />
                    Waiting for the worker to validate this request.
                  </div>
                )}
              </div>
              <p className="text-muted-foreground mt-5 text-xs leading-5">
                Bus and restaurant search are not configured. No availability or
                estimates are being invented for those categories.
              </p>
            </div>
          ) : null}

          {execution && !planning ? (
            <div className="space-y-5">
              <div className="border-border bg-card/70 flex flex-col justify-between gap-4 rounded-3xl border p-5 sm:flex-row sm:items-center sm:p-6">
                <div>
                  <p
                    className={`inline-flex items-center gap-2 text-xs font-semibold tracking-[0.15em] ${
                      execution.status === "COMPLETED"
                        ? "text-success"
                        : execution.status === "PARTIAL_SUCCESS"
                          ? "text-warning"
                          : "text-destructive"
                    }`}
                  >
                    {execution.status === "COMPLETED" ? (
                      <CheckCircle2 aria-hidden className="size-4" />
                    ) : (
                      <AlertCircle aria-hidden className="size-4" />
                    )}
                    {execution.status.replace("_", " ")}
                  </p>
                  <h2 className="mt-2 text-xl font-semibold">
                    {execution.status === "COMPLETED"
                      ? "Your verified searches are ready"
                      : execution.status === "PARTIAL_SUCCESS"
                        ? "Some verified results are ready"
                        : execution.status === "CANCELLED"
                          ? "Search cancelled"
                          : "No complete set of results was returned"}
                  </h2>
                  <p className="text-muted-foreground mt-1 text-xs">
                    Updated{" "}
                    {new Intl.DateTimeFormat(undefined, {
                      dateStyle: "medium",
                      timeStyle: "short",
                    }).format(
                      new Date(execution.completed_at ?? execution.created_at),
                    )}
                  </p>
                </div>
                <div className="flex flex-wrap gap-2">
                  <Button
                    type="button"
                    variant="outline"
                    className="gap-2"
                    disabled={saving || saved}
                    onClick={() => void savePlan()}
                  >
                    {saving ? (
                      <LoaderCircle
                        aria-hidden
                        className="size-4 animate-spin"
                      />
                    ) : saved ? (
                      <Check aria-hidden className="size-4" />
                    ) : (
                      <Save aria-hidden className="size-4" />
                    )}
                    {saved ? "Saved" : saving ? "Saving…" : "Save trip brief"}
                  </Button>
                  {savedId ? (
                    <Link
                      href={`/trips/${encodeURIComponent(savedId)}`}
                      className="text-primary hover:bg-primary/10 inline-flex h-9 items-center gap-1.5 rounded-lg px-3 text-sm font-medium"
                    >
                      View saved <ArrowRight aria-hidden className="size-4" />
                    </Link>
                  ) : null}
                </div>
              </div>

              {notice ? (
                <FormMessage tone="success">{notice}</FormMessage>
              ) : null}
              {requestError ? <FormMessage>{requestError}</FormMessage> : null}

              <div className="border-border bg-card/50 rounded-3xl border p-5 sm:p-6">
                <div className="mb-4 flex items-center gap-2">
                  <span className="bg-primary/10 text-primary grid size-8 place-items-center rounded-lg">
                    <Compass aria-hidden className="size-4" />
                  </span>
                  <h3 className="font-semibold">Search agent responses</h3>
                </div>
                <div className="space-y-3">
                  {execution.agents.map((agent) => (
                    <AgentCard key={agent.category} agent={agent} />
                  ))}
                </div>
              </div>

              <ComparisonDashboard
                key={execution.id}
                execution={execution}
                defaultCurrency={currency}
                onUpdate={updateComparison}
                updating={updatingComparison}
              />

              {selectedDestination ? (
                <p className="text-muted-foreground text-center text-[11px]">
                  Destination suggestion by Geoapify ·{" "}
                  <a
                    href={selectedDestination.attribution_url}
                    target="_blank"
                    rel="noreferrer"
                    className="hover:text-foreground underline underline-offset-2"
                  >
                    provider information
                  </a>
                </p>
              ) : null}
            </div>
          ) : null}
        </section>
      </div>
    </div>
  );
}

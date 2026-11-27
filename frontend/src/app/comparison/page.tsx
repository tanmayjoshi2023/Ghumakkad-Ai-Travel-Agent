"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import { Award, Bus, Clock, Plane, Scale } from "lucide-react";
import { SiteShell } from "@/components/layout/site-shell";
import { Badge } from "@/components/ui/badge";
import {
  platformApi,
  REGIONAL_CURRENCIES,
  type TravelComparisonReport,
} from "@/lib/api/platform";
import {
  loadSearchSession,
  type StoredSearchSession,
} from "@/lib/search-session";
import { formatMoney, resolveClientCurrency } from "@/lib/currency";

export default function ComparisonPage() {
  const [session, setSession] = useState<StoredSearchSession | null>(null);
  const [report, setReport] = useState<TravelComparisonReport | null>(null);
  const [targetCurrency, setTargetCurrency] = useState("INR");
  const [loading, setLoading] = useState(false);

  useEffect(() => {
    let cancelled = false;
    void Promise.resolve().then(() => {
      if (cancelled) return;
      const stored = loadSearchSession();
      if (stored) {
        setSession(stored);
        setTargetCurrency(
          resolveClientCurrency({ explicit: stored.request.currency }).currency,
        );
        setReport(stored.response.comparison ?? null);
      } else {
        setTargetCurrency(resolveClientCurrency({}).currency);
      }
    });
    return () => {
      cancelled = true;
    };
  }, []);

  async function recomputeCurrency(nextCurrency: string) {
    setTargetCurrency(nextCurrency);
    if (!session) return;
    setLoading(true);
    try {
      const updated = await platformApi.analyzeComparison({
        origin: session.request.origin,
        destination: session.request.destination,
        target_currency: nextCurrency,
        flights: session.response.flights?.normalized_results ?? [],
        buses: session.response.buses?.results ?? [],
        departure_airport_distance_km:
          session.response.origin_resolution.selected_airport?.distance_km ??
          null,
      });
      setReport(updated);
    } finally {
      setLoading(false);
    }
  }

  return (
    <SiteShell>
      <div className="section-wrap space-y-6 py-8">
        <div className="flex flex-wrap items-end justify-between gap-4">
          <div>
            <p className="text-primary text-xs font-semibold tracking-wider uppercase">
              Multi-Modal Travel Comparison
            </p>
            <h1 className="font-heading mt-1 flex items-center gap-2 text-2xl font-extrabold sm:text-3xl">
              <Scale aria-hidden className="text-primary size-6" />
              Flights vs Regional Buses
            </h1>
            {report ? (
              <p className="text-muted-foreground mt-1 text-xs">
                {report.origin} → {report.destination} · {report.flight_count}{" "}
                flight(s), {report.bus_count} bus(es)
              </p>
            ) : null}
          </div>

          <div className="flex items-center gap-3">
            <label className="text-xs font-medium">
              Compare in currency
              <select
                value={targetCurrency}
                onChange={(e) => recomputeCurrency(e.target.value)}
                disabled={loading || !session}
                className="field-shell ml-2 inline-block h-9 w-28"
              >
                {REGIONAL_CURRENCIES.map((c) => (
                  <option key={c.code} value={c.code}>
                    {c.code}
                  </option>
                ))}
              </select>
            </label>
          </div>
        </div>

        {!report ? (
          <section className="panel-surface p-8 text-center">
            <h2 className="font-heading text-lg font-bold">
              Run a multi-modal search first to compare options
            </h2>
            <p className="text-muted-foreground mx-auto mt-2 max-w-md text-sm">
              Ghumakkad compares verified flight schedules, airport transit
              buffer time, bus availability, and converted fares side by side.
            </p>
            <Link href="/" className="btn-ocean mt-5 inline-flex text-xs">
              Start a search
            </Link>
          </section>
        ) : (
          <>
            {report.insights.length > 0 ? (
              <section className="grid gap-4 md:grid-cols-2 lg:grid-cols-4">
                {report.insights.map((insight) => (
                  <article key={insight.category} className="panel-surface p-5">
                    <div className="flex items-center justify-between gap-2">
                      <Badge className="bg-primary text-primary-foreground uppercase">
                        {insight.category.replace("_", " ")}
                      </Badge>
                      <Award aria-hidden className="text-coral size-4" />
                    </div>
                    <h2 className="font-heading mt-3 text-base font-bold">
                      {insight.title}
                    </h2>
                    <p className="text-primary mt-1 text-xs font-semibold">
                      {insight.summary}
                    </p>
                    <p className="text-muted-foreground mt-2 text-xs leading-5">
                      {insight.reasoning}
                    </p>
                  </article>
                ))}
              </section>
            ) : null}

            {report.notes.length > 0 ? (
              <aside className="border-coral/40 bg-secondary/70 rounded-2xl border p-4 text-xs">
                {report.notes.map((note) => (
                  <p key={note}>{note}</p>
                ))}
              </aside>
            ) : null}

            <section className="panel-surface overflow-x-auto">
              <table className="w-full min-w-[760px] text-left text-xs">
                <thead className="border-border bg-surface border-b">
                  <tr>
                    <th className="px-4 py-3 font-semibold">Mode & Operator</th>
                    <th className="px-4 py-3 font-semibold">Route Points</th>
                    <th className="px-4 py-3 font-semibold">Transit Time</th>
                    <th className="px-4 py-3 font-semibold">
                      Total Est. Journey
                    </th>
                    <th className="px-4 py-3 font-semibold">
                      Cost ({report.target_currency})
                    </th>
                    <th className="px-4 py-3 font-semibold">Availability</th>
                  </tr>
                </thead>
                <tbody className="divide-border divide-y">
                  {report.options.map((row, idx) => (
                    <tr
                      key={`${row.mode}-${row.title}-${idx}`}
                      className="hover:bg-secondary/40 transition"
                    >
                      <td className="px-4 py-3.5">
                        <div className="flex items-center gap-2 font-semibold">
                          {row.mode === "flight" ? (
                            <Plane
                              aria-hidden
                              className="text-primary size-4 shrink-0"
                            />
                          ) : (
                            <Bus
                              aria-hidden
                              className="text-coral size-4 shrink-0"
                            />
                          )}
                          <span>{row.title}</span>
                        </div>
                        <span className="text-muted-foreground">
                          {row.stops !== null
                            ? row.stops === 0
                              ? "Direct"
                              : `${row.stops} stop(s)`
                            : "Intercity"}
                        </span>
                      </td>
                      <td className="px-4 py-3.5">
                        {row.boarding_or_departure_point ?? "Origin"} →{" "}
                        {row.dropping_or_arrival_point ?? "Destination"}
                      </td>
                      <td className="px-4 py-3.5">
                        {row.duration_minutes !== null
                          ? `${Math.floor(row.duration_minutes / 60)}h ${row.duration_minutes % 60}m`
                          : "—"}
                        {row.estimated_transfer_minutes ? (
                          <span className="text-muted-foreground block">
                            +{row.estimated_transfer_minutes}m airport buffer
                          </span>
                        ) : null}
                      </td>
                      <td className="px-4 py-3.5 font-semibold">
                        <span className="inline-flex items-center gap-1">
                          <Clock aria-hidden className="size-3.5" />
                          {row.total_estimated_duration_minutes !== null
                            ? `${Math.floor(row.total_estimated_duration_minutes / 60)}h ${row.total_estimated_duration_minutes % 60}m`
                            : "—"}
                        </span>
                      </td>
                      <td className="px-4 py-3.5 font-bold">
                        {row.converted_fare !== null
                          ? formatMoney(row.converted_fare, row.target_currency)
                          : row.original_fare !== null
                            ? formatMoney(
                                row.original_fare,
                                row.original_currency ?? row.target_currency,
                              )
                            : "Unavailable"}
                      </td>
                      <td className="px-4 py-3.5">
                        <Badge className="bg-secondary text-secondary-foreground">
                          {row.availability_status}
                        </Badge>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </section>
          </>
        )}
      </div>
    </SiteShell>
  );
}

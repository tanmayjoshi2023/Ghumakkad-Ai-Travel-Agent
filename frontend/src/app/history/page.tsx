"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import { History, Search, Trash2 } from "lucide-react";
import { SiteShell } from "@/components/layout/site-shell";
import { Badge } from "@/components/ui/badge";
import { ApiError, api } from "@/lib/api/client";
import { platformApi } from "@/lib/api/platform";
import type { SearchHistory } from "@/lib/api/types";

export default function SearchHistoryPage() {
  const [items, setItems] = useState<SearchHistory[]>([]);
  const [loading, setLoading] = useState(true);
  const [authError, setAuthError] = useState(false);

  useEffect(() => {
    api
      .getSearchHistory()
      .then(setItems)
      .catch((err: unknown) => {
        if (err instanceof ApiError && err.status === 401) {
          setAuthError(true);
        }
      })
      .finally(() => setLoading(false));
  }, []);

  async function removeEntry(id: string) {
    try {
      await platformApi.deleteSearchHistory(id);
      setItems((prev) => prev.filter((item) => item.id !== id));
    } catch {
      // Ignore deletion errors in list UI.
    }
  }

  return (
    <SiteShell>
      <div className="section-wrap max-w-4xl space-y-6 py-8">
        <div className="flex flex-wrap items-end justify-between gap-4">
          <div>
            <p className="text-primary text-xs font-semibold tracking-wider uppercase">
              Activity Log
            </p>
            <h1 className="font-heading mt-1 flex items-center gap-2 text-2xl font-extrabold sm:text-3xl">
              <History aria-hidden className="text-primary size-6" />
              Search History
            </h1>
          </div>
          <Link href="/" className="btn-ocean text-xs">
            <Search aria-hidden className="size-3.5" />
            New multi-modal search
          </Link>
        </div>

        {authError ? (
          <section className="panel-surface p-6">
            <p className="text-sm font-semibold">
              Sign in to view and clear your past searches.
            </p>
            <Link
              href="/login?next=/history"
              className="btn-ocean mt-4 inline-flex text-xs"
            >
              Sign in
            </Link>
          </section>
        ) : loading ? (
          <p className="text-muted-foreground text-sm">
            Loading search history...
          </p>
        ) : items.length === 0 ? (
          <section className="panel-surface p-8 text-center">
            <p className="text-muted-foreground text-sm">
              No searches logged yet. Provider runs from the Home Search page
              appear here.
            </p>
          </section>
        ) : (
          <div className="space-y-3">
            {items.map((entry) => (
              <article
                key={entry.id}
                className="panel-surface flex flex-wrap items-center justify-between gap-4 p-4"
              >
                <div>
                  <div className="flex items-center gap-2">
                    <span className="font-heading text-sm font-bold capitalize">
                      {entry.category}
                    </span>
                    <Badge className="bg-secondary text-secondary-foreground">
                      {entry.provider}
                    </Badge>
                    <Badge
                      className={
                        entry.status === "success" ||
                        entry.status === "available"
                          ? "bg-primary/15 text-foreground"
                          : "border-coral/50 bg-coral/15 text-foreground border"
                      }
                    >
                      {entry.status}
                    </Badge>
                  </div>
                  <p className="text-muted-foreground mt-1 text-xs">
                    {entry.result_count} result(s) ·{" "}
                    {new Date(entry.created_at).toLocaleString()}
                  </p>
                </div>

                <button
                  type="button"
                  onClick={() => removeEntry(entry.id)}
                  aria-label="Delete search history entry"
                  className="border-border text-destructive hover:bg-coral/20 rounded-lg border p-2 transition"
                >
                  <Trash2 aria-hidden className="size-4" />
                </button>
              </article>
            ))}
          </div>
        )}
      </div>
    </SiteShell>
  );
}

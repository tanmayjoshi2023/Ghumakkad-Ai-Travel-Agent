"use client";

import { useEffect, useId, useState } from "react";
import { LoaderCircle, MapPin, Search } from "lucide-react";
import { FormMessage } from "@/components/auth/form-message";
import { Input } from "@/components/ui/input";
import { api } from "@/lib/api/client";
import type { LocationSuggestion } from "@/lib/api/types";

export function LocationAutocomplete({
  value,
  onChange,
  onSelect,
  label = "Search a place",
  placeholder = "Start typing a city or address",
}: {
  value: string;
  onChange: (value: string) => void;
  onSelect: (suggestion: LocationSuggestion) => void;
  label?: string;
  placeholder?: string;
}) {
  const inputId = useId();
  const listId = useId();
  const [results, setResults] = useState<LocationSuggestion[]>([]);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [attribution, setAttribution] = useState("Geoapify");
  const [selectedLabel, setSelectedLabel] = useState<string | null>(null);

  useEffect(() => {
    const query = value.trim();
    if (query.length < 3 || query === selectedLabel) {
      return;
    }

    const controller = new AbortController();
    const timer = window.setTimeout(async () => {
      setLoading(true);
      setError(null);
      try {
        const response = await api.searchLocations(query, controller.signal);
        setResults(response.results);
        setAttribution(response.attribution);
      } catch (requestError) {
        if (!controller.signal.aborted) {
          setResults([]);
          setError(
            requestError instanceof Error
              ? requestError.message
              : "Location suggestions are temporarily unavailable.",
          );
        }
      } finally {
        if (!controller.signal.aborted) setLoading(false);
      }
    }, 1000);

    return () => {
      window.clearTimeout(timer);
      controller.abort();
    };
  }, [selectedLabel, value]);

  function updateValue(nextValue: string) {
    setSelectedLabel(null);
    setResults([]);
    setError(null);
    setLoading(false);
    onChange(nextValue);
  }

  function select(suggestion: LocationSuggestion) {
    setSelectedLabel(suggestion.label);
    setResults([]);
    onChange(suggestion.label);
    onSelect(suggestion);
  }

  return (
    <div className="relative">
      <label htmlFor={inputId} className="field-label">
        {label}
      </label>
      <div className="relative">
        <Search
          aria-hidden
          className="text-muted-foreground pointer-events-none absolute top-1/2 left-4 size-4 -translate-y-1/2"
        />
        <Input
          id={inputId}
          value={value}
          onChange={(event) => updateValue(event.target.value)}
          placeholder={placeholder}
          autoComplete="off"
          role="combobox"
          aria-autocomplete="list"
          aria-expanded={loading || results.length > 0}
          aria-controls={listId}
          className="bg-background/70 h-12 rounded-xl pr-10 pl-11"
        />
        {loading ? (
          <LoaderCircle
            aria-hidden
            className="text-primary absolute top-1/2 right-4 size-4 -translate-y-1/2 animate-spin"
          />
        ) : null}
      </div>
      {error ? (
        <div className="mt-2">
          <FormMessage>{error}</FormMessage>
        </div>
      ) : null}
      {loading ? (
        <p role="status" className="text-muted-foreground mt-2 text-xs">
          Searching places…
        </p>
      ) : null}
      {results.length > 0 ? (
        <div
          id={listId}
          role="listbox"
          aria-label="Location suggestions"
          className="border-border bg-popover absolute z-20 mt-2 max-h-64 w-full overflow-y-auto rounded-2xl border p-1.5 shadow-2xl"
        >
          {results.map((result) => (
            <button
              key={result.id}
              type="button"
              role="option"
              aria-selected="false"
              onClick={() => select(result)}
              className="hover:bg-accent focus-visible:bg-accent flex w-full items-start gap-3 rounded-xl px-3 py-3 text-left transition focus-visible:outline-none"
            >
              <span className="bg-primary/10 text-primary mt-0.5 grid size-8 shrink-0 place-items-center rounded-lg">
                <MapPin aria-hidden className="size-4" />
              </span>
              <span className="min-w-0">
                <span className="block truncate text-sm font-medium">
                  {result.label}
                </span>
                <span className="text-muted-foreground mt-1 block truncate text-xs">
                  {[result.city, result.state, result.country]
                    .filter(Boolean)
                    .join(", ")}
                </span>
              </span>
            </button>
          ))}
          <div className="border-border text-muted-foreground border-t px-3 py-2 text-[10px]">
            Suggestions by{" "}
            <a
              href="https://www.geoapify.com/"
              target="_blank"
              rel="noreferrer"
              className="hover:text-foreground underline underline-offset-2"
            >
              {attribution}
            </a>
          </div>
        </div>
      ) : null}
    </div>
  );
}

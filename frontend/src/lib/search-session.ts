import type {
  OrchestratedSearchRequest,
  OrchestratedSearchResponse,
  SavedFiltersPayload,
} from "@/lib/api/platform";

const SESSION_KEY = "ghumakkad-last-search";
const FILTER_KEY = "ghumakkad-active-filters";

export type StoredSearchSession = {
  request: OrchestratedSearchRequest;
  response: OrchestratedSearchResponse;
  executedAt: string;
};

export function saveSearchSession(payload: StoredSearchSession): void {
  if (typeof window === "undefined") return;
  try {
    window.sessionStorage.setItem(SESSION_KEY, JSON.stringify(payload));
  } catch {
    // Ignore sessionStorage quota issues.
  }
}

export function loadSearchSession(): StoredSearchSession | null {
  if (typeof window === "undefined") return null;
  try {
    const raw = window.sessionStorage.getItem(SESSION_KEY);
    if (!raw) return null;
    return JSON.parse(raw) as StoredSearchSession;
  } catch {
    return null;
  }
}

export function saveActiveFilters(filters: SavedFiltersPayload): void {
  if (typeof window === "undefined") return;
  try {
    window.sessionStorage.setItem(FILTER_KEY, JSON.stringify(filters));
  } catch {
    // Ignore.
  }
}

export function loadActiveFilters(): SavedFiltersPayload | null {
  if (typeof window === "undefined") return null;
  try {
    const raw = window.sessionStorage.getItem(FILTER_KEY);
    if (!raw) return null;
    return JSON.parse(raw) as SavedFiltersPayload;
  } catch {
    return null;
  }
}

export function clearActiveFilters(): void {
  if (typeof window === "undefined") return;
  try {
    window.sessionStorage.removeItem(FILTER_KEY);
  } catch {
    // Ignore.
  }
}

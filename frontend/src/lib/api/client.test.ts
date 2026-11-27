import { afterEach, describe, expect, it, vi } from "vitest";

import { api, apiRequest } from "@/lib/api/client";

afterEach(() => {
  vi.unstubAllGlobals();
  document.cookie = "csrf_token=; Max-Age=0; path=/";
});

describe("apiRequest", () => {
  it("sends cookies and the CSRF token for a protected mutation", async () => {
    document.cookie = "csrf_token=test-token; path=/";
    const fetchMock = vi.fn().mockResolvedValue(
      new Response(JSON.stringify({ message: "Saved." }), {
        status: 201,
        headers: { "Content-Type": "application/json" },
      }),
    );
    vi.stubGlobal("fetch", fetchMock);

    await apiRequest("/trips", {
      method: "POST",
      body: JSON.stringify({ destination: "Oslo" }),
    });

    const [url, options] = fetchMock.mock.calls[0] as [string, RequestInit];
    expect(url).toBe("/api/v1/trips");
    expect(options.credentials).toBe("include");
    expect(new Headers(options.headers).get("X-CSRF-Token")).toBe("test-token");
  });

  it("surfaces API validation errors with their status", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue(
        new Response(JSON.stringify({ detail: "Not authenticated." }), {
          status: 401,
          headers: { "Content-Type": "application/json" },
        }),
      ),
    );

    await expect(apiRequest("/auth/me")).rejects.toMatchObject({
      name: "ApiError",
      message: "Not authenticated.",
      status: 401,
    });
  });

  it("sends an idempotency key when creating an asynchronous trip search", async () => {
    document.cookie = "csrf_token=test-token; path=/";
    const fetchMock = vi.fn().mockResolvedValue(
      new Response(JSON.stringify({ id: "execution-id", status: "PENDING" }), {
        status: 202,
        headers: { "Content-Type": "application/json" },
      }),
    );
    vi.stubGlobal("fetch", fetchMock);

    await api.createTripSearch(
      {
        origin: "Oslo",
        destination: "Bergen",
        departure_date: "2027-01-12",
        return_date: "2027-01-14",
        trip_type: "round_trip",
        adults: 1,
        children: 0,
        rooms: 1,
        travel_class: "economy",
        budget_amount: null,
        budget_currency: "USD",
        requested_categories: ["flights"],
        travel_styles: [],
        additional_instructions: "",
      },
      "trip-search-key-0001",
    );

    const [url, options] = fetchMock.mock.calls[0] as [string, RequestInit];
    expect(url).toBe("/api/v1/trips/searches");
    expect(new Headers(options.headers).get("Idempotency-Key")).toBe(
      "trip-search-key-0001",
    );
    expect(new Headers(options.headers).get("X-CSRF-Token")).toBe("test-token");
  });
});

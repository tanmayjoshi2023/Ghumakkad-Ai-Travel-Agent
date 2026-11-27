import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { GhumakkadBrand } from "@/components/brand/ghumakkad-logo";
import { BudgetCurrencyInput } from "@/components/currency/budget-currency-input";
import { HomeSearchForm } from "@/components/search/home-search-form";
import { formatMoney, resolveClientCurrency } from "@/lib/currency";

vi.mock("next/navigation", () => ({
  useRouter: () => ({ push: vi.fn(), replace: vi.fn() }),
  usePathname: () => "/",
  useSearchParams: () => new URLSearchParams(""),
}));

vi.mock("@/lib/api/platform", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/lib/api/platform")>();
  return {
    ...actual,
    platformApi: {
      ...actual.platformApi,
      getProfile: vi.fn().mockResolvedValue({
        id: "u-in",
        full_name: "Aarav Sharma",
        email: "aarav@example.in",
        preferred_currency: "INR",
        resolved_currency: "INR",
        currency_source: "country",
        country_code: "IN",
        locale: "en-IN",
        timezone_name: "Asia/Kolkata",
        default_location: {
          id: "loc-in",
          label: "Home",
          country: "India",
          country_code: "IN",
          state: "Punjab",
          district: null,
          city: "Ludhiana",
          locality: null,
          postal_code: null,
          latitude: null,
          longitude: null,
          source: "manual",
          coordinates_consented_at: null,
          created_at: "2026-01-01T00:00:00Z",
          updated_at: "2026-01-01T00:00:00Z",
        },
      }),
      listTravellers: vi.fn().mockResolvedValue([]),
      resolveAirport: vi.fn().mockResolvedValue({
        location: {
          query: "Ludhiana",
          label: "Ludhiana",
          country: "India",
          country_code: "IN",
          state: "Punjab",
          city: "Ludhiana",
          latitude: null,
          longitude: null,
          resolution_source: "manual",
          warning: null,
        },
        selected_airport: null,
        alternatives: [],
        selection_mode: "unresolved",
        message: "Select hub",
      }),
    },
  };
});

describe("Ghumakkad identity, currency localization, and search UX", () => {
  it("formats INR with Indian numbering and resolves India -> INR automatically", () => {
    expect(formatMoney(150000, "INR")).toBe("₹1,50,000");
    expect(formatMoney(10000, "USD")).toBe("$10,000");

    const resolvedIn = resolveClientCurrency({
      profile: {
        country_code: "IN",
        preferred_currency: "USD",
        currency_overridden: false,
      },
    });
    expect(resolvedIn.currency).toBe("INR");
    expect(resolvedIn.source).toBe("country");

    const resolvedOverride = resolveClientCurrency({
      profile: {
        country_code: "IN",
        preferred_currency: "GBP",
        currency_overridden: true,
      },
    });
    expect(resolvedOverride.currency).toBe("GBP");
  });

  it("renders Ghumakkad brand and explicit BudgetCurrencyInput prefix & ISO badge", () => {
    const onAmount = vi.fn();
    const onCurrency = vi.fn();

    render(
      <div>
        <GhumakkadBrand showTagline />
        <BudgetCurrencyInput
          amount="10000"
          currency="INR"
          onAmountChange={onAmount}
          onCurrencyChange={onCurrency}
        />
      </div>,
    );

    expect(screen.getByText("Ghumakkad")).toBeInTheDocument();
    expect(screen.getByText("Explore More. Worry Less.")).toBeInTheDocument();
    expect(screen.getByText("INR — Indian Rupee")).toBeInTheDocument();
    expect(screen.getByText("₹")).toBeInTheDocument();

    fireEvent.change(screen.getByLabelText("Budget currency"), {
      target: { value: "EUR" },
    });
    expect(onCurrency).toHaveBeenCalledWith("EUR");
  });

  it("initializes HomeSearchForm with Indian user INR currency cleanly", async () => {
    render(<HomeSearchForm />);
    expect(
      await screen.findByText(/Region: India · Currency: INR/i),
    ).toBeInTheDocument();
    expect(
      screen.getByRole("combobox", { name: /display prices in/i }),
    ).toHaveValue("INR");
  });
});

import type { PlatformProfile } from "@/lib/api/platform";

export type CurrencyInfo = {
  code: string;
  symbol: string;
  name: string;
  defaultLocale: string;
  decimals: number;
};

export const CURRENCY_CATALOG: CurrencyInfo[] = [
  {
    code: "INR",
    symbol: "₹",
    name: "Indian Rupee",
    defaultLocale: "en-IN",
    decimals: 0,
  },
  {
    code: "USD",
    symbol: "$",
    name: "US Dollar",
    defaultLocale: "en-US",
    decimals: 2,
  },
  {
    code: "EUR",
    symbol: "€",
    name: "Euro",
    defaultLocale: "de-DE",
    decimals: 2,
  },
  {
    code: "GBP",
    symbol: "£",
    name: "British Pound",
    defaultLocale: "en-GB",
    decimals: 2,
  },
  {
    code: "JPY",
    symbol: "¥",
    name: "Japanese Yen",
    defaultLocale: "ja-JP",
    decimals: 0,
  },
  {
    code: "AED",
    symbol: "AED",
    name: "UAE Dirham",
    defaultLocale: "en-AE",
    decimals: 2,
  },
  {
    code: "SGD",
    symbol: "S$",
    name: "Singapore Dollar",
    defaultLocale: "en-SG",
    decimals: 2,
  },
  {
    code: "AUD",
    symbol: "A$",
    name: "Australian Dollar",
    defaultLocale: "en-AU",
    decimals: 2,
  },
  {
    code: "CAD",
    symbol: "CA$",
    name: "Canadian Dollar",
    defaultLocale: "en-CA",
    decimals: 2,
  },
  {
    code: "CHF",
    symbol: "CHF",
    name: "Swiss Franc",
    defaultLocale: "de-CH",
    decimals: 2,
  },
  {
    code: "THB",
    symbol: "฿",
    name: "Thai Baht",
    defaultLocale: "th-TH",
    decimals: 0,
  },
  {
    code: "MYR",
    symbol: "RM",
    name: "Malaysian Ringgit",
    defaultLocale: "ms-MY",
    decimals: 2,
  },
  {
    code: "NPR",
    symbol: "रू",
    name: "Nepalese Rupee",
    defaultLocale: "ne-NP",
    decimals: 2,
  },
  {
    code: "LKR",
    symbol: "Rs",
    name: "Sri Lankan Rupee",
    defaultLocale: "si-LK",
    decimals: 2,
  },
];

export const COUNTRY_TO_CURRENCY: Record<string, string> = {
  IN: "INR",
  US: "USD",
  GB: "GBP",
  UK: "GBP",
  JP: "JPY",
  AE: "AED",
  SG: "SGD",
  AU: "AUD",
  CA: "CAD",
  CH: "CHF",
  TH: "THB",
  MY: "MYR",
  NP: "NPR",
  LK: "LKR",
  AT: "EUR",
  BE: "EUR",
  DE: "EUR",
  ES: "EUR",
  FI: "EUR",
  FR: "EUR",
  GR: "EUR",
  IE: "EUR",
  IT: "EUR",
  NL: "EUR",
  PT: "EUR",
};

export const COUNTRY_OPTIONS: {
  code: string;
  name: string;
  currency: string;
  locale: string;
  timezone: string;
}[] = [
  {
    code: "IN",
    name: "India",
    currency: "INR",
    locale: "en-IN",
    timezone: "Asia/Kolkata",
  },
  {
    code: "US",
    name: "United States",
    currency: "USD",
    locale: "en-US",
    timezone: "America/New_York",
  },
  {
    code: "GB",
    name: "United Kingdom",
    currency: "GBP",
    locale: "en-GB",
    timezone: "Europe/London",
  },
  {
    code: "DE",
    name: "Germany",
    currency: "EUR",
    locale: "de-DE",
    timezone: "Europe/Berlin",
  },
  {
    code: "FR",
    name: "France",
    currency: "EUR",
    locale: "fr-FR",
    timezone: "Europe/Paris",
  },
  {
    code: "ES",
    name: "Spain",
    currency: "EUR",
    locale: "es-ES",
    timezone: "Europe/Madrid",
  },
  {
    code: "IT",
    name: "Italy",
    currency: "EUR",
    locale: "it-IT",
    timezone: "Europe/Rome",
  },
  {
    code: "JP",
    name: "Japan",
    currency: "JPY",
    locale: "ja-JP",
    timezone: "Asia/Tokyo",
  },
  {
    code: "AE",
    name: "United Arab Emirates",
    currency: "AED",
    locale: "en-AE",
    timezone: "Asia/Dubai",
  },
  {
    code: "SG",
    name: "Singapore",
    currency: "SGD",
    locale: "en-SG",
    timezone: "Asia/Singapore",
  },
  {
    code: "AU",
    name: "Australia",
    currency: "AUD",
    locale: "en-AU",
    timezone: "Australia/Sydney",
  },
  {
    code: "CA",
    name: "Canada",
    currency: "CAD",
    locale: "en-CA",
    timezone: "America/Toronto",
  },
  {
    code: "CH",
    name: "Switzerland",
    currency: "CHF",
    locale: "de-CH",
    timezone: "Europe/Zurich",
  },
  {
    code: "TH",
    name: "Thailand",
    currency: "THB",
    locale: "th-TH",
    timezone: "Asia/Bangkok",
  },
  {
    code: "MY",
    name: "Malaysia",
    currency: "MYR",
    locale: "ms-MY",
    timezone: "Asia/Kuala_Lumpur",
  },
];

export function getCurrencyInfo(code: string | null | undefined): CurrencyInfo {
  const normalized = (code || "INR").trim().toUpperCase();
  return (
    CURRENCY_CATALOG.find((item) => item.code === normalized) ?? {
      code: normalized,
      symbol: normalized,
      name: normalized,
      defaultLocale: "en-US",
      decimals: 2,
    }
  );
}

export function currencyForCountry(
  countryCode: string | null | undefined,
): string | null {
  if (!countryCode) return null;
  return COUNTRY_TO_CURRENCY[countryCode.trim().toUpperCase()] ?? null;
}

export function countryFromBrowserLocale(): string | null {
  if (typeof navigator === "undefined") return null;
  const candidates = [
    navigator.language,
    ...(navigator.languages ?? []),
  ].filter(Boolean);
  for (const tag of candidates) {
    const parts = tag.replace("_", "-").split("-");
    if (parts.length >= 2) {
      const region = parts[parts.length - 1]?.toUpperCase();
      if (region && region.length === 2 && COUNTRY_TO_CURRENCY[region]) {
        return region;
      }
    }
  }
  try {
    const tz = Intl.DateTimeFormat().resolvedOptions().timeZone;
    if (tz === "Asia/Kolkata" || tz === "Asia/Calcutta") return "IN";
    if (tz === "Europe/London") return "GB";
    if (tz === "Asia/Tokyo") return "JP";
    if (tz === "Asia/Dubai") return "AE";
    if (tz === "Asia/Singapore") return "SG";
  } catch {
    // Ignore Intl errors in restricted runtimes.
  }
  return null;
}

export type ResolvedCurrencyResult = {
  currency: string;
  source:
    "explicit" | "saved_profile" | "country" | "locale" | "prompt_fallback";
  selectionRequired: boolean;
};

/**
 * Resolves the active display/input currency cleanly in priority order:
 * 1. Explicit currency passed by user or URL
 * 2. Saved explicit preference in user profile
 * 3. Country associated with profile / home location
 * 4. Browser/profile locale region detection (including Asia/Kolkata -> INR)
 * 5. Never silently pretend USD unless the user's region/profile actually resolved to it;
 *    surfaces selectionRequired=true when genuinely ambiguous.
 */
export function resolveClientCurrency(options: {
  explicit?: string | null;
  profile?: Partial<PlatformProfile> | null;
  fallbackCountryCode?: string | null;
}): ResolvedCurrencyResult {
  const explicit = options.explicit?.trim().toUpperCase();
  if (explicit && /^[A-Z]{3}$/.test(explicit)) {
    return { currency: explicit, source: "explicit", selectionRequired: false };
  }

  const prof = options.profile;
  if (prof?.resolved_currency && !prof.currency_selection_required) {
    return {
      currency: prof.resolved_currency.toUpperCase(),
      source: prof.currency_source === "country" ? "country" : "saved_profile",
      selectionRequired: false,
    };
  }

  if (prof?.currency_overridden && prof.preferred_currency) {
    return {
      currency: prof.preferred_currency.toUpperCase(),
      source: "saved_profile",
      selectionRequired: false,
    };
  }

  const profileCountry =
    prof?.country_code ??
    prof?.default_location?.country_code ??
    options.fallbackCountryCode ??
    null;
  const fromCountry = currencyForCountry(profileCountry);
  if (fromCountry) {
    return {
      currency: fromCountry,
      source: "country",
      selectionRequired: false,
    };
  }

  if (prof?.preferred_currency && prof.preferred_currency !== "USD") {
    return {
      currency: prof.preferred_currency.toUpperCase(),
      source: "saved_profile",
      selectionRequired: false,
    };
  }

  const browserCountry = countryFromBrowserLocale();
  const fromLocale = currencyForCountry(browserCountry);
  if (fromLocale) {
    return { currency: fromLocale, source: "locale", selectionRequired: false };
  }

  if (prof?.locale && prof.locale !== "en-US") {
    const parts = prof.locale.replace("_", "-").split("-");
    const localeCurrency = currencyForCountry(parts[parts.length - 1]);
    if (localeCurrency) {
      return {
        currency: localeCurrency,
        source: "locale",
        selectionRequired: false,
      };
    }
  }

  return {
    currency: prof?.preferred_currency || "INR",
    source: "prompt_fallback",
    selectionRequired: !prof?.country_code && !prof?.default_location,
  };
}

export function formatMoney(
  amount: number | string | null | undefined,
  currencyCode: string | null | undefined,
  explicitLocale?: string | null,
): string {
  if (amount === null || amount === undefined || amount === "") return "—";
  const numeric = typeof amount === "number" ? amount : Number(amount);
  const normalizedCode = currencyCode?.trim().toUpperCase() ?? "";
  if (!/^[A-Z]{3}$/.test(normalizedCode)) {
    return Number.isFinite(numeric)
      ? `${numeric.toLocaleString("en-US")} (currency unavailable)`
      : `${String(amount)} (currency unavailable)`;
  }
  const info = getCurrencyInfo(normalizedCode);
  if (!Number.isFinite(numeric)) {
    return `${String(amount)} ${info.code}`;
  }

  // Use Indian numbering system for INR (₹1,50,000) unless a custom non-default locale overrides it cleanly
  const formattingLocale =
    info.code === "INR"
      ? "en-IN"
      : explicitLocale && explicitLocale !== "UTC"
        ? explicitLocale
        : info.defaultLocale;

  try {
    const hasFraction = Math.abs(numeric % 1) > 0.001;
    return new Intl.NumberFormat(formattingLocale, {
      style: "currency",
      currency: info.code,
      minimumFractionDigits: hasFraction ? Math.min(2, info.decimals || 2) : 0,
      maximumFractionDigits: hasFraction ? 2 : info.decimals === 0 ? 0 : 2,
    }).format(numeric);
  } catch {
    return `${info.symbol} ${numeric.toLocaleString()} ${info.code}`;
  }
}

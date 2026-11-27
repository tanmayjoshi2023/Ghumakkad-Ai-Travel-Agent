"""Country-to-currency mapping and strict user currency resolution helpers."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

CurrencySource = Literal[
    "explicit",
    "saved_profile",
    "country",
    "locale",
    "unresolved",
]


@dataclass(frozen=True)
class CurrencyMetadata:
    code: str
    symbol: str
    name: str
    default_locale: str
    decimals: int = 2


CURRENCY_CATALOG: dict[str, CurrencyMetadata] = {
    "INR": CurrencyMetadata("INR", "₹", "Indian Rupee", "en-IN", 0),
    "USD": CurrencyMetadata("USD", "$", "US Dollar", "en-US", 2),
    "EUR": CurrencyMetadata("EUR", "€", "Euro", "de-DE", 2),
    "GBP": CurrencyMetadata("GBP", "£", "British Pound", "en-GB", 2),
    "JPY": CurrencyMetadata("JPY", "¥", "Japanese Yen", "ja-JP", 0),
    "AED": CurrencyMetadata("AED", "AED", "UAE Dirham", "en-AE", 2),
    "SGD": CurrencyMetadata("SGD", "S$", "Singapore Dollar", "en-SG", 2),
    "AUD": CurrencyMetadata("AUD", "A$", "Australian Dollar", "en-AU", 2),
    "CAD": CurrencyMetadata("CAD", "CA$", "Canadian Dollar", "en-CA", 2),
    "CHF": CurrencyMetadata("CHF", "CHF", "Swiss Franc", "de-CH", 2),
    "THB": CurrencyMetadata("THB", "฿", "Thai Baht", "th-TH", 0),
    "MYR": CurrencyMetadata("MYR", "RM", "Malaysian Ringgit", "ms-MY", 2),
    "IDR": CurrencyMetadata("IDR", "Rp", "Indonesian Rupiah", "id-ID", 0),
    "VND": CurrencyMetadata("VND", "₫", "Vietnamese Dong", "vi-VN", 0),
    "KRW": CurrencyMetadata("KRW", "₩", "South Korean Won", "ko-KR", 0),
    "CNY": CurrencyMetadata("CNY", "¥", "Chinese Yuan", "zh-CN", 2),
    "HKD": CurrencyMetadata("HKD", "HK$", "Hong Kong Dollar", "en-HK", 2),
    "NZD": CurrencyMetadata("NZD", "NZ$", "New Zealand Dollar", "en-NZ", 2),
    "SAR": CurrencyMetadata("SAR", "SAR", "Saudi Riyal", "ar-SA", 2),
    "QAR": CurrencyMetadata("QAR", "QAR", "Qatari Riyal", "ar-QA", 2),
    "NPR": CurrencyMetadata("NPR", "रू", "Nepalese Rupee", "ne-NP", 2),
    "LKR": CurrencyMetadata("LKR", "Rs", "Sri Lankan Rupee", "si-LK", 2),
    "BDT": CurrencyMetadata("BDT", "৳", "Bangladeshi Taka", "bn-BD", 2),
    "ZAR": CurrencyMetadata("ZAR", "R", "South African Rand", "en-ZA", 2),
    "BRL": CurrencyMetadata("BRL", "R$", "Brazilian Real", "pt-BR", 2),
    "MXN": CurrencyMetadata("MXN", "MX$", "Mexican Peso", "es-MX", 2),
    "TRY": CurrencyMetadata("TRY", "₺", "Turkish Lira", "tr-TR", 2),
    "SEK": CurrencyMetadata("SEK", "kr", "Swedish Krona", "sv-SE", 2),
    "NOK": CurrencyMetadata("NOK", "kr", "Norwegian Krone", "nb-NO", 2),
    "DKK": CurrencyMetadata("DKK", "kr", "Danish Krone", "da-DK", 2),
}


COUNTRY_TO_CURRENCY: dict[str, str] = {
    "IN": "INR",
    "US": "USD",
    "GB": "GBP",
    "UK": "GBP",
    "JP": "JPY",
    "AE": "AED",
    "SG": "SGD",
    "AU": "AUD",
    "CA": "CAD",
    "CH": "CHF",
    "TH": "THB",
    "MY": "MYR",
    "ID": "IDR",
    "VN": "VND",
    "KR": "KRW",
    "CN": "CNY",
    "HK": "HKD",
    "NZ": "NZD",
    "SA": "SAR",
    "QA": "QAR",
    "NP": "NPR",
    "LK": "LKR",
    "BD": "BDT",
    "ZA": "ZAR",
    "BR": "BRL",
    "MX": "MXN",
    "TR": "TRY",
    "SE": "SEK",
    "NO": "NOK",
    "DK": "DKK",
    # Eurozone countries
    "AT": "EUR",
    "BE": "EUR",
    "CY": "EUR",
    "EE": "EUR",
    "FI": "EUR",
    "FR": "EUR",
    "DE": "EUR",
    "GR": "EUR",
    "IE": "EUR",
    "IT": "EUR",
    "LV": "EUR",
    "LT": "EUR",
    "LU": "EUR",
    "MT": "EUR",
    "NL": "EUR",
    "PT": "EUR",
    "SK": "EUR",
    "SI": "EUR",
    "ES": "EUR",
    "HR": "EUR",
}

COUNTRY_TO_LOCALE: dict[str, str] = {
    "IN": "en-IN",
    "US": "en-US",
    "GB": "en-GB",
    "JP": "ja-JP",
    "AE": "en-AE",
    "SG": "en-SG",
    "AU": "en-AU",
    "CA": "en-CA",
    "CH": "de-CH",
    "DE": "de-DE",
    "FR": "fr-FR",
    "ES": "es-ES",
    "IT": "it-IT",
    "NL": "nl-NL",
    "TH": "th-TH",
    "MY": "ms-MY",
    "ID": "id-ID",
    "VN": "vi-VN",
    "KR": "ko-KR",
    "NZ": "en-NZ",
}

COUNTRY_TO_TIMEZONE: dict[str, str] = {
    "IN": "Asia/Kolkata",
    "US": "America/New_York",
    "GB": "Europe/London",
    "JP": "Asia/Tokyo",
    "AE": "Asia/Dubai",
    "SG": "Asia/Singapore",
    "AU": "Australia/Sydney",
    "CA": "America/Toronto",
    "CH": "Europe/Zurich",
    "DE": "Europe/Berlin",
    "FR": "Europe/Paris",
    "ES": "Europe/Madrid",
    "IT": "Europe/Rome",
    "NL": "Europe/Amsterdam",
    "TH": "Asia/Bangkok",
}


def currency_for_country(country_code: str | None) -> str | None:
    if not country_code:
        return None
    return COUNTRY_TO_CURRENCY.get(country_code.strip().upper())


def locale_for_country(country_code: str | None) -> str | None:
    if not country_code:
        return None
    return COUNTRY_TO_LOCALE.get(country_code.strip().upper())


def timezone_for_country(country_code: str | None) -> str | None:
    if not country_code:
        return None
    return COUNTRY_TO_TIMEZONE.get(country_code.strip().upper())


def country_from_locale(locale_tag: str | None) -> str | None:
    if not locale_tag:
        return None
    cleaned = locale_tag.split(",")[0].split(";")[0].strip().replace("_", "-")
    parts = [part for part in cleaned.split("-") if part]
    if len(parts) >= 2 and len(parts[-1]) == 2 and parts[-1].isalpha():
        return parts[-1].upper()
    return None


def currency_metadata(code: str | None) -> CurrencyMetadata | None:
    if not code:
        return None
    return CURRENCY_CATALOG.get(code.strip().upper())


def currency_name(code: str) -> str:
    meta = currency_metadata(code)
    return meta.name if meta is not None else code.upper()


@dataclass(frozen=True)
class CurrencyResolution:
    currency: str | None
    source: CurrencySource
    country_code: str | None
    selection_required: bool


def resolve_user_currency(
    *,
    explicit_currency: str | None = None,
    saved_profile_currency: str | None = None,
    currency_overridden: bool = False,
    country_code: str | None = None,
    locale_tag: str | None = None,
    fallback_default: str | None = None,
) -> CurrencyResolution:
    """Resolve active user currency without silently forcing USD on regional users.

    Priority order:
    1. Explicit currency selected for the current search/action.
    2. Saved explicit user preference from profile.
    3. Country associated with user profile or home location.
    4. Browser/profile locale region tag (when an international tag exists).
    5. Saved non-overridden profile value (only if no country/locale could refine it)
       or unresolved prompt indicator when no regional signal exists.
    """
    normalized_country = country_code.strip().upper() if country_code else None
    if explicit_currency and explicit_currency.strip():
        return CurrencyResolution(
            currency=explicit_currency.strip().upper(),
            source="explicit",
            country_code=normalized_country,
            selection_required=False,
        )

    if currency_overridden and saved_profile_currency and saved_profile_currency.strip():
        return CurrencyResolution(
            currency=saved_profile_currency.strip().upper(),
            source="saved_profile",
            country_code=normalized_country,
            selection_required=False,
        )

    country_currency = currency_for_country(normalized_country)
    if country_currency is not None:
        return CurrencyResolution(
            currency=country_currency,
            source="country",
            country_code=normalized_country,
            selection_required=False,
        )

    locale_country = country_from_locale(locale_tag)
    locale_currency = currency_for_country(locale_country)
    if locale_currency is not None and not (
        # Do not let default uncustomized "en-US" hide that no country was chosen when checking unset profiles
        saved_profile_currency == "USD"
        and normalized_country is None
        and not currency_overridden
        and locale_tag in (None, "", "en-US", "UTC")
    ):
        return CurrencyResolution(
            currency=locale_currency,
            source="locale",
            country_code=locale_country,
            selection_required=False,
        )

    if saved_profile_currency and saved_profile_currency.strip() and saved_profile_currency != "USD":
        return CurrencyResolution(
            currency=saved_profile_currency.strip().upper(),
            source="saved_profile",
            country_code=normalized_country,
            selection_required=False,
        )

    return CurrencyResolution(
        currency=fallback_default,
        source="unresolved" if fallback_default is None else "saved_profile",
        country_code=normalized_country,
        selection_required=fallback_default is None,
    )


def resolve_user_request_currency(
    *,
    explicit_currency: str | None,
    user: object | None,
    accept_language: str | None = None,
    default_fallback: str = "USD",
) -> str:
    """Resolve currency for an incoming API request using profile, country, and locale."""
    if explicit_currency and explicit_currency.strip():
        return explicit_currency.strip().upper()
    profile = getattr(user, "profile", None) if user is not None else None
    default_loc = getattr(profile, "default_location", None) if profile is not None else None
    country_code = (
        getattr(profile, "country_code", None)
        or (getattr(default_loc, "country_code", None) if default_loc is not None else None)
    )
    locale_tag = (
        getattr(profile, "locale", None)
        if profile is not None and getattr(profile, "locale", None) not in (None, "", "en-US")
        else accept_language
    )
    resolved = resolve_user_currency(
        explicit_currency=None,
        saved_profile_currency=getattr(profile, "preferred_currency", None),
        currency_overridden=True if (
            profile is not None
            and getattr(profile, "preferred_currency", None) not in (None, "", "USD")
        ) else False,
        country_code=country_code,
        locale_tag=locale_tag,
        fallback_default=default_fallback,
    )
    return resolved.currency or default_fallback

import Image from "next/image";
import { formatMoney } from "@/lib/currency";
import { buildGoogleMapsUrl } from "@/lib/maps";
import type {
  NormalizedFlightResult,
  NormalizedHotelResult,
  NormalizedTripSearchResult,
} from "@/lib/api/types";

function supplied(value: string | null) {
  return value ?? "Not provided by provider";
}

function priceText(
  amount: number | string | null | undefined,
  currency: string | null | undefined,
  label?: string | null,
) {
  if (label) return label;
  if (amount === null || amount === undefined) return "Price not provided";
  if (currency === "INR") return formatMoney(amount, currency);
  return currency
    ? `${amount} ${currency}`
    : `${amount} (currency code not provided)`;
}

function observedText(result: NormalizedTripSearchResult) {
  if (!result.observed_at) return "Provider timestamp not available";
  const timestamp = new Date(result.observed_at);
  if (!Number.isFinite(timestamp.getTime())) {
    return "Provider timestamp not available";
  }
  return `Observed ${new Intl.DateTimeFormat(undefined, {
    dateStyle: "medium",
    timeStyle: "short",
  }).format(timestamp)}`;
}

function airportLabel(name: string | null, code: string | null) {
  if (name && code) return `${name} (${code})`;
  return name ?? code ?? "Airport not provided";
}

function FlightResult({ result }: { result: NormalizedFlightResult }) {
  return (
    <>
      <div className="flex items-center gap-2.5">
        {result.airline_logo ? (
          <Image
            src={result.airline_logo}
            alt={result.airline ?? "Airline"}
            width={24}
            height={24}
            unoptimized
            className="size-6 shrink-0 rounded object-contain"
          />
        ) : null}
        <h4 className="min-w-0 font-medium break-words">
          {result.airline ?? "Airline not provided"}
          {result.flight_number ? ` · ${result.flight_number}` : ""}
        </h4>
      </div>
      <p className="text-muted-foreground mt-1 text-xs">
        {supplied(result.departure_time)} → {supplied(result.arrival_time)}
      </p>
      <div className="mt-3 flex flex-wrap gap-x-4 gap-y-1 text-xs">
        <span>
          Duration:{" "}
          {result.duration_minutes === null
            ? "Not provided"
            : `${result.duration_minutes} min`}
        </span>
        <span>
          Stops:{" "}
          {result.stops === null
            ? "Not provided"
            : result.stops === 0
              ? "Nonstop"
              : result.stops}
        </span>
        <span>Fare: {priceText(result.fare, result.currency)}</span>
      </div>
      {result.segments.length ? (
        <ol className="text-muted-foreground mt-3 space-y-1 text-xs">
          {result.segments.map((segment, index) => (
            <li key={`${segment.flight_number ?? "segment"}-${index}`}>
              {airportLabel(
                segment.departure_airport_name,
                segment.departure_airport_code,
              )}{" "}
              →{" "}
              {airportLabel(
                segment.arrival_airport_name,
                segment.arrival_airport_code,
              )}
              {segment.flight_number ? ` · ${segment.flight_number}` : ""}
            </li>
          ))}
        </ol>
      ) : null}
      {result.baggage_information.length ? (
        <p className="text-muted-foreground mt-2 text-xs">
          Baggage: {result.baggage_information.join(" · ")}
        </p>
      ) : null}
      {result.booking_url ? (
        <a
          href={result.booking_url}
          target="_blank"
          rel="noopener noreferrer"
          className="text-primary mt-3 inline-flex text-xs font-medium underline underline-offset-4"
        >
          View booking option
        </a>
      ) : (
        <span className="text-muted-foreground mt-3 inline-block text-xs">
          Booking Link Unavailable
        </span>
      )}
    </>
  );
}

function HotelResult({ result }: { result: NormalizedHotelResult }) {
  return (
    <>
      {result.image_urls[0] ? (
        <Image
          src={result.image_urls[0]}
          alt={`${result.name} provider photo`}
          width={640}
          height={360}
          unoptimized
          className="mb-3 h-40 w-full rounded-lg object-cover"
        />
      ) : null}
      <h4 className="min-w-0 font-medium break-words">
        {typeof result.name === "string" && result.name.trim()
          ? result.name.trim()
          : "Hotel property"}
      </h4>
      {result.address ? (
        <p className="text-muted-foreground mt-1 text-xs">{result.address}</p>
      ) : null}
      {result.rating !== null || result.review_count !== null ? (
        <p className="text-muted-foreground mt-2 text-xs">
          {result.rating === null
            ? "Rating not provided"
            : `${result.rating} / 5`}
          {result.review_count === null
            ? ""
            : ` · ${result.review_count} reviews`}
        </p>
      ) : null}
      <div className="mt-3 flex flex-wrap gap-x-4 gap-y-1 text-xs">
        <span>
          Nightly:{" "}
          {priceText(
            result.nightly_price,
            result.currency,
            result.nightly_price_label,
          )}
        </span>
        <span>
          Total stay:{" "}
          {priceText(
            result.total_stay_price,
            result.currency,
            result.total_stay_price_label,
          )}
        </span>
      </div>
      {result.nightly_price_before_taxes !== null ||
      result.total_stay_price_before_taxes !== null ? (
        <p className="text-muted-foreground mt-2 text-xs">
          Before taxes/fees: nightly{" "}
          {priceText(result.nightly_price_before_taxes, result.currency)} ·
          total{" "}
          {priceText(result.total_stay_price_before_taxes, result.currency)}
        </p>
      ) : null}
      {result.amenities.length ? (
        <p className="text-muted-foreground mt-2 text-xs">
          {result.amenities.join(" · ")}
        </p>
      ) : null}
      {result.cancellation_policy || result.free_cancellation !== null ? (
        <p className="text-muted-foreground mt-2 text-xs">
          {result.cancellation_policy ??
            (result.free_cancellation
              ? "Free cancellation reported"
              : "Free cancellation not offered")}
        </p>
      ) : null}
      {(() => {
        const mapsUrl = buildGoogleMapsUrl({
          latitude: result.latitude,
          longitude: result.longitude,
          name: result.name,
          address: result.address,
        });
        return (
          <div className="mt-3 flex flex-wrap items-center gap-3">
            {mapsUrl ? (
              <a
                href={mapsUrl}
                target="_blank"
                rel="noopener noreferrer"
                className="text-primary inline-flex text-xs font-medium underline underline-offset-4"
              >
                Open in Maps
              </a>
            ) : null}
            {result.booking_url ? (
              <a
                href={result.booking_url}
                target="_blank"
                rel="noopener noreferrer"
                className="text-primary inline-flex text-xs font-medium underline underline-offset-4"
              >
                View booking option
              </a>
            ) : (
              <span className="text-muted-foreground inline-block text-xs">
                Booking Link Unavailable
              </span>
            )}
          </div>
        );
      })()}
    </>
  );
}

export function ProviderResultCard({
  result,
}: {
  result: NormalizedTripSearchResult;
}) {
  const hasPrice =
    result.kind === "flight"
      ? result.fare !== null
      : result.nightly_price !== null || result.total_stay_price !== null;
  return (
    <article className="border-border bg-background/45 rounded-xl border p-4">
      {result.kind === "flight" ? (
        <FlightResult result={result} />
      ) : (
        <HotelResult result={result} />
      )}
      <p className="text-muted-foreground border-border mt-3 border-t pt-2 text-[11px]">
        {result.provider} · provider result #{result.source_result_index + 1} ·{" "}
        {observedText(result)}
        {result.currency
          ? ` · ${result.currency} (${result.currency_source === "provider_result" ? "provider-reported" : result.currency_source === "search_request" ? "search currency" : "source unspecified"})`
          : ""}
        {hasPrice && !result.currency
          ? " · currency code not provided; do not compare across currencies"
          : ""}
      </p>
    </article>
  );
}

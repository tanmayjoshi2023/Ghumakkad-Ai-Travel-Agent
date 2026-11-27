"use client";

import { useState } from "react";
import {
  CheckCircle2,
  Clock3,
  ExternalLink,
  Hotel,
  MapPin,
  Navigation,
  Star,
} from "lucide-react";
import { Badge } from "@/components/ui/badge";
import type { PlatformHotelResult } from "@/lib/api/platform";
import { formatMoney } from "@/lib/currency";
import { buildGoogleMapsUrl } from "@/lib/maps";

export function HotelDiscoveryCard({
  hotel,
  fallbackSearchUrl,
}: {
  hotel: PlatformHotelResult;
  fallbackSearchUrl?: string | null;
}) {
  const [imgFailed, setImgFailed] = useState(false);
  const hotelName =
    typeof hotel.name === "string" && hotel.name.trim()
      ? hotel.name.trim()
      : "Hotel property";
  const primaryImage = hotel.image_urls?.[0] ?? null;
  const hotelUrl = hotel.booking_url ?? null;
  const providerUrl =
    hotel.provider_url && hotel.provider_url !== hotelUrl
      ? hotel.provider_url
      : fallbackSearchUrl && fallbackSearchUrl !== hotelUrl
        ? fallbackSearchUrl
        : null;
  const mapsUrl = buildGoogleMapsUrl({
    latitude: hotel.latitude,
    longitude: hotel.longitude,
    name: hotelName,
    address: hotel.address,
  });

  const hasNightly =
    Boolean(hotel.nightly_price_label) ||
    (hotel.nightly_price !== null && hotel.nightly_price !== undefined);
  const hasTotal =
    Boolean(hotel.total_stay_price_label) ||
    (hotel.total_stay_price !== null && hotel.total_stay_price !== undefined);

  return (
    <article className="panel-surface hover:border-primary/40 flex min-w-0 flex-col overflow-hidden transition">
      <div className="bg-surface relative aspect-[16/10] w-full overflow-hidden">
        {primaryImage && !imgFailed ? (
          <img
            src={primaryImage}
            alt={hotelName}
            className="size-full object-cover"
            loading="lazy"
            onError={() => setImgFailed(true)}
          />
        ) : (
          <div className="bg-secondary/60 text-primary flex size-full flex-col items-center justify-center gap-2 px-4 text-center">
            <Hotel aria-hidden className="size-8" />
            <span className="text-xs font-medium">
              {imgFailed
                ? "Property photo could not be loaded"
                : "No verified property photograph supplied"}
            </span>
          </div>
        )}
        <div className="absolute top-3 left-3 flex flex-wrap gap-1.5">
          {hotel.hotel_class ? (
            <Badge className="bg-background/90 text-foreground border-border border backdrop-blur-xs">
              {hotel.hotel_class}
            </Badge>
          ) : null}
          {hotel.free_cancellation ? (
            <Badge className="bg-primary text-primary-foreground">
              Free cancellation
            </Badge>
          ) : null}
        </div>
      </div>

      <div className="flex min-w-0 flex-1 flex-col justify-between p-5">
        <div className="min-w-0">
          <div className="flex flex-wrap items-start justify-between gap-2">
            <h3 className="font-heading min-w-0 flex-1 text-base leading-snug font-bold break-words">
              {hotelName}
            </h3>
            {hotel.rating !== null && hotel.rating !== undefined ? (
              <span className="bg-secondary text-foreground inline-flex shrink-0 items-center gap-1 rounded-full px-2.5 py-1 text-xs font-semibold">
                <Star
                  aria-hidden
                  className="text-coral size-3.5 fill-current"
                />
                {hotel.rating}
                {hotel.review_count ? ` (${hotel.review_count})` : ""}
              </span>
            ) : (
              <span className="border-border text-muted-foreground shrink-0 rounded-full border px-2.5 py-1 text-[11px] font-medium">
                Rating Unavailable
              </span>
            )}
          </div>

          {hotel.address ? (
            <p className="text-muted-foreground mt-1.5 flex items-center gap-1.5 text-xs">
              <MapPin aria-hidden className="text-primary size-3.5 shrink-0" />
              <span className="min-w-0 break-words">{hotel.address}</span>
            </p>
          ) : null}

          {(hotel.check_in_time || hotel.check_out_time) && (
            <p className="text-muted-foreground mt-2 flex items-center gap-1.5 text-xs">
              <Clock3 aria-hidden className="size-3.5 shrink-0" />
              <span>
                {hotel.check_in_time ? `Check-in ${hotel.check_in_time}` : ""}
                {hotel.check_in_time && hotel.check_out_time ? " · " : ""}
                {hotel.check_out_time
                  ? `Check-out ${hotel.check_out_time}`
                  : ""}
              </span>
            </p>
          )}

          {hotel.amenities?.length ? (
            <div className="mt-3 flex flex-wrap gap-1.5">
              {hotel.amenities.slice(0, 5).map((amenity) => (
                <span
                  key={amenity}
                  className="border-border bg-background/70 text-muted-foreground rounded-full border px-2.5 py-0.5 text-[11px]"
                >
                  {amenity}
                </span>
              ))}
            </div>
          ) : null}
        </div>

        <div className="border-border mt-5 space-y-3 border-t pt-4">
          <div>
            {hasNightly ? (
              <p className="font-heading text-lg font-bold">
                {hotel.nightly_price_label ??
                  formatMoney(hotel.nightly_price, hotel.currency)}
                <span className="text-muted-foreground text-xs font-normal">
                  {" "}
                  / night
                </span>
              </p>
            ) : (
              <p className="text-muted-foreground text-xs font-medium">
                Current nightly price unavailable — confirm with provider
              </p>
            )}
            {hasTotal ? (
              <p className="text-muted-foreground text-xs">
                Total stay:{" "}
                {hotel.total_stay_price_label ??
                  formatMoney(hotel.total_stay_price, hotel.currency)}
              </p>
            ) : null}
            <p className="text-primary mt-1 flex items-center gap-1 text-[11px] font-medium">
              <CheckCircle2 aria-hidden className="size-3" />
              Source: {hotel.provider}
            </p>
            <p className="text-muted-foreground mt-0.5 text-[11px]">
              Last observed fare — final price may differ. Confirm with the
              provider.
            </p>
          </div>

          <div className="flex flex-wrap gap-2">
            {mapsUrl ? (
              <a
                href={mapsUrl}
                target="_blank"
                rel="noopener noreferrer"
                className="border-border bg-secondary text-foreground hover:bg-secondary/80 inline-flex items-center gap-1.5 rounded-lg border px-3 py-2 text-xs font-semibold transition"
              >
                <Navigation aria-hidden className="text-primary size-3.5" />
                Open in Maps
              </a>
            ) : null}

            {hotelUrl ? (
              <a
                href={hotelUrl}
                target="_blank"
                rel="noopener noreferrer"
                className="btn-ocean rounded-lg px-3.5 py-2 text-xs"
              >
                View Hotel Booking
                <ExternalLink aria-hidden className="size-3.5" />
              </a>
            ) : providerUrl ? (
              <a
                href={providerUrl}
                target="_blank"
                rel="noopener noreferrer"
                className="border-border bg-card hover:bg-secondary inline-flex items-center gap-1.5 rounded-lg border px-3.5 py-2 text-xs font-semibold transition"
              >
                View on {hotel.provider}
                <ExternalLink aria-hidden className="size-3.5" />
              </a>
            ) : (
              <span className="border-border bg-muted/60 text-muted-foreground inline-flex cursor-not-allowed items-center rounded-lg border px-3 py-2 text-xs font-medium">
                Booking Link Unavailable
              </span>
            )}
          </div>
        </div>
      </div>
    </article>
  );
}

export function buildGoogleMapsUrl(input: {
  latitude?: number | string | null;
  longitude?: number | string | null;
  name?: string | null;
  address?: string | null;
}): string | null {
  const lat =
    input.latitude !== null &&
    input.latitude !== undefined &&
    input.latitude !== ""
      ? Number(input.latitude)
      : NaN;
  const lon =
    input.longitude !== null &&
    input.longitude !== undefined &&
    input.longitude !== ""
      ? Number(input.longitude)
      : NaN;

  if (
    Number.isFinite(lat) &&
    Number.isFinite(lon) &&
    lat >= -90 &&
    lat <= 90 &&
    lon >= -180 &&
    lon <= 180
  ) {
    return `https://www.google.com/maps/search/?api=1&query=${lat},${lon}`;
  }

  const parts = [input.name, input.address]
    .map((part) => (typeof part === "string" ? part.trim() : ""))
    .filter(Boolean);

  if (parts.length === 0) return null;
  return `https://www.google.com/maps/search/?api=1&query=${encodeURIComponent(parts.join(", "))}`;
}

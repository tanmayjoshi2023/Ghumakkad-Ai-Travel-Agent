import type { Metadata } from "next";
import { SavedTripDetail } from "@/components/workspace/saved-trip-detail";

export const metadata: Metadata = { title: "Saved trip" };

export default function SavedTripPage() {
  return <SavedTripDetail />;
}

import type { Metadata } from "next";
import { LocationOnboarding } from "@/components/locations/location-onboarding";

export const metadata: Metadata = { title: "Set your home base" };

export default function OnboardingPage() {
  return <LocationOnboarding />;
}

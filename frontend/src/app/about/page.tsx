import type { Metadata } from "next";
import Link from "next/link";
import { Compass } from "lucide-react";
import { SiteShell } from "@/components/layout/site-shell";

export const metadata: Metadata = { title: "About" };

export default function AboutPage() {
  return (
    <SiteShell>
      <div className="section-wrap max-w-4xl space-y-6 py-12">
        <p className="text-primary text-xs font-semibold tracking-wider uppercase">
          About Ghumakkad
        </p>
        <h1 className="font-heading flex items-center gap-2.5 text-3xl font-extrabold">
          <Compass aria-hidden className="text-primary size-7" />
          Explore More. Worry Less.
        </h1>
        <p className="text-muted-foreground text-sm leading-6">
          Ghumakkad combines verified provider searches, smart regional airport
          intelligence, multi-modal flight vs bus comparisons, regional currency
          clarity, and human-first itinerary editing without hidden fees or
          fabricated travel inventory.
        </p>
        <div className="grid gap-4 sm:grid-cols-3">
          <div className="panel-surface p-5">
            <h2 className="font-heading text-base font-bold">
              Airport Intelligence
            </h2>
            <p className="text-muted-foreground mt-1.5 text-xs leading-5">
              Automatically maps cities to operational commercial hubs with full
              manual override support.
            </p>
          </div>
          <div className="panel-surface p-5">
            <h2 className="font-heading text-base font-bold">
              Verified Providers Only
            </h2>
            <p className="text-muted-foreground mt-1.5 text-xs leading-5">
              Every fare, stay, and unavailability notice reflects real provider
              responses with partial-success resilience.
            </p>
          </div>
          <div className="panel-surface p-5">
            <h2 className="font-heading text-base font-bold">
              User-Owned Controls
            </h2>
            <p className="text-muted-foreground mt-1.5 text-xs leading-5">
              Home locations, currency formats, companion lists, and filters
              remain opt-in and editable anytime.
            </p>
          </div>
        </div>
        <Link href="/" className="btn-ocean inline-flex text-xs">
          Start planning a trip
        </Link>
      </div>
    </SiteShell>
  );
}

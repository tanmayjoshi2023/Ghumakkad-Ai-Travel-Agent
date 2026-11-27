import type { Metadata } from "next";
import Link from "next/link";
import { Building2 } from "lucide-react";
import { SiteShell } from "@/components/layout/site-shell";

export const metadata: Metadata = { title: "Company" };

export default function CompanyPage() {
  return (
    <SiteShell>
      <div className="section-wrap max-w-4xl space-y-6 py-12">
        <p className="text-primary text-xs font-semibold tracking-wider uppercase">
          Company & Platform Architecture
        </p>
        <h1 className="font-heading flex items-center gap-2.5 text-3xl font-extrabold">
          <Building2 aria-hidden className="text-primary size-7" />
          Built for resilient multi-modal discovery
        </h1>
        <section className="panel-surface space-y-4 p-6 text-sm leading-6">
          <p className="text-muted-foreground">
            Ghumakkad separates location intelligence, flight search, bus
            availability, hotel discovery, currency conversion, and comparison
            scoring into independent backend services coordinated by a common
            orchestration layer.
          </p>
          <p className="text-muted-foreground">
            Future transport modes—including regional rail and car rentals—plug
            cleanly into the orchestrator without rewriting core travel screens.
          </p>
        </section>
        <Link
          href="/contact"
          className="text-primary text-xs font-semibold hover:underline"
        >
          Contact our team →
        </Link>
      </div>
    </SiteShell>
  );
}

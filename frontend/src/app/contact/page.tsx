import type { Metadata } from "next";
import Link from "next/link";
import { Mail } from "lucide-react";
import { SiteShell } from "@/components/layout/site-shell";

export const metadata: Metadata = { title: "Contact" };

export default function ContactPage() {
  return (
    <SiteShell>
      <div className="section-wrap max-w-3xl space-y-6 py-12">
        <p className="text-primary text-xs font-semibold tracking-wider uppercase">
          Contact & Support
        </p>
        <h1 className="font-heading flex items-center gap-2.5 text-3xl font-extrabold">
          <Mail aria-hidden className="text-primary size-7" />
          Get in touch
        </h1>
        <section className="panel-surface space-y-4 p-6 text-sm">
          <p className="text-muted-foreground leading-6">
            Need help with account verification, provider troubleshooting, or
            saved itineraries? Review your account status in Settings or send an
            inquiry through your deployment administrator channel.
          </p>
          <div className="grid gap-4 pt-2 sm:grid-cols-2">
            <div className="border-border rounded-xl border p-4">
              <h2 className="font-heading text-sm font-bold">Account Help</h2>
              <p className="text-muted-foreground mt-1 text-xs">
                Password resets and location privacy preferences are available
                directly in your workspace.
              </p>
              <Link
                href="/settings"
                className="text-primary mt-2 inline-block text-xs font-semibold hover:underline"
              >
                Open Settings →
              </Link>
            </div>
            <div className="border-border rounded-xl border p-4">
              <h2 className="font-heading text-sm font-bold">
                Platform Status
              </h2>
              <p className="text-muted-foreground mt-1 text-xs">
                Provider-level health and partial-success statuses appear live
                inside each search execution.
              </p>
              <Link
                href="/history"
                className="text-primary mt-2 inline-block text-xs font-semibold hover:underline"
              >
                Check Search History →
              </Link>
            </div>
          </div>
        </section>
      </div>
    </SiteShell>
  );
}

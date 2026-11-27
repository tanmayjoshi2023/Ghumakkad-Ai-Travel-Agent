import Link from "next/link";
import {
  ArrowRight,
  Compass,
  Hotel,
  MapPinned,
  Mountain,
  Plane,
  Scale,
  SlidersHorizontal,
  Sparkles,
  Users,
} from "lucide-react";
import { GhumakkadMark } from "@/components/brand/ghumakkad-logo";
import { SiteShell } from "@/components/layout/site-shell";
import { HomeSearchForm } from "@/components/search/home-search-form";

const DESTINATION_HUBS = [
  {
    href: "/search-results",
    title: "Multi-Modal Results",
    summary:
      "Smart city-to-airport ranking, live flights, regional buses, and partial-success resilience.",
    icon: Compass,
  },
  {
    href: "/comparison",
    title: "Flight vs Bus Comparison",
    summary:
      "Side-by-side cost in your local currency, realistic airport transfer buffers, and clarity insights.",
    icon: Scale,
  },
  {
    href: "/hotels",
    title: "Hotel Discovery",
    summary:
      "Verified stays with photos, star ratings, check-in schedules, and direct booking links.",
    icon: Hotel,
  },
  {
    href: "/live-discovery",
    title: "Live Discovery",
    summary:
      "Explore local restaurants, heritage walks, and viewpoints with ratings and Open in Maps.",
    icon: MapPinned,
  },
  {
    href: "/recommendations",
    title: "Discover Next",
    summary:
      "Curated destination inspiration tailored from your interests and recent routes.",
    icon: Sparkles,
  },
  {
    href: "/travellers",
    title: "Traveller Profiles",
    summary:
      "Save travel companions once so group searches and bookings stay effortless.",
    icon: Users,
  },
  {
    href: "/preferences",
    title: "Home & Regional Currency",
    summary:
      "Country-aware currency resolution, nearby commercial hubs, and saved defaults.",
    icon: SlidersHorizontal,
  },
];

const CURATED_ESCAPES = [
  {
    place: "Leh & Spiti Valley",
    region: "Himalayan High Passes · India",
    badge: "From ₹14,500 est.",
    icon: Mountain,
    query: "Shimla",
  },
  {
    place: "Goa & Konkan Coast",
    region: "Sunsets & Coastal Ferries · India",
    badge: "Weekend Favourite",
    icon: Compass,
    query: "Goa",
  },
  {
    place: "Kyoto & Hakone",
    region: "Heritage Rail & Onsen · Japan",
    badge: "Culture & Trails",
    icon: Plane,
    query: "Kyoto",
  },
];

export default function HomePage() {
  return (
    <SiteShell>
      {/* Hero Banner */}
      <section className="border-border/70 relative overflow-hidden border-b bg-[#101C2C] text-[#F8FAFC]">
        <div
          aria-hidden
          className="pointer-events-none absolute inset-0 bg-[radial-gradient(circle_at_15%_20%,rgba(255,122,54,0.22),transparent_42%),radial-gradient(circle_at_85%_15%,rgba(255,181,71,0.18),transparent_38%)]"
        />
        <div className="section-wrap relative py-12 sm:py-16 lg:py-20">
          <div className="grid items-center gap-10 lg:grid-cols-[1.15fr_0.85fr]">
            <div className="max-w-2xl">
              <div className="inline-flex items-center gap-2 rounded-full border border-[#FFB547]/35 bg-white/10 px-3.5 py-1.5 text-xs font-semibold tracking-wide text-[#FFB547]">
                <GhumakkadMark size={18} />
                <span>GHUMAKKAD · EXPLORE MORE. WORRY LESS.</span>
              </div>

              <h1 className="font-heading mt-5 text-4xl font-extrabold tracking-tight text-white sm:text-5xl lg:text-6xl">
                Jaagte Nahi,{" "}
                <span className="text-[#FF7A36]">Ghoomte Raho!</span>
              </h1>

              <p className="mt-4 max-w-xl text-sm leading-6 text-slate-300 sm:text-base sm:leading-7">
                Plan bold journeys straight from your home city without guessing
                airport codes or fighting foreign currency math. Compare
                verified flights, regional buses, and real stays—in the currency
                that feels like home.
              </p>

              <div className="mt-7 flex flex-wrap items-center gap-3">
                <Link
                  href="/planner"
                  className="inline-flex items-center gap-2 rounded-full bg-[#FF7A36] px-6 py-3 text-sm font-bold text-[#101C2C] shadow-lg transition hover:bg-[#FFB547]"
                >
                  Start Planning
                  <ArrowRight aria-hidden className="size-4" />
                </Link>
                <Link
                  href="/recommendations"
                  className="inline-flex items-center gap-2 rounded-full border border-white/25 bg-white/10 px-5 py-3 text-sm font-semibold text-white backdrop-blur-xs transition hover:bg-white/20"
                >
                  Explore Destinations
                </Link>
              </div>
            </div>

            {/* Destination Visual Atmosphere Cards */}
            <div className="grid gap-3 sm:grid-cols-3 lg:grid-cols-1">
              {CURATED_ESCAPES.map((item) => {
                const Icon = item.icon;
                return (
                  <Link
                    key={item.place}
                    href={`/recommendations?q=${encodeURIComponent(item.query)}`}
                    className="group flex items-center justify-between gap-4 rounded-2xl border border-white/15 bg-white/5 p-4 backdrop-blur-xs transition hover:-translate-y-0.5 hover:border-[#FF7A36]/60 hover:bg-white/10"
                  >
                    <div className="flex min-w-0 items-center gap-3.5">
                      <span className="grid size-11 shrink-0 place-items-center rounded-xl bg-[#FF7A36]/20 text-[#FFB547] transition group-hover:bg-[#FF7A36] group-hover:text-[#101C2C]">
                        <Icon aria-hidden className="size-5" />
                      </span>
                      <div className="min-w-0">
                        <p className="truncate text-sm font-bold text-white">
                          {item.place}
                        </p>
                        <p className="truncate text-xs text-slate-300">
                          {item.region}
                        </p>
                      </div>
                    </div>
                    <span className="shrink-0 rounded-full border border-[#FFB547]/35 bg-[#FFB547]/10 px-2.5 py-1 text-[11px] font-semibold text-[#FFB547]">
                      {item.badge}
                    </span>
                  </Link>
                );
              })}
            </div>
          </div>

          {/* Search Card */}
          <div className="text-foreground mt-10">
            <HomeSearchForm />
          </div>
        </div>
      </section>

      {/* Workspaces Directory */}
      <section className="section-wrap py-12 sm:py-16">
        <div className="mb-6 flex flex-wrap items-center justify-between gap-4">
          <div>
            <p className="text-primary text-xs font-bold tracking-wider uppercase">
              Explore More. Worry Less.
            </p>
            <h2 className="font-heading mt-1 text-2xl font-extrabold">
              Everything your journey needs in one place
            </h2>
          </div>
          <Link
            href="/planner"
            className="text-primary text-xs font-bold hover:underline"
          >
            Open AI trip studio & itinerary builder →
          </Link>
        </div>

        <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
          {DESTINATION_HUBS.map((hub) => {
            const Icon = hub.icon;
            return (
              <Link
                key={hub.href}
                href={hub.href}
                className="panel-surface group hover:border-primary/45 flex flex-col justify-between p-5 transition duration-200 hover:-translate-y-0.5 hover:shadow-md"
              >
                <div>
                  <span className="bg-secondary text-primary group-hover:bg-primary group-hover:text-primary-foreground inline-flex size-10 items-center justify-center rounded-xl transition">
                    <Icon aria-hidden className="size-5" />
                  </span>
                  <h3 className="font-heading mt-4 text-base font-bold">
                    {hub.title}
                  </h3>
                  <p className="text-muted-foreground mt-1.5 text-xs leading-5">
                    {hub.summary}
                  </p>
                </div>
                <span className="text-primary mt-4 inline-flex items-center gap-1 text-xs font-bold">
                  Open workspace
                  <ArrowRight
                    aria-hidden
                    className="size-3.5 transition-transform group-hover:translate-x-0.5"
                  />
                </span>
              </Link>
            );
          })}
        </div>
      </section>
    </SiteShell>
  );
}

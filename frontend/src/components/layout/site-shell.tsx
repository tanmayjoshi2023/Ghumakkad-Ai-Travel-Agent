"use client";

import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { useEffect, useRef, useState } from "react";
import {
  ChevronDown,
  Compass,
  Filter,
  HelpCircle,
  History,
  Hotel,
  LayoutDashboard,
  LogOut,
  Luggage,
  MapPinned,
  Menu,
  Plane,
  Scale,
  Settings,
  SlidersHorizontal,
  Sparkles,
  User,
  Users,
  X,
} from "lucide-react";
import { GhumakkadBrand } from "@/components/brand/ghumakkad-logo";
import { ThemeToggle } from "@/components/theme/theme-provider";
import { api } from "@/lib/api/client";
import { platformApi } from "@/lib/api/platform";
import type { AuthUser } from "@/lib/api/types";
import { resolveClientCurrency } from "@/lib/currency";

const PRIMARY_NAV = [
  { href: "/dashboard", label: "Overview", icon: LayoutDashboard },
  { href: "/recommendations", label: "Discover", icon: Sparkles },
  { href: "/planner", label: "Plan a Trip", icon: Compass },
  { href: "/trips", label: "My Trips", icon: Luggage },
];

const ACCOUNT_MENU_SECTIONS = [
  {
    heading: "Planning & Discovery",
    items: [
      {
        href: "/search-results",
        label: "Flights & Multi-Modal Search",
        icon: Plane,
      },
      { href: "/comparison", label: "Flight vs Bus Comparison", icon: Scale },
      { href: "/hotels", label: "Hotel Discovery", icon: Hotel },
      { href: "/live-discovery", label: "Live Discovery", icon: MapPinned },
      { href: "/filters", label: "Saved Filters", icon: Filter },
      { href: "/history", label: "Search History", icon: History },
    ],
  },
  {
    heading: "Account & Preferences",
    items: [
      { href: "/dashboard", label: "Profile & Overview", icon: User },
      {
        href: "/preferences",
        label: "Travel & Regional Preferences",
        icon: SlidersHorizontal,
      },
      { href: "/travellers", label: "Companion Travellers", icon: Users },
      { href: "/settings", label: "Settings", icon: Settings },
      { href: "/contact", label: "Help & Support", icon: HelpCircle },
    ],
  },
];

export function SiteShell({
  children,
  user: providedUser,
}: {
  children: React.ReactNode;
  user?: AuthUser | null;
}) {
  const pathname = usePathname();
  const router = useRouter();
  const [user, setUser] = useState<AuthUser | null>(providedUser ?? null);
  const [activeCurrency, setActiveCurrency] = useState<string>("INR");
  const [mobileOpen, setMobileOpen] = useState(false);
  const [accountOpen, setAccountOpen] = useState(false);
  const dropdownRef = useRef<HTMLDivElement | null>(null);

  useEffect(() => {
    let active = true;
    void Promise.resolve().then(() => {
      if (active) setActiveCurrency(resolveClientCurrency({}).currency);
    });
    return () => {
      active = false;
    };
  }, []);

  useEffect(() => {
    if (providedUser !== undefined) return;
    const controller = new AbortController();
    api
      .currentUser(controller.signal)
      .then((current) => setUser(current))
      .catch(() => setUser(null));
    return () => controller.abort();
  }, [providedUser, pathname]);

  useEffect(() => {
    if (!user) return;
    let active = true;
    platformApi
      .getProfile()
      .then((prof) => {
        if (!active) return;
        setActiveCurrency(resolveClientCurrency({ profile: prof }).currency);
      })
      .catch(() => undefined);
    return () => {
      active = false;
    };
  }, [user]);

  useEffect(() => {
    function handleOutside(event: MouseEvent) {
      if (
        dropdownRef.current &&
        !dropdownRef.current.contains(event.target as Node)
      ) {
        setAccountOpen(false);
      }
    }
    function handleKey(event: KeyboardEvent) {
      if (event.key === "Escape") {
        setAccountOpen(false);
        setMobileOpen(false);
      }
    }
    document.addEventListener("mousedown", handleOutside);
    document.addEventListener("keydown", handleKey);
    return () => {
      document.removeEventListener("mousedown", handleOutside);
      document.removeEventListener("keydown", handleKey);
    };
  }, []);

  async function handleLogout() {
    setAccountOpen(false);
    setMobileOpen(false);
    try {
      await api.logout();
    } catch {
      // Clear local session state regardless of server error.
    }
    setUser(null);
    router.replace("/login");
  }

  const initials = user
    ? user.full_name
        .split(/\s+/)
        .slice(0, 2)
        .map((part) => part[0]?.toUpperCase() ?? "")
        .join("")
    : "G";

  return (
    <div className="flex min-h-screen flex-col">
      <a href="#main-content" className="skip-link">
        Skip to content
      </a>

      <header className="border-border bg-background/95 sticky top-0 z-40 border-b backdrop-blur-md">
        <div className="section-wrap grid h-16 grid-cols-[auto_1fr_auto] items-center gap-4">
          <Link
            href="/"
            className="flex shrink-0 items-center"
            aria-label="Ghumakkad home"
          >
            <GhumakkadBrand size={36} />
          </Link>

          <nav
            aria-label="Main navigation"
            className="hidden items-center justify-center gap-1 lg:flex"
          >
            {PRIMARY_NAV.map((item) => {
              const Icon = item.icon;
              const active = pathname.startsWith(item.href);
              return (
                <Link
                  key={item.href}
                  href={item.href}
                  aria-current={active ? "page" : undefined}
                  className={`inline-flex items-center gap-1.5 rounded-full px-3.5 py-2 text-xs font-semibold whitespace-nowrap transition ${
                    active
                      ? "bg-primary text-primary-foreground shadow-xs"
                      : "text-muted-foreground hover:bg-secondary hover:text-foreground"
                  }`}
                >
                  <Icon aria-hidden className="size-3.5" />
                  {item.label}
                </Link>
              );
            })}
          </nav>

          <div className="flex items-center justify-end gap-2">
            <Link
              href="/settings#regional"
              title="Active regional currency"
              className="border-border bg-card text-foreground hover:bg-secondary hidden h-9 items-center rounded-full border px-3 text-xs font-bold tracking-wide transition sm:inline-flex"
            >
              {activeCurrency}
            </Link>

            <ThemeToggle />

            <div className="relative hidden lg:block" ref={dropdownRef}>
              {user ? (
                <>
                  <button
                    type="button"
                    aria-haspopup="menu"
                    aria-expanded={accountOpen}
                    onClick={() => setAccountOpen((prev) => !prev)}
                    className="border-border bg-card hover:bg-secondary inline-flex h-9 items-center gap-2 rounded-full border pr-3 pl-1.5 text-xs font-semibold transition"
                  >
                    <span className="bg-primary text-primary-foreground grid size-6 place-items-center rounded-full text-[11px] font-bold">
                      {initials}
                    </span>
                    <span className="max-w-[110px] truncate">
                      {user.full_name.split(" ")[0]}
                    </span>
                    <ChevronDown
                      aria-hidden
                      className={`size-3.5 transition-transform ${
                        accountOpen ? "rotate-180" : ""
                      }`}
                    />
                  </button>

                  {accountOpen ? (
                    <div
                      role="menu"
                      aria-label="Account and workspace menu"
                      className="border-border bg-popover text-popover-foreground absolute top-11 right-0 z-50 w-72 rounded-2xl border p-2 shadow-xl"
                    >
                      <div className="border-border mb-1.5 border-b px-3 py-2">
                        <p className="truncate text-xs font-bold">
                          {user.full_name}
                        </p>
                        <p className="text-muted-foreground truncate text-[11px]">
                          {user.email}
                        </p>
                      </div>

                      {ACCOUNT_MENU_SECTIONS.map((section) => (
                        <div key={section.heading} className="py-1">
                          <p className="text-muted-foreground px-3 py-1 text-[10px] font-semibold tracking-wider uppercase">
                            {section.heading}
                          </p>
                          {section.items.map((item) => {
                            const Icon = item.icon;
                            const active = pathname.startsWith(item.href);
                            return (
                              <Link
                                key={item.href + item.label}
                                href={item.href}
                                role="menuitem"
                                onClick={() => setAccountOpen(false)}
                                className={`flex items-center gap-2.5 rounded-xl px-3 py-2 text-xs font-medium transition ${
                                  active
                                    ? "bg-secondary text-primary font-semibold"
                                    : "hover:bg-surface text-foreground"
                                }`}
                              >
                                <Icon
                                  aria-hidden
                                  className="text-primary size-3.5 shrink-0"
                                />
                                <span>{item.label}</span>
                              </Link>
                            );
                          })}
                        </div>
                      ))}

                      <div className="border-border mt-1 border-t pt-1.5">
                        <button
                          type="button"
                          role="menuitem"
                          onClick={handleLogout}
                          className="text-destructive hover:bg-destructive/10 flex w-full items-center gap-2.5 rounded-xl px-3 py-2 text-left text-xs font-semibold transition"
                        >
                          <LogOut aria-hidden className="size-3.5" />
                          Sign out
                        </button>
                      </div>
                    </div>
                  ) : null}
                </>
              ) : (
                <div className="flex items-center gap-2">
                  <button
                    type="button"
                    aria-haspopup="menu"
                    aria-expanded={accountOpen}
                    onClick={() => setAccountOpen((prev) => !prev)}
                    className="border-border bg-card hover:bg-secondary inline-flex h-9 items-center gap-1.5 rounded-full border px-3 text-xs font-semibold transition"
                  >
                    Tools
                    <ChevronDown
                      aria-hidden
                      className={`size-3.5 transition-transform ${
                        accountOpen ? "rotate-180" : ""
                      }`}
                    />
                  </button>
                  {accountOpen ? (
                    <div
                      role="menu"
                      aria-label="Travel tools menu"
                      className="border-border bg-popover text-popover-foreground absolute top-11 right-0 z-50 w-64 rounded-2xl border p-2 shadow-xl"
                    >
                      {ACCOUNT_MENU_SECTIONS[0].items.map((item) => {
                        const Icon = item.icon;
                        return (
                          <Link
                            key={item.href}
                            href={item.href}
                            role="menuitem"
                            onClick={() => setAccountOpen(false)}
                            className="hover:bg-surface text-foreground flex items-center gap-2.5 rounded-xl px-3 py-2 text-xs font-medium transition"
                          >
                            <Icon
                              aria-hidden
                              className="text-primary size-3.5 shrink-0"
                            />
                            <span>{item.label}</span>
                          </Link>
                        );
                      })}
                    </div>
                  ) : null}
                  <Link
                    href="/login"
                    className="text-muted-foreground hover:text-foreground px-3 py-1.5 text-xs font-semibold transition"
                  >
                    Sign in
                  </Link>
                  <Link
                    href="/register"
                    className="btn-adventure rounded-full px-4 py-2 text-xs"
                  >
                    Get started
                  </Link>
                </div>
              )}
            </div>

            <button
              type="button"
              onClick={() => setMobileOpen((prev) => !prev)}
              aria-label={mobileOpen ? "Close navigation" : "Open navigation"}
              aria-expanded={mobileOpen}
              className="border-border bg-card inline-flex size-9 items-center justify-center rounded-full border lg:hidden"
            >
              {mobileOpen ? (
                <X aria-hidden className="size-4" />
              ) : (
                <Menu aria-hidden className="size-4" />
              )}
            </button>
          </div>
        </div>

        {/* Mobile responsive drawer */}
        {mobileOpen ? (
          <div className="border-border bg-card max-h-[82vh] overflow-y-auto border-t px-4 py-4 lg:hidden">
            <p className="text-muted-foreground mb-2 text-[10px] font-semibold tracking-wider uppercase">
              Primary Navigation
            </p>
            <div className="grid grid-cols-2 gap-2">
              {PRIMARY_NAV.map((item) => {
                const Icon = item.icon;
                const active = pathname.startsWith(item.href);
                return (
                  <Link
                    key={item.href}
                    href={item.href}
                    onClick={() => setMobileOpen(false)}
                    className={`flex items-center gap-2 rounded-xl px-3 py-2 text-xs font-semibold ${
                      active
                        ? "bg-primary text-primary-foreground"
                        : "bg-surface text-foreground"
                    }`}
                  >
                    <Icon aria-hidden className="size-3.5" />
                    {item.label}
                  </Link>
                );
              })}
            </div>

            {ACCOUNT_MENU_SECTIONS.map((section) => (
              <div key={section.heading} className="mt-4">
                <p className="text-muted-foreground mb-2 text-[10px] font-semibold tracking-wider uppercase">
                  {section.heading}
                </p>
                <div className="grid grid-cols-2 gap-2">
                  {section.items.map((item) => {
                    const Icon = item.icon;
                    const active = pathname.startsWith(item.href);
                    return (
                      <Link
                        key={item.href + item.label}
                        href={item.href}
                        onClick={() => setMobileOpen(false)}
                        className={`flex items-center gap-2 rounded-xl px-3 py-2 text-xs font-medium ${
                          active
                            ? "bg-secondary text-primary font-semibold"
                            : "bg-surface text-foreground"
                        }`}
                      >
                        <Icon
                          aria-hidden
                          className="text-primary size-3.5 shrink-0"
                        />
                        <span className="truncate">{item.label}</span>
                      </Link>
                    );
                  })}
                </div>
              </div>
            ))}

            <div className="border-border mt-4 flex items-center justify-between border-t pt-3">
              {user ? (
                <>
                  <Link
                    href="/settings"
                    onClick={() => setMobileOpen(false)}
                    className="truncate text-xs font-semibold"
                  >
                    {user.full_name} ({activeCurrency})
                  </Link>
                  <button
                    type="button"
                    onClick={handleLogout}
                    className="text-destructive shrink-0 text-xs font-semibold"
                  >
                    Sign out
                  </button>
                </>
              ) : (
                <div className="flex items-center gap-3">
                  <Link
                    href="/login"
                    onClick={() => setMobileOpen(false)}
                    className="text-xs font-semibold"
                  >
                    Sign in
                  </Link>
                  <Link
                    href="/register"
                    onClick={() => setMobileOpen(false)}
                    className="text-primary text-xs font-semibold"
                  >
                    Create account
                  </Link>
                </div>
              )}
            </div>
          </div>
        ) : null}
      </header>

      <main id="main-content" className="flex-1">
        {children}
      </main>

      <footer className="border-border bg-surface/80 mt-16 border-t py-10">
        <div className="section-wrap flex flex-col justify-between gap-6 sm:flex-row sm:items-center">
          <div>
            <GhumakkadBrand size={32} showTagline />
            <p className="text-muted-foreground mt-2 max-w-md text-xs leading-5">
              Intelligent multi-modal travel discovery, smart regional airport
              intelligence, and local-currency clarity for every explorer.
            </p>
          </div>
          <nav
            aria-label="Footer navigation"
            className="flex flex-wrap items-center gap-5 text-xs font-medium"
          >
            <Link
              href="/live-discovery"
              className="text-muted-foreground hover:text-foreground"
            >
              Live Discovery
            </Link>
            <Link
              href="/comparison"
              className="text-muted-foreground hover:text-foreground"
            >
              Comparison
            </Link>
            <Link
              href="/filters"
              className="text-muted-foreground hover:text-foreground"
            >
              Filters
            </Link>
            <Link
              href="/trips"
              className="text-muted-foreground hover:text-foreground"
            >
              My Trips
            </Link>
            <Link
              href="/about"
              className="text-muted-foreground hover:text-foreground"
            >
              About
            </Link>
            <Link
              href="/company"
              className="text-muted-foreground hover:text-foreground"
            >
              Company
            </Link>
            <Link
              href="/contact"
              className="text-muted-foreground hover:text-foreground"
            >
              Contact
            </Link>
          </nav>
        </div>
      </footer>
    </div>
  );
}

"use client";

import { useState } from "react";
import Link from "next/link";
import { Menu, X } from "lucide-react";
import { GhumakkadBrand } from "@/components/brand/ghumakkad-logo";
import { Button } from "@/components/ui/button";

export function LandingHeader() {
  const [menuOpen, setMenuOpen] = useState(false);

  return (
    <header className="border-border/60 relative z-20 border-b">
      <div className="section-wrap flex h-[76px] items-center justify-between">
        <Link
          href="/"
          className="flex items-center"
          aria-label="Ghumakkad home"
        >
          <GhumakkadBrand size={38} />
        </Link>

        <nav
          aria-label="Main navigation"
          className="hidden items-center gap-8 md:flex"
        >
          <a
            href="#how-it-works"
            className="text-muted-foreground hover:text-foreground text-sm transition"
          >
            How it works
          </a>
          <a
            href="#features"
            className="text-muted-foreground hover:text-foreground text-sm transition"
          >
            The experience
          </a>
          <Link
            href="/login"
            className="text-muted-foreground hover:text-foreground text-sm transition"
          >
            Sign in
          </Link>
          <Link
            href="/register"
            className="bg-primary text-primary-foreground hover:bg-primary-hover inline-flex h-10 items-center justify-center rounded-full px-5 text-sm font-medium transition"
          >
            Start planning
          </Link>
        </nav>

        <Button
          type="button"
          variant="ghost"
          size="icon"
          className="md:hidden"
          aria-label={menuOpen ? "Close menu" : "Open menu"}
          aria-expanded={menuOpen}
          onClick={() => setMenuOpen((open) => !open)}
        >
          {menuOpen ? <X aria-hidden /> : <Menu aria-hidden />}
        </Button>
      </div>

      {menuOpen ? (
        <nav
          aria-label="Mobile navigation"
          className="border-border bg-background absolute inset-x-0 top-full flex flex-col gap-1 border-b px-5 py-4 shadow-xl md:hidden"
        >
          <a
            href="#how-it-works"
            onClick={() => setMenuOpen(false)}
            className="text-muted-foreground hover:bg-surface-raised hover:text-foreground rounded-lg px-3 py-3 text-sm"
          >
            How it works
          </a>
          <a
            href="#features"
            onClick={() => setMenuOpen(false)}
            className="text-muted-foreground hover:bg-surface-raised hover:text-foreground rounded-lg px-3 py-3 text-sm"
          >
            The experience
          </a>
          <Link
            href="/login"
            onClick={() => setMenuOpen(false)}
            className="text-muted-foreground hover:bg-surface-raised hover:text-foreground rounded-lg px-3 py-3 text-sm"
          >
            Sign in
          </Link>
          <Link
            href="/register"
            onClick={() => setMenuOpen(false)}
            className="bg-primary text-primary-foreground mt-2 inline-flex h-11 items-center justify-center rounded-full px-5 text-sm font-medium"
          >
            Create your account
          </Link>
        </nav>
      ) : null}
    </header>
  );
}

"use client";

import Link from "next/link";
import { motion, useReducedMotion } from "framer-motion";
import {
  ArrowDownRight,
  ArrowRight,
  Compass,
  MapPin,
  Plane,
  Sparkles,
} from "lucide-react";

export function Hero() {
  const reducedMotion = useReducedMotion();
  const reveal = reducedMotion
    ? {}
    : {
        initial: { opacity: 0, y: 18 },
        animate: { opacity: 1, y: 0 },
        transition: { duration: 0.65, ease: "easeOut" as const },
      };

  return (
    <section className="section-wrap grid min-h-[650px] items-center gap-12 pt-16 pb-20 lg:grid-cols-[1.05fr_0.95fr] lg:gap-16 lg:pt-20 lg:pb-24">
      <div className="relative z-10">
        <motion.div
          {...reveal}
          className="border-border bg-surface/65 text-muted-foreground inline-flex items-center gap-2 rounded-full border px-3.5 py-2 text-xs font-medium tracking-wide"
        >
          <Sparkles aria-hidden className="text-primary size-3.5" />A MORE
          THOUGHTFUL WAY TO TRAVEL
        </motion.div>
        <motion.h1
          {...reveal}
          transition={{ ...reveal.transition, delay: reducedMotion ? 0 : 0.08 }}
          className="mt-7 max-w-[700px] text-[clamp(3.2rem,7vw,5.75rem)] leading-[0.98] font-semibold tracking-[-0.065em]"
        >
          The world,
          <br />
          <span className="from-foreground via-primary to-coral bg-gradient-to-r bg-clip-text text-transparent">
            a little closer.
          </span>
        </motion.h1>
        <motion.p
          {...reveal}
          transition={{ ...reveal.transition, delay: reducedMotion ? 0 : 0.16 }}
          className="text-muted-foreground mt-7 max-w-[510px] text-base leading-7 sm:text-lg sm:leading-8"
        >
          Jaagte Nahi, Ghoomte Raho! Bring your dates, travel style, and local
          budget together—Ghumakkad turns every spark into a confident
          departure.
        </motion.p>
        <motion.div
          {...reveal}
          transition={{ ...reveal.transition, delay: reducedMotion ? 0 : 0.24 }}
          className="mt-9 flex flex-col gap-3 sm:flex-row"
        >
          <Link
            href="/register"
            className="bg-primary text-primary-foreground shadow-primary/20 hover:bg-primary-hover inline-flex h-12 items-center justify-center gap-2 rounded-full px-6 text-sm font-semibold shadow-lg transition"
          >
            Plan your first trip
            <ArrowRight aria-hidden className="size-4" />
          </Link>
          <a
            href="#how-it-works"
            className="border-border bg-surface/50 text-foreground hover:bg-surface-raised inline-flex h-12 items-center justify-center gap-2 rounded-full border px-6 text-sm font-medium transition"
          >
            See how it works
            <ArrowDownRight
              aria-hidden
              className="text-muted-foreground size-4"
            />
          </a>
        </motion.div>
        <motion.div
          {...reveal}
          transition={{ ...reveal.transition, delay: reducedMotion ? 0 : 0.32 }}
          className="text-muted-foreground mt-10 flex flex-wrap items-center gap-x-7 gap-y-3 text-xs"
        >
          <span className="inline-flex items-center gap-2">
            <span className="bg-success size-1.5 rounded-full" />
            Your plan, your choices
          </span>
          <span className="inline-flex items-center gap-2">
            <span className="bg-primary size-1.5 rounded-full" />
            Search powered by real providers
          </span>
        </motion.div>
      </div>

      <motion.div
        {...reveal}
        transition={{ ...reveal.transition, delay: reducedMotion ? 0 : 0.18 }}
        className="relative mx-auto w-full max-w-[570px]"
      >
        <div className="bg-primary/10 absolute -inset-8 rounded-[44%] blur-3xl" />
        <div className="glass-panel relative min-h-[400px] overflow-hidden rounded-[32px] p-5 sm:min-h-[490px] sm:p-8">
          <div className="absolute inset-0 bg-[radial-gradient(circle_at_64%_32%,rgb(91_111_245/19%),transparent_43%),linear-gradient(145deg,rgb(17_27_43/5%),rgb(11_18_32/50%))]" />
          <div className="border-primary/20 absolute top-4 -right-10 size-[270px] rounded-full border bg-[radial-gradient(circle_at_40%_36%,rgb(113_132_255/22%),rgb(23_36_55/10%)_54%,transparent_72%)] sm:top-8 sm:right-0 sm:size-[350px]" />
          <div className="absolute top-14 right-8 size-[210px] rounded-full border border-white/10 sm:top-16 sm:right-12 sm:size-[280px]" />
          <div className="absolute top-20 right-14 size-[150px] rounded-full border border-white/10 sm:top-24 sm:right-20 sm:size-[210px]" />

          <svg
            aria-hidden="true"
            className="absolute inset-0 size-full opacity-75"
            viewBox="0 0 560 500"
            fill="none"
            preserveAspectRatio="xMidYMid slice"
          >
            <path
              d="M75 354C149 295 173 338 233 280C285 230 331 264 365 195C398 129 437 140 492 92"
              stroke="url(#route)"
              strokeWidth="1.5"
              strokeDasharray="5 8"
            />
            <circle cx="75" cy="354" r="5" fill="#0B6E75" />
            <circle cx="492" cy="92" r="5" fill="#FF7A59" />
            <defs>
              <linearGradient
                id="route"
                x1="75"
                y1="354"
                x2="492"
                y2="92"
                gradientUnits="userSpaceOnUse"
              >
                <stop stopColor="#0B6E75" />
                <stop offset="1" stopColor="#FF7A59" />
              </linearGradient>
            </defs>
          </svg>

          <div className="relative flex items-center justify-between">
            <span className="text-muted-foreground text-[10px] font-semibold tracking-[0.22em]">
              NORTHSTAR / JOURNEY STUDIO
            </span>
            <span className="border-border bg-background/50 grid size-9 place-items-center rounded-full border">
              <Compass aria-hidden className="text-primary size-4" />
            </span>
          </div>

          <div className="border-border/80 bg-background/80 absolute top-[37%] left-6 flex items-center gap-2 rounded-xl border px-3 py-2 shadow-xl backdrop-blur-md sm:left-10">
            <span className="bg-success/10 text-success grid size-8 place-items-center rounded-lg">
              <MapPin aria-hidden className="size-4" />
            </span>
            <span>
              <span className="text-muted-foreground block text-[10px]">
                START WITH
              </span>
              <span className="text-xs font-medium">Your own home base</span>
            </span>
          </div>

          <div className="border-primary/20 bg-primary/15 text-primary absolute top-[20%] right-5 grid size-11 place-items-center rounded-2xl border shadow-xl sm:right-12 sm:size-14">
            <Plane aria-hidden className="size-5 -rotate-12 sm:size-6" />
          </div>

          <div className="border-border/80 bg-card/90 absolute right-5 bottom-5 left-5 rounded-2xl border p-4 shadow-2xl backdrop-blur-xl sm:right-8 sm:bottom-8 sm:left-8 sm:p-5">
            <div className="flex items-start justify-between gap-4">
              <div>
                <p className="text-primary text-[10px] font-semibold tracking-[0.18em]">
                  FROM FIRST IDEA
                </p>
                <p className="mt-2 text-lg font-medium tracking-tight sm:text-xl">
                  To a plan that feels like yours.
                </p>
              </div>
              <span className="bg-surface-raised text-muted-foreground grid size-9 shrink-0 place-items-center rounded-xl">
                <Sparkles aria-hidden className="size-4" />
              </span>
            </div>
            <div className="border-border text-muted-foreground mt-5 grid grid-cols-3 gap-2 border-t pt-4 text-[10px] sm:text-xs">
              <span>Pick a place</span>
              <span>Set your pace</span>
              <span>Explore options</span>
            </div>
          </div>
        </div>
      </motion.div>
    </section>
  );
}

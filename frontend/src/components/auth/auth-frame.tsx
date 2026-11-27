import Link from "next/link";
import { ArrowLeft, Compass, Sparkles } from "lucide-react";
import {
  GhumakkadBrand,
  GhumakkadMark,
} from "@/components/brand/ghumakkad-logo";

export function AuthFrame({
  eyebrow,
  title,
  description,
  children,
}: {
  eyebrow: string;
  title: string;
  description: string;
  children: React.ReactNode;
}) {
  return (
    <main className="relative grid min-h-screen lg:grid-cols-[1fr_0.82fr]">
      <section className="flex flex-col px-5 py-6 sm:px-10 lg:px-14">
        <Link
          href="/"
          className="flex w-fit items-center"
          aria-label="Ghumakkad home"
        >
          <GhumakkadBrand size={38} />
        </Link>
        <div className="mx-auto flex w-full max-w-[440px] flex-1 flex-col justify-center py-12">
          <Link
            href="/"
            className="text-muted-foreground hover:text-foreground mb-8 inline-flex w-fit items-center gap-2 text-xs transition"
          >
            <ArrowLeft aria-hidden className="size-3.5" /> Back to home
          </Link>
          <p className="text-primary text-xs font-semibold tracking-[0.2em]">
            {eyebrow}
          </p>
          <h1 className="mt-3 text-3xl font-semibold tracking-tight sm:text-4xl">
            {title}
          </h1>
          <p className="text-muted-foreground mt-3 text-sm leading-6">
            {description}
          </p>
          <div className="mt-8">{children}</div>
        </div>
        <p className="text-muted-foreground text-center text-xs lg:text-left">
          Your journey, your choices. Always.
        </p>
      </section>

      <aside className="border-border/70 bg-surface/50 relative hidden overflow-hidden border-l p-12 lg:flex lg:flex-col lg:justify-between">
        <div className="absolute inset-0 bg-[radial-gradient(ellipse_at_68%_30%,color-mix(in_srgb,var(--primary)_18%,transparent),transparent_52%)]" />
        <div className="border-border bg-card/60 text-primary relative ml-auto grid size-14 place-items-center rounded-2xl border">
          <Sparkles aria-hidden className="size-6" />
        </div>
        <div className="relative mx-auto max-w-md">
          <div className="mb-9">
            <GhumakkadMark size={64} />
          </div>
          <p className="text-primary text-xs font-semibold tracking-[0.2em]">
            EXPLORE MORE. WORRY LESS.
          </p>
          <h2 className="mt-4 text-4xl leading-[1.12] font-semibold tracking-tight">
            Every great trip starts with a feeling.
          </h2>
          <p className="text-muted-foreground mt-5 text-sm leading-7">
            Save the details that matter. Plan in your home currency, compare
            real routes effortlessly, and keep the final decisions in your
            hands.
          </p>
        </div>
        <div className="border-border text-muted-foreground relative flex items-center justify-between border-t pt-5 text-[11px]">
          <span>GHUMAKKAD TRAVEL STUDIO</span>
          <span className="inline-flex items-center gap-1">
            <Compass aria-hidden className="size-3" />
            EXPLORE MORE. WORRY LESS.
          </span>
        </div>
      </aside>
    </main>
  );
}

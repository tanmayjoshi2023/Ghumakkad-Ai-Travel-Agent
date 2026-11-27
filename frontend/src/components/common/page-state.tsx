import { AlertCircle, Compass, LoaderCircle } from "lucide-react";
import { Button } from "@/components/ui/button";

export function LoadingState({
  label = "Loading your workspace",
}: {
  label?: string;
}) {
  return (
    <div
      role="status"
      className="flex min-h-[45vh] flex-col items-center justify-center gap-4 text-center"
    >
      <LoaderCircle aria-hidden className="text-primary size-7 animate-spin" />
      <p className="text-muted-foreground text-sm">{label}</p>
    </div>
  );
}

export function ErrorState({
  message,
  onRetry,
}: {
  message: string;
  onRetry?: () => void;
}) {
  return (
    <section
      role="alert"
      className="border-destructive/30 bg-card mx-auto flex max-w-lg flex-col items-start gap-4 rounded-2xl border p-6"
    >
      <span className="bg-destructive/10 text-destructive grid size-10 place-items-center rounded-xl">
        <AlertCircle aria-hidden className="size-5" />
      </span>
      <div>
        <h2 className="font-semibold">We couldn’t load this right now</h2>
        <p className="text-muted-foreground mt-1 text-sm leading-6">
          {message}
        </p>
      </div>
      {onRetry ? (
        <Button type="button" variant="outline" onClick={onRetry}>
          Try again
        </Button>
      ) : null}
    </section>
  );
}

export function EmptyState({
  title,
  description,
  action,
}: {
  title: string;
  description: string;
  action?: React.ReactNode;
}) {
  return (
    <div className="border-border bg-background/35 flex min-h-44 flex-col items-center justify-center rounded-2xl border border-dashed px-5 py-8 text-center">
      <span className="bg-primary/10 text-primary mb-3 grid size-10 place-items-center rounded-xl">
        <Compass aria-hidden className="size-5" />
      </span>
      <h3 className="font-medium">{title}</h3>
      <p className="text-muted-foreground mt-1 max-w-sm text-sm leading-6">
        {description}
      </p>
      {action ? <div className="mt-4">{action}</div> : null}
    </div>
  );
}

"use client";

import Link from "next/link";
import { useState } from "react";
import { useRouter } from "next/navigation";
import { zodResolver } from "@hookform/resolvers/zod";
import { useForm } from "react-hook-form";
import { z } from "zod";
import { ArrowRight, LoaderCircle, MailCheck } from "lucide-react";
import { FormMessage } from "@/components/auth/form-message";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { api } from "@/lib/api/client";

const emailSchema = z.object({
  email: z.email("Enter a valid email address."),
});
const resetSchema = z.object({
  code: z.string().regex(/^\d{6}$/, "Enter the 6-digit code."),
  new_password: z.string().min(12, "Use at least 12 characters.").max(128),
});

export function PasswordResetForm() {
  const router = useRouter();
  const [stage, setStage] = useState<"request" | "confirm">("request");
  const [email, setEmail] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const emailForm = useForm<{ email: string }>({
    resolver: zodResolver(emailSchema),
    defaultValues: { email: "" },
  });
  const resetForm = useForm<{ code: string; new_password: string }>({
    resolver: zodResolver(resetSchema),
    defaultValues: { code: "", new_password: "" },
  });

  async function requestReset(values: { email: string }) {
    setBusy(true);
    setError(null);
    try {
      const normalizedEmail = values.email.trim().toLowerCase();
      await api.requestPasswordReset(normalizedEmail);
      setEmail(normalizedEmail);
      setStage("confirm");
      setNotice(
        "If the address is registered, reset instructions will arrive by email.",
      );
    } catch (requestError) {
      setError(
        requestError instanceof Error
          ? requestError.message
          : "A reset request could not be sent.",
      );
    } finally {
      setBusy(false);
    }
  }

  async function confirmReset(values: { code: string; new_password: string }) {
    setBusy(true);
    setError(null);
    setNotice(null);
    try {
      await api.confirmPasswordReset({
        email,
        code: values.code,
        new_password: values.new_password,
      });
      setNotice("Your password has been updated. You can sign in now.");
      window.setTimeout(() => router.replace("/login"), 1200);
    } catch (requestError) {
      setError(
        requestError instanceof Error
          ? requestError.message
          : "The password could not be reset.",
      );
    } finally {
      setBusy(false);
    }
  }

  return (
    <div>
      {stage === "request" ? (
        <form
          className="space-y-4"
          onSubmit={emailForm.handleSubmit(requestReset)}
          noValidate
        >
          <div>
            <label htmlFor="reset-email" className="field-label">
              Email address
            </label>
            <Input
              id="reset-email"
              type="email"
              autoComplete="email"
              placeholder="you@example.com"
              aria-invalid={Boolean(emailForm.formState.errors.email)}
              className="bg-background/70 h-12 rounded-xl px-4"
              {...emailForm.register("email")}
            />
            {emailForm.formState.errors.email ? (
              <p className="text-destructive mt-1.5 text-xs" role="alert">
                {emailForm.formState.errors.email.message}
              </p>
            ) : null}
          </div>
          {error ? <FormMessage>{error}</FormMessage> : null}
          <Button
            type="submit"
            className="h-12 w-full rounded-xl"
            disabled={busy}
          >
            {busy ? (
              <LoaderCircle aria-hidden className="size-4 animate-spin" />
            ) : null}
            Send reset instructions
            {!busy ? (
              <ArrowRight aria-hidden className="ml-auto size-4" />
            ) : null}
          </Button>
        </form>
      ) : (
        <div>
          <span className="bg-primary/10 text-primary mb-5 grid size-12 place-items-center rounded-2xl">
            <MailCheck aria-hidden className="size-6" />
          </span>
          <p className="text-muted-foreground mb-5 text-sm">
            Enter the six-digit code sent to{" "}
            <span className="text-foreground font-medium">{email}</span>.
          </p>
          <form
            className="space-y-4"
            onSubmit={resetForm.handleSubmit(confirmReset)}
            noValidate
          >
            <div>
              <label htmlFor="reset-code" className="field-label">
                Reset code
              </label>
              <Input
                id="reset-code"
                autoComplete="one-time-code"
                inputMode="numeric"
                maxLength={6}
                placeholder="000000"
                aria-invalid={Boolean(resetForm.formState.errors.code)}
                className="bg-background/70 h-12 rounded-xl px-4 font-mono tracking-[0.25em]"
                {...resetForm.register("code")}
              />
              {resetForm.formState.errors.code ? (
                <p className="text-destructive mt-1.5 text-xs" role="alert">
                  {resetForm.formState.errors.code.message}
                </p>
              ) : null}
            </div>
            <div>
              <label htmlFor="new-password" className="field-label">
                New password
              </label>
              <Input
                id="new-password"
                type="password"
                autoComplete="new-password"
                placeholder="At least 12 characters"
                aria-invalid={Boolean(resetForm.formState.errors.new_password)}
                className="bg-background/70 h-12 rounded-xl px-4"
                {...resetForm.register("new_password")}
              />
              {resetForm.formState.errors.new_password ? (
                <p className="text-destructive mt-1.5 text-xs" role="alert">
                  {resetForm.formState.errors.new_password.message}
                </p>
              ) : null}
            </div>
            {error ? <FormMessage>{error}</FormMessage> : null}
            <Button
              type="submit"
              className="h-12 w-full rounded-xl"
              disabled={busy}
            >
              {busy ? (
                <LoaderCircle aria-hidden className="size-4 animate-spin" />
              ) : null}
              Update password
              {!busy ? (
                <ArrowRight aria-hidden className="ml-auto size-4" />
              ) : null}
            </Button>
          </form>
        </div>
      )}
      {notice ? (
        <div className="mt-4">
          <FormMessage tone="success">{notice}</FormMessage>
        </div>
      ) : null}
      <p className="text-muted-foreground mt-7 text-center text-sm">
        Remembered it?{" "}
        <Link
          href="/login"
          className="text-primary font-medium hover:underline"
        >
          Back to sign in
        </Link>
      </p>
    </div>
  );
}

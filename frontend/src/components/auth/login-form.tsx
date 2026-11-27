"use client";

import Link from "next/link";
import { useState } from "react";
import { useRouter } from "next/navigation";
import { zodResolver } from "@hookform/resolvers/zod";
import { useForm } from "react-hook-form";
import { z } from "zod";
import { ArrowRight, LoaderCircle } from "lucide-react";
import { FormMessage } from "@/components/auth/form-message";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { api } from "@/lib/api/client";

const loginSchema = z.object({
  email: z.email("Enter a valid email address."),
  password: z.string().min(1, "Enter your password."),
});

type LoginFields = z.infer<typeof loginSchema>;

export function LoginForm() {
  const router = useRouter();
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const form = useForm<LoginFields>({
    resolver: zodResolver(loginSchema),
    defaultValues: { email: "", password: "" },
  });

  async function submit(values: LoginFields) {
    setBusy(true);
    setError(null);
    try {
      await api.login({
        email: values.email.trim().toLowerCase(),
        password: values.password,
      });
      const profile = await api.getProfile();
      const requestedPath = new URLSearchParams(window.location.search).get(
        "next",
      );
      const safeRequestedPath =
        requestedPath?.startsWith("/") && !requestedPath.startsWith("//")
          ? requestedPath
          : null;
      router.replace(
        profile.default_location
          ? (safeRequestedPath ?? "/dashboard")
          : "/onboarding",
      );
    } catch (requestError) {
      setError(
        requestError instanceof Error
          ? requestError.message
          : "Sign-in could not be completed.",
      );
    } finally {
      setBusy(false);
    }
  }

  return (
    <div>
      <form
        className="space-y-4"
        onSubmit={form.handleSubmit(submit)}
        noValidate
      >
        <div>
          <label htmlFor="login-email" className="field-label">
            Email address
          </label>
          <Input
            id="login-email"
            type="email"
            autoComplete="email"
            placeholder="you@example.com"
            aria-invalid={Boolean(form.formState.errors.email)}
            className="bg-background/70 h-12 rounded-xl px-4"
            {...form.register("email")}
          />
          {form.formState.errors.email ? (
            <p className="text-destructive mt-1.5 text-xs" role="alert">
              {form.formState.errors.email.message}
            </p>
          ) : null}
        </div>
        <div>
          <div className="mb-2 flex items-center justify-between">
            <label htmlFor="login-password" className="field-label mb-0">
              Password
            </label>
            <Link
              href="/forgot-password"
              className="text-primary text-xs font-medium hover:underline"
            >
              Forgot password?
            </Link>
          </div>
          <Input
            id="login-password"
            type="password"
            autoComplete="current-password"
            placeholder="Your password"
            aria-invalid={Boolean(form.formState.errors.password)}
            className="bg-background/70 h-12 rounded-xl px-4"
            {...form.register("password")}
          />
          {form.formState.errors.password ? (
            <p className="text-destructive mt-1.5 text-xs" role="alert">
              {form.formState.errors.password.message}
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
          Sign in
          {!busy ? <ArrowRight aria-hidden className="ml-auto size-4" /> : null}
        </Button>
      </form>
      <p className="text-muted-foreground mt-7 text-center text-sm">
        New to Ghumakkad?{" "}
        <Link
          href="/register"
          className="text-primary font-medium hover:underline"
        >
          Create an account
        </Link>
      </p>
    </div>
  );
}

"use client";

import Link from "next/link";
import { useEffect, useMemo, useState } from "react";
import { useRouter } from "next/navigation";
import { zodResolver } from "@hookform/resolvers/zod";
import { useForm } from "react-hook-form";
import { z } from "zod";
import { ArrowRight, LoaderCircle, MailCheck } from "lucide-react";
import { FormMessage } from "@/components/auth/form-message";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { api } from "@/lib/api/client";

const registerSchema = z
  .object({
    full_name: z.string().trim().min(1, "Enter your name.").max(160),
    email: z.email("Enter a valid email address."),
    password: z
      .string()
      .min(12, "Use at least 12 characters.")
      .max(128, "Password must be 128 characters or fewer."),
    confirm_password: z.string(),
  })
  .refine((value) => value.password === value.confirm_password, {
    path: ["confirm_password"],
    message: "Passwords do not match.",
  });

type RegisterFields = z.infer<typeof registerSchema>;
type Step = "details" | "verification" | "verified";

export function RegisterForm() {
  const router = useRouter();
  const [step, setStep] = useState<Step>("details");
  const [pendingEmail, setPendingEmail] = useState("");
  const [pendingPassword, setPendingPassword] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [resendSeconds, setResendSeconds] = useState(0);

  const schema = useMemo(
    () =>
      z.object({
        code: z.string().regex(/^\d{6}$/, "Enter the 6-digit code."),
      }),
    [],
  );
  const registerForm = useForm<RegisterFields>({
    resolver: zodResolver(registerSchema),
    defaultValues: {
      full_name: "",
      email: "",
      password: "",
      confirm_password: "",
    },
  });
  const codeForm = useForm<{ code: string }>({
    resolver: zodResolver(schema),
    defaultValues: { code: "" },
  });

  useEffect(() => {
    if (resendSeconds <= 0) return;
    const timer = window.setInterval(
      () => setResendSeconds((seconds) => Math.max(0, seconds - 1)),
      1000,
    );
    return () => window.clearInterval(timer);
  }, [resendSeconds]);

  async function register(values: RegisterFields) {
    setBusy(true);
    setError(null);
    setNotice(null);
    try {
      await api.register({
        full_name: values.full_name.trim(),
        email: values.email.trim().toLowerCase(),
        password: values.password,
      });
      setPendingEmail(values.email.trim().toLowerCase());
      setPendingPassword(values.password);
      setStep("verification");
      setResendSeconds(60);
      setNotice(
        "If this address can receive the verification message, a code is on its way.",
      );
    } catch (requestError) {
      setError(
        requestError instanceof Error
          ? requestError.message
          : "Registration could not be completed.",
      );
    } finally {
      setBusy(false);
    }
  }

  async function verify(values: { code: string }) {
    setBusy(true);
    setError(null);
    setNotice(null);
    try {
      await api.verifyEmail({ email: pendingEmail, code: values.code });
      setStep("verified");
      setPendingPassword("");
      if (!pendingPassword) {
        setNotice("Your email is verified. Sign in to continue.");
        return;
      }
      try {
        await api.login({ email: pendingEmail, password: pendingPassword });
        const profile = await api.getProfile();
        router.replace(profile.default_location ? "/dashboard" : "/onboarding");
      } catch (requestError) {
        setError(
          requestError instanceof Error
            ? `Email verified, but sign-in could not be completed: ${requestError.message}`
            : "Email verified, but sign-in could not be completed.",
        );
      }
    } catch (requestError) {
      setError(
        requestError instanceof Error
          ? requestError.message
          : "The code could not be verified.",
      );
    } finally {
      setBusy(false);
    }
  }

  async function resendCode() {
    setBusy(true);
    setError(null);
    setNotice(null);
    try {
      await api.resendVerification(pendingEmail);
      setResendSeconds(60);
      setNotice("If the address is eligible, a new code will arrive shortly.");
    } catch (requestError) {
      setError(
        requestError instanceof Error
          ? requestError.message
          : "A new code could not be requested.",
      );
    } finally {
      setBusy(false);
    }
  }

  if (step === "verified") {
    return (
      <div className="space-y-4">
        <div className="bg-success/10 text-success mb-6 grid size-12 place-items-center rounded-2xl">
          <MailCheck aria-hidden className="size-6" />
        </div>
        <h2 className="text-xl font-semibold">Email verified</h2>
        {error ? <FormMessage>{error}</FormMessage> : null}
        {notice ? <FormMessage tone="success">{notice}</FormMessage> : null}
        <Link
          href="/login"
          className="bg-primary text-primary-foreground hover:bg-primary-hover inline-flex h-12 w-full items-center justify-center gap-2 rounded-xl px-4 text-sm font-medium transition"
        >
          Continue to sign in <ArrowRight aria-hidden className="size-4" />
        </Link>
      </div>
    );
  }
  if (step === "verification") {
    return (
      <div>
        <div className="bg-primary/10 text-primary mb-6 grid size-12 place-items-center rounded-2xl">
          <MailCheck aria-hidden className="size-6" />
        </div>
        <h2 className="text-xl font-semibold">Check your inbox</h2>
        <p className="text-muted-foreground mt-2 text-sm leading-6">
          Enter the six-digit verification code sent to{" "}
          <span className="text-foreground font-medium">{pendingEmail}</span>.
        </p>
        <form
          className="mt-6 space-y-4"
          onSubmit={codeForm.handleSubmit(verify)}
          noValidate
        >
          <div>
            <label htmlFor="verification-code" className="field-label">
              Verification code
            </label>
            <Input
              id="verification-code"
              autoComplete="one-time-code"
              inputMode="numeric"
              maxLength={6}
              placeholder="000000"
              aria-invalid={Boolean(codeForm.formState.errors.code)}
              className="bg-background/70 h-12 rounded-xl text-center font-mono text-lg tracking-[0.35em]"
              {...codeForm.register("code")}
            />
            {codeForm.formState.errors.code ? (
              <p className="text-destructive mt-1.5 text-xs" role="alert">
                {codeForm.formState.errors.code.message}
              </p>
            ) : null}
          </div>
          {error ? <FormMessage>{error}</FormMessage> : null}
          {notice ? <FormMessage tone="success">{notice}</FormMessage> : null}
          <Button
            type="submit"
            className="h-12 w-full rounded-xl"
            disabled={busy}
          >
            {busy ? (
              <LoaderCircle aria-hidden className="size-4 animate-spin" />
            ) : null}
            Verify email
            {!busy ? (
              <ArrowRight aria-hidden className="ml-auto size-4" />
            ) : null}
          </Button>
        </form>
        <div className="text-muted-foreground mt-5 flex flex-wrap items-center justify-between gap-3 text-xs">
          <span>Didn’t receive a code?</span>
          <button
            type="button"
            className="text-primary font-medium underline-offset-4 hover:underline disabled:cursor-not-allowed disabled:opacity-50"
            disabled={busy || resendSeconds > 0}
            onClick={() => void resendCode()}
          >
            {resendSeconds > 0
              ? `Resend in ${resendSeconds}s`
              : "Send a new code"}
          </button>
        </div>
        <p className="text-muted-foreground mt-7 text-center text-sm">
          Already verified?{" "}
          <Link
            href="/login"
            className="text-primary font-medium hover:underline"
          >
            Sign in
          </Link>
        </p>
      </div>
    );
  }

  return (
    <div>
      <form
        className="space-y-4"
        onSubmit={registerForm.handleSubmit(register)}
        noValidate
      >
        <div>
          <label htmlFor="full-name" className="field-label">
            Your name
          </label>
          <Input
            id="full-name"
            autoComplete="name"
            placeholder="Alex Morgan"
            aria-invalid={Boolean(registerForm.formState.errors.full_name)}
            className="bg-background/70 h-12 rounded-xl px-4"
            {...registerForm.register("full_name")}
          />
          {registerForm.formState.errors.full_name ? (
            <p className="text-destructive mt-1.5 text-xs" role="alert">
              {registerForm.formState.errors.full_name.message}
            </p>
          ) : null}
        </div>
        <div>
          <label htmlFor="register-email" className="field-label">
            Email address
          </label>
          <Input
            id="register-email"
            type="email"
            autoComplete="email"
            placeholder="you@example.com"
            aria-invalid={Boolean(registerForm.formState.errors.email)}
            className="bg-background/70 h-12 rounded-xl px-4"
            {...registerForm.register("email")}
          />
          {registerForm.formState.errors.email ? (
            <p className="text-destructive mt-1.5 text-xs" role="alert">
              {registerForm.formState.errors.email.message}
            </p>
          ) : null}
        </div>
        <div>
          <label htmlFor="register-password" className="field-label">
            Password
          </label>
          <Input
            id="register-password"
            type="password"
            autoComplete="new-password"
            placeholder="At least 12 characters"
            aria-invalid={Boolean(registerForm.formState.errors.password)}
            className="bg-background/70 h-12 rounded-xl px-4"
            {...registerForm.register("password")}
          />
          {registerForm.formState.errors.password ? (
            <p className="text-destructive mt-1.5 text-xs" role="alert">
              {registerForm.formState.errors.password.message}
            </p>
          ) : null}
        </div>
        <div>
          <label htmlFor="confirm-password" className="field-label">
            Confirm password
          </label>
          <Input
            id="confirm-password"
            type="password"
            autoComplete="new-password"
            placeholder="Enter your password again"
            aria-invalid={Boolean(
              registerForm.formState.errors.confirm_password,
            )}
            className="bg-background/70 h-12 rounded-xl px-4"
            {...registerForm.register("confirm_password")}
          />
          {registerForm.formState.errors.confirm_password ? (
            <p className="text-destructive mt-1.5 text-xs" role="alert">
              {registerForm.formState.errors.confirm_password.message}
            </p>
          ) : null}
        </div>
        {error ? <FormMessage>{error}</FormMessage> : null}
        {notice ? <FormMessage tone="success">{notice}</FormMessage> : null}
        <Button
          type="submit"
          className="h-12 w-full rounded-xl"
          disabled={busy}
        >
          {busy ? (
            <LoaderCircle aria-hidden className="size-4 animate-spin" />
          ) : null}
          Create your account
          {!busy ? <ArrowRight aria-hidden className="ml-auto size-4" /> : null}
        </Button>
      </form>
      <p className="text-muted-foreground mt-7 text-center text-sm">
        Already have an account?{" "}
        <Link
          href="/login"
          className="text-primary font-medium hover:underline"
        >
          Sign in
        </Link>
      </p>
    </div>
  );
}

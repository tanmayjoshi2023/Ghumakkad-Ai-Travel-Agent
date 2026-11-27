import type { Metadata } from "next";
import { AuthFrame } from "@/components/auth/auth-frame";
import { PasswordResetForm } from "@/components/auth/password-reset-form";

export const metadata: Metadata = { title: "Reset password" };

export default function ForgotPasswordPage() {
  return (
    <AuthFrame
      eyebrow="ACCOUNT RECOVERY"
      title="Let’s get you back in."
      description="We’ll send a one-time reset code if the email address is associated with an account."
    >
      <PasswordResetForm />
    </AuthFrame>
  );
}

import type { Metadata } from "next";
import { AuthFrame } from "@/components/auth/auth-frame";
import { LoginForm } from "@/components/auth/login-form";

export const metadata: Metadata = { title: "Sign in" };

export default function LoginPage() {
  return (
    <AuthFrame
      eyebrow="WELCOME BACK"
      title="Pick up where you left off."
      description="Sign in to return to your saved places, plans, and travel preferences."
    >
      <LoginForm />
    </AuthFrame>
  );
}

import type { Metadata } from "next";
import { AuthFrame } from "@/components/auth/auth-frame";
import { RegisterForm } from "@/components/auth/register-form";

export const metadata: Metadata = { title: "Create an account" };

export default function RegisterPage() {
  return (
    <AuthFrame
      eyebrow="MAKE IT YOURS"
      title="Your next chapter starts here."
      description="Create an account to save your home base and start planning trips around what matters to you."
    >
      <RegisterForm />
    </AuthFrame>
  );
}

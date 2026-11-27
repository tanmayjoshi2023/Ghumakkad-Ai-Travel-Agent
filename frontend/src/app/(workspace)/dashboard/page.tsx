import type { Metadata } from "next";
import { Dashboard } from "@/components/workspace/dashboard";

export const metadata: Metadata = { title: "Your travel studio" };

export default function DashboardPage() {
  return <Dashboard />;
}

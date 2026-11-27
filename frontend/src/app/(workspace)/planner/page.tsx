import type { Metadata } from "next";
import { TravelPlanner } from "@/components/planner/travel-planner";

export const metadata: Metadata = { title: "Plan a trip" };

export default function PlannerPage() {
  return <TravelPlanner />;
}

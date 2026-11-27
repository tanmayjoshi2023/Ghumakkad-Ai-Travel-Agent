import type { Metadata } from "next";
import { Suspense } from "react";
import { SearchResultsView } from "@/components/search/search-results-view";

export const metadata: Metadata = {
  title: "Search Results",
};

export default function SearchResultsPage() {
  return (
    <Suspense
      fallback={
        <div className="section-wrap py-10 text-sm">
          Loading search workspace...
        </div>
      }
    >
      <SearchResultsView />
    </Suspense>
  );
}

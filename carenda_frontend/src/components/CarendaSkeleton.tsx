import React from "react";
import { Skeleton } from "@/components/ui/Skeleton";

/** The home page before anything is known: the same places, no text. */
export function CarendaSkeleton() {
  return (
    <main role="status" aria-label="Yuklanmoqda" className="relative mx-auto min-h-app w-full max-w-md bg-page px-3.5 pt-4">
      <div className="space-y-3">
        <Skeleton className="h-[46px] w-[58%]" small />
        <Skeleton className="mt-5 h-[86px] w-[70%]" />
        <Skeleton className="h-11" small />
        {[1, 2, 3].map((i) => (
          <Skeleton key={i} className="h-44" />
        ))}
      </div>
      <div className="fixed inset-x-0 bottom-0 z-40 bg-gradient-to-b from-transparent to-page to-45% px-3 pt-7 pb-[calc(0.75rem+var(--safe-bottom))]">
        <div className="mx-auto h-[66px] max-w-[424px] rounded-card bg-card shadow-lift" />
      </div>
    </main>
  );
}

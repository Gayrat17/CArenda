import React from "react";
import { cx } from "@/lib/cx";

/** The frame of a page that stands by itself, without the menu at the bottom. */
export function Page({ className, children }: { className?: string; children: React.ReactNode }) {
  return (
    <main
      className={cx(
        "mx-auto min-h-app w-full max-w-md overflow-x-hidden bg-page px-3.5 pt-4 pb-[calc(1.5rem+var(--safe-bottom))] text-ink",
        className
      )}
    >
      {children}
    </main>
  );
}

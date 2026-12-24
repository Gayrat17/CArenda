"use client";

import React from "react";
import { cx } from "@/lib/cx";
import { bringIntoView } from "@/lib/utils";

/** Opens and closes a part of a page without a jump, and scrolls to it if it opened out of sight. */
export function Fold({ open, children }: { open: boolean; children: React.ReactNode }) {
  return (
    <div
      onTransitionEnd={(e) => {
        if (open && e.target === e.currentTarget) bringIntoView(e.currentTarget);
      }}
      className={cx(
        "grid scroll-mb-4 transition-[grid-template-rows,visibility] duration-[340ms] ease-soft",
        open ? "visible grid-rows-[1fr]" : "invisible grid-rows-[0fr]"
      )}
    >
      <div className="min-h-0 overflow-hidden">{children}</div>
    </div>
  );
}

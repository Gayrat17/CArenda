import React from "react";
import { cx } from "@/lib/cx";

/** How much of a sum has been covered; `part` is from 0 to 1. */
export function Meter({ part, className }: { part: number; className?: string }) {
  const share = Math.min(1, Math.max(0, part || 0));
  return (
    <span aria-hidden="true" className={cx("block h-2 overflow-hidden rounded-full bg-[color-mix(in_srgb,var(--mute)_18%,transparent)]", className)}>
      <span
        // A little more than its width, so that nothing of an empty one shows at the round end
        style={{ translate: `${(share - 1) * 102}%` }}
        className="block h-full rounded-full bg-paid-bar transition-[translate] duration-500 ease-soft"
      />
    </span>
  );
}

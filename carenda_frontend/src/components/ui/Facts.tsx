import React from "react";
import { cx } from "@/lib/cx";

/** Facts one under another: the name on the left, the value on the right. */
export function Facts({ className, children }: { className?: string; children: React.ReactNode }) {
  return <dl className={cx("text-[15px] leading-snug", className)}>{children}</dl>;
}

interface FactProps {
  label: React.ReactNode;
  /** paid: received money; debt: what is owed. */
  tone?: "paid" | "debt";
  /** The line that matters most, e.g. a total. */
  strong?: boolean;
  children: React.ReactNode;
}

export function Fact({ label, tone, strong = false, children }: FactProps) {
  return (
    <div className="flex items-baseline justify-between gap-3 border-t border-line py-2.5 first:border-t-0 first:pt-0 last:pb-0">
      <dt className={cx("min-w-0", strong ? "font-semibold" : "text-mute")}>{label}</dt>
      <dd
        className={cx(
          "num text-right",
          strong ? "text-[17px] font-bold" : "font-semibold",
          tone === "paid" && "text-paid",
          tone === "debt" && "text-debt"
        )}
      >
        {children}
      </dd>
    </div>
  );
}

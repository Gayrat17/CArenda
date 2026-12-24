import React from "react";
import { cx } from "@/lib/cx";

export type BadgeTone = "debt" | "paid" | "warn" | "brand" | "plain";

const TONES: Record<BadgeTone, string> = {
  debt: "bg-debt-soft text-debt-ink",
  paid: "bg-paid-soft text-paid",
  warn: "bg-warn-soft text-warn-ink",
  brand: "bg-brand-soft text-brand-ink",
  plain: "bg-soft text-mute",
};

/** A short state next to a name: "To'langan", "Muddati o'tgan". */
export function Badge({ tone = "plain", className, children }: { tone?: BadgeTone; className?: string; children: React.ReactNode }) {
  return (
    <span className={cx("inline-flex shrink-0 items-center gap-1 rounded-full px-2.5 py-0.5 text-[13px] leading-5 font-semibold whitespace-nowrap", TONES[tone], className)}>
      {children}
    </span>
  );
}

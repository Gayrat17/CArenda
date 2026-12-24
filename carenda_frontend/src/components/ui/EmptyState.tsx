import React from "react";
import type { LucideIcon } from "lucide-react";
import { cx } from "@/lib/cx";

interface EmptyStateProps {
  icon: LucideIcon;
  title: string;
  text?: React.ReactNode;
  /** What to do about it. */
  action?: React.ReactNode;
  tone?: "brand" | "debt" | "paid";
  className?: string;
}

const TONES = {
  brand: "bg-brand-soft text-brand-ink",
  debt: "bg-debt-soft text-debt-ink",
  paid: "bg-paid-soft text-paid",
};

/** Stands where a list would be: nothing there yet, nothing found, or it could not be loaded. */
export function EmptyState({ icon: Icon, title, text, action, tone = "brand", className }: EmptyStateProps) {
  return (
    <div className={cx("flex flex-col items-center gap-2 px-6 py-10 text-center", className)}>
      <span className={cx("mb-1 grid size-16 place-items-center rounded-full", TONES[tone])}>
        <Icon className="size-7" aria-hidden="true" />
      </span>
      <h2 className="text-lg leading-tight font-bold">{title}</h2>
      {text && <p className="max-w-[300px] text-[15px] leading-snug text-mute">{text}</p>}
      {action && <div className="mt-3">{action}</div>}
    </div>
  );
}

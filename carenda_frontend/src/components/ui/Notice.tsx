"use client";

import React from "react";
import type { LucideIcon } from "lucide-react";
import { AlertCircle, AlertTriangle, CheckCircle2, Info } from "lucide-react";
import { cx } from "@/lib/cx";
import { bringIntoView } from "@/lib/utils";

type NoticeTone = "debt" | "warn" | "paid" | "brand";

const TONES: Record<NoticeTone, [string, LucideIcon]> = {
  debt: ["bg-debt-soft text-debt-ink", AlertCircle],
  warn: ["bg-warn-soft text-warn-ink", AlertTriangle],
  paid: ["bg-paid-soft text-paid", CheckCircle2],
  brand: ["bg-brand-soft text-brand-ink", Info],
};

interface NoticeProps {
  /** debt: an error; warn: something to know before going on; paid: success; brand: a hint. */
  tone: NoticeTone;
  title?: React.ReactNode;
  children?: React.ReactNode;
  /** A button or a link under the text. */
  action?: React.ReactNode;
  /** Scrolls itself into view when it appears: for the answer to a button far below. */
  reveal?: boolean;
  className?: string;
}

/** A message inside a page or a window. */
export function Notice({ tone, title, children, action, reveal = tone === "debt", className }: NoticeProps) {
  const [colours, Icon] = TONES[tone];
  return (
    <div
      ref={reveal ? bringIntoView : undefined}
      role={tone === "debt" ? "alert" : "status"}
      className={cx("flex scroll-my-4 animate-rise gap-2.5 rounded-control px-3.5 py-3 text-sm leading-snug", colours, className)}
    >
      <Icon className="mt-px size-[18px] shrink-0" aria-hidden="true" />
      <div className="min-w-0 flex-1 break-words">
        {title && <p className="font-semibold">{title}</p>}
        {children && <div className={cx(title ? "mt-0.5" : undefined)}>{children}</div>}
        {action && <div className="mt-2.5">{action}</div>}
      </div>
    </div>
  );
}

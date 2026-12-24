"use client";

import React from "react";
import { ChevronLeft } from "lucide-react";
import { IconButton } from "./Button";

interface PageHeaderProps {
  title: React.ReactNode;
  subtitle?: React.ReactNode;
  /** One small action on the right. */
  action?: React.ReactNode;
  /** For a page that is opened from another one. */
  onBack?: () => void;
}

/** The name of a page. */
export function PageHeader({ title, subtitle, action, onBack }: PageHeaderProps) {
  return (
    <header className="mb-4 flex items-center gap-3 px-0.5">
      {onBack && (
        <IconButton icon={ChevronLeft} label="Orqaga" look="card" onClick={onBack} className="rounded-full" />
      )}
      <div className="min-w-0 flex-1">
        <h1 className="text-[25px] leading-[1.2] font-bold tracking-[-.02em]">{title}</h1>
        {subtitle && <p className="mt-0.5 text-sm leading-snug text-mute">{subtitle}</p>}
      </div>
      {action}
    </header>
  );
}

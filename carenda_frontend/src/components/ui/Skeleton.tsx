import React from "react";
import { cx } from "@/lib/cx";

interface SkeletonProps {
  className?: string;
  /** With the corners of a field or a button instead of a card's. */
  small?: boolean;
}

/** Holds the place of something that is loading. Give it the size of what will come. */
export function Skeleton({ className, small }: SkeletonProps) {
  return (
    <div
      aria-hidden="true"
      className={cx(
        "animate-pulse bg-[color-mix(in_srgb,var(--mute)_13%,var(--page))]",
        small ? "rounded-control" : "rounded-card",
        className
      )}
    />
  );
}

interface LoadingProps {
  label?: string;
  className?: string;
  children: React.ReactNode;
}

/** The Skeletons of a page or a window; a screen reader hears only that it is loading. */
export function Loading({ label = "Yuklanmoqda", className = "space-y-3", children }: LoadingProps) {
  return (
    <div role="status" aria-label={label} className={className}>
      {children}
    </div>
  );
}

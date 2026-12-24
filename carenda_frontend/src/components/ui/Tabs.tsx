"use client";

import React, { useEffect, useLayoutEffect, useRef } from "react";
import { cx } from "@/lib/cx";
import { haptic } from "@/lib/haptic";

export interface TabItem<T extends string> {
  id: T;
  label: string;
  count?: number;
  /** Colour of the number while the tab is open. */
  tone?: "debt" | "warn";
}

interface TabsProps<T extends string> {
  /** What is being chosen; read aloud. */
  label: string;
  items: TabItem<T>[];
  value: T;
  onChange: (value: T) => void;
  /** The number under the label, for more than three tabs. */
  stacked?: boolean;
  className?: string;
}

/** Switches between lists of the same page. The light part slides to the open one. */
export function Tabs<T extends string>({ label, items, value, onChange, stacked = false, className }: TabsProps<T>) {
  const bar = useRef<HTMLDivElement>(null);

  const place = () => {
    const active = bar.current?.querySelector<HTMLElement>("[aria-pressed=true]");
    if (!active) return;
    bar.current?.style.setProperty("--x", `${active.offsetLeft}px`);
    bar.current?.style.setProperty("--w", `${active.offsetWidth}px`);
  };
  useLayoutEffect(place);
  useEffect(() => {
    const watch = new ResizeObserver(place);
    if (bar.current) watch.observe(bar.current);
    return () => watch.disconnect();
  }, []);

  return (
    <div
      ref={bar}
      role="group"
      aria-label={label}
      style={{ gridTemplateColumns: `repeat(${items.length}, auto)` }}
      className={cx("relative grid rounded-control bg-track p-1", className)}
    >
      <span
        aria-hidden="true"
        className="absolute inset-y-1 left-0 w-[var(--w)] translate-x-[var(--x)] rounded-[10px] bg-pill shadow-[0_1px_3px_rgb(16_24_40/.16)] transition-[translate,width] duration-[380ms] ease-soft"
      />
      {items.map((item) => {
        const isOpen = item.id === value;
        return (
          <button
            key={item.id}
            type="button"
            aria-pressed={isOpen}
            onClick={() => {
              if (isOpen) return;
              haptic("select");
              onChange(item.id);
            }}
            className={cx(
              "relative flex cursor-pointer touch-manipulation items-center justify-center whitespace-nowrap px-1.5 font-semibold transition-colors duration-200",
              stacked ? "min-h-12 flex-col text-[13px] leading-tight" : "min-h-9 gap-1.5 text-sm",
              isOpen ? "text-ink" : "text-mute"
            )}
          >
            {item.label}
            {item.count !== undefined &&
              (stacked ? (
                <span className={cx("num text-[13px]", isOpen && item.tone === "debt" && item.count > 0 && "text-debt")}>{item.count}</span>
              ) : (
                <span
                  className={cx(
                    "num min-w-[21px] rounded-full px-1.5 text-center text-[13px] leading-5 transition-colors duration-200",
                    isOpen && item.tone === "debt"
                      ? "bg-debt-fill text-white"
                      : isOpen && item.tone === "warn"
                        ? "bg-warn-soft text-warn-ink"
                        : "bg-[color-mix(in_srgb,var(--mute)_20%,transparent)]"
                  )}
                >
                  {item.count}
                </span>
              ))}
          </button>
        );
      })}
    </div>
  );
}

"use client";

import React from "react";
import Link from "next/link";
import type { LucideIcon } from "lucide-react";
import { cx } from "@/lib/cx";

export interface TabBarItem<T extends string> {
  /** Without `onChange` it is also the address of the page. */
  id: T;
  label: string;
  icon: LucideIcon;
  /** The red number on the icon: how many wait for an action. */
  count?: number;
  /** The main action of the app: a blue square instead of a plain icon. */
  main?: boolean;
}

interface TabBarProps<T extends string> {
  items: TabBarItem<T>[];
  value: T;
  /** Left out when every item is a page of its own. */
  onChange?: (value: T) => void;
}

/** The menu at the bottom of a panel: four places, the light slides to the open one. */
export function TabBar<T extends string>({ items, value, onChange }: TabBarProps<T>) {
  const activeIndex = Math.max(0, items.findIndex((item) => item.id === value));

  return (
    <div className="pointer-events-none fixed inset-x-0 bottom-0 z-40 bg-gradient-to-b from-transparent to-page to-45% px-3 pt-7 pb-[calc(0.75rem+var(--safe-bottom))]">
      <nav
        aria-label="Asosiy menyu"
        className="pointer-events-auto relative mx-auto grid max-w-[424px] grid-cols-4 rounded-card bg-card px-1.5 pt-2 pb-[7px] shadow-lift"
      >
        <span
          aria-hidden="true"
          style={{ translate: `${activeIndex * 100}%` }}
          className="absolute top-2 left-1.5 flex w-[calc((100%-0.75rem)/4)] justify-center transition-[translate] duration-[420ms] ease-soft"
        >
          <span className="h-[30px] w-[54px] rounded-full bg-brand-soft" />
        </span>

        {items.map(({ id, label, icon: Icon, count = 0, main }, index) => {
          const shared = {
            "aria-current": index === activeIndex ? ("page" as const) : undefined,
            className: cx(
              "group relative grid cursor-pointer touch-manipulation justify-items-center gap-1 text-xs leading-[1.3] font-semibold transition-colors duration-200",
              index === activeIndex ? "text-brand-ink" : "text-mute"
            ),
          };
          const content = (
            <>
              <span className="relative grid h-[30px] place-items-center transition-[scale] duration-[340ms] ease-pop group-active:scale-[.88] group-active:duration-90">
                {main ? (
                  <span className="grid size-[30px] place-items-center rounded-[10px] bg-brand text-white">
                    <Icon className="size-[18px]" strokeWidth={2.6} aria-hidden="true" />
                  </span>
                ) : (
                  <Icon className="size-5" aria-hidden="true" />
                )}
                {count > 0 && (
                  <span className="num absolute -top-[3px] left-[calc(50%+5px)] min-w-[19px] rounded-full bg-debt-fill px-[5px] text-center text-xs leading-[19px] text-white">
                    {count}
                  </span>
                )}
              </span>
              {label}
            </>
          );
          return onChange ? (
            <button key={id} type="button" onClick={() => onChange(id)} {...shared}>
              {content}
            </button>
          ) : (
            <Link key={id} href={id} {...shared}>
              {content}
            </Link>
          );
        })}
      </nav>
    </div>
  );
}

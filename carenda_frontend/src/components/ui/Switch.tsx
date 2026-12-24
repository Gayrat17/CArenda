"use client";

import React from "react";
import { cx } from "@/lib/cx";

interface SwitchProps {
  label: React.ReactNode;
  hint?: React.ReactNode;
  checked: boolean;
  onChange: (checked: boolean) => void;
  disabled?: boolean;
}

/** An option that is on or off. The whole row can be tapped. */
export function Switch({ label, hint, checked, onChange, disabled }: SwitchProps) {
  return (
    <label className="relative flex min-h-11 cursor-pointer touch-manipulation items-center justify-between gap-3 has-disabled:cursor-default has-disabled:opacity-50">
      <span className="min-w-0">
        <span className="block text-[15px] leading-snug font-semibold">{label}</span>
        {hint && <span className="mt-0.5 block text-[13px] leading-snug text-mute">{hint}</span>}
      </span>
      <input
        type="checkbox"
        role="switch"
        checked={checked}
        disabled={disabled}
        onChange={(e) => onChange(e.target.checked)}
        className="peer sr-only"
      />
      <span
        aria-hidden="true"
        className={cx(
          "relative h-[30px] w-[50px] shrink-0 rounded-full bg-[color-mix(in_srgb,var(--mute)_40%,var(--card))] transition-colors duration-200",
          "after:absolute after:top-[3px] after:left-[3px] after:size-6 after:rounded-full after:bg-white after:shadow-[0_1px_3px_rgb(16_24_40/.3)] after:transition-[translate] after:duration-[340ms] after:ease-pop",
          "peer-checked:bg-brand peer-checked:after:translate-x-5",
          "peer-focus-visible:outline-2 peer-focus-visible:outline-offset-2 peer-focus-visible:outline-brand"
        )}
      />
    </label>
  );
}

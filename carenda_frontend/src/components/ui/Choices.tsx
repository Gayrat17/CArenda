"use client";

import React, { useId } from "react";

interface ChoicesProps<T> {
  legend: React.ReactNode;
  choices: { value: T; label: React.ReactNode; hint?: React.ReactNode }[];
  /** Null while nothing is chosen. */
  value: T | null;
  onChange: (value: T) => void;
}

/** One of a few answers, each with a word on what it does. The whole row can be tapped. */
export function Choices<T extends string | number | boolean>({ legend, choices, value, onChange }: ChoicesProps<T>) {
  const name = useId();
  return (
    <fieldset>
      <legend className="mb-1.5 text-sm font-semibold">{legend}</legend>
      <div className="space-y-2">
        {choices.map((choice) => (
          <label
            key={String(choice.value)}
            className="relative flex min-h-11 cursor-pointer touch-manipulation items-center gap-3 rounded-control border-[1.5px] border-transparent bg-soft px-3.5 py-2.5 transition-colors duration-200 has-checked:border-brand has-checked:bg-brand-soft has-focus-visible:outline-2 has-focus-visible:outline-offset-2 has-focus-visible:outline-brand"
          >
            <input
              type="radio"
              name={name}
              checked={value === choice.value}
              onChange={() => onChange(choice.value)}
              className="peer sr-only"
            />
            <span className="min-w-0 flex-1">
              <span className="block text-[15px] leading-snug font-semibold text-ink">{choice.label}</span>
              {choice.hint && <span className="mt-0.5 block text-[13px] leading-snug text-mute">{choice.hint}</span>}
            </span>
            <span
              aria-hidden="true"
              className="size-6 shrink-0 rounded-full border-2 border-mute bg-card peer-checked:border-[7px] peer-checked:border-brand"
            />
          </label>
        ))}
      </div>
    </fieldset>
  );
}

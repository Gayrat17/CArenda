"use client";

import React, { createContext, useContext, useId } from "react";
import { CalendarDays, ChevronDown } from "lucide-react";
import { cx } from "@/lib/cx";
import { formatDate } from "@/lib/utils";

const FieldContext = createContext<{ id: string; noteId?: string; invalid: boolean } | null>(null);

interface FieldProps {
  label: React.ReactNode;
  /** Under the field: what to write or what it is for. */
  hint?: React.ReactNode;
  /** Takes the place of the hint. */
  error?: React.ReactNode;
  /** A small button on the right of the label. */
  action?: React.ReactNode;
  className?: string;
  children: React.ReactNode;
}

/** A label, the control below it and a note. The controls of this file find their label by themselves. */
export function Field({ label, hint, error, action, className, children }: FieldProps) {
  const id = useId();
  const note = error || hint;
  return (
    <div className={className}>
      <div className="mb-1.5 flex min-h-5 items-center justify-between gap-2">
        <label htmlFor={id} className="text-sm leading-5 font-semibold">
          {label}
        </label>
        {action}
      </div>
      <FieldContext value={{ id, noteId: note ? `${id}-note` : undefined, invalid: Boolean(error) }}>
        {children}
      </FieldContext>
      {note && (
        <p id={`${id}-note`} className={cx("mt-1.5 text-[13px] leading-snug", error ? "font-semibold text-debt-ink" : "text-mute")}>
          {note}
        </p>
      )}
    </div>
  );
}

const CONTROL =
  "block w-full min-w-0 rounded-control border-[1.5px] border-transparent bg-soft px-3.5 text-base text-ink outline-none " +
  "transition-colors duration-200 placeholder:text-mute placeholder:opacity-100 focus:border-brand focus:bg-card " +
  "aria-invalid:border-debt disabled:cursor-not-allowed disabled:text-mute disabled:opacity-100";

/** The attributes that tie a control to its <Field>; a control of its own kind spreads them too. */
export function useField() {
  const field = useContext(FieldContext);
  return { id: field?.id, "aria-describedby": field?.noteId, "aria-invalid": field?.invalid || undefined };
}

export function Input({ className, ...rest }: React.ComponentProps<"input">) {
  return <input {...useField()} className={cx(CONTROL, "h-12", className)} {...rest} />;
}

export function Textarea({ className, ...rest }: React.ComponentProps<"textarea">) {
  return <textarea {...useField()} className={cx(CONTROL, "min-h-20 resize-none py-3", className)} {...rest} />;
}

/** The phone's own list of choices. */
export function Select({ className, children, ...rest }: React.ComponentProps<"select">) {
  return (
    <div className="relative">
      <select {...useField()} className={cx(CONTROL, "h-12 appearance-none truncate pr-11", className)} {...rest}>
        {children}
      </select>
      <ChevronDown aria-hidden="true" className="pointer-events-none absolute top-1/2 right-3.5 size-5 -translate-y-1/2 text-mute" />
    </div>
  );
}

/** An input with a fixed sign inside, e.g. $ before the sum or % after it. */
export function InputWithSign({ before, after, className, ...rest }: React.ComponentProps<"input"> & { before?: string; after?: string }) {
  return (
    <div className="relative">
      {before && <span aria-hidden="true" className="pointer-events-none absolute inset-y-0 left-3.5 flex items-center font-semibold text-mute">{before}</span>}
      <Input className={cx(before && "pl-8", after && "pr-10", className)} {...rest} />
      {after && <span aria-hidden="true" className="pointer-events-none absolute inset-y-0 right-3.5 flex items-center font-semibold text-mute">{after}</span>}
    </div>
  );
}

interface DateInputProps extends Omit<React.ComponentProps<"input">, "value" | "onChange" | "type"> {
  /** YYYY-MM-DD, or empty. */
  value: string;
  onChange: (value: string) => void;
}

/**
 * Shows the date as 24.12.2026 in every client; the phone's own date picker lies over it.
 * By itself an empty date field shows today's date on an iPhone, as if it had been chosen.
 */
export function DateInput({ value, onChange, className, ...rest }: DateInputProps) {
  return (
    <div className={cx("relative flex h-12 items-center justify-between rounded-control border-[1.5px] border-transparent bg-soft px-3.5 transition-colors duration-200 focus-within:border-brand", className)}>
      <span className={cx("num text-base", value ? "text-ink" : "text-mute")}>{value ? formatDate(value) : "Tanlanmagan"}</span>
      <CalendarDays className="size-5 text-mute" aria-hidden="true" />
      <input
        {...useField()}
        type="date"
        value={value}
        onChange={(e) => onChange(e.target.value)}
        className="absolute inset-0 size-full cursor-pointer opacity-0 [&::-webkit-calendar-picker-indicator]:absolute [&::-webkit-calendar-picker-indicator]:inset-0 [&::-webkit-calendar-picker-indicator]:size-full [&::-webkit-calendar-picker-indicator]:cursor-pointer"
        {...rest}
      />
    </div>
  );
}

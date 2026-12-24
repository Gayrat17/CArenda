"use client";

import React, { useId } from "react";
import { Check } from "lucide-react";
import { Input, useField } from "@/components/ui/Field";
import { cx } from "@/lib/cx";
import { formatUzbekPhone, validateUzbekPhone } from "@/lib/utils";

export interface UzbekPhoneInputProps {
  value: string;
  onChange: (formatted: string, backendClean: string) => void;
  id?: string;
  name?: string;
  required?: boolean;
  disabled?: boolean;
  placeholder?: string;
  className?: string;
  showStatusBadge?: boolean;
}

export function UzbekPhoneInput({
  value,
  onChange,
  id,
  name,
  required = false,
  disabled = false,
  placeholder = "+998 (90) 123-45-67",
  className,
  showStatusBadge = true,
}: UzbekPhoneInputProps) {
  const autoId = useId();
  const field = useField();
  const inputId = id ?? field.id ?? autoId;

  // Validate current value
  const phoneInfo = validateUzbekPhone(value);
  const hasOperatorError = phoneInfo.hasOperator && !phoneInfo.isValidOperator;

  const handleChange = (e: React.ChangeEvent<HTMLInputElement>) => {
    const rawVal = e.target.value;

    let prevDigits = value.replace(/\D/g, "");
    if (prevDigits.startsWith("998")) prevDigits = prevDigits.slice(3);
    else if (prevDigits.startsWith("8") && prevDigits.length === 10) prevDigits = prevDigits.slice(1);

    let newDigits = rawVal.replace(/\D/g, "");
    if (newDigits.startsWith("998")) newDigits = newDigits.slice(3);
    else if (newDigits.startsWith("8") && newDigits.length === 10) newDigits = newDigits.slice(1);

    // Backspace on a formatting char (')', '-', space) leaves the same digits: remove one.
    // Other digits mean that another number was pasted over this one.
    if (rawVal.length < value.length && newDigits === prevDigits && newDigits.length > 0) {
      newDigits = newDigits.slice(0, -1);
    }

    newDigits = newDigits.slice(0, 9);
    const formatted = formatUzbekPhone(newDigits.length > 0 ? `998${newDigits}` : "");
    const backendClean = newDigits.length === 9 ? `+998${newDigits}` : "";
    onChange(formatted, backendClean);
  };

  const handleKeyDown = (e: React.KeyboardEvent<HTMLInputElement>) => {
    const input = e.currentTarget;
    const start = input.selectionStart ?? 0;
    const end = input.selectionEnd ?? 0;

    // Prevent deleting "+998 " prefix
    if (e.key === "Backspace" && start <= 5 && end <= 5) {
      e.preventDefault();
    }
  };

  return (
    <div className="w-full">
      <div className="relative">
        <Input
          id={inputId}
          name={name}
          type="tel"
          required={required}
          disabled={disabled}
          value={value || "+998 "}
          onChange={handleChange}
          onKeyDown={handleKeyDown}
          placeholder={placeholder}
          autoComplete="tel"
          aria-invalid={hasOperatorError || field["aria-invalid"] || undefined}
          className={cx("num font-semibold", showStatusBadge && "pr-10", className)}
        />

        {showStatusBadge && phoneInfo.isValid && !hasOperatorError && (
          <Check
            aria-hidden="true"
            className="pointer-events-none absolute top-1/2 right-3.5 size-4 -translate-y-1/2 text-paid"
          />
        )}
      </div>

      {/* A message of the field itself stands in the same place */}
      {hasOperatorError && !field["aria-invalid"] && (
        <p className="mt-1.5 animate-rise text-[13px] leading-snug font-semibold text-debt-ink">
          Noto&apos;g&apos;ri operator kodi kiritildi
        </p>
      )}
    </div>
  );
}

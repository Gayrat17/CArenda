"use client";

import React, { useId } from "react";
import { useField } from "@/components/ui/Field";
import { cx } from "@/lib/cx";
import { formatPlateNumber, getUzbekPlateInfo } from "@/lib/utils";

export interface UzbekLicensePlateInputProps {
  value: string;
  onChange: (plateNumber: string) => void;
  id?: string;
  name?: string;
  required?: boolean;
  disabled?: boolean;
  placeholder?: string;
  className?: string;
  autoFocus?: boolean;
}

export function UzbekLicensePlateInput({
  value,
  onChange,
  id,
  name,
  required = false,
  disabled = false,
  placeholder = "01 A 777 AA",
  className,
  autoFocus = false,
}: UzbekLicensePlateInputProps) {
  const autoId = useId();
  const field = useField();
  const inputId = id ?? field.id ?? autoId;

  const plateInfo = getUzbekPlateInfo(value);
  const isRegionInvalid = plateInfo.hasRegion && !plateInfo.isRegionValid;

  const handleChange = (e: React.ChangeEvent<HTMLInputElement>) => {
    const rawVal = e.target.value;

    // Handle backspace when user deletes a space (not when another plate is pasted over)
    let nextVal = rawVal;
    if (rawVal.length === value.length - 1) {
      const prevClean = value.replace(/[^A-Z0-9]/gi, "");
      const newClean = rawVal.replace(/[^A-Z0-9]/gi, "");
      if (newClean === prevClean) {
        nextVal = rawVal.slice(0, -1);
      }
    }

    const formatted = formatPlateNumber(nextVal);
    onChange(formatted);
  };

  return (
    <div className="w-full">
      <div
        className={cx(
          "flex h-12 items-stretch overflow-hidden rounded-control border-[1.5px] bg-soft",
          "transition-colors duration-200 focus-within:bg-card",
          isRegionInvalid || field["aria-invalid"] ? "border-debt" : "border-transparent focus-within:border-brand",
          className
        )}
      >
        <input
          id={inputId}
          name={name}
          type="text"
          required={required}
          disabled={disabled}
          autoFocus={autoFocus}
          value={value}
          onChange={handleChange}
          placeholder={placeholder}
          autoComplete="off"
          spellCheck={false}
          aria-describedby={plateInfo.hasRegion ? `${inputId}-region` : field["aria-describedby"]}
          aria-invalid={isRegionInvalid || field["aria-invalid"] || undefined}
          className={cx(
            "min-w-0 flex-1 bg-transparent px-3.5 text-base font-semibold tracking-widest uppercase outline-none",
            "placeholder:font-normal placeholder:tracking-normal placeholder:text-mute disabled:text-mute"
          )}
        />

        <div
          className="my-1.5 flex shrink-0 flex-col items-center justify-center gap-0.5 border-l border-line px-3 select-none"
        >
          <svg
            viewBox="0 0 24 16"
            className="h-3.5 w-5 rounded-[1px] border border-line"
            aria-label="O'zbekiston bayrog'i"
          >
            <rect width="24" height="5" fill="#0099B5" />
            <rect y="5" width="24" height="0.5" fill="#CE1126" />
            <rect y="5.5" width="24" height="5" fill="#FFFFFF" />
            <rect y="10.5" width="24" height="0.5" fill="#CE1126" />
            <rect y="11" width="24" height="5" fill="#1EB53A" />
          </svg>
          <span className="text-[13px] leading-none font-semibold">UZ</span>
        </div>
      </div>

      {plateInfo.hasRegion && (
        <p
          id={`${inputId}-region`}
          className={cx(
            "mt-1.5 animate-rise text-[13px] leading-snug",
            isRegionInvalid ? "font-semibold text-debt-ink" : "text-mute"
          )}
        >
          {isRegionInvalid ? "Mavjud bo'lmagan hudud kodi" : plateInfo.regionName}
          {plateInfo.isValid && (plateInfo.plateType === "individual" ? " · Jismoniy shaxs" : " · Yuridik shaxs")}
        </p>
      )}
    </div>
  );
}

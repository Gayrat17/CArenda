"use client";

import React, { useRef } from "react";
import { Search, X } from "lucide-react";
import { cx } from "@/lib/cx";
import { IconButton } from "./Button";
import { Input } from "./Field";

interface SearchInputProps {
  value: string;
  onChange: (value: string) => void;
  placeholder: string;
  className?: string;
}

/** The search field of a list on a page. */
export function SearchInput({ value, onChange, placeholder, className }: SearchInputProps) {
  const box = useRef<HTMLDivElement>(null);

  return (
    // on-soft: the field would be lost on the page in its usual grey
    <div ref={box} className={cx("on-soft relative", className)}>
      <Input
        type="search"
        enterKeyHint="search"
        aria-label={placeholder}
        placeholder={placeholder}
        value={value}
        onChange={(e) => onChange(e.target.value)}
        // Enter has nothing to send: it only puts the keyboard away
        onKeyDown={(e) => e.key === "Enter" && e.currentTarget.blur()}
        className="appearance-none pr-12 pl-11 shadow-card [&::-webkit-search-cancel-button]:appearance-none"
      />
      <Search aria-hidden="true" className="pointer-events-none absolute top-1/2 left-3.5 size-5 -translate-y-1/2 text-mute" />
      {value && (
        // A button places itself relatively, so the corner is its wrapper's
        <span className="absolute top-1.5 right-1.5">
          <IconButton
            icon={X}
            label="Tozalash"
            look="ghost"
            size="s"
            onClick={() => {
              onChange("");
              box.current?.querySelector("input")?.focus();
            }}
            className="text-mute!"
          />
        </span>
      )}
    </div>
  );
}

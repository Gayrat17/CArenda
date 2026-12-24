"use client";

import React from "react";
import { cx } from "@/lib/cx";

export function Card({ className, ...rest }: React.ComponentProps<"div">) {
  return <div className={cx("rounded-card bg-card shadow-card", className)} {...rest} />;
}

/** A card that opens something. */
export function TapCard({ className, type = "button", ...rest }: React.ComponentProps<"button">) {
  return (
    <button
      type={type}
      className={cx(
        "block w-full cursor-pointer touch-manipulation rounded-card bg-card text-left shadow-card",
        "transition-[scale] duration-[340ms] ease-pop active:scale-[.98] active:duration-90",
        className
      )}
      {...rest}
    />
  );
}

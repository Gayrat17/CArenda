"use client";

import React from "react";
import type { LucideIcon } from "lucide-react";
import { cx } from "@/lib/cx";

/** main: the most important action of a screen; danger: what cannot be undone; card: soft, for the page itself. */
type ButtonLook = "main" | "second" | "soft" | "card" | "danger" | "ghost";
/** 48 px at the bottom of a window, 44 px on a card, 36 px for quick choices. */
type ButtonSize = "l" | "m" | "s";

interface ButtonShape {
  look?: ButtonLook;
  size?: ButtonSize;
  /** As wide as its container. */
  wide?: boolean;
  /** Only an icon inside: a square. */
  square?: boolean;
}

const LOOKS: Record<ButtonLook, string> = {
  main: "bg-brand text-white hover:bg-brand-press active:bg-brand-press",
  second: "bg-brand-soft text-brand-ink",
  soft: "bg-soft text-ink",
  card: "bg-card text-ink shadow-card",
  danger: "bg-debt-soft text-debt-ink",
  ghost: "bg-transparent text-brand-ink hover:bg-soft",
};
const SIZES: Record<ButtonSize, [text: string, square: string]> = {
  l: ["min-h-12 px-5 text-base", "size-12"],
  m: ["min-h-11 px-4 text-[15px]", "size-11"],
  s: ["min-h-9 px-3 text-sm", "size-9"],
};

/** The look of a button, for links that act as one (a phone call, a page of the app). */
export function buttonClass({ look = "soft", size = "m", wide, square }: ButtonShape = {}): string {
  return cx(
    "relative inline-flex items-center justify-center gap-2 rounded-control font-semibold leading-tight",
    "select-none touch-manipulation cursor-pointer transition-[scale,background-color,color,opacity]",
    "duration-[340ms] ease-pop active:scale-[.955] active:duration-90",
    "disabled:opacity-50 disabled:cursor-default disabled:active:scale-100",
    LOOKS[look],
    SIZES[size][square ? 1 : 0],
    square && "shrink-0",
    wide && "w-full"
  );
}

/** A check mark that draws itself. */
export function DrawnCheck({ className = "size-5" }: { className?: string }) {
  return (
    <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.6" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true" className={cx("shrink-0", className)}>
      <path pathLength="1" strokeDasharray="1" d="M4 12l5 5L20 6" className="animate-draw" />
    </svg>
  );
}

interface ButtonProps extends React.ComponentProps<"button">, Omit<ButtonShape, "square"> {
  icon?: LucideIcon;
  /** busy: the action is running; done: it has just succeeded. Neither can be pressed. */
  state?: "busy" | "done";
  /** The text while `state` is "done". */
  doneLabel?: string;
}

/** The one button of the app. */
export function Button({
  look,
  size,
  wide,
  icon: Icon,
  state,
  doneLabel,
  type = "button",
  className,
  onClick,
  children,
  ...rest
}: ButtonProps) {
  return (
    <button
      type={type}
      aria-busy={state === "busy" || undefined}
      aria-disabled={state ? true : undefined}
      // Not `disabled`: that would lose the focus, and preventing the click also stops the form
      onClick={(e) => (state ? e.preventDefault() : onClick?.(e))}
      className={cx(
        buttonClass({ look, size, wide }),
        state && "pointer-events-none",
        state === "done" && "bg-paid-fill! text-white!",
        className
      )}
      {...rest}
    >
      <span
        key={state === "done" ? "done" : "label"}
        className={cx(
          "inline-flex min-w-0 items-center justify-center gap-2 transition-opacity duration-150",
          state === "busy" && "opacity-0",
          state === "done" && "animate-rise"
        )}
      >
        {state === "done" ? <DrawnCheck /> : Icon && <Icon className={cx("shrink-0", size === "s" ? "size-4" : "size-5")} aria-hidden="true" />}
        {(state === "done" && doneLabel) || children}
      </span>
      {state === "busy" && (
        <span aria-hidden="true" className="absolute size-5 rounded-full border-[2.5px] border-current border-r-transparent animate-spin" />
      )}
    </button>
  );
}

interface IconButtonProps extends Omit<React.ComponentProps<"button">, "children">, Omit<ButtonShape, "square" | "wide"> {
  icon: LucideIcon;
  /** What the button does; read aloud, as there is no text on it. */
  label: string;
}

export function IconButton({ icon: Icon, label, look, size, type = "button", className, ...rest }: IconButtonProps) {
  return (
    <button type={type} aria-label={label} title={label} className={cx(buttonClass({ look, size, square: true }), className)} {...rest}>
      <Icon className={size === "s" ? "size-[18px]" : "size-5"} aria-hidden="true" />
    </button>
  );
}

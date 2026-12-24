"use client";

import React, { useEffect, useId, useRef } from "react";
import { createPortal } from "react-dom";
import { ChevronLeft, X } from "lucide-react";
import { cx } from "@/lib/cx";
import { IconButton } from "./Button";
import { useClosing } from "./Presence";

interface SheetProps {
  title: React.ReactNode;
  subtitle?: React.ReactNode;
  children: React.ReactNode;
  /** Stays in view while the content scrolls: the place of the main action. */
  footer?: React.ReactNode;
  /** Makes the window a form, the footer included. */
  onSubmit?: (event: React.FormEvent<HTMLFormElement>) => void;
  /** As tall as the screen allows, for a window that works like a page. */
  tall?: boolean;
  /** An action is running: the window cannot be closed, nor its content changed. */
  busy?: boolean;
  /** Something has been typed: ✕ and "back" still close, a stray touch does not. */
  guarded?: boolean;
  /** For a second page inside the window: an arrow, which Telegram's "back" presses too. */
  onBack?: () => void;
  onClose: () => void;
}

/** Pixels hidden below this are the browser's own bars, not a keyboard. */
const KEYBOARD_MIN = 80;

/**
 * A window that comes up from the bottom. Close it with ✕, the dark area, a pull down, Escape or
 * Telegram's "back" (components/DialogA11y.tsx). Wrap it in <Presence> for the way out.
 */
export function Sheet({
  title,
  subtitle,
  children,
  footer,
  onSubmit,
  tall = false,
  busy = false,
  guarded = false,
  onBack,
  onClose,
}: SheetProps) {
  const id = useId();
  const closing = useClosing();
  const root = useRef<HTMLDivElement>(null);
  const pull = useRef<{ y: number; at: number; by: number } | null>(null);

  // An iPhone draws the keyboard over the page: the window moves up above it.
  useEffect(() => {
    const view = window.visualViewport;
    if (!view) return;
    const place = () => {
      const hidden = view.scale > 1.01 ? 0 : window.innerHeight - view.height - view.offsetTop;
      root.current?.style.setProperty("--keyboard", `${hidden > KEYBOARD_MIN ? Math.round(hidden) : 0}px`);
    };
    view.addEventListener("resize", place);
    view.addEventListener("scroll", place);
    return () => {
      view.removeEventListener("resize", place);
      view.removeEventListener("scroll", place);
    };
  }, []);

  const pullBy = (px: number) => root.current?.style.setProperty("--pull", `${px}px`);

  const handlePointerDown = (e: React.PointerEvent<HTMLElement>) => {
    if (busy || e.button !== 0 || (e.target as Element).closest("button, a")) return;
    pull.current = { y: e.clientY, at: e.timeStamp, by: 0 };
    e.currentTarget.setPointerCapture(e.pointerId);
    root.current?.setAttribute("data-pulling", "");
  };
  const handlePointerMove = (e: React.PointerEvent<HTMLElement>) => {
    if (!pull.current) return;
    pull.current.by = Math.max(0, e.clientY - pull.current.y);
    pullBy(guarded ? pull.current.by * 0.15 : pull.current.by);
  };
  const handlePointerEnd = (e: React.PointerEvent<HTMLElement>) => {
    const { by = 0, at = 0 } = pull.current ?? {};
    if (!pull.current) return;
    pull.current = null;
    root.current?.removeAttribute("data-pulling");
    const isFlick = by > 30 && by / (e.timeStamp - at) > 0.55;
    // The closing animation goes on from where the finger let go
    if (!guarded && (by > 110 || isFlick)) onClose();
    else pullBy(0);
  };

  const body = (
    <>
      <div
        inert={busy}
        className={cx(
          "no-scrollbar min-h-0 flex-1 overflow-y-auto overscroll-contain px-4 pt-1",
          footer ? "pb-4" : "pb-[calc(1.25rem+var(--safe-bottom))]"
        )}
      >
        {children}
      </div>
      {footer && (
        <footer className="shrink-0 border-t border-line px-4 pt-2.5 pb-[calc(1rem+var(--safe-bottom))]">{footer}</footer>
      )}
    </>
  );
  const bodyClass = "flex min-h-0 flex-1 flex-col";

  return createPortal(
    <div
      ref={root}
      role="dialog"
      aria-modal={closing ? undefined : true}
      aria-labelledby={`${id}-title`}
      data-closing={closing || undefined}
      className="sheet fixed inset-0 z-[60] flex items-end justify-center sm:items-center sm:p-4"
    >
      <div
        aria-hidden="true"
        onClick={busy || guarded ? undefined : onClose}
        className="sheet-veil absolute inset-0 bg-[rgb(8_12_20/.52)]"
      />
      <div
        className={cx(
          "sheet-panel relative flex w-full max-w-md flex-col rounded-t-card bg-card text-ink shadow-lift sm:rounded-card",
          tall ? "h-[97%]" : "max-h-[97%]"
        )}
      >
        <header
          onPointerDown={handlePointerDown}
          onPointerMove={handlePointerMove}
          onPointerUp={handlePointerEnd}
          onPointerCancel={handlePointerEnd}
          className={cx(
            "relative flex shrink-0 touch-none cursor-grab justify-between gap-3 px-4 pt-5.5 pb-2.5",
            "before:absolute before:top-2 before:left-1/2 before:h-[5px] before:w-9.5 before:-translate-x-1/2 before:rounded-full before:bg-line",
            subtitle ? "items-start" : "items-center"
          )}
        >
          {onBack && (
            // Before ✕ in the page: DialogA11y presses the first of the two
            <IconButton icon={ChevronLeft} label="Orqaga" size="s" data-dialog-close disabled={busy} onClick={onBack} className="rounded-full" />
          )}
          <div className="min-w-0 flex-1">
            <h2 id={`${id}-title`} className="text-[19px] leading-tight font-bold tracking-[-.01em]">
              {title}
            </h2>
            {subtitle && <div className="mt-0.5 text-sm text-mute">{subtitle}</div>}
          </div>
          <IconButton icon={X} label="Yopish" size="s" data-dialog-close disabled={busy} onClick={onClose} className="rounded-full" />
        </header>

        {onSubmit ? (
          // Each window checks its own fields and says what is wrong, so no browser bubbles
          <form noValidate onSubmit={onSubmit} className={bodyClass}>
            {body}
          </form>
        ) : (
          <div className={bodyClass}>{body}</div>
        )}
      </div>
    </div>,
    document.body
  );
}

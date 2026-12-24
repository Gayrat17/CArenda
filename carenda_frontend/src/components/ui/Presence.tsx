"use client";

import React, { createContext, useContext, useEffect, useState } from "react";
import { motionMs } from "@/lib/motion";

const ClosingContext = createContext(false);

/** Whether the surrounding window is on its way out. */
export const useClosing = () => useContext(ClosingContext);

interface Shown {
  node: React.ReactNode;
  open: boolean;
  /** Grows with every opening, so a window opened again starts anew. */
  round: number;
}

/**
 * Lets a window play its closing animation. The condition goes inside:
 * `<Presence>{target && <PaymentModal ... />}</Presence>`. Once it turns false, the last window
 * stays for a moment as it was, marked as closing.
 */
export function Presence({ children }: { children: React.ReactNode }) {
  const [shown, setShown] = useState<Shown>({ node: null, open: false, round: 0 });
  const isOpen = Boolean(children);

  if (isOpen && (!shown.open || shown.node !== children)) {
    setShown({ node: children, open: true, round: shown.open ? shown.round : shown.round + 1 });
  } else if (!isOpen && shown.open) {
    setShown({ ...shown, open: false });
  }

  const isLeaving = !shown.open && shown.node !== null;
  useEffect(() => {
    if (!isLeaving) return;
    const timer = window.setTimeout(() => setShown((prev) => ({ ...prev, node: null })), motionMs(270));
    return () => window.clearTimeout(timer);
  }, [isLeaving]);

  if (shown.node === null) return null;
  return (
    <ClosingContext key={shown.round} value={!shown.open}>
      {shown.node}
    </ClosingContext>
  );
}

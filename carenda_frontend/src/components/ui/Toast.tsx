"use client";

import React, { useEffect, useSyncExternalStore } from "react";
import { AlertCircle, Info } from "lucide-react";
import { cx } from "@/lib/cx";
import { dismissToast, getToast, subscribeToToast, type ToastMessage } from "@/lib/notify";
import { DrawnCheck } from "./Button";
import { Presence, useClosing } from "./Presence";

/** Long enough to be read: an error usually says what to do. */
const lifetime = ({ text, detail = "", kind }: ToastMessage) =>
  Math.min(10_000, (kind === "error" ? 3500 : 2200) + (text.length + detail.length) * 45);

const LOOKS = {
  success: "bg-paid-fill text-white",
  error: "bg-debt-fill text-white",
  info: "bg-brand-soft text-brand-ink",
};

function ToastCard({ toast }: { toast: ToastMessage }) {
  const closing = useClosing();
  return (
    <div
      role={toast.kind === "error" ? "alert" : "status"}
      data-closing={closing || undefined}
      onClick={() => dismissToast(toast.id)}
      className="toast fixed inset-x-3.5 top-[calc(var(--safe-top)+10px)] z-[80] mx-auto flex max-w-[420px] cursor-pointer items-center gap-3 rounded-card bg-card px-3.5 py-3 text-ink shadow-lift"
    >
      <span className={cx("grid size-8 shrink-0 place-items-center rounded-full", LOOKS[toast.kind])}>
        {toast.kind === "success" ? (
          <DrawnCheck className="size-[18px]" />
        ) : toast.kind === "error" ? (
          <AlertCircle className="size-[18px]" aria-hidden="true" />
        ) : (
          <Info className="size-[18px]" aria-hidden="true" />
        )}
      </span>
      <div className="min-w-0 text-[15px] leading-snug break-words">
        <p className="font-semibold">{toast.text}</p>
        {toast.detail && <p className="text-sm text-mute">{toast.detail}</p>}
      </div>
    </div>
  );
}

/** Shows what lib/notify.ts is told, above everything else. Once, in the root layout. */
export function ToastHost() {
  const toast = useSyncExternalStore(subscribeToToast, getToast, () => null);

  useEffect(() => {
    if (!toast) return;
    const timer = window.setTimeout(() => dismissToast(toast.id), lifetime(toast));
    return () => window.clearTimeout(timer);
  }, [toast]);

  return <Presence>{toast && <ToastCard key={toast.id} toast={toast} />}</Presence>;
}

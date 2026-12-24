"use client";

import React from "react";
import { isLoginExpired } from "@/lib/api";
import { Button } from "./Button";

interface StaleNoticeProps {
  /** What the last refresh failed with. */
  error: unknown;
  onRetry: () => void;
  /** The retry is running. */
  busy?: boolean;
}

/** A refresh failed while older data stays on the screen. */
export function StaleNotice({ error, onRetry, busy = false }: StaleNoticeProps) {
  // Only reopening the app renews Telegram's login data: trying again would never help.
  const mustReopen = isLoginExpired(error);

  return (
    <div
      role="alert"
      className="flex items-center justify-between gap-3 rounded-control bg-warn-soft py-2 pr-2 pl-3.5 text-sm leading-snug text-warn-ink"
    >
      <span className="min-w-0 py-1">
        {mustReopen
          ? "Kirish muddati tugagan. Ilovani yopib, botdan qayta oching."
          : "Yangilab bo'lmadi, ma'lumotlar eskirgan bo'lishi mumkin."}
      </span>
      {!mustReopen && (
        <Button
          size="s"
          look="card"
          state={busy ? "busy" : undefined}
          onClick={onRetry}
          className="shrink-0 whitespace-nowrap"
        >
          Qayta urinish
        </Button>
      )}
    </div>
  );
}

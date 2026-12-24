"use client";

import React from "react";
import { Clock, RefreshCw, WifiOff } from "lucide-react";
import { isLoginExpired } from "@/lib/api";
import { cx } from "@/lib/cx";
import { Button } from "./Button";
import { EmptyState } from "./EmptyState";

interface LoadErrorProps {
  /** What the request failed with. */
  error: unknown;
  onRetry: () => void;
  /** The retry is running. */
  busy?: boolean;
  /** Fill the screen; otherwise it is a card inside the page. */
  fullScreen?: boolean;
}

/** Shown in place of data that could not be loaded, so that it never looks like "none" or 0. */
export function LoadError({ error, onRetry, busy = false, fullScreen = false }: LoadErrorProps) {
  // Only reopening the app renews Telegram's login data: trying again would never help.
  const mustReopen = isLoginExpired(error);

  return (
    <div
      role="alert"
      className={cx(
        "text-ink",
        fullScreen ? "flex min-h-app w-full flex-col items-center justify-center bg-page" : "rounded-card bg-card shadow-card"
      )}
    >
      <EmptyState
        icon={mustReopen ? Clock : WifiOff}
        tone="debt"
        title={mustReopen ? "Ilovani qaytadan oching" : "Ma'lumotlarni yuklab bo'lmadi"}
        text={
          mustReopen
            ? "Kirish muddati tugagan. Ilovani yopib, botdagi tugma orqali qaytadan oching."
            : error instanceof Error && error.message
              ? error.message
              : "Internet aloqasini tekshirib, qaytadan urinib ko'ring."
        }
        action={
          mustReopen ? (
            <Button look="main" onClick={() => window.Telegram?.WebApp?.close?.()}>
              Ilovani yopish
            </Button>
          ) : (
            <Button look="main" icon={RefreshCw} state={busy ? "busy" : undefined} onClick={onRetry}>
              Qayta urinish
            </Button>
          )
        }
      />
    </div>
  );
}

import { useEffect } from "react";

interface RefreshOptions {
  enabled?: boolean;
  /** Also refresh this often while the page is on the screen. */
  intervalMs?: number;
}

/**
 * Calls `refresh` when the person comes back to the Mini App. Telegram shows an app that is
 * still open again without loading it anew, so whatever happened meanwhile in the bot or in
 * the other person's app would stay invisible. `refresh` must be a stable callback.
 */
export function useRefreshOnReturn(
  refresh: () => void,
  { enabled = true, intervalMs }: RefreshOptions = {}
): void {
  useEffect(() => {
    if (!enabled) return;
    const tg = window.Telegram?.WebApp;
    let refreshedAt = 0;
    const onReturn = () => {
      // Several of these events can fire together
      if (document.visibilityState !== "visible" || Date.now() - refreshedAt < 1000) return;
      refreshedAt = Date.now();
      refresh();
    };
    const timer = intervalMs ? window.setInterval(onReturn, intervalMs) : undefined;
    tg?.onEvent?.("activated", onReturn);
    window.addEventListener("focus", onReturn);
    document.addEventListener("visibilitychange", onReturn);
    return () => {
      window.clearInterval(timer);
      tg?.offEvent?.("activated", onReturn);
      window.removeEventListener("focus", onReturn);
      document.removeEventListener("visibilitychange", onReturn);
    };
  }, [refresh, enabled, intervalMs]);
}

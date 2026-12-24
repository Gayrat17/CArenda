import { useSyncExternalStore } from "react";

// Telegram answers requestFullscreen() with one of these. After a refusal (fullscreenFailed)
// isFullscreen stays false and the app simply goes on in the normal window.
const EVENTS = ["fullscreenChanged", "fullscreenFailed"];

function subscribe(onChange: () => void) {
  const tg = window.Telegram?.WebApp;
  EVENTS.forEach((event) => tg?.onEvent?.(event, onChange));
  return () => EVENTS.forEach((event) => tg?.offEvent?.(event, onChange));
}

const getIsFullscreen = () => window.Telegram?.WebApp?.isFullscreen ?? false;
const getServerIsFullscreen = () => false;

/** Whether Telegram is showing the Mini App in fullscreen mode right now. */
export function useTelegramFullscreen(): boolean {
  return useSyncExternalStore(subscribe, getIsFullscreen, getServerIsFullscreen);
}

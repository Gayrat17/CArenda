import { useSyncExternalStore } from "react";

const subscribe = () => () => {};

/**
 * false during SSR and hydration, true afterwards — without a setState-in-effect.
 * Use it to gate anything that reads window/localStorage/Telegram so the first
 * client render matches the server HTML.
 */
export function useIsClient(): boolean {
  return useSyncExternalStore(
    subscribe,
    () => true,
    () => false
  );
}

let clientNowMs: number | null = null;
const getClientNow = () => (clientNowMs ??= Date.now());
const getServerNow = () => null;

/**
 * Current time in ms on the client, null during SSR/prerender (Next.js forbids reading
 * the clock while prerendering, and it would mismatch on hydration anyway). Captured
 * once per page load — meant for day-level calculations, not a ticking clock.
 */
export function useClientNow(): number | null {
  return useSyncExternalStore(subscribe, getClientNow, getServerNow);
}

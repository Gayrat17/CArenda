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

import { haptic } from "./haptic";

/**
 * Short messages about what has just happened. They slide in at the top of the screen
 * (components/ui/Toast.tsx) and leave by themselves, so they never stop the work.
 */

type NotifyKind = "info" | "success" | "error";

export interface ToastMessage {
  id: number;
  kind: NotifyKind;
  text: string;
  detail?: string;
}

let current: ToastMessage | null = null;
let lastId = 0;
const listeners = new Set<() => void>();

function show(next: ToastMessage | null) {
  current = next;
  listeners.forEach((listener) => listener());
}

export function subscribeToToast(listener: () => void): () => void {
  listeners.add(listener);
  return () => listeners.delete(listener);
}

export const getToast = () => current;

export function dismissToast(id: number): void {
  if (current?.id === id) show(null);
}

/** `detail` goes on a second, quieter line: whose payment, how much. */
export function notify(message: string, kind: NotifyKind = "info", detail?: string): void {
  if (kind !== "info") haptic(kind);
  show({ id: ++lastId, kind, text: message, detail });
}

/** Xatolik obyektidan foydalanuvchiga ko'rsatiladigan matn. */
export function notifyError(err: unknown, fallback: string): void {
  notify(err instanceof Error && err.message ? err.message : fallback, "error");
}

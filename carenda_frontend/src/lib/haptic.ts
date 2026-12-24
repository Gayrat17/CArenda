type HapticKind = "success" | "error" | "select";

/** A short vibration of the phone. Clients without it stay silent. */
export function haptic(kind: HapticKind): void {
  const feedback = window.Telegram?.WebApp?.HapticFeedback;
  try {
    if (kind === "select") feedback?.selectionChanged?.();
    else feedback?.notificationOccurred?.(kind);
  } catch {
    // eski klientlarda qo'llab-quvvatlanmaydi
  }
}

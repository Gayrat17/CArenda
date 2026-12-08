/**
 * Mini App ichida xabar ko'rsatish.
 *
 * Telegram ichida native popup (Telegram.WebApp.showAlert) ishlatiladi — u
 * brauzerning `alert()` oynasidan farqli ravishda Telegram uslubida chiqadi va
 * barcha mijozlarda ishlaydi. Telegramdan tashqarida (dev, oddiy brauzer)
 * `window.alert` ga qaytadi.
 */

type NotifyKind = "info" | "success" | "error";

interface TelegramPopupApi {
  showAlert?: (message: string, callback?: () => void) => void;
  isVersionAtLeast?: (version: string) => boolean;
  HapticFeedback?: { notificationOccurred?: (type: string) => void };
}

function telegram(): TelegramPopupApi | undefined {
  if (typeof window === "undefined") return undefined;
  return (window as unknown as { Telegram?: { WebApp?: TelegramPopupApi } }).Telegram?.WebApp;
}

export function notify(message: string, kind: NotifyKind = "info"): void {
  if (typeof window === "undefined") return;
  const tg = telegram();

  if (kind !== "info") {
    try {
      tg?.HapticFeedback?.notificationOccurred?.(kind);
    } catch {
      // eski mijozlarda qo'llab-quvvatlanmaydi
    }
  }

  // showAlert Bot API 6.2 dan beri mavjud; eskiroq versiyada yoki boshqa popup
  // ochiq bo'lsa xato tashlaydi — o'shanda brauzer oynasiga qaytamiz.
  const supported =
    typeof tg?.showAlert === "function" &&
    (typeof tg.isVersionAtLeast !== "function" || tg.isVersionAtLeast("6.2"));
  if (supported) {
    try {
      tg!.showAlert!(message);
      return;
    } catch {
      // pastga tushadi
    }
  }
  window.alert(message);
}

/** Xatolik obyektidan foydalanuvchiga ko'rsatiladigan matn. */
export function notifyError(err: unknown, fallback: string): void {
  notify(err instanceof Error && err.message ? err.message : fallback, "error");
}

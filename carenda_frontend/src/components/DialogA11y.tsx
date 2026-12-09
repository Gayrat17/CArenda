"use client";

import { useEffect } from "react";

/**
 * Barcha modal oynalar uchun yagona boshqaruv (accessibility + Telegram "orqaga").
 *
 * Modal ildizi `role="dialog" aria-modal="true"` bilan belgilanadi, uni yopuvchi
 * element (X tugmasi, fon yoki "Bekor qilish") esa `data-dialog-close` bilan.
 * Shu komponent esa:
 *  - ochilgan oynalarni ochilish tartibida (stek) kuzatadi: eng ustki oyna — oxirgi
 *    ochilgani, DOM dagi o'rni emas (to'lov oynasi tafsilotlar ustida ochilsa ham);
 *  - Escape va Telegram "orqaga" tugmasi faqat eng ustki oynani yopadi; biror oyna
 *    ochiq turgan ekan, "orqaga" tugmasi ko'rinib turadi — aks holda Android'da
 *    "orqaga" butun Mini App'ni yopib yuborardi;
 *  - Tab fokusini ustki oyna ichida ushlab turadi;
 *  - oyna ochiq paytda orqa sahifa scroll bo'lishini to'xtatadi;
 *  - oyna yopilgach fokusni uni ochgan elementga qaytaradi.
 * Ochilganda fokus inputga emas, oynaning o'ziga qo'yiladi — aks holda mobil
 * klaviatura o'z-o'zidan ochilib ketardi.
 */

const FOCUSABLE =
  'a[href], button:not([disabled]), input:not([disabled]):not([type="hidden"]), select:not([disabled]), textarea:not([disabled]), [tabindex]:not([tabindex="-1"])';

type TelegramBackButton = {
  isVisible?: boolean;
  show: () => void;
  hide: () => void;
  onClick: (cb: () => void) => void;
  offClick: (cb: () => void) => void;
};

function backButton(): TelegramBackButton | null {
  const tg = (window as unknown as { Telegram?: { WebApp?: { BackButton?: TelegramBackButton } } })
    .Telegram?.WebApp;
  return tg?.BackButton ?? null;
}

interface Entry {
  el: HTMLElement;
  returnFocus: HTMLElement | null;
}

export function DialogA11y() {
  useEffect(() => {
    const stack: Entry[] = [];
    let savedOverflow = "";
    let backOwned = false; // we showed the BackButton (a page may have shown it already)

    const top = () => stack[stack.length - 1]?.el ?? null;

    // The closer that belongs to this dialog, not to a dialog nested inside it.
    const closerOf = (dialog: HTMLElement) =>
      Array.from(dialog.querySelectorAll<HTMLElement>("[data-dialog-close]:not([disabled])")).find(
        (el) => el.closest('[aria-modal="true"]') === dialog
      ) ?? null;

    const closeTop = () => {
      const dialog = top();
      if (!dialog) return false;
      const close = closerOf(dialog);
      if (!close) return false;
      close.click();
      return true;
    };

    const onBack = () => {
      closeTop();
    };

    const syncBackButton = () => {
      const bb = backButton();
      if (!bb) return;
      if (stack.length > 0 && !backOwned) {
        backOwned = !bb.isVisible;
        bb.onClick(onBack);
        bb.show();
        // keep a flag so page-level handlers (e.g. /subscription) can step aside
        document.documentElement.dataset.dialogOpen = "1";
      } else if (stack.length === 0 && document.documentElement.dataset.dialogOpen) {
        bb.offClick(onBack);
        if (backOwned) bb.hide();
        backOwned = false;
        delete document.documentElement.dataset.dialogOpen;
      }
    };

    const sync = () => {
      const present = new Set(document.querySelectorAll<HTMLElement>('[aria-modal="true"]'));
      const before = top();

      // Closed dialogs leave the stack; their opener regains focus if it still exists.
      for (let i = stack.length - 1; i >= 0; i--) {
        if (!present.has(stack[i].el) || !stack[i].el.isConnected) {
          const [gone] = stack.splice(i, 1);
          if (i === stack.length && gone.returnFocus?.isConnected) {
            gone.returnFocus.focus({ preventScroll: true });
          }
        }
      }
      // Newly opened dialogs go on top, in document order among themselves.
      for (const el of present) {
        if (!stack.some((e) => e.el === el)) {
          if (stack.length === 0) {
            savedOverflow = document.body.style.overflow;
            document.body.style.overflow = "hidden";
          }
          stack.push({ el, returnFocus: document.activeElement as HTMLElement | null });
        }
      }
      if (stack.length === 0 && before) {
        document.body.style.overflow = savedOverflow;
      }

      const next = top();
      if (next && next !== before && !next.contains(document.activeElement)) {
        if (!next.hasAttribute("tabindex")) next.setAttribute("tabindex", "-1");
        next.style.outline = "none";
        next.focus({ preventScroll: true });
      }
      syncBackButton();
    };

    const onKeyDown = (e: KeyboardEvent) => {
      const dialog = top();
      if (!dialog) return;
      if (e.key === "Escape") {
        if (closeTop()) e.preventDefault();
        return;
      }
      if (e.key === "Tab") {
        const items = Array.from(dialog.querySelectorAll<HTMLElement>(FOCUSABLE)).filter(
          (el) => el.offsetParent !== null
        );
        if (items.length === 0) {
          e.preventDefault();
          return;
        }
        const first = items[0];
        const last = items[items.length - 1];
        const active = document.activeElement;
        if (e.shiftKey && (active === first || active === dialog)) {
          e.preventDefault();
          last.focus();
        } else if (!e.shiftKey && active === last) {
          e.preventDefault();
          first.focus();
        }
      }
    };

    const observer = new MutationObserver(sync);
    observer.observe(document.body, { childList: true, subtree: true });
    document.addEventListener("keydown", onKeyDown);
    sync();

    return () => {
      observer.disconnect();
      document.removeEventListener("keydown", onKeyDown);
      if (stack.length) document.body.style.overflow = savedOverflow;
      const bb = backButton();
      if (bb && document.documentElement.dataset.dialogOpen) {
        bb.offClick(onBack);
        if (backOwned) bb.hide();
        delete document.documentElement.dataset.dialogOpen;
      }
    };
  }, []);

  return null;
}

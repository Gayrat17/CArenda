"use client";

import { useEffect } from "react";

/**
 * Barcha modal oynalar uchun yagona accessibility boshqaruvi.
 *
 * Modal ildizi `role="dialog" aria-modal="true"` bilan belgilanadi, uni yopuvchi
 * element (X tugmasi, fon yoki "Bekor qilish") esa `data-dialog-close` bilan.
 * Shu komponent esa:
 *  - Escape bosilganda eng ustki modalni yopadi;
 *  - Tab fokusini modal ichida ushlab turadi;
 *  - modal ochiq paytda orqa sahifa scroll bo'lishini to'xtatadi;
 *  - modal yopilgach fokusni uni ochgan elementga qaytaradi.
 * Ochilganda fokus inputga emas, oynaning o'ziga qo'yiladi — aks holda mobil
 * klaviatura o'z-o'zidan ochilib ketardi.
 */

const FOCUSABLE =
  'a[href], button:not([disabled]), input:not([disabled]):not([type="hidden"]), select:not([disabled]), textarea:not([disabled]), [tabindex]:not([tabindex="-1"])';

function openDialogs(): HTMLElement[] {
  return Array.from(document.querySelectorAll<HTMLElement>('[aria-modal="true"]'));
}

export function DialogA11y() {
  useEffect(() => {
    let top: HTMLElement | null = null;
    let returnFocus: HTMLElement | null = null;
    let savedOverflow = "";

    const sync = () => {
      const dialogs = openDialogs();
      const next = dialogs[dialogs.length - 1] ?? null;
      if (next === top) return;

      if (!top && next) {
        returnFocus = document.activeElement as HTMLElement | null;
        savedOverflow = document.body.style.overflow;
        document.body.style.overflow = "hidden";
      }
      if (top && !next) {
        document.body.style.overflow = savedOverflow;
        if (returnFocus?.isConnected) returnFocus.focus({ preventScroll: true });
        returnFocus = null;
      }
      top = next;
      if (next && !next.contains(document.activeElement)) {
        if (!next.hasAttribute("tabindex")) next.setAttribute("tabindex", "-1");
        next.style.outline = "none";
        next.focus({ preventScroll: true });
      }
    };

    const onKeyDown = (e: KeyboardEvent) => {
      if (!top) return;
      if (e.key === "Escape") {
        const close = top.querySelector<HTMLElement>("[data-dialog-close]:not([disabled])");
        if (close) {
          e.preventDefault();
          close.click();
        }
        return;
      }
      if (e.key === "Tab") {
        const items = Array.from(top.querySelectorAll<HTMLElement>(FOCUSABLE)).filter(
          (el) => el.offsetParent !== null
        );
        if (items.length === 0) {
          e.preventDefault();
          return;
        }
        const first = items[0];
        const last = items[items.length - 1];
        const active = document.activeElement;
        if (e.shiftKey && (active === first || active === top)) {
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
      if (top) document.body.style.overflow = savedOverflow;
    };
  }, []);

  return null;
}

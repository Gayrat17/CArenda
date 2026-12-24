"use client";

import { useEffect } from "react";
import { applyLook } from "@/lib/theme";
import { useTelegramFullscreen } from "@/lib/useTelegramFullscreen";

/**
 * Ilovaning Telegram oynasi: ochilish, fullscreen, tepa panel va ranglar.
 *
 * Telefonda ilova fullscreen'da ochiladi. Telegram sarlavhasi yo'qoladi, faqat ✕ va •••
 * tugmalari qoladi; ularning orasida shu komponentning "CARENDA" paneli turadi. Panel
 * balandligi va kontentning tepa bo'shlig'i bitta o'lchamdan olinadi: --safe-top (globals.css).
 * Fullscreen bo'lmasa (kompyuter, eski versiya, rad javobi) ilova oddiy oynada qoladi.
 *
 * Ilova yorug' yoki qorong'i ko'rinishni Telegram mavzusidan oladi (lib/theme.ts) va mavzu
 * almashsa, darhol ergashadi. Telegram sarlavhasi, foni va pastki paneliga sahifaning o'z
 * rangi beriladi, aks holda ular bilan ilova orasida keskin "tikuv" ko'rinadi.
 */

interface TelegramChromeApi {
  setHeaderColor?: (color: string) => void;
  setBackgroundColor?: (color: string) => void;
  setBottomBarColor?: (color: string) => void;
  isVersionAtLeast?: (version: string) => boolean;
}

const pageColour = () => getComputedStyle(document.documentElement).getPropertyValue("--page").trim();

function call(tg: TelegramChromeApi, minVersion: string, fn: (() => void) | undefined) {
  if (!fn) return;
  if (typeof tg.isVersionAtLeast === "function" && !tg.isVersionAtLeast(minVersion)) return;
  try {
    fn();
  } catch {
    // eski mijozlar bu metodni qo'llab-quvvatlamaydi
  }
}

export function TelegramChrome() {
  const isFullscreen = useTelegramFullscreen();

  useEffect(() => {
    const tg = window.Telegram?.WebApp;
    if (!tg) return;
    tg.ready?.();
    tg.expand?.();
    const isPhone = tg.platform === "ios" || tg.platform === "android";
    if (isPhone && tg.isVersionAtLeast?.("8.0") && !tg.isFullscreen) {
      try {
        tg.requestFullscreen?.();
      } catch {
        // ilova oddiy rejimda ishlayveradi
      }
    }
  }, []);

  useEffect(() => {
    const paint = () => {
      applyLook();
      const tg = (window as unknown as { Telegram?: { WebApp?: TelegramChromeApi } }).Telegram?.WebApp;
      if (!tg) return;
      const page = pageColour();
      call(tg, "6.1", tg.setHeaderColor && (() => tg.setHeaderColor!(page)));
      call(tg, "6.1", tg.setBackgroundColor && (() => tg.setBackgroundColor!(page)));
      call(tg, "7.10", tg.setBottomBarColor && (() => tg.setBottomBarColor!(page)));
    };
    paint();
    const tg = window.Telegram?.WebApp;
    tg?.onEvent?.("themeChanged", paint);
    return () => tg?.offEvent?.("themeChanged", paint);
  }, []);

  if (!isFullscreen) return null;

  // Oyna va xabarlardan ham ustda turadi: ✕ va ••• ostida hech qachon kontent ko'rinmaydi.
  return (
    <div className="fixed inset-x-0 top-0 z-[90] h-[var(--safe-top)] pt-[var(--tg-safe-area-inset-top,0px)] flex items-center justify-center overflow-hidden select-none bg-page">
      <span className="text-sm font-bold uppercase tracking-wider text-brand-ink">Carenda</span>
    </div>
  );
}

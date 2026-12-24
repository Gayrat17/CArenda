"use client";

import { useEffect } from "react";
import { usePathname } from "next/navigation";
import { useTelegramFullscreen } from "@/lib/useTelegramFullscreen";

/**
 * Ilovaning Telegram oynasi: ochilish, fullscreen, tepa panel va ranglar.
 *
 * Telefonda ilova fullscreen'da ochiladi. Telegram sarlavhasi yo'qoladi, faqat ✕ va •••
 * tugmalari qoladi; ularning orasida shu komponentning "CARENDA" paneli turadi. Panel
 * balandligi va kontentning tepa bo'shlig'i bitta o'lchamdan olinadi: --safe-top (globals.css).
 * Fullscreen bo'lmasa (kompyuter, eski versiya, rad javobi) ilova oddiy oynada qoladi.
 *
 * Sarlavha, fon va pastki panel ranglari ilova sahifasiga moslanadi.
 * Ilova hozircha faqat yorug' mavzuda chizilgan. Ranglar berilmasa, Telegram
 * tungi rejimida sarlavha qora, ilova esa oq bo'lib, keskin "tikuv" ko'rinadi.
 * Superadmin paneli qorong'i, shuning uchun unga qorong'i ranglar beriladi.
 */

interface TelegramChromeApi {
  setHeaderColor?: (color: string) => void;
  setBackgroundColor?: (color: string) => void;
  setBottomBarColor?: (color: string) => void;
  isVersionAtLeast?: (version: string) => boolean;
}

const LIGHT = { header: "#f8fafc", background: "#f8fafc", bottomBar: "#ffffff" };
const DARK = { header: "#020617", background: "#020617", bottomBar: "#0f172a" };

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
  const pathname = usePathname();
  const isFullscreen = useTelegramFullscreen();
  const isDark = Boolean(pathname?.startsWith("/superadmin"));
  const colors = isDark ? DARK : LIGHT;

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
    const tg = (window as unknown as { Telegram?: { WebApp?: TelegramChromeApi } }).Telegram?.WebApp;
    if (!tg) return;
    call(tg, "6.1", tg.setHeaderColor && (() => tg.setHeaderColor!(colors.header)));
    call(tg, "6.1", tg.setBackgroundColor && (() => tg.setBackgroundColor!(colors.background)));
    call(tg, "7.10", tg.setBottomBarColor && (() => tg.setBottomBarColor!(colors.bottomBar)));
  }, [colors]);

  if (!isFullscreen) return null;

  // Oynalardan (z-[60]) ham ustda turadi: ✕ va ••• ostida hech qachon kontent ko'rinmaydi.
  return (
    <div
      className="fixed inset-x-0 top-0 z-[70] h-[var(--safe-top)] pt-[var(--tg-safe-area-inset-top,0px)] flex items-center justify-center overflow-hidden select-none"
      style={{ backgroundColor: colors.background }}
    >
      <span
        className={`text-sm font-bold uppercase tracking-wider ${isDark ? "text-white" : "text-blue-600"}`}
      >
        Carenda
      </span>
    </div>
  );
}

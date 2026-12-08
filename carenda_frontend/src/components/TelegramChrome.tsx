"use client";

import { useEffect } from "react";
import { usePathname } from "next/navigation";

/**
 * Telegram sarlavhasi, fon va pastki panel ranglarini ilova sahifasiga moslaydi.
 *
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

  useEffect(() => {
    const tg = (window as unknown as { Telegram?: { WebApp?: TelegramChromeApi } }).Telegram?.WebApp;
    if (!tg) return;
    const c = pathname?.startsWith("/superadmin") ? DARK : LIGHT;
    call(tg, "6.1", tg.setHeaderColor && (() => tg.setHeaderColor!(c.header)));
    call(tg, "6.1", tg.setBackgroundColor && (() => tg.setBackgroundColor!(c.background)));
    call(tg, "7.10", tg.setBottomBarColor && (() => tg.setBottomBarColor!(c.bottomBar)));
  }, [pathname]);

  return null;
}

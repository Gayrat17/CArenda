"use client";

import React, { useState } from "react";
import { Check, Copy, Share2 } from "lucide-react";
import { prepareInvitation } from "@/lib/api";
import { notify } from "@/lib/notify";

interface InviteLinkCardProps {
  inviteLink: string;
  title: string;
  description: string;
}

const SHARE_TEXT = "Carenda botida menga bog'lanish uchun havolani oching va «Start» tugmasini bosing.";

type WebApp = NonNullable<NonNullable<Window["Telegram"]>["WebApp"]>;

/** Shares the link as the user's own text: works everywhere, but iMe replaces t.me links in it. */
function shareAsText(inviteLink: string) {
  const url = `https://t.me/share/url?url=${encodeURIComponent(inviteLink)}&text=${encodeURIComponent(SHARE_TEXT)}`;
  const tg = window.Telegram?.WebApp;
  if (typeof tg?.openTelegramLink === "function") {
    try {
      tg.openTelegramLink(url);
      return;
    } catch {
      // eski klientlarda oddiy oynada ochiladi
    }
  }
  window.open(url, "_blank", "noopener,noreferrer");
}

/** Shares an invitation written by the bot, which no client can change. */
function shareFromBot(tg: WebApp, messageId: string, onUnsupported: () => void) {
  const onFailed = (event?: { error?: string }) => {
    stopListening();
    if (event?.error !== "USER_DECLINED") onUnsupported();
  };
  const stopListening = () => tg.offEvent?.("shareMessageFailed", onFailed);
  tg.onEvent?.("shareMessageFailed", onFailed);
  try {
    tg.shareMessage?.(messageId, (sent) => {
      if (sent) stopListening();
    });
  } catch {
    onFailed();
  }
}

export function InviteLinkCard({ inviteLink, title, description }: InviteLinkCardProps) {
  const [copied, setCopied] = useState(false);
  const [preparing, setPreparing] = useState(false);

  const handleCopy = async () => {
    try {
      await navigator.clipboard.writeText(inviteLink);
      setCopied(true);
      setTimeout(() => setCopied(false), 2000);
    } catch {
      notify("Nusxalab bo'lmadi. Havolani bosib turib nusxalang.", "error");
    }
  };

  const handleShare = async () => {
    const tg = window.Telegram?.WebApp;
    if (tg?.shareMessage && tg.isVersionAtLeast?.("8.0")) {
      setPreparing(true);
      try {
        const { prepared_message_id } = await prepareInvitation();
        shareFromBot(tg, prepared_message_id, () => shareAsText(inviteLink));
        return;
      } catch (err) {
        console.warn("Taklif xabari tayyorlanmadi, havola matn sifatida ulashiladi:", err);
      } finally {
        setPreparing(false);
      }
    }
    shareAsText(inviteLink);
  };

  return (
    <div className="bg-blue-50 border border-blue-200 px-4 py-3 rounded-2xl shadow-xs space-y-2">
      <span className="block text-xs font-bold text-blue-900 uppercase tracking-wide">
        {title}
      </span>
      <div className="bg-white px-3.5 py-2.5 rounded-xl border border-blue-200">
        <span className="block break-all select-all font-mono font-bold text-xs text-blue-700">
          {inviteLink}
        </span>
      </div>
      <div className="grid grid-cols-2 gap-2">
        <button
          type="button"
          onClick={handleCopy}
          className="flex items-center justify-center gap-1.5 text-xs font-semibold px-2.5 py-2 bg-blue-600 hover:bg-blue-700 text-white rounded-lg transition active:scale-95 cursor-pointer"
        >
          {copied ? <Check className="w-3.5 h-3.5 text-emerald-300" /> : <Copy className="w-3.5 h-3.5" />}
          <span>{copied ? "Nusxalandi" : "Nusxalash"}</span>
        </button>
        <button
          type="button"
          onClick={handleShare}
          disabled={preparing}
          className="flex items-center justify-center gap-1.5 text-xs font-semibold px-2.5 py-2 bg-white hover:bg-blue-100 text-blue-700 border border-blue-200 rounded-lg transition active:scale-95 disabled:opacity-50 cursor-pointer"
        >
          <Share2 className="w-3.5 h-3.5" />
          <span>Ulashish</span>
        </button>
      </div>
      <p className="text-[12px] text-blue-700 leading-relaxed">{description}</p>
    </div>
  );
}

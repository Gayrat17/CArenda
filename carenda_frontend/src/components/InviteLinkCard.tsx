"use client";

import React, { useState } from "react";
import { Copy, Share2 } from "lucide-react";
import { prepareInvitation } from "@/lib/api";
import { useCopy } from "@/lib/useCopy";
import { Button } from "@/components/ui/Button";

interface InviteLinkCardProps {
  inviteLink: string;
  title?: string;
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

/** The arendator's invite link with its two actions. Its container is up to the page. */
export function InviteLinkCard({ inviteLink, title, description }: InviteLinkCardProps) {
  const { copied, copy } = useCopy();
  const [preparing, setPreparing] = useState(false);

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
    <div>
      {title && <h3 className="font-semibold">{title}</h3>}
      <p className={title ? "mt-0.5 text-sm text-mute" : "text-sm text-mute"}>{description}</p>
      <p className="my-3 rounded-control bg-soft px-3.5 py-3 text-sm font-semibold break-all text-brand-ink select-all">
        {inviteLink}
      </p>
      <div className="grid grid-cols-2 gap-2">
        <Button icon={Copy} state={copied ? "done" : undefined} doneLabel="Nusxalandi" onClick={() => copy(inviteLink)}>
          Nusxalash
        </Button>
        <Button look="main" icon={Share2} state={preparing ? "busy" : undefined} onClick={handleShare}>
          Ulashish
        </Button>
      </div>
    </div>
  );
}

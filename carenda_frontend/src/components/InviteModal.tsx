"use client";

import React, { useEffect, useState } from "react";
import Image from "next/image";
import { Loader2, UserPlus, X } from "lucide-react";
import { getInviteQr } from "@/lib/api";
import { InviteLinkCard } from "@/components/InviteLinkCard";
import { InviteQr } from "@/types/fleet";

interface InviteModalProps {
  inviteLink: string;
  onClose: () => void;
}

export function InviteModal({ inviteLink, onClose }: InviteModalProps) {
  const [invite, setInvite] = useState<InviteQr | null>(null);
  const [qrFailed, setQrFailed] = useState(false);

  useEffect(() => {
    getInviteQr()
      .then(setInvite)
      .catch(() => setQrFailed(true));
  }, []);

  return (
    <div role="dialog" aria-modal="true" className="fixed inset-0 z-[60] flex items-end sm:items-center justify-center bg-black/50 backdrop-blur-xs p-0 sm:p-4">
      <div className="w-full max-w-md bg-white rounded-t-3xl sm:rounded-2xl shadow-xl max-h-full overflow-y-auto pb-[var(--safe-bottom)] sm:pb-0 animate-in fade-in slide-in-from-bottom duration-200">
        <div className="flex items-center justify-between px-5 py-4 border-b border-slate-100">
          <div className="flex items-center gap-2">
            <div className="p-2 bg-blue-100 text-blue-700 rounded-full">
              <UserPlus className="w-5 h-5" />
            </div>
            <h3 className="font-semibold text-slate-900 text-base">Ijarachi taklif qilish</h3>
          </div>
          <button
            data-dialog-close
            type="button"
            aria-label="Yopish"
            onClick={onClose}
            className="p-2 text-slate-400 hover:text-slate-600 rounded-full hover:bg-slate-100"
          >
            <X className="w-5 h-5" />
          </button>
        </div>

        <div className="p-5 space-y-4">
          {/* Fixed size, so nothing moves when the picture arrives */}
          <div className="w-56 h-56 mx-auto p-2 bg-white border border-slate-200 rounded-2xl flex items-center justify-center">
            {invite ? (
              <Image
                src={invite.qr}
                alt="Taklif havolasining QR kodi"
                width={208}
                height={208}
                unoptimized
                className="w-full h-full object-contain"
              />
            ) : qrFailed ? (
              <p className="text-xs text-slate-500 text-center">QR kodni yuklab bo&apos;lmadi.</p>
            ) : (
              <Loader2 className="w-6 h-6 text-blue-600 animate-spin" aria-hidden="true" />
            )}
          </div>

          {/* The link in the QR answer is the current one: it may have been renewed in the bot */}
          <InviteLinkCard
            inviteLink={invite?.invite_link || inviteLink}
            title="Taklif havolasi"
            description="Ijarachi QR kodni skanerlab yoki havolani ochib, telefon raqamini yuborsa, sizga bog'lanadi."
          />
        </div>
      </div>
    </div>
  );
}

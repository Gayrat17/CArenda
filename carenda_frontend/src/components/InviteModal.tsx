"use client";

import React, { useEffect, useState } from "react";
import Image from "next/image";
import { getInviteQr } from "@/lib/api";
import { InviteLinkCard } from "@/components/InviteLinkCard";
import { Sheet } from "@/components/ui/Sheet";
import { Skeleton } from "@/components/ui/Skeleton";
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
    <Sheet title="Ijarachi taklif qilish" onClose={onClose}>
      {/* Fixed size, so nothing moves when the picture arrives */}
      <div className="mx-auto mt-1 mb-4 size-56">
        {invite ? (
          // White in both looks: cameras read a dark code on a light background best
          <Image
            src={invite.qr}
            alt="Taklif havolasining QR kodi"
            width={224}
            height={224}
            unoptimized
            className="size-full animate-fade rounded-card border border-line bg-white object-contain p-2"
          />
        ) : qrFailed ? (
          <p className="grid size-full place-items-center rounded-card bg-soft p-4 text-center text-sm text-mute">
            QR kodni yuklab bo&apos;lmadi.
          </p>
        ) : (
          <Skeleton className="size-full" />
        )}
      </div>

      {/* The link in the QR answer is the current one: it may have been renewed in the bot */}
      <InviteLinkCard
        inviteLink={invite?.invite_link || inviteLink}
        description="Ijarachi QR kodni skanerlab yoki havolani ochib, telefon raqamini yuborsa, sizga bog'lanadi."
      />
    </Sheet>
  );
}

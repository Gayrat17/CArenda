import React from "react";
import { InviteLinkCard } from "@/components/InviteLinkCard";

/** For a renter who is not connected: the link to send them. */
export function RenterInvite({ inviteLink, hasContract }: { inviteLink: string; hasContract: boolean }) {
  const match = hasContract
    ? "shartnomadagi bilan bir xil bo'lsa, shartnoma unga ulanadi"
    : "shu raqam bilan bir xil bo'lsa, u sizga bog'lanadi";

  return (
    <div className="on-soft mt-3 rounded-control bg-soft p-3.5">
      <InviteLinkCard
        inviteLink={inviteLink}
        title="Ijarachi Telegramga ulanmagan"
        description={`Unga taklif havolasini yuboring. Havolani ochgan ijarachining raqami ${match}. Avval siz uzgan ijarachining so'rovini botda yoki «Ijarachilar» bo'limida tasdiqlaysiz.`}
      />
    </div>
  );
}

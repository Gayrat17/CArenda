"use client";

import React, { useState } from "react";
import { unlinkDriverTelegram } from "@/lib/api";
import { Button } from "@/components/ui/Button";
import { ConfirmSheet } from "@/components/ui/ConfirmSheet";
import { Presence } from "@/components/ui/Presence";
import { notify } from "@/lib/notify";
import { useAction } from "@/lib/useAction";

interface UnlinkRenterProps {
  driverId: number;
  /** A renter without a contract has none to be unlinked from. */
  hasContract?: boolean;
  onDone: () => void;
}

/** The "Telegramga ulangan" line of a renter, with the way to unlink them. */
export function UnlinkRenter({ driverId, hasContract = true, onDone }: UnlinkRenterProps) {
  const [open, setOpen] = useState(false);
  const { run, busy, error, setError } = useAction<"unlink">();

  const handleUnlink = () =>
    void run("unlink", {
      request: () => unlinkDriverTelegram(driverId),
      onDone: (res) => {
        setOpen(false);
        notify(res.detail || "Telegram bog'lanishi uzildi.", "success");
        onDone();
      },
      fallback: "Telegramdan uzishda xatolik yuz berdi.",
    });

  return (
    <div className="flex items-center justify-between gap-2">
      <p className="text-sm">Telegramga ulangan</p>
      <Button
        look="danger"
        size="s"
        onClick={() => {
          setError(null);
          setOpen(true);
        }}
      >
        Uzish
      </Button>

      <Presence>
        {open && (
          <ConfirmSheet
            look="danger"
            title="Telegramdan uzilsinmi?"
            text={`Ijarachining Telegram akkaunti ${
              hasContract ? "shartnomadan " : ""
            }uziladi. Qayta ulash uchun unga taklif havolasini yuborasiz va so'rovini botda yoki «Ijarachilar» bo'limida tasdiqlaysiz.`}
            confirmLabel="Uzish"
            busy={busy}
            error={error}
            onConfirm={handleUnlink}
            onClose={() => setOpen(false)}
          />
        )}
      </Presence>
    </div>
  );
}

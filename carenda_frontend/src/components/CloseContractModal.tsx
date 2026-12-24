"use client";

import React, { useState } from "react";
import { closeContract } from "@/lib/api";
import { notify } from "@/lib/notify";
import { useAction } from "@/lib/useAction";
import { ConfirmSheet } from "@/components/ui/ConfirmSheet";
import { Field, Textarea } from "@/components/ui/Field";

interface CloseContractModalProps {
  contractId: number;
  carName: string;
  driverName: string;
  onClose: () => void;
  onSuccess: () => void;
}

export function CloseContractModal({
  contractId,
  carName,
  driverName,
  onClose,
  onSuccess,
}: CloseContractModalProps) {
  const [closeNote, setCloseNote] = useState("");
  const { run, busy, error } = useAction<"close">();

  const handleClose = () =>
    void run("close", {
      request: () => closeContract(contractId, { close_note: closeNote.trim() }),
      onDone: () => {
        onSuccess();
        onClose();
        notify("Shartnoma yopildi", "success", carName);
      },
      fallback: "Shartnomani yopishda xatolik yuz berdi.",
    });

  return (
    <ConfirmSheet
      look="danger"
      title="Shartnoma yopilsinmi?"
      text={`${carName} bo'sh holatga qaytadi, ${driverName}ning qolgan to'lovlari bekor qilinadi. Buni qaytarib bo'lmaydi.`}
      confirmLabel="Ha, yopish"
      busy={busy}
      error={error}
      onConfirm={handleClose}
      onClose={onClose}
    >
      <Field label="Sababi yoki izoh (ixtiyoriy)">
        <Textarea
          rows={2}
          value={closeNote}
          onChange={(e) => setCloseNote(e.target.value)}
          placeholder="Masalan: mashina muddatidan oldin qaytarildi"
        />
      </Field>
    </ConfirmSheet>
  );
}

"use client";

import React, { useState } from "react";
import { closeContract } from "@/lib/api";
import { notify } from "@/lib/notify";
import { useAction } from "@/lib/useAction";
import { Contract } from "@/types/fleet";
import { isOpen } from "@/components/PaymentSchedule";
import { ConfirmSheet } from "@/components/ui/ConfirmSheet";
import { Field, Textarea } from "@/components/ui/Field";
import { formatUSD, sumMoney } from "@/lib/utils";

interface CloseContractModalProps {
  contract: Contract;
  carName: string;
  onClose: () => void;
  onSuccess: () => void;
}

/** Ends a contract: finishes one that is paid in full, closes another before its time. */
export function CloseContractModal({ contract, carName, onClose, onSuccess }: CloseContractModalProps) {
  const [closeNote, setCloseNote] = useState("");
  const { run, busy, error } = useAction<"close">();
  const owed = contract.payments.filter(isOpen);
  const finished = owed.length === 0;

  const handleClose = () =>
    void run("close", {
      request: () => closeContract(contract.id, { close_note: closeNote.trim() }),
      onDone: () => {
        onSuccess();
        onClose();
        notify(finished ? "Shartnoma yakunlandi" : "Shartnoma yopildi", "success", carName);
      },
      fallback: "Shartnomani yopishda xatolik yuz berdi.",
    });

  return (
    <ConfirmSheet
      look={finished ? "main" : "danger"}
      title={finished ? "Shartnoma yakunlansinmi?" : "Shartnoma yopilsinmi?"}
      text={
        finished ? (
          <>
            <span className="capitalize">{contract.driver_name}</span> hamma oyni to&apos;lagan. Shartnoma
            «Yopilgan»lar ro&apos;yxatiga o&apos;tadi, {carName} esa bo&apos;sh deb belgilanadi.
          </>
        ) : (
          <>
            <span className="capitalize">{contract.driver_name}</span> hali to&apos;lamagan{" "}
            <b className="num text-debt">{formatUSD(sumMoney(owed.map((p) => p.remaining_amount)))}</b> ({owed.length}{" "}
            oy) bekor qilinadi, {carName} bo&apos;sh deb belgilanadi. Buni qaytarib bo&apos;lmaydi.
          </>
        )
      }
      confirmLabel={finished ? "Yakunlash" : "Ha, yopish"}
      busy={busy}
      error={error}
      onConfirm={handleClose}
      onClose={onClose}
    >
      <Field label={finished ? "Izoh (ixtiyoriy)" : "Sababi yoki izoh (ixtiyoriy)"}>
        <Textarea
          rows={2}
          value={closeNote}
          onChange={(e) => setCloseNote(e.target.value)}
          placeholder={
            finished ? "Masalan: mashina ijarachiga o'tdi" : "Masalan: mashina muddatidan oldin qaytarildi"
          }
        />
      </Field>
    </ConfirmSheet>
  );
}

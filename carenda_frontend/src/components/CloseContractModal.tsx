"use client";

import React, { useState } from "react";
import { closeContract } from "@/lib/api";
import { notify } from "@/lib/notify";
import { useAction } from "@/lib/useAction";
import { Contract } from "@/types/fleet";
import { isOpen } from "@/components/PaymentSchedule";
import { Choices } from "@/components/ui/Choices";
import { ConfirmSheet } from "@/components/ui/ConfirmSheet";
import { Field, Textarea } from "@/components/ui/Field";
import { formatUSD, sumMoney } from "@/lib/utils";

interface CloseContractModalProps {
  contract: Contract;
  carName: string;
  onClose: () => void;
  /** `carGone`: the car is the renter's now and not in the list any more. */
  onSuccess: (carGone: boolean) => void;
}

/** Ends a contract: finishes one that is paid in full, closes another before its time. */
export function CloseContractModal({ contract, carName, onClose, onSuccess }: CloseContractModalProps) {
  const [closeNote, setCloseNote] = useState("");
  // Who has the car after a contract that is paid in full: true is the renter
  const [transferred, setTransferred] = useState<boolean | null>(null);
  const { run, busy, error, setError } = useAction<"close">();
  const owed = contract.payments.filter(isOpen);
  const finished = owed.length === 0;

  const handleClose = () => {
    if (finished && transferred === null) {
      setError("Mashina kimda qolishini tanlang.");
      return;
    }
    const carGone = finished && transferred === true;
    void run("close", {
      request: () =>
        closeContract(contract.id, {
          close_note: closeNote.trim(),
          car_transferred: finished ? carGone : undefined,
        }),
      onDone: () => {
        onSuccess(carGone);
        onClose();
        notify(
          finished ? "Shartnoma yakunlandi" : "Shartnoma yopildi",
          "success",
          carGone ? `${carName} ijarachiga o'tdi` : carName
        );
      },
      fallback: "Shartnomani yopishda xatolik yuz berdi.",
    });
  };

  return (
    <ConfirmSheet
      look={finished ? "main" : "danger"}
      title={finished ? "Shartnoma yakunlansinmi?" : "Shartnoma yopilsinmi?"}
      text={
        finished ? (
          <>
            <span className="capitalize">{contract.driver_name}</span> hamma oyni to&apos;lagan. Shartnoma
            «Yopilgan»lar ro&apos;yxatiga o&apos;tadi.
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
      {finished && (
        <Choices
          legend="Mashina kimda qoladi?"
          value={transferred}
          onChange={(value) => {
            setTransferred(value);
            setError(null);
          }}
          choices={[
            {
              value: true,
              label: "Ijarachiga o'tdi",
              hint: "Mashina ro'yxatingizdan chiqadi, shartnoma tarixi saqlanadi.",
            },
            {
              value: false,
              label: "Menda qoladi",
              hint: "Mashina bo'sh deb belgilanadi, uni yana ijaraga bera olasiz.",
            },
          ]}
        />
      )}
      <Field label={finished ? "Izoh (ixtiyoriy)" : "Sababi yoki izoh (ixtiyoriy)"}>
        <Textarea
          rows={2}
          value={closeNote}
          onChange={(e) => setCloseNote(e.target.value)}
          placeholder={
            finished ? "Masalan: hujjatlar rasmiylashtirildi" : "Masalan: mashina muddatidan oldin qaytarildi"
          }
        />
      </Field>
    </ConfirmSheet>
  );
}

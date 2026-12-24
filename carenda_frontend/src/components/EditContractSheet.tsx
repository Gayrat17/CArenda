"use client";

import React, { useState } from "react";
import { updateContract } from "@/lib/api";
import { notify } from "@/lib/notify";
import { useAction } from "@/lib/useAction";
import { formatPercent, moneyField } from "@/lib/utils";
import { Contract } from "@/types/fleet";
import { RentLine } from "@/components/RentLine";
import { readTerms, TermsFields, TermsTotals, type TermsDraft } from "@/components/TermsFields";
import { Button } from "@/components/ui/Button";
import { Notice } from "@/components/ui/Notice";
import { Sheet } from "@/components/ui/Sheet";

const draftOf = (contract: Contract): TermsDraft => ({
  carPrice: moneyField(contract.car_price),
  initialPayment: moneyField(contract.initial_payment),
  annualPercent: formatPercent(contract.annual_percent),
  monthsCount: contract.months_count,
  startDate: contract.start_date,
  paymentDay: String(contract.payment_day),
});

interface EditContractSheetProps {
  contract: Contract;
  onClose: () => void;
  /** Reloads the window behind and its page. */
  onSaved: () => Promise<void>;
}

/** Corrects the terms of a contract that has not taken a monthly payment yet. */
export function EditContractSheet({ contract, onClose, onSaved }: EditContractSheetProps) {
  const [saved] = useState(() => draftOf(contract));
  const [draft, setDraft] = useState(saved);
  const { run, stateOf, busy, error, setError } = useAction<"save">();

  const changed = (Object.keys(saved) as (keyof TermsDraft)[]).some((name) => draft[name] !== saved[name]);
  const hasPostponed = contract.payments.some((p) => p.is_postponed);

  const handleSubmit = (e: React.FormEvent) => {
    e.preventDefault();
    if (!changed) {
      onClose();
      return;
    }
    const { terms, error: termsError } = readTerms(draft);
    if (!terms) {
      setError(termsError);
      return;
    }
    void run("save", {
      request: async () => {
        await updateContract(contract.id, terms);
        await onSaved();
      },
      onDone: () => {
        onClose();
        notify("Shartnoma tuzatildi", "success", "To'lovlar jadvali qaytadan tuzildi.");
      },
      fallback: "Shartnomani saqlashda xatolik yuz berdi.",
    });
  };

  return (
    <Sheet
      title="Shartlarni tuzatish"
      subtitle={<RentLine renter={contract.driver_name} car={contract.car_name} plate={contract.plate_number} />}
      busy={busy}
      guarded={changed}
      onClose={onClose}
      onSubmit={handleSubmit}
      footer={
        <>
          {error && (
            <Notice tone="debt" className="mb-2.5">
              {error}
            </Notice>
          )}
          <div className="grid grid-cols-2 gap-2">
            <Button size="l" disabled={busy} onClick={onClose}>
              Bekor qilish
            </Button>
            <Button type="submit" look="main" size="l" state={stateOf("save")} doneLabel="Saqlandi">
              Saqlash
            </Button>
          </div>
        </>
      }
    >
      <TermsFields
        draft={draft}
        onChange={(change) => {
          setError(null);
          setDraft((prev) => ({ ...prev, ...change }));
        }}
      />
      <div className="mt-4 rounded-control bg-soft p-3.5">
        <TermsTotals draft={draft} />
      </div>
      {changed && (
        <Notice tone="warn" className="mt-3">
          To&apos;lovlar jadvali yangi shartlar bo&apos;yicha qaytadan tuziladi.
          {hasPostponed && " Surilgan muddat bekor bo'ladi."}
        </Notice>
      )}
    </Sheet>
  );
}

"use client";

import React, { useState } from "react";
import { Pencil, Trash2 } from "lucide-react";
import { deleteContract } from "@/lib/api";
import { notify } from "@/lib/notify";
import { useAction } from "@/lib/useAction";
import { formatUSD } from "@/lib/utils";
import { Contract } from "@/types/fleet";
import { EditContractSheet } from "@/components/EditContractSheet";
import { isOpen } from "@/components/PaymentSchedule";
import { Button } from "@/components/ui/Button";
import { ConfirmSheet } from "@/components/ui/ConfirmSheet";
import { Presence } from "@/components/ui/Presence";

interface ContractActionsProps {
  /** Null once the contract is gone; its window then still has a moment to close. */
  contract: Contract | null;
  onCloseContract: () => void;
  /** Reloads the window and the page behind it. */
  onChanged: () => Promise<void>;
}

/** What can be done with a running contract as a whole, at the bottom of its window. */
export function ContractActions({ contract, onCloseContract, onChanged }: ContractActionsProps) {
  const [openWindow, setOpenWindow] = useState<"edit" | "delete" | null>(null);
  const { run, busy, error, setError } = useAction<"delete">();

  // One that is paid in full is finished with the button at the top
  const isRunning = contract !== null && contract.payments.some(isOpen);
  const isUnpaid = isRunning && contract.payments.every((p) => parseFloat(p.paid_amount) === 0);
  const close = () => setOpenWindow(null);

  const handleDelete = (id: number, carName: string) =>
    void run("delete", {
      request: () => deleteContract(id),
      onDone: () => {
        close();
        notify("Shartnoma o'chirildi", "success", carName);
        void onChanged();
      },
      fallback: "Shartnomani o'chirishda xatolik yuz berdi.",
    });

  return (
    <>
      {isUnpaid && (
        <section className="on-soft mt-5 rounded-control bg-soft p-3.5">
          <h3 className="font-semibold">Xato tuzilganmi?</h3>
          <p className="mt-0.5 text-sm leading-snug text-mute">
            Birinchi oylik to&apos;lov tushguncha shartlarni tuzatish yoki shartnomani o&apos;chirish mumkin.
          </p>
          <div className="mt-3 grid grid-cols-2 gap-2">
            <Button icon={Pencil} onClick={() => setOpenWindow("edit")}>
              Tuzatish
            </Button>
            <Button
              look="danger"
              icon={Trash2}
              onClick={() => {
                setError(null);
                setOpenWindow("delete");
              }}
            >
              O&apos;chirish
            </Button>
          </div>
        </section>
      )}

      {isRunning && (
        <Button look="danger" size="l" wide className="mt-5" onClick={onCloseContract}>
          Shartnomani yopish
        </Button>
      )}

      <Presence>
        {openWindow === "edit" && contract && (
          <EditContractSheet contract={contract} onClose={close} onSaved={onChanged} />
        )}
      </Presence>
      <Presence>
        {openWindow === "delete" && contract && (
          <ConfirmSheet
            look="danger"
            title="Shartnoma o'chirilsinmi?"
            text={
              <>
                <p>
                  <span className="capitalize">{contract.driver_name}</span> bilan tuzilgan shartnoma to&apos;lovlar
                  jadvali bilan butunlay o&apos;chadi. {contract.car_name} bo&apos;sh deb belgilanadi, ijarachi
                  ro&apos;yxatda qoladi.
                </p>
                {Number(contract.initial_payment) > 0 && (
                  <p className="mt-2">
                    Boshlang&apos;ich to&apos;lov (<b className="num text-ink">{formatUSD(contract.initial_payment)}</b>)
                    hisobotdan ham chiqadi.
                  </p>
                )}
                <p className="mt-2">Ijara haqiqatan boshlangan bo&apos;lsa, uni o&apos;chirmang, yoping.</p>
              </>
            }
            confirmLabel="Ha, o'chirish"
            busy={busy}
            error={error}
            onConfirm={() => handleDelete(contract.id, contract.car_name)}
            onClose={close}
          />
        )}
      </Presence>
    </>
  );
}

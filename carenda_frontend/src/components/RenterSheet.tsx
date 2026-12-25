"use client";

import React, { useState } from "react";
import { ChevronRight, Pencil, Trash2 } from "lucide-react";
import { deleteDriver } from "@/lib/api";
import { Driver, DriverContract } from "@/types/fleet";
import { ClosedBadge } from "@/components/ClosedBadge";
import { ClosedContractSheet } from "@/components/ClosedContractSheet";
import { RenterEditSheet } from "@/components/RenterEditSheet";
import { RenterInvite } from "@/components/RenterInvite";
import { RenterPhones } from "@/components/RenterPhones";
import { UnlinkRenter } from "@/components/UnlinkRenter";
import { Badge } from "@/components/ui/Badge";
import { Button } from "@/components/ui/Button";
import { ConfirmSheet } from "@/components/ui/ConfirmSheet";
import { Presence } from "@/components/ui/Presence";
import { Sheet } from "@/components/ui/Sheet";
import { notify } from "@/lib/notify";
import { useAction } from "@/lib/useAction";

interface RenterSheetProps {
  renter: Driver;
  inviteLink?: string | null;
  /** Opens the window of the car with a running contract. */
  onOpenCar: (carId: number) => void;
  /** Reloads the renters and everything else. */
  onChanged: () => Promise<unknown>;
  onClose: () => void;
}

export function RenterSheet({ renter, inviteLink, onOpenCar, onChanged, onClose }: RenterSheetProps) {
  const [editing, setEditing] = useState(false);
  const [deleting, setDeleting] = useState(false);
  const [closedId, setClosedId] = useState<number | null>(null);
  const { run, busy, error, setError } = useAction<"delete">();
  const hasActive = renter.contracts.some((c) => c.is_active);

  const handleDelete = () =>
    void run("delete", {
      request: () => deleteDriver(renter.id),
      onDone: () => {
        setDeleting(false);
        onClose();
        notify("Ijarachi o'chirildi", "success", renter.full_name);
        void onChanged();
      },
      fallback: "Ijarachini o'chirishda xatolik yuz berdi.",
    });

  const openContract = (contract: DriverContract) =>
    contract.is_active ? onOpenCar(contract.car_id) : setClosedId(contract.id);

  return (
    <>
      <Sheet
        tall
        title={<span className="block break-words capitalize">{renter.full_name}</span>}
        subtitle={renter.is_approved ? <Badge tone="paid">Ulangan</Badge> : <Badge>Ulanmagan</Badge>}
        onClose={onClose}
      >
        <div className="mt-2">
          <RenterPhones phone={renter.phone} secondPhone={renter.secondary_phone} />
        </div>
        <Button wide icon={Pencil} className="mt-2" onClick={() => setEditing(true)}>
          Tahrirlash
        </Button>

        <section className="mt-5">
          <h3 className="mb-2.5 font-semibold">Shartnomalar</h3>
          {renter.contracts.length === 0 ? (
            <p className="rounded-control bg-soft p-3.5 text-[15px] text-mute">Shartnomasi yo&apos;q</p>
          ) : (
            <ul className="on-soft divide-y divide-line rounded-control bg-soft px-3.5">
              {renter.contracts.map((contract) => (
                <li key={contract.id}>
                  <button
                    type="button"
                    onClick={() => openContract(contract)}
                    className="flex w-full cursor-pointer touch-manipulation items-center gap-2 py-3 text-left"
                  >
                    <span className="min-w-0 flex-1">
                      <span className="block font-semibold break-words">{contract.car_name}</span>
                      <span className="num block text-sm text-mute">{contract.plate_number}</span>
                    </span>
                    {contract.is_active ? (
                      <Badge tone="brand">Faol</Badge>
                    ) : (
                      <ClosedBadge transferredOn={contract.transferred_on} />
                    )}
                    <ChevronRight className="size-5 shrink-0 text-mute" aria-hidden="true" />
                  </button>
                </li>
              ))}
            </ul>
          )}
        </section>

        {renter.telegram_linked ? (
          <div className="on-soft mt-5 rounded-control bg-soft p-3.5">
            <UnlinkRenter driverId={renter.id} hasContract={hasActive} onDone={() => void onChanged()} />
          </div>
        ) : (
          inviteLink && (
            <div className="mt-5">
              <RenterInvite inviteLink={inviteLink} hasContract={hasActive} />
            </div>
          )
        )}

        {!renter.telegram_linked && renter.contracts.length === 0 && (
          <Button
            look="danger"
            size="l"
            wide
            icon={Trash2}
            className="mt-5"
            onClick={() => {
              setError(null);
              setDeleting(true);
            }}
          >
            Ijarachini o&apos;chirish
          </Button>
        )}
      </Sheet>

      {/* Windows opened from this one lie over it */}
      <Presence>
        {editing && <RenterEditSheet renter={renter} onSaved={onChanged} onClose={() => setEditing(false)} />}
      </Presence>
      <Presence>
        {deleting && (
          <ConfirmSheet
            look="danger"
            title="Ijarachi o'chirilsinmi?"
            text={`${renter.full_name} ro'yxatdan o'chiriladi. Shartnomasi yo'q, shuning uchun hisobotlarga ta'sir qilmaydi.`}
            confirmLabel="O'chirish"
            busy={busy}
            error={error}
            onConfirm={handleDelete}
            onClose={() => setDeleting(false)}
          />
        )}
      </Presence>
      <Presence>
        {closedId !== null && (
          <ClosedContractSheet
            contractId={closedId}
            onClose={() => setClosedId(null)}
            onChanged={() => void onChanged()}
          />
        )}
      </Presence>
    </>
  );
}

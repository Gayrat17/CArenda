"use client";

import React, { useCallback, useEffect, useRef, useState } from "react";
import { getContract, setCarTransferred } from "@/lib/api";
import { notify } from "@/lib/notify";
import { useAction } from "@/lib/useAction";
import { Contract } from "@/types/fleet";
import { ClosedBadge } from "@/components/ClosedBadge";
import { ContractTerms } from "@/components/ContractTerms";
import { PaymentHistory } from "@/components/PaymentHistory";
import { RenterPhones } from "@/components/RenterPhones";
import { ScheduleSection } from "@/components/ScheduleSection";
import { Button } from "@/components/ui/Button";
import { ConfirmSheet } from "@/components/ui/ConfirmSheet";
import { Fact, Facts } from "@/components/ui/Facts";
import { LoadError } from "@/components/ui/LoadError";
import { Presence } from "@/components/ui/Presence";
import { Sheet } from "@/components/ui/Sheet";
import { Loading, Skeleton } from "@/components/ui/Skeleton";
import { StaleNotice } from "@/components/ui/StaleNotice";
import { formatDate, formatUSD } from "@/lib/utils";

/** The payments of a closed contract cannot be changed. */
const nothingChanges = async () => {};

interface ClosedContractSheetProps {
  contractId: number;
  onClose: () => void;
  /** Reloads what is behind the window; `transferred`: the car has just been marked as the renter's. */
  onChanged: (transferred: boolean) => void;
}

/** A closed contract: to be read; only the mark of a car that went to the renter can be changed. */
export function ClosedContractSheet({ contractId, onClose, onChanged }: ClosedContractSheetProps) {
  const [contract, setContract] = useState<Contract | null>(null);
  const [loadError, setLoadError] = useState<unknown>(null);
  const [retrying, setRetrying] = useState(false);
  const lastLoad = useRef(0);
  const [asking, setAsking] = useState(false);
  const { run, busy, error, setError } = useAction<"transfer">();

  const load = useCallback((): Promise<void> => {
    const current = ++lastLoad.current;
    return getContract(contractId)
      .then((data) => {
        if (current !== lastLoad.current) return;
        setLoadError(null);
        setContract(data);
      })
      .catch((err: unknown) => {
        if (current === lastLoad.current) setLoadError(err);
      })
      .finally(() => setRetrying(false));
  }, [contractId]);

  useEffect(() => {
    load();
  }, [load]);

  const handleRetry = () => {
    setRetrying(true);
    void load();
  };

  const handleTransfer = () => {
    if (!contract) return;
    const transferred = !contract.transferred_on;
    void run("transfer", {
      request: () => setCarTransferred(contract.id, transferred),
      onDone: (changed) => {
        setContract(changed);
        setAsking(false);
        notify(transferred ? "Ijarachiga o'tgan deb belgilandi" : "Belgi olib tashlandi", "success", changed.car_name);
        onChanged(transferred);
      },
      fallback: "Belgini saqlashda xatolik yuz berdi.",
    });
  };

  const ask = () => {
    setError(null);
    setAsking(true);
  };

  return (
    <>
      <Sheet
        tall
        title={contract?.car_name || "Shartnoma"}
        subtitle={
          contract && (
            <span className="flex flex-wrap items-center gap-2">
              <span className="num">{contract.plate_number}</span>
              <ClosedBadge cancelledAmount={contract.cancelled_amount} transferredOn={contract.transferred_on} />
            </span>
          )
        }
        onClose={onClose}
      >
        {!contract && loadError !== null && <LoadError error={loadError} onRetry={handleRetry} busy={retrying} />}

        {!contract && loadError === null && (
          <Loading className="space-y-3 pt-3">
            <Skeleton className="h-28" small />
            <Skeleton className="h-24" small />
            <Skeleton className="h-64" small />
          </Loading>
        )}

        {contract && loadError !== null && <StaleNotice error={loadError} onRetry={handleRetry} busy={retrying} />}

        {contract && (
          <>
            <div className="mt-3 rounded-control bg-soft p-3.5">
              <Facts>
                <Fact label="Boshlangan">{formatDate(contract.start_date)}</Fact>
                <Fact label="Yopilgan">{contract.closed_at ? formatDate(contract.closed_at) : "—"}</Fact>
                {contract.transferred_on && (
                  <Fact label="Ijarachiga o'tgan">{formatDate(contract.transferred_on)}</Fact>
                )}
                {Number(contract.cancelled_amount) > 0 && (
                  <Fact label="Bekor qilingan qarz">{formatUSD(contract.cancelled_amount)}</Fact>
                )}
              </Facts>
              {contract.close_note && (
                <div className="mt-2.5 border-t border-line pt-2.5">
                  <p className="text-[15px] text-mute">Izoh</p>
                  <p className="mt-0.5 text-[15px] break-words whitespace-pre-wrap">{contract.close_note}</p>
                </div>
              )}
            </div>

            {contract.can_transfer_car && (
              <Button look="second" size="l" wide className="mt-3" onClick={ask}>
                Mashina ijarachiga o&apos;tdi
              </Button>
            )}
            {contract.transferred_on && (
              <Button look="ghost" size="l" wide className="mt-3" onClick={ask}>
                Belgini olib tashlash
              </Button>
            )}

            <section className="mt-5">
              <h3 className="mb-2.5 font-semibold">Ijarachi</h3>
              <RenterPhones
                name={contract.driver_name}
                phone={contract.driver_phone}
                secondPhone={contract.driver_secondary_phone}
              />
            </section>

            <ScheduleSection payments={contract.payments} />
            <PaymentHistory contractId={contract.id} history={contract.payment_history ?? []} onChanged={nothingChanges} />
            <ContractTerms contract={contract} />
          </>
        )}
      </Sheet>

      <Presence>
        {asking && contract && (
          <ConfirmSheet
            title={contract.transferred_on ? "Mashina sizda qoldimi?" : "Mashina ijarachiga o'tdimi?"}
            text={
              contract.transferred_on
                ? `«Ijarachiga o'tgan» belgisi olib tashlanadi, ${contract.car_name} yana bo'sh mashina bo'lib ro'yxatingizda chiqadi.`
                : `${contract.car_name} mashinalar ro'yxatingizdan chiqadi, shartnoma tarixi saqlanadi. Xato bo'lsa, belgini shu yerda olib tashlaysiz.`
            }
            confirmLabel={contract.transferred_on ? "Olib tashlash" : "Ha, o'tdi"}
            busy={busy}
            error={error}
            onConfirm={handleTransfer}
            onClose={() => setAsking(false)}
          />
        )}
      </Presence>
    </>
  );
}

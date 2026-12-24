"use client";

import React, { useCallback, useEffect, useRef, useState } from "react";
import { getContract } from "@/lib/api";
import { Contract } from "@/types/fleet";
import { ClosedBadge } from "@/components/ClosedBadge";
import { ContractTerms } from "@/components/ContractTerms";
import { PaymentHistory } from "@/components/PaymentHistory";
import { RenterPhones } from "@/components/RenterPhones";
import { ScheduleSection } from "@/components/ScheduleSection";
import { Fact, Facts } from "@/components/ui/Facts";
import { LoadError } from "@/components/ui/LoadError";
import { Sheet } from "@/components/ui/Sheet";
import { Loading, Skeleton } from "@/components/ui/Skeleton";
import { StaleNotice } from "@/components/ui/StaleNotice";
import { formatDate, formatUSD } from "@/lib/utils";

/** Nothing of a closed contract can be changed. */
const nothingChanges = async () => {};

/** A closed contract, to be read only. */
export function ClosedContractSheet({ contractId, onClose }: { contractId: number; onClose: () => void }) {
  const [contract, setContract] = useState<Contract | null>(null);
  const [loadError, setLoadError] = useState<unknown>(null);
  const [retrying, setRetrying] = useState(false);
  const lastLoad = useRef(0);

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

  return (
    <Sheet
      tall
      title={contract?.car_name || "Shartnoma"}
      subtitle={
        contract && (
          <span className="flex flex-wrap items-center gap-2">
            <span className="num">{contract.plate_number}</span>
            <ClosedBadge cancelledAmount={contract.cancelled_amount} />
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
  );
}

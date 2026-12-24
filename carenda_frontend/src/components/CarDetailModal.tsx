"use client";

import React, { useCallback, useEffect, useRef, useState } from "react";
import { FileSpreadsheet, Wrench } from "lucide-react";
import { downloadSingleContractExcel, getCarDetail, updateCar } from "@/lib/api";
import { CarDetail } from "@/types/fleet";
import { formatDate, formatPercent, formatUSD, getContractStatusInfo, sumMoney } from "@/lib/utils";
import { notifyError } from "@/lib/notify";
import { useAction } from "@/lib/useAction";
import { Badge } from "@/components/ui/Badge";
import { Button } from "@/components/ui/Button";
import { Fact, Facts } from "@/components/ui/Facts";
import { LoadError } from "@/components/ui/LoadError";
import { Meter } from "@/components/ui/Meter";
import { Notice } from "@/components/ui/Notice";
import { Presence } from "@/components/ui/Presence";
import { Sheet } from "@/components/ui/Sheet";
import { Loading, Skeleton } from "@/components/ui/Skeleton";
import { StaleNotice } from "@/components/ui/StaleNotice";
import type { PaymentTarget } from "./PaymentModal";
import { CloseContractModal } from "./CloseContractModal";
import { ContractRenter } from "./ContractRenter";
import { NextPayment } from "./NextPayment";
import { PaymentHistory } from "./PaymentHistory";
import { daysUntil, isOpen, PaymentSchedule } from "./PaymentSchedule";

interface CarDetailModalProps {
  carId: number;
  inviteLink?: string | null;
  /** A new value reloads the window in place. */
  refreshTrigger?: number;
  onClose: () => void;
  onRentClick: (car: CarDetail) => void;
  onPaymentClick: (target: PaymentTarget) => void;
  onRefreshParent: () => void;
}

export function CarDetailModal({
  carId,
  inviteLink,
  refreshTrigger,
  onClose,
  onRentClick,
  onPaymentClick,
  onRefreshParent,
}: CarDetailModalProps) {
  const [car, setCar] = useState<CarDetail | null>(null);
  const [loadError, setLoadError] = useState<unknown>(null);
  const [retrying, setRetrying] = useState(false);
  const lastLoad = useRef(0);
  const [closeModalOpen, setCloseModalOpen] = useState(false);
  const [downloadingExcel, setDownloadingExcel] = useState(false);
  const status = useAction<"maintenance">();

  // Promise chain so state is only set in callbacks (no synchronous setState in the effect).
  // The old content stays until the new one arrives, so the reader keeps their place, and an
  // answer that comes after a newer one is dropped.
  const fetchDetail = useCallback((): Promise<void> => {
    const load = ++lastLoad.current;
    return getCarDetail(carId, { forceRefresh: true })
      .then((data) => {
        if (load !== lastLoad.current) return;
        setLoadError(null);
        setCar(data);
      })
      .catch((err: unknown) => {
        if (load === lastLoad.current) setLoadError(err);
      })
      .finally(() => setRetrying(false));
  }, [carId]);

  useEffect(() => {
    fetchDetail();
  }, [fetchDetail, refreshTrigger]);

  const handleRetry = () => {
    setRetrying(true);
    void fetchDetail();
  };

  const reloadAll = async () => {
    await fetchDetail();
    onRefreshParent();
  };

  const handleToggleMaintenance = () => {
    if (!car) return;
    const newStatus = car.status === "available" ? "maintenance" : "available";
    void status.run("maintenance", {
      request: async () => {
        await updateCar(car.id, { status: newStatus });
        await reloadAll();
      },
      onDone: () => {},
      fallback: "Holatni o'zgartirishda xatolik yuz berdi.",
    });
  };

  const activeContract = car?.active_contract;

  const handleDownloadContractExcel = async () => {
    if (!activeContract) return;
    try {
      setDownloadingExcel(true);
      const cleanPlate = (car?.plate_number || "").replace(/\s+/g, "");
      const suggestedName = cleanPlate
        ? `shartnoma_${cleanPlate}_${activeContract.id}.xlsx`
        : `shartnoma_${activeContract.id}.xlsx`;
      await downloadSingleContractExcel(activeContract.id, suggestedName);
    } catch (err: unknown) {
      notifyError(err, "Excel hisobotini yuklab olishda xatolik yuz berdi.");
    } finally {
      setDownloadingExcel(false);
    }
  };

  // Compute status info based on contract status and payment overdue
  const payments = activeContract?.payments ?? [];
  const isOverdue = payments.some((p) => isOpen(p) && daysUntil(p.due_date) < 0);

  // The sums above the schedule
  const paidSum = sumMoney(payments.map((p) => p.paid_amount));
  const expectedSum = sumMoney(payments.map((p) => p.expected_amount));

  const statusInfo = car
    ? getContractStatusInfo(
        Boolean(car.status === "rented" && activeContract),
        isOverdue,
        car.status === "maintenance"
      )
    : null;

  return (
    <>
      <Sheet
        tall
        title={car?.name || "Shartnoma"}
        subtitle={
          car &&
          statusInfo && (
            <span className="flex flex-wrap items-center gap-2">
              <span className="num">{car.plate_number}</span>
              <Badge tone={statusInfo.tone}>{statusInfo.label}</Badge>
            </span>
          )
        }
        onClose={onClose}
      >
        {!car && loadError !== null && <LoadError error={loadError} onRetry={handleRetry} busy={retrying} />}

        {!car && loadError === null && (
          <Loading className="space-y-3 pt-3">
            <Skeleton className="h-48" small />
            <Skeleton className="h-24" small />
            <Skeleton className="h-64" small />
          </Loading>
        )}

        {car && loadError !== null && <StaleNotice error={loadError} onRetry={handleRetry} busy={retrying} />}

        {/* A car without a running contract */}
        {car && car.status !== "rented" && (
          <section className="mt-3">
            <div className="rounded-control bg-soft p-3.5">
              <Facts>
                <Fact label="Narxi">{formatUSD(car.default_price)}</Fact>
                <Fact label="Qo'shilgan sana">{formatDate(car.created_at)}</Fact>
              </Facts>
            </div>

            {car.status === "available" ? (
              <Button
                look="main"
                size="l"
                wide
                className="mt-3"
                onClick={() => {
                  onRentClick(car);
                  onClose();
                }}
              >
                Shartnoma tuzish
              </Button>
            ) : (
              <Notice tone="warn" className="mt-3">
                Mashina ta&apos;mirda. Shartnoma tuzish uchun uni bo&apos;sh deb belgilang.
              </Notice>
            )}

            {status.error && (
              <Notice tone="debt" className="mt-2">
                {status.error}
              </Notice>
            )}
            <Button
              size="l"
              wide
              icon={Wrench}
              className="mt-2"
              state={status.stateOf("maintenance")}
              doneLabel="Saqlandi"
              onClick={handleToggleMaintenance}
            >
              {car.status === "available" ? "Ta'mirga o'tkazish" : "Bo'sh deb belgilash"}
            </Button>
          </section>
        )}

        {car && car.status === "rented" && activeContract && (
          <div key={activeContract.id}>
            <NextPayment
              payments={activeContract.payments}
              onPay={(payment) =>
                onPaymentClick({
                  ...payment,
                  schedule: activeContract.payments,
                  car_name: car.name,
                  plate_number: car.plate_number,
                  driver_name: activeContract.driver_name,
                })
              }
            />
            <ContractRenter contract={activeContract} inviteLink={inviteLink} onChanged={reloadAll} />
            <section className="mt-5">
              <h3 className="mb-2.5 font-semibold">To&apos;lovlar jadvali</h3>
              <div className="on-soft rounded-control bg-soft p-3.5">
                <div className="mb-2.5 flex justify-between gap-3">
                  <p>
                    <span className="block text-[13px] text-mute">To&apos;langan</span>
                    <b className="num text-[19px] text-paid">{formatUSD(paidSum)}</b>
                  </p>
                  <p className="text-right">
                    <span className="block text-[13px] text-mute">Qoldiq</span>
                    <b className="num text-[19px]">{formatUSD(sumMoney(payments.map((p) => p.remaining_amount)))}</b>
                  </p>
                </div>
                <Meter part={paidSum / (expectedSum || 1)} />
                <div className="mt-3 border-t border-line">
                  <PaymentSchedule payments={activeContract.payments} />
                </div>
              </div>
              {activeContract.payments.some(isOpen) && (
                <p className="mt-2 text-sm text-mute">Oylar navbati bilan to&apos;lanadi.</p>
              )}
            </section>
            <PaymentHistory history={activeContract.payment_history ?? []} />

            <section className="mt-5">
              <h3 className="mb-2.5 font-semibold">Shartnoma shartlari</h3>
              <div className="rounded-control bg-soft p-3.5">
                <Facts>
                  {activeContract.invite_code && <Fact label="Shartnoma raqami">{activeContract.invite_code}</Fact>}
                  <Fact label="Boshlangan sana">{formatDate(activeContract.start_date)}</Fact>
                  <Fact label="Muddati">{activeContract.months_count} oy</Fact>
                  <Fact label="To'lov kuni">har oyning {activeContract.payment_day}-kuni</Fact>
                  <Fact label="Mashina narxi">{formatUSD(activeContract.car_price)}</Fact>
                  <Fact label="Boshlang'ich to'lov" tone="paid">
                    {formatUSD(activeContract.initial_payment)}
                  </Fact>
                  <Fact label="Qolgan qarz asosi">{formatUSD(activeContract.principal_amount)}</Fact>
                  <Fact label="Yillik ustama">{formatPercent(activeContract.annual_percent)}%</Fact>
                  <Fact label="Jami summa">{formatUSD(activeContract.total_amount)}</Fact>
                  <Fact label="Oylik to'lov" strong>
                    {formatUSD(activeContract.monthly_amount)}
                  </Fact>
                </Facts>
              </div>
              <Button
                size="l"
                wide
                icon={FileSpreadsheet}
                className="mt-2"
                state={downloadingExcel ? "busy" : undefined}
                onClick={handleDownloadContractExcel}
              >
                Excel yuklab olish
              </Button>
            </section>
          </div>
        )}

        {car && (car.year || car.notes) && (
          <section className="mt-5">
            <h3 className="mb-2.5 font-semibold">Mashina</h3>
            <div className="rounded-control bg-soft p-3.5">
              {car.year && (
                <Facts>
                  <Fact label="Yili">{car.year}</Fact>
                </Facts>
              )}
              {car.notes && (
                <div className={car.year ? "mt-2.5 border-t border-line pt-2.5" : undefined}>
                  <p className="text-[15px] text-mute">Izoh</p>
                  <p className="mt-0.5 text-[15px] break-words whitespace-pre-wrap">{car.notes}</p>
                </div>
              )}
            </div>
          </section>
        )}

        {car && car.status === "rented" && activeContract && (
          <Button look="danger" size="l" wide className="mt-5" onClick={() => setCloseModalOpen(true)}>
            Shartnomani yopish
          </Button>
        )}

        {car?.past_contracts && car.past_contracts.length > 0 && (
          <section className="mt-5">
            <h3 className="mb-2.5 font-semibold">Oldingi shartnomalar ({car.past_contracts.length})</h3>
            <ul className="divide-y divide-line rounded-control bg-soft px-3.5">
              {car.past_contracts.map((past) => (
                <li key={past.id} className="py-3">
                  <p className="font-semibold break-words capitalize">{past.driver_name}</p>
                  <p className="num text-sm text-mute">
                    {formatDate(past.start_date)} – {formatDate(past.closed_at)}
                  </p>
                  <p className="num text-sm">
                    {formatUSD(past.monthly_amount)} / oy · {past.months_count} oy
                  </p>
                  {past.close_note && <p className="mt-0.5 text-sm break-words text-mute">{past.close_note}</p>}
                </li>
              ))}
            </ul>
          </section>
        )}
      </Sheet>

      {/* Windows opened from this one lie over it */}
      <Presence>
        {closeModalOpen && activeContract && car && (
          <CloseContractModal
            contractId={activeContract.id}
            carName={car.name}
            driverName={activeContract.driver_name}
            onClose={() => setCloseModalOpen(false)}
            onSuccess={() => {
              fetchDetail();
              onRefreshParent();
            }}
          />
        )}
      </Presence>
    </>
  );
}

"use client";

import React, { useCallback, useEffect, useRef, useState } from "react";
import { ChevronRight, Pencil, Wrench } from "lucide-react";
import { getCarDetail, updateCar } from "@/lib/api";
import { CarDetail } from "@/types/fleet";
import { formatDate, formatUSD, getContractStatusInfo } from "@/lib/utils";
import { useAction } from "@/lib/useAction";
import { notify } from "@/lib/notify";
import { Badge } from "@/components/ui/Badge";
import { Button, IconButton } from "@/components/ui/Button";
import { Fact, Facts } from "@/components/ui/Facts";
import { LoadError } from "@/components/ui/LoadError";
import { Notice } from "@/components/ui/Notice";
import { Presence } from "@/components/ui/Presence";
import { Sheet } from "@/components/ui/Sheet";
import { Loading, Skeleton } from "@/components/ui/Skeleton";
import { StaleNotice } from "@/components/ui/StaleNotice";
import type { PaymentTarget } from "./PaymentModal";
import { CarEditSheet } from "./CarEditSheet";
import { ClosedBadge } from "./ClosedBadge";
import { ClosedContractSheet } from "./ClosedContractSheet";
import { CloseContractModal } from "./CloseContractModal";
import { ContractActions } from "./ContractActions";
import { ContractRenter } from "./ContractRenter";
import { ContractTerms } from "./ContractTerms";
import { NextPayment } from "./NextPayment";
import { PaymentHistory } from "./PaymentHistory";
import { daysUntil, isOpen } from "./PaymentSchedule";
import { ScheduleSection } from "./ScheduleSection";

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
  const [editingCar, setEditingCar] = useState(false);
  const [openClosedId, setOpenClosedId] = useState<number | null>(null);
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

  const isOverdue = Boolean(activeContract?.payments.some((p) => isOpen(p) && daysUntil(p.due_date) < 0));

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
              {car.status === "transferred" ? (
                <Badge tone="paid">Ijarachiga o&apos;tgan</Badge>
              ) : (
                <Badge tone={statusInfo.tone}>{statusInfo.label}</Badge>
              )}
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

        {/* A car without a running contract. One that went to the renter (marked on another phone, say) offers nothing */}
        {car && car.status !== "rented" && car.status !== "transferred" && (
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
                  start_date: activeContract.start_date,
                  car_name: car.name,
                  plate_number: car.plate_number,
                  driver_name: activeContract.driver_name,
                })
              }
              onFinish={() => setCloseModalOpen(true)}
            />
            <ContractRenter contract={activeContract} inviteLink={inviteLink} onChanged={reloadAll} />
            <ScheduleSection payments={activeContract.payments} />
            <PaymentHistory
              contractId={activeContract.id}
              history={activeContract.payment_history ?? []}
              renterLinked={activeContract.driver_telegram_linked}
              onChanged={reloadAll}
            />
            <ContractTerms contract={activeContract} />
          </div>
        )}

        {car && (
          <section className="mt-5">
            <div className="mb-2.5 flex items-center justify-between gap-2">
              <h3 className="font-semibold">Mashina</h3>
              <IconButton icon={Pencil} label="Mashinani tahrirlash" size="s" onClick={() => setEditingCar(true)} />
            </div>
            <div className="rounded-control bg-soft p-3.5">
              <Facts>
                <Fact label="Nomi">
                  <span className="break-words whitespace-normal">{car.name}</span>
                </Fact>
                <Fact label="Davlat raqami">{car.plate_number}</Fact>
                {car.year && <Fact label="Yili">{car.year}</Fact>}
              </Facts>
              {car.notes && (
                <div className="mt-2.5 border-t border-line pt-2.5">
                  <p className="text-[15px] text-mute">Izoh</p>
                  <p className="mt-0.5 text-[15px] break-words whitespace-pre-wrap">{car.notes}</p>
                </div>
              )}
            </div>
          </section>
        )}

        <ContractActions
          contract={(car?.status === "rented" && activeContract) || null}
          onCloseContract={() => setCloseModalOpen(true)}
          onChanged={reloadAll}
        />

        {car?.past_contracts && car.past_contracts.length > 0 && (
          <section className="mt-5">
            <h3 className="mb-2.5 font-semibold">Oldingi shartnomalar ({car.past_contracts.length})</h3>
            <ul className="on-soft divide-y divide-line rounded-control bg-soft px-3.5">
              {car.past_contracts.map((past) => (
                <li key={past.id}>
                  <button
                    type="button"
                    onClick={() => setOpenClosedId(past.id)}
                    className="flex w-full cursor-pointer touch-manipulation items-center gap-2 py-3 text-left"
                  >
                    <span className="min-w-0 flex-1">
                      <span className="flex items-start justify-between gap-2">
                        <span className="min-w-0 font-semibold break-words capitalize">{past.driver_name}</span>
                        <ClosedBadge cancelledAmount={past.cancelled_amount} transferredOn={past.transferred_on} />
                      </span>
                      <span className="num block text-sm text-mute">
                        {formatDate(past.start_date)} – {formatDate(past.closed_at)}
                      </span>
                      <span className="num block text-sm">
                        {formatUSD(past.monthly_amount)} / oy · {past.months_count} oy
                      </span>
                      {past.close_note && (
                        <span className="mt-0.5 block text-sm break-words text-mute">{past.close_note}</span>
                      )}
                    </span>
                    <ChevronRight className="size-5 shrink-0 text-mute" aria-hidden="true" />
                  </button>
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
            contract={activeContract}
            carName={car.name}
            onClose={() => setCloseModalOpen(false)}
            onSuccess={(carGone) => {
              if (carGone) onClose();
              else fetchDetail();
              onRefreshParent();
            }}
          />
        )}
      </Presence>
      <Presence>
        {editingCar && car && (
          <CarEditSheet
            car={car}
            onClose={() => setEditingCar(false)}
            onSaved={reloadAll}
            onDeleted={() => {
              onClose();
              onRefreshParent();
              notify("Mashina o'chirildi", "success", car.name);
            }}
          />
        )}
      </Presence>
      <Presence>
        {openClosedId !== null && (
          <ClosedContractSheet
            contractId={openClosedId}
            onClose={() => setOpenClosedId(null)}
            onChanged={(transferred) => {
              if (!transferred) {
                void reloadAll();
                return;
              }
              // The car is out of the list: both windows close
              setOpenClosedId(null);
              onClose();
              onRefreshParent();
            }}
          />
        )}
      </Presence>
    </>
  );
}

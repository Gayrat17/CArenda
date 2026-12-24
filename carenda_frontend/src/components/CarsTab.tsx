"use client";

import React, { useCallback, useEffect, useMemo, useState } from "react";
import { CircleCheck, FileSpreadsheet, FileText, Plus, User } from "lucide-react";
import { CarListItem } from "@/types/fleet";
import { downloadExcelReport, getContracts } from "@/lib/api";
import { notifyError } from "@/lib/notify";
import { Badge } from "@/components/ui/Badge";
import { Button } from "@/components/ui/Button";
import { Card, TapCard } from "@/components/ui/Card";
import { EmptyState } from "@/components/ui/EmptyState";
import { LoadError } from "@/components/ui/LoadError";
import { PageHeader } from "@/components/ui/PageHeader";
import { Loading, Skeleton } from "@/components/ui/Skeleton";
import { StaleNotice } from "@/components/ui/StaleNotice";
import { Tabs } from "@/components/ui/Tabs";
import { cx } from "@/lib/cx";
import { formatDate, formatUSD, getContractStatusInfo } from "@/lib/utils";
import type { ContractSummary } from "@/types/fleet";

export type ContractFilter = "all" | "active" | "overdue" | "closed";

interface CarsTabProps {
  cars: CarListItem[];
  loading: boolean;
  overdueContractIds?: Set<number>;
  onNavigateTab: (tab: "dashboard" | "cars" | "contract" | "settings") => void;
  onSelectCar: (carId: number) => void;
  /** Filter to open with (the dashboard's cards deep-link into a filtered list). */
  initialFilter?: ContractFilter;
  /** Closed contracts count from the dashboard, shown before the list is fetched. */
  closedContractsCount?: number;
}

const isRunning = (key: string) => key === "active" || key === "overdue";

// Shared default: a fresh `new Set()` per render would bust every memo below.
const NO_OVERDUE_IDS: Set<number> = new Set();

const EMPTY_TITLES: Record<ContractFilter, string> = {
  all: "Shartnoma topilmadi",
  active: "Faol shartnoma yo'q",
  overdue: "Muddati o'tgan qarz yo'q",
  closed: "Yopilgan shartnoma yo'q",
};

function ListSkeleton() {
  return (
    <Loading>
      {[1, 2, 3, 4].map((i) => (
        <Skeleton key={i} className="h-[118px]" />
      ))}
    </Loading>
  );
}

/** The renter's name with the small figure before it. */
function Renter({ name }: { name: string }) {
  return (
    <span className="flex min-w-0 flex-1 items-center gap-1.5">
      <User className="size-4 shrink-0 text-mute" aria-hidden="true" />
      <span className="truncate capitalize">{name}</span>
    </span>
  );
}

function EmptyFilter({ filter }: { filter: ContractFilter }) {
  return (
    <Card>
      <EmptyState
        icon={filter === "overdue" ? CircleCheck : FileText}
        tone={filter === "overdue" ? "paid" : "brand"}
        title={EMPTY_TITLES[filter]}
      />
    </Card>
  );
}

export function CarsTab({
  cars,
  loading,
  overdueContractIds = NO_OVERDUE_IDS,
  onNavigateTab,
  onSelectCar,
  initialFilter = "all",
  closedContractsCount = 0,
}: CarsTabProps) {
  const [filter, setFilter] = useState<ContractFilter>(initialFilter);
  // Closed contracts live on their own: a car can be re-rented, so the car list can't show them.
  // `count` is the prop value the rows were fetched for: once it moves on, their number is stale.
  const [closed, setClosed] = useState<{ rows: ContractSummary[]; count: number } | null>(null);
  const [closedError, setClosedError] = useState<unknown>(null);
  const [retryingClosed, setRetryingClosed] = useState(false);
  const [closedAttempt, setClosedAttempt] = useState(0);

  useEffect(() => {
    if (filter !== "closed") return;
    let cancelled = false;
    getContracts(false, { forceRefresh: true })
      .then((rows) => {
        if (cancelled) return;
        setClosed({ rows, count: closedContractsCount });
        setClosedError(null);
        setRetryingClosed(false);
      })
      .catch((err: unknown) => {
        if (cancelled) return;
        setClosedError(err);
        setRetryingClosed(false);
      });
    return () => {
      cancelled = true;
    };
  }, [filter, closedContractsCount, closedAttempt]);

  const retryClosed = () => {
    setRetryingClosed(true);
    setClosedAttempt((n) => n + 1);
  };

  const changeFilter = (next: ContractFilter) => {
    // Coming back after a failure: show the skeleton, not the old error
    if (next === "closed") setClosedError(null);
    setFilter(next);
  };

  const [downloadingExcel, setDownloadingExcel] = useState(false);

  const handleDownloadExcel = async () => {
    try {
      setDownloadingExcel(true);
      await downloadExcelReport();
    } catch (err: unknown) {
      notifyError(err, "Excel hisobotini yuklab olishda xatolik.");
    } finally {
      setDownloadingExcel(false);
    }
  };

  // Determine contract status for each car item
  const getItemStatus = useCallback((car: CarListItem) => {
    const hasActiveContract = Boolean(
      car.status === "rented" && car.active_contract_summary
    );
    const isOverdue = Boolean(
      hasActiveContract &&
        car.active_contract_summary?.contract_id &&
        overdueContractIds.has(car.active_contract_summary.contract_id)
    );
    return getContractStatusInfo(hasActiveContract, isOverdue, car.status === "maintenance");
  }, [overdueContractIds]);

  // Precompute tab counts. "active" is every running contract, debtors included, so it
  // matches the dashboard's active contracts count; "overdue" is a subset of it.
  const counts = useMemo(() => {
    let active = 0;
    let overdue = 0;

    for (const car of cars) {
      const status = getItemStatus(car);
      if (isRunning(status.key)) active++;
      if (status.key === "overdue") overdue++;
    }

    return {
      all: cars.length,
      active,
      overdue,
      closed: closed?.count === closedContractsCount ? closed.rows.length : closedContractsCount,
    };
  }, [cars, getItemStatus, closed, closedContractsCount]);

  // Filtered cars list
  const filteredCars = useMemo(() => {
    if (filter === "all") return cars;
    if (filter === "closed") return [];
    if (filter === "active") return cars.filter((car) => isRunning(getItemStatus(car).key));
    return cars.filter((car) => getItemStatus(car).key === filter);
  }, [cars, filter, getItemStatus]);

  const renderCar = (car: CarListItem) => {
    const statusInfo = getItemStatus(car);
    const activeContract = car.status === "rented" ? car.active_contract_summary : null;

    return (
      <TapCard key={car.id} onClick={() => onSelectCar(car.id)} className="p-4">
        <span className="flex items-center justify-between gap-2">
          <span className="min-w-0 truncate text-base font-semibold">{car.name}</span>
          <Badge tone={statusInfo.tone}>{statusInfo.label}</Badge>
        </span>
        <span className="mt-0.5 block truncate text-sm text-mute">
          <span className="num">{car.plate_number}</span>
          {car.year ? ` · ${car.year}` : ""}
          {car.notes ? ` · ${car.notes}` : ""}
        </span>

        {activeContract ? (
          <span className="mt-3 flex items-center justify-between gap-3 border-t border-line pt-3">
            <Renter name={activeContract.driver_name} />
            <span className="shrink-0 text-right">
              <span className="num block">
                <b className="font-bold">{formatUSD(activeContract.monthly_amount)}</b>
                <span className="text-sm text-mute"> / oy</span>
              </span>
              {activeContract.next_due_date && (
                <span
                  className={cx(
                    "num block text-sm",
                    statusInfo.key === "overdue" ? "font-semibold text-debt" : "text-mute"
                  )}
                >
                  To&apos;lov: {formatDate(activeContract.next_due_date)}
                </span>
              )}
            </span>
          </span>
        ) : (
          <span className="mt-3 flex items-center justify-between gap-3 border-t border-line pt-3 text-sm">
            <span className="text-mute">Faol shartnoma yo&apos;q</span>
            {Number(car.default_price) > 0 && (
              <span className="num shrink-0 font-semibold">Narxi: {formatUSD(car.default_price)}</span>
            )}
          </span>
        )}
      </TapCard>
    );
  };

  const renderClosed = (c: ContractSummary) => (
    <Card key={c.id} className="p-4">
      <div className="flex items-center justify-between gap-2">
        <h3 className="min-w-0 truncate text-base font-semibold">{c.car_name}</h3>
        <Badge>Yopilgan</Badge>
      </div>
      <p className="num mt-0.5 text-sm text-mute">{c.plate_number}</p>
      <div className="mt-3 border-t border-line pt-3">
        <div className="flex items-center justify-between gap-3">
          <Renter name={c.driver_name} />
          <b className="num shrink-0 font-bold">{formatUSD(c.total_amount)}</b>
        </div>
        <p className="num mt-0.5 text-right text-sm text-mute">
          {formatDate(c.start_date)} – {c.closed_at ? formatDate(c.closed_at) : "—"}
        </p>
        {c.close_note && <p className="mt-1.5 text-sm break-words text-mute">{c.close_note}</p>}
      </div>
    </Card>
  );

  let list: React.ReactNode;
  if (filter === "closed") {
    // A separate source: a re-rented car hides its old contract
    if (closed === null) {
      list =
        closedError !== null ? (
          <LoadError error={closedError} onRetry={retryClosed} busy={retryingClosed} />
        ) : (
          <ListSkeleton />
        );
    } else {
      list = (
        <div className="space-y-3">
          {closedError !== null && <StaleNotice error={closedError} onRetry={retryClosed} busy={retryingClosed} />}
          {closed.rows.length === 0 ? <EmptyFilter filter="closed" /> : closed.rows.map(renderClosed)}
        </div>
      );
    }
  } else if (loading) {
    list = <ListSkeleton />;
  } else if (cars.length === 0) {
    list = (
      <Card>
        <EmptyState
          icon={FileText}
          title="Hali shartnoma yo'q"
          text="Birinchi shartnomani tuzing: mashina ham shu yerda qo'shiladi."
          action={
            <Button look="main" icon={Plus} onClick={() => onNavigateTab("contract")}>
              Shartnoma qo&apos;shish
            </Button>
          }
        />
      </Card>
    );
  } else if (filteredCars.length === 0) {
    list = <EmptyFilter filter={filter} />;
  } else {
    list = <div className="space-y-3">{filteredCars.map(renderCar)}</div>;
  }

  return (
    <>
      <PageHeader
        title="Shartnomalar"
        subtitle={`${cars.length} ta mashina · ${counts.active} ta faol shartnoma`}
        action={
          <Button
            size="s"
            look="card"
            icon={FileSpreadsheet}
            state={downloadingExcel ? "busy" : undefined}
            onClick={handleDownloadExcel}
            aria-label="Excel hisobotini yuklab olish"
            className="shrink-0"
          >
            Excel
          </Button>
        }
      />

      <Tabs<ContractFilter>
        label="Shartnomalar ro'yxati"
        stacked
        value={filter}
        onChange={changeFilter}
        items={[
          { id: "all", label: "Barchasi", count: counts.all },
          { id: "active", label: "Faol", count: counts.active },
          { id: "overdue", label: "Muddati o'tgan", count: counts.overdue, tone: "debt" },
          { id: "closed", label: "Yopilgan", count: counts.closed },
        ]}
      />

      <div key={filter} className="mt-3 animate-rise">
        {list}
      </div>
    </>
  );
}

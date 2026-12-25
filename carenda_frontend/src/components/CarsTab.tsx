"use client";

import React, { useCallback, useEffect, useMemo, useState } from "react";
import { CircleCheck, FileSpreadsheet, FileText, Plus, User, UserPlus } from "lucide-react";
import { CarListItem } from "@/types/fleet";
import { downloadExcelReport, getContracts } from "@/lib/api";
import { notifyError } from "@/lib/notify";
import { ClosedBadge } from "@/components/ClosedBadge";
import { ClosedContractSheet } from "@/components/ClosedContractSheet";
import { NothingFound } from "@/components/NothingFound";
import { RentersList, SEARCH_FROM, type RentersProps } from "@/components/RentersList";
import { Badge } from "@/components/ui/Badge";
import { Button } from "@/components/ui/Button";
import { Card, TapCard } from "@/components/ui/Card";
import { EmptyState } from "@/components/ui/EmptyState";
import { LoadError } from "@/components/ui/LoadError";
import { PageHeader } from "@/components/ui/PageHeader";
import { Presence } from "@/components/ui/Presence";
import { SearchInput } from "@/components/ui/SearchInput";
import { Loading, Skeleton } from "@/components/ui/Skeleton";
import { StaleNotice } from "@/components/ui/StaleNotice";
import { Tabs } from "@/components/ui/Tabs";
import { cx } from "@/lib/cx";
import { matches } from "@/lib/search";
import { formatDate, formatUSD, getContractStatusInfo } from "@/lib/utils";
import type { ContractSummary } from "@/types/fleet";

export type ContractFilter = "all" | "active" | "overdue" | "closed";
type Section = "contracts" | "renters";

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
  /** For the "Ijarachilar" part. */
  renters: RentersProps;
  /** That part has been opened: its lists should be fresh. */
  onOpenRenters: () => void;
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
  renters,
  onOpenRenters,
}: CarsTabProps) {
  // The page always opens on the contracts
  const [section, setSection] = useState<Section>("contracts");
  const [query, setQuery] = useState("");
  const [openClosedId, setOpenClosedId] = useState<number | null>(null);
  const [filter, setFilter] = useState<ContractFilter>(initialFilter);
  // Closed contracts live on their own: a car can be re-rented, so the car list can't show them.
  // `count` is the prop value the rows were fetched for: once it moves on, their number is stale.
  const [closed, setClosed] = useState<{ rows: ContractSummary[]; count: number } | null>(null);
  const [closedError, setClosedError] = useState<unknown>(null);
  const [retryingClosed, setRetryingClosed] = useState(false);
  const [closedAttempt, setClosedAttempt] = useState(0);

  const isSearching = query.trim() !== "";
  // A search counts the closed contracts too, so it needs them
  const wantsClosed = section === "contracts" && (filter === "closed" || isSearching);

  useEffect(() => {
    if (!wantsClosed) return;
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
    // `cars` is new after every reload of the page: a renamed car or renter must show here too
  }, [wantsClosed, closedContractsCount, closedAttempt, cars]);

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

  const found = useMemo(
    () =>
      cars.filter((car) => {
        const contract = car.status === "rented" ? car.active_contract_summary : null;
        return matches(query, [
          car.name,
          car.plate_number,
          contract?.driver_name,
          contract?.driver_phone,
          contract?.driver_secondary_phone,
        ]);
      }),
    [cars, query]
  );
  const foundClosed = useMemo(
    () =>
      closed?.rows.filter((c) =>
        matches(query, [c.car_name, c.plate_number, c.driver_name, c.driver_phone, c.driver_secondary_phone])
      ),
    [closed, query]
  );

  // Precompute tab counts. "active" is every running contract, debtors included, so it
  // matches the dashboard's active contracts count; "overdue" is a subset of it.
  const counts = useMemo(() => {
    let active = 0;
    let overdue = 0;

    for (const car of found) {
      const status = getItemStatus(car);
      if (isRunning(status.key)) active++;
      if (status.key === "overdue") overdue++;
    }

    // While searching, the total from the dashboard would mislead until the rows arrive
    let closedCount: number | undefined = closedContractsCount;
    if (isSearching) closedCount = foundClosed?.length;
    else if (closed?.count === closedContractsCount) closedCount = closed.rows.length;

    return { all: found.length, active, overdue, closed: closedCount };
  }, [found, foundClosed, getItemStatus, closed, closedContractsCount, isSearching]);

  // Filtered cars list
  const filteredCars = useMemo(() => {
    if (filter === "all") return found;
    if (filter === "closed") return [];
    if (filter === "active") return found.filter((car) => isRunning(getItemStatus(car).key));
    return found.filter((car) => getItemStatus(car).key === filter);
  }, [found, filter, getItemStatus]);

  const activeTotal = cars.filter((car) => isRunning(getItemStatus(car).key)).length;
  const showSearch = isSearching || cars.length + (closed?.rows.length ?? closedContractsCount) >= SEARCH_FROM;
  const nothingFound = <NothingFound query={query} onClear={() => setQuery("")} />;

  const changeSection = (next: Section) => {
    setQuery("");
    setSection(next);
    if (next === "renters") onOpenRenters();
  };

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
    <TapCard key={c.id} onClick={() => setOpenClosedId(c.id)} className="p-4">
      <span className="flex items-center justify-between gap-2">
        <span className="min-w-0 truncate text-base font-semibold">{c.car_name}</span>
        <ClosedBadge cancelledAmount={c.cancelled_amount} transferredOn={c.transferred_on} />
      </span>
      <span className="num mt-0.5 block text-sm text-mute">{c.plate_number}</span>
      <span className="mt-3 block border-t border-line pt-3">
        <span className="flex items-center justify-between gap-3">
          <Renter name={c.driver_name} />
          <b className="num shrink-0 font-bold">{formatUSD(c.total_amount)}</b>
        </span>
        <span className="num mt-0.5 block text-right text-sm text-mute">
          {formatDate(c.start_date)} – {c.closed_at ? formatDate(c.closed_at) : "—"}
        </span>
        {c.close_note && <span className="mt-1.5 block text-sm break-words text-mute">{c.close_note}</span>}
      </span>
    </TapCard>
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
          {foundClosed?.length ? (
            foundClosed.map(renderClosed)
          ) : isSearching ? (
            nothingFound
          ) : (
            <EmptyFilter filter="closed" />
          )}
        </div>
      );
    }
  } else if (loading) {
    list = <ListSkeleton />;
  } else if (cars.length === 0 && !isSearching) {
    // With closed contracts the list is empty because the cars have gone to renters
    const hadContracts = closedContractsCount > 0;
    list = (
      <Card>
        <EmptyState
          icon={FileText}
          title={hadContracts ? "Ro'yxatda mashina yo'q" : "Hali shartnoma yo'q"}
          text={
            hadContracts
              ? "Oldingi shartnomalar «Yopilgan» bo'limida. Yangi shartnoma tuzsangiz, mashina shu yerda chiqadi."
              : "Birinchi shartnomani tuzing: mashina ham shu yerda qo'shiladi."
          }
          action={
            <Button look="main" icon={Plus} onClick={() => onNavigateTab("contract")}>
              Shartnoma qo&apos;shish
            </Button>
          }
        />
      </Card>
    );
  } else if (filteredCars.length === 0) {
    list = isSearching ? nothingFound : <EmptyFilter filter={filter} />;
  } else {
    list = <div className="space-y-3">{filteredCars.map(renderCar)}</div>;
  }

  const linkedCount = renters.drivers?.filter((d) => d.is_approved).length ?? 0;
  const waiting = renters.requestsError === null ? (renters.requests?.length ?? 0) : 0;

  return (
    <>
      <PageHeader
        title={section === "contracts" ? "Shartnomalar" : "Ijarachilar"}
        subtitle={
          section === "contracts"
            ? `${cars.length} ta mashina · ${activeTotal} ta faol shartnoma`
            : renters.drivers
              ? `${renters.drivers.length} ta ijarachi · ${linkedCount} ta ulangan`
              : "Ulangan va ulanmaganlar"
        }
        action={
          section === "contracts" ? (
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
          ) : (
            renters.inviteLink && (
              <Button size="s" look="card" icon={UserPlus} onClick={renters.onInvite} className="shrink-0">
                Taklif qilish
              </Button>
            )
          )
        }
      />

      <Tabs<Section>
        label="Bo'lim"
        value={section}
        onChange={changeSection}
        items={[
          { id: "contracts", label: "Shartnomalar" },
          { id: "renters", label: "Ijarachilar", count: waiting || undefined, tone: "warn" },
        ]}
      />

      <div className="mt-3">
        {section === "renters" ? (
          <RentersList {...renters} onOpenCar={onSelectCar} />
        ) : (
          <>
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
            {showSearch && (
              <SearchInput value={query} onChange={setQuery} placeholder="Raqam, mashina yoki ijarachi" className="mt-3" />
            )}
            <div key={filter} className="mt-3 animate-rise">
              {list}
            </div>
          </>
        )}
      </div>

      <Presence>
        {openClosedId !== null && (
          <ClosedContractSheet
            contractId={openClosedId}
            onClose={() => setOpenClosedId(null)}
            // Reloads the cars and the dashboard; new cars fetch the closed list again
            onChanged={() => void renters.onChanged()}
          />
        )}
      </Presence>
    </>
  );
}

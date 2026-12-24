"use client";

import React, { useCallback, useEffect, useMemo, useState } from "react";
import { Plus, FileText, Calendar, User, ChevronRight, FileSpreadsheet } from "lucide-react";
import { CarListItem } from "@/types/fleet";
import { downloadExcelReport, getContracts } from "@/lib/api";
import { notifyError } from "@/lib/notify";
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

// Shared default: a fresh `new Set()` per render would bust every memo below.
const NO_OVERDUE_IDS: Set<number> = new Set();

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
  const [closedContracts, setClosedContracts] = useState<ContractSummary[] | null>(null);
  const [closedError, setClosedError] = useState(false);

  useEffect(() => {
    if (filter !== "closed" || closedContracts !== null) return;
    let cancelled = false;
    getContracts(false, { forceRefresh: true })
      .then((rows) => {
        if (!cancelled) setClosedContracts(rows);
      })
      .catch(() => {
        if (!cancelled) setClosedError(true);
      });
    return () => {
      cancelled = true;
    };
  }, [filter, closedContracts]);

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
    return getContractStatusInfo(hasActiveContract, isOverdue);
  }, [overdueContractIds]);

  // Precompute tab counts. "active" is every running contract, debtors included, so it
  // matches the dashboard's active contracts count; "overdue" is a subset of it.
  const counts = useMemo(() => {
    let active = 0;
    let overdue = 0;

    for (const car of cars) {
      const status = getItemStatus(car);
      if (status.key !== "free") active++;
      if (status.key === "overdue") overdue++;
    }

    return {
      all: cars.length,
      active,
      overdue,
      closed: closedContracts ? closedContracts.length : closedContractsCount,
    };
  }, [cars, getItemStatus, closedContracts, closedContractsCount]);

  // Filtered cars list
  const filteredCars = useMemo(() => {
    if (filter === "all") return cars;
    if (filter === "closed") return [];
    if (filter === "active") return cars.filter((car) => getItemStatus(car).key !== "free");
    return cars.filter((car) => getItemStatus(car).key === filter);
  }, [cars, filter, getItemStatus]);

  return (
    <div className="space-y-4 pb-28">
      {/* Page Header */}
      <div className="flex items-center justify-between gap-2">
        <div className="min-w-0">
          <h1 className="text-xl font-bold text-slate-900 leading-tight">
            Shartnomalar
          </h1>
          <p className="text-xs text-slate-500">
            {cars.length} ta mashina · {counts.active} ta faol shartnoma
          </p>
        </div>
        <button
          type="button"
          onClick={handleDownloadExcel}
          disabled={downloadingExcel}
          className="shrink-0 flex items-center gap-1.5 py-2 px-3 bg-white hover:bg-slate-50 active:scale-98 text-slate-700 border border-slate-200/90 rounded-xl text-xs font-semibold shadow-2xs transition disabled:opacity-50 cursor-pointer"
        >
          <FileSpreadsheet className="w-4 h-4 text-emerald-600 shrink-0" />
          <span className="whitespace-nowrap">
            {downloadingExcel ? "Tayyorlanmoqda..." : "Excel hisobot"}
          </span>
        </button>
      </div>

      {/* Status Filter Tabs (label over count; the longest label gets the widest column) */}
      <div className="grid grid-cols-[1fr_0.8fr_1.4fr_1fr] gap-1 p-1 bg-slate-200/70 rounded-xl text-xs font-medium text-slate-600">
        <button
          type="button"
          onClick={() => setFilter("all")}
          aria-pressed={filter === "all"}
          className={`h-11 px-1 rounded-lg transition cursor-pointer text-center flex flex-col items-center justify-center leading-tight ${
            filter === "all"
              ? "bg-white text-slate-900 font-semibold shadow-xs"
              : "text-slate-600 hover:text-slate-900"
          }`}
        >
          <span className="whitespace-nowrap">Barchasi</span>
          <span className="text-[12px] opacity-75 font-bold">{counts.all}</span>
        </button>
        <button
          type="button"
          onClick={() => setFilter("active")}
          aria-pressed={filter === "active"}
          className={`h-11 px-1 rounded-lg transition cursor-pointer text-center flex flex-col items-center justify-center leading-tight ${
            filter === "active"
              ? "bg-white text-blue-600 font-semibold shadow-xs"
              : "text-slate-600 hover:text-slate-900"
          }`}
        >
          <span className="whitespace-nowrap">Faol</span>
          <span className="text-[12px] opacity-75 font-bold">{counts.active}</span>
        </button>
        <button
          type="button"
          onClick={() => setFilter("overdue")}
          aria-pressed={filter === "overdue"}
          className={`h-11 px-1 rounded-lg transition cursor-pointer text-center flex flex-col items-center justify-center leading-tight ${
            filter === "overdue"
              ? "bg-white text-rose-700 font-semibold shadow-xs"
              : "text-slate-600 hover:text-slate-900"
          }`}
        >
          <span className="whitespace-nowrap">Muddati o&apos;tgan</span>
          <span className="text-[12px] opacity-75 font-bold">{counts.overdue}</span>
        </button>
        <button
          type="button"
          onClick={() => setFilter("closed")}
          aria-pressed={filter === "closed"}
          className={`h-11 px-1 rounded-lg transition cursor-pointer text-center flex flex-col items-center justify-center leading-tight ${
            filter === "closed"
              ? "bg-white text-slate-800 font-semibold shadow-xs"
              : "text-slate-600 hover:text-slate-900"
          }`}
        >
          <span className="whitespace-nowrap">Yopilgan</span>
          <span className="text-[12px] opacity-75 font-bold">{counts.closed}</span>
        </button>
      </div>

      {/* Closed contracts (separate source: a re-rented car hides its old contract) */}
      {filter === "closed" ? (
        closedContracts === null ? (
          <div className="py-16 flex flex-col items-center justify-center text-slate-400 gap-2" role="status">
            {closedError ? (
              <p className="text-xs text-rose-600">Yopilgan shartnomalarni yuklab bo&apos;lmadi.</p>
            ) : (
              <>
                <div className="w-7 h-7 border-2 border-blue-600 border-t-transparent rounded-full animate-spin" />
                <p className="text-xs">Yuklanmoqda...</p>
              </>
            )}
          </div>
        ) : closedContracts.length === 0 ? (
          <div className="flex items-center gap-3 px-4 py-3 bg-white border border-slate-100 rounded-2xl shadow-xs">
            <div className="w-9 h-9 bg-slate-100 text-slate-500 rounded-full flex items-center justify-center shrink-0">
              <FileText className="w-5 h-5" />
            </div>
            <p className="text-sm font-semibold text-slate-900">Yopilgan shartnoma yo&apos;q</p>
          </div>
        ) : (
          <div className="space-y-2.5">
            {closedContracts.map((c) => (
              <div
                key={c.id}
                className="bg-white px-4 py-3 rounded-2xl border border-slate-100 shadow-xs space-y-1.5"
              >
                <div className="flex items-center justify-between gap-2">
                  <div className="flex items-center gap-2 min-w-0">
                    <h3 className="font-bold text-base text-slate-900 truncate">{c.car_name}</h3>
                    <span className="shrink-0 font-mono text-xs bg-slate-100 border border-slate-200 px-2 py-0.5 rounded text-slate-800 font-medium">
                      {c.plate_number}
                    </span>
                  </div>
                  <span className="shrink-0 text-xs px-2.5 py-0.5 rounded-full font-semibold border bg-slate-100 text-slate-600 border-slate-200">
                    Yopilgan
                  </span>
                </div>
                <div className="border-t border-slate-100" />
                <div className="flex items-center justify-between text-xs gap-2">
                  <div className="flex items-center gap-1.5 min-w-0 flex-1">
                    <User className="w-3.5 h-3.5 text-slate-400 shrink-0" />
                    <span className="capitalize font-medium text-slate-800 truncate">{c.driver_name}</span>
                  </div>
                  <div className="text-right shrink-0">
                    <div className="font-bold text-slate-700 text-sm">{formatUSD(c.total_amount)}</div>
                    <div className="text-xs text-slate-500 flex items-center justify-end gap-1 mt-0.5">
                      <Calendar className="w-3 h-3 text-slate-400" />
                      <span>
                        {formatDate(c.start_date)} – {c.closed_at ? formatDate(c.closed_at) : "—"}
                      </span>
                    </div>
                  </div>
                </div>
                {c.close_note && (
                  <p className="text-xs text-slate-500 italic">{c.close_note}</p>
                )}
              </div>
            ))}
          </div>
        )
      ) : loading ? (
        <div className="py-20 flex flex-col items-center justify-center text-slate-400 gap-2">
          <div className="w-7 h-7 border-2 border-blue-600 border-t-transparent rounded-full animate-spin" />
          <p className="text-xs">Shartnomalar yuklanmoqda...</p>
        </div>
      ) : filteredCars.length === 0 ? (
        <div className="p-8 bg-white border border-slate-100 rounded-3xl text-center space-y-3 shadow-xs">
          <div className="w-12 h-12 bg-slate-100 text-slate-400 rounded-full flex items-center justify-center mx-auto">
            <FileText className="w-6 h-6" />
          </div>
          <div>
            <h3 className="font-semibold text-slate-900 text-sm">
              {cars.length === 0 ? "Shartnomalar mavjud emas" : "Shartnoma topilmadi"}
            </h3>
            <p className="text-xs text-slate-500 max-w-xs mx-auto mt-1">
              {cars.length === 0
                ? "Shartnomalar mavjud emas. Yangi shartnoma tuzish orqali birinchi mashinangizni qo'shing."
                : "Ushbu filtr bo'yicha shartnomalar mavjud emas."}
            </p>
          </div>
          {cars.length === 0 && (
            <button
              onClick={() => onNavigateTab("contract")}
              className="inline-flex items-center gap-1.5 py-2.5 px-4 bg-blue-600 hover:bg-blue-700 text-white text-xs font-semibold rounded-xl transition shadow-xs cursor-pointer"
            >
              <Plus className="w-4 h-4" />
              Yangi shartnoma tuzish
            </button>
          )}
        </div>
      ) : (
        <div className="space-y-2.5">
          {filteredCars.map((car) => {
            const statusInfo = getItemStatus(car);
            const activeContract = car.active_contract_summary;

            return (
              <div
                key={car.id}
                onClick={() => onSelectCar(car.id)}
                className="bg-white px-4 py-3 rounded-2xl border border-slate-100 hover:border-blue-200 cursor-pointer shadow-xs transition space-y-1.5 group"
              >
                {/* Top Row: Car Model + plate (Left) | Status Badge + Chevron (Right) */}
                <div className="flex items-center justify-between gap-2">
                  <div className="flex items-center gap-2 min-w-0">
                    <h3 className="font-bold text-base text-slate-900 truncate group-hover:text-blue-600 transition">
                      {car.name}
                    </h3>
                    <span className="shrink-0 font-mono text-xs bg-slate-100 border border-slate-200 px-2 py-0.5 rounded text-slate-800 font-medium">
                      {car.plate_number}
                    </span>
                  </div>

                  <div className="flex items-center gap-1.5 shrink-0">
                    <span
                      className={`text-xs px-2.5 py-0.5 rounded-full font-semibold border ${statusInfo.bg} ${statusInfo.text} ${statusInfo.border}`}
                    >
                      {statusInfo.label}
                    </span>
                    <ChevronRight className="w-4 h-4 text-slate-400 group-hover:translate-x-0.5 transition" />
                  </div>
                </div>

                {/* Optional row: year + notes (only when present) */}
                {(car.year || car.notes) && (
                  <div className="flex items-center gap-2 flex-wrap">
                    {car.year && (
                      <span className="shrink-0 bg-slate-100 text-slate-600 text-xs px-2 py-0.5 rounded-md font-medium">
                        {car.year}
                      </span>
                    )}
                    {car.notes && (
                      <span className="text-[12px] text-slate-500 bg-slate-50 border border-slate-100 px-2 py-0.5 rounded-full truncate max-w-[200px]">
                        {car.notes}
                      </span>
                    )}
                  </div>
                )}

                {/* Divider */}
                <div className="border-t border-slate-100" />

                {/* Bottom Row: Client Full Name (Left) | Monthly & Next Payment (Right) */}
                {car.status === "rented" && activeContract ? (
                  <div className="flex items-center justify-between text-xs gap-2">
                    <div className="flex items-center gap-1.5 text-slate-800 min-w-0 flex-1">
                      <User className="w-3.5 h-3.5 text-slate-400 shrink-0" />
                      <span className="capitalize font-medium text-slate-800 truncate">
                        {activeContract.driver_name}
                      </span>
                    </div>
                    <div className="text-right shrink-0">
                      <div className="font-bold text-blue-600 text-sm">
                        {formatUSD(activeContract.monthly_amount)} / oy
                      </div>
                      {activeContract.next_due_date && (
                        <div className="text-xs text-slate-500 flex items-center justify-end gap-1 mt-0.5">
                          <Calendar className="w-3 h-3 text-slate-400" />
                          <span>To&apos;lov: {formatDate(activeContract.next_due_date)}</span>
                        </div>
                      )}
                    </div>
                  </div>
                ) : (
                  <div className="flex items-center justify-between text-xs text-slate-500">
                    <span className="italic text-slate-400">Faol shartnoma yo&apos;q</span>
                    <span className="font-semibold text-slate-600">
                      Standart: {formatUSD(car.default_price)}
                    </span>
                  </div>
                )}
              </div>
            );
          })}
        </div>
      )}
    </div>
  );
}

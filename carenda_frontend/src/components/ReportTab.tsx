"use client";

import React, { useEffect, useRef } from "react";
import { ChevronLeft, TrendingUp } from "lucide-react";
import { DashboardResponse } from "@/types/fleet";
import { formatUSD } from "@/lib/utils";

interface ReportTabProps {
  dashboard: DashboardResponse | null;
  onBack: () => void;
}

export function ReportTab({ dashboard, onBack }: ReportTabProps) {
  // Kept in a ref so that a new onBack on each render does not re-subscribe the button.
  const onBackRef = useRef(onBack);
  useEffect(() => {
    onBackRef.current = onBack;
  }, [onBack]);

  // Telegram's own "back" returns to the home tab instead of closing the app.
  useEffect(() => {
    const backBtn = (
      window.Telegram?.WebApp as unknown as
        | {
            BackButton?: {
              show: () => void;
              hide: () => void;
              onClick: (cb: () => void) => void;
              offClick: (cb: () => void) => void;
            };
          }
        | undefined
    )?.BackButton;
    if (!backBtn) return;
    backBtn.show();
    // While a dialog is open, DialogA11y owns "back" (it closes the dialog instead).
    const handleBack = () => {
      if (document.documentElement.dataset.dialogOpen) return;
      onBackRef.current();
    };
    backBtn.onClick(handleBack);
    return () => {
      backBtn.offClick(handleBack);
      backBtn.hide();
    };
  }, []);

  const totalExpectedNum = parseFloat(dashboard?.total_expected_usd || "0");
  const totalCollectedNum = parseFloat(dashboard?.total_collected_usd || "0");
  const overallProgress =
    totalExpectedNum > 0
      ? Math.min(100, Math.round((totalCollectedNum / totalExpectedNum) * 1000) / 10)
      : 0;

  return (
    <div className="space-y-3 pb-28">
      {/* Page Header */}
      <div className="flex items-center gap-3">
        <button
          type="button"
          onClick={onBack}
          aria-label="Asosiy sahifaga qaytish"
          className="w-10 h-10 shrink-0 flex items-center justify-center bg-white border border-slate-100 rounded-full text-slate-600 hover:text-slate-900 shadow-xs transition active:scale-95 cursor-pointer"
        >
          <ChevronLeft className="w-5 h-5" />
        </button>
        <div className="min-w-0">
          <h1 className="text-xl font-bold text-slate-900 leading-tight">Hisobot</h1>
          <p className="text-xs text-slate-500">Tushum, qarz va shu oy natijasi</p>
        </div>
      </div>

      {!dashboard ? (
        <div className="space-y-3 animate-pulse">
          <div className="h-40 bg-white/70 border border-slate-100 rounded-3xl p-5 shadow-xs flex flex-col justify-between">
            <div className="h-4 bg-slate-200 rounded w-1/3" />
            <div className="h-8 bg-slate-200 rounded w-1/2" />
            <div className="h-3 bg-slate-200 rounded w-full" />
            <div className="h-2 bg-slate-200 rounded w-full" />
          </div>
          <div className="h-52 bg-white/70 border border-slate-100 rounded-3xl shadow-xs" />
          <div className="h-24 bg-white/70 border border-slate-100 rounded-3xl shadow-xs" />
        </div>
      ) : (
        <>
          {/* All-time collected and portfolio overview */}
          <div className="bg-gradient-to-br from-slate-900 via-indigo-950 to-blue-950 text-white px-4 py-4 rounded-3xl shadow-md border border-indigo-900/40 space-y-2.5">
            <div className="flex items-center justify-between gap-2 text-xs text-indigo-200 font-medium">
              <span className="flex items-center gap-1.5 font-semibold uppercase tracking-wider text-[12px] text-blue-300">
                <TrendingUp className="w-4 h-4 text-emerald-400 shrink-0" />
                Jami yig&apos;ilgan tushum
              </span>
              <span className="shrink-0 whitespace-nowrap px-2.5 py-0.5 rounded-full bg-emerald-500/20 text-emerald-300 border border-emerald-500/30 font-bold text-[12px]">
                {overallProgress}% yig&apos;ildi
              </span>
            </div>

            {/* Collected amount across all contracts */}
            <div>
              <p className="text-3xl font-black tracking-tight text-white leading-tight whitespace-nowrap">
                {formatUSD(dashboard.total_collected_usd)}
              </p>
              <div className="flex items-center justify-between text-[12px] text-indigo-200/80 pt-0.5 flex-wrap gap-x-3 gap-y-0.5">
                <span className="whitespace-nowrap">
                  Jami shartnoma qiymati: <strong className="text-white font-bold">{formatUSD(dashboard.total_expected_usd)}</strong>
                </span>
                <span className="whitespace-nowrap text-rose-300 font-semibold">
                  Qoldiq qarz: {formatUSD(dashboard.total_remaining_usd)}
                </span>
              </div>
            </div>

            {/* Overall Progress Bar */}
            <div
              className="w-full bg-white/10 rounded-full h-2 overflow-hidden"
              role="progressbar"
              aria-valuenow={overallProgress}
              aria-valuemin={0}
              aria-valuemax={100}
              aria-label="Yig'ilgan ulush"
            >
              <div
                className="bg-gradient-to-r from-emerald-400 to-cyan-400 h-2 rounded-full transition-all duration-500"
                style={{ width: `${overallProgress}%` }}
              />
            </div>
          </div>

          {/* Current month */}
          <div className="bg-white px-4 py-3.5 rounded-3xl border border-slate-100 shadow-xs space-y-2.5">
            <h2 className="font-bold text-sm text-slate-900">Bu oy</h2>

            <div className="space-y-1">
              <div className="flex items-center justify-between gap-2 text-sm">
                <span className="text-slate-700">Yig&apos;ilgan</span>
                <span className="whitespace-nowrap font-bold text-emerald-600">
                  {formatUSD(dashboard.this_month_received_usd ?? "0.00")}
                </span>
              </div>
              <div className="flex items-center justify-between gap-2 text-xs text-slate-500 pl-3">
                <span className="min-w-0">Oylik to&apos;lovlardan</span>
                <span className="whitespace-nowrap">
                  {formatUSD(dashboard.this_month_received_installments_usd ?? "0.00")}
                </span>
              </div>
              <div className="flex items-center justify-between gap-2 text-xs text-slate-500 pl-3">
                <span className="min-w-0">Boshlang&apos;ich to&apos;lovlardan</span>
                <span className="whitespace-nowrap">
                  {formatUSD(dashboard.this_month_received_initial_usd ?? "0.00")}
                </span>
              </div>
            </div>

            <div className="flex items-center justify-between gap-2 text-sm border-t border-slate-100 pt-2.5">
              <span className="min-w-0 text-slate-700">
                Kutilayotgan{" "}
                <span className="text-xs text-slate-500">
                  ({dashboard.this_month_pending_count ?? 0} ta to&apos;lov)
                </span>
              </span>
              <span className="whitespace-nowrap font-bold text-slate-900">
                {formatUSD(dashboard.this_month_pending_usd ?? "0.00")}
              </span>
            </div>

            <div className="flex items-center justify-between gap-2 text-sm border-t border-slate-100 pt-2.5">
              <span className="min-w-0 text-slate-700">
                Muddati o&apos;tgan{" "}
                <span className="text-xs text-slate-500">
                  ({dashboard.overdue_count ?? 0} ta shartnoma)
                </span>
              </span>
              <span className="whitespace-nowrap font-bold text-rose-600">
                {formatUSD(dashboard.total_overdue_usd ?? "0.00")}
              </span>
            </div>

            <p className="text-[12px] text-slate-400 leading-snug">
              Yig&apos;ilgan: shu oyda qabul qilingan pullar. Kutilayotgan: muddati bugundan oy
              oxirigacha bo&apos;lgan to&apos;lovlar.
            </p>
          </div>

          {/* Contracts */}
          <div className="bg-white px-4 py-3.5 rounded-3xl border border-slate-100 shadow-xs space-y-2">
            <h2 className="font-bold text-sm text-slate-900">Shartnomalar</h2>
            <div className="flex items-center justify-between gap-2 text-sm">
              <span className="text-slate-700">Faol</span>
              <span className="whitespace-nowrap font-bold text-slate-900">
                {dashboard.active_contracts_count ?? 0} ta
              </span>
            </div>
            <div className="flex items-center justify-between gap-2 text-sm">
              <span className="text-slate-700">Yopilgan</span>
              <span className="whitespace-nowrap font-bold text-slate-900">
                {dashboard.completed_contracts_count ?? 0} ta
              </span>
            </div>
          </div>
        </>
      )}
    </div>
  );
}

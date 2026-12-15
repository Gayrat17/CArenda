"use client";

import React, { useState } from "react";
import type { ContractFilter } from "@/components/CarsTab";
import { useRouter } from "next/navigation";
import {
  TrendingUp,
  AlertCircle,
  Clock,
  Phone,
  CheckCircle2,
  ShieldCheck,
  FileSpreadsheet,
  Copy,
  Check,
  MessageSquare,
  Lock,
  PlusCircle,
  CalendarClock,
  Calendar,
  FileText,
  ChevronRight,
  Zap,
} from "lucide-react";
import {
  DashboardResponse,
  OverduePaymentItem,
  UpcomingPaymentItem,
  User,
} from "@/types/fleet";
import {
  formatDate,
  formatUSD,
  cleanPhoneNumber,
} from "@/lib/utils";
import { downloadExcelReport } from "@/lib/api";
import { notifyError } from "@/lib/notify";
import { resolveUserIdentity } from "@/lib/identity";

interface DashboardTabProps {
  user: User | null;
  dashboard: DashboardResponse | null;
  onPaymentClick: (payment: OverduePaymentItem | UpcomingPaymentItem) => void;
  onRefresh: () => void;
  onNavigateTab: (tab: "dashboard" | "cars" | "contract" | "settings") => void;
  /** Opens the contracts tab pre-filtered (KPI cards deep-link into it). */
  onOpenContracts: (filter: ContractFilter) => void;
}

export function DashboardTab({
  user,
  dashboard,
  onPaymentClick,
  onNavigateTab,
  onOpenContracts,
}: DashboardTabProps) {
  const router = useRouter();
  const [downloadingExcel, setDownloadingExcel] = useState(false);
  const [copiedCode, setCopiedCode] = useState(false);
  // null until the user picks a tab; until then the first non-empty list is shown.
  const [pickedListTab, setActiveListTab] = useState<"overdue" | "upcoming" | null>(null);

  // Clickable KPI cards behave like buttons for keyboard and screen-reader users too.
  const cardProps = (action: () => void) => ({
    onClick: action,
    role: "button" as const,
    tabIndex: 0,
    onKeyDown: (e: React.KeyboardEvent) => {
      if (e.key === "Enter" || e.key === " ") {
        e.preventDefault();
        action();
      }
    },
  });

  // KPI cards switch the list below and bring it into view; the list sits under the fold.
  const showList = (tab: "overdue" | "upcoming") => {
    setActiveListTab(tab);
    const reduceMotion = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    document.getElementById("attention-list")?.scrollIntoView({
      behavior: reduceMotion ? "auto" : "smooth",
      block: "start",
    });
  };

  const handleCopyTenantCode = async () => {
    if (!user?.tenant_code) return;
    try {
      await navigator.clipboard.writeText(user.tenant_code);
      setCopiedCode(true);
      setTimeout(() => setCopiedCode(false), 2000);
    } catch {
      // ignore clipboard error
    }
  };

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

  const identity = resolveUserIdentity(user);
  const overdueList = dashboard?.overdue_payments || [];
  const upcomingList = dashboard?.upcoming_payments || [];
  const overdueCount = dashboard?.overdue_count ?? overdueList.length;
  const upcomingCount = dashboard?.upcoming_count ?? upcomingList.length;
  const activeListTab =
    pickedListTab ?? (overdueCount === 0 && upcomingCount > 0 ? "upcoming" : "overdue");

  const totalContracts =
    dashboard?.total_contracts_count ??
    (dashboard?.active_contracts_count || 0) +
      (dashboard?.completed_contracts_count || 0);

  const totalExpectedNum = parseFloat(dashboard?.total_expected_usd || "0");
  const totalCollectedNum = parseFloat(dashboard?.total_collected_usd || "0");
  const overallProgress =
    totalExpectedNum > 0
      ? Math.min(100, Math.round((totalCollectedNum / totalExpectedNum) * 1000) / 10)
      : 0;

  // Still to be collected this month (what is already paid is not "kutilmoqda").
  const thisMonthRemainingNum = parseFloat(
    dashboard?.this_month_remaining_usd || "0"
  );

  return (
    <div className="space-y-3 pb-28">
      {/* 1. Top Header: brand row doubles as the subscription row, then identity */}
      <div className="bg-white px-4 py-3.5 rounded-3xl border border-slate-100 shadow-xs space-y-1.5">
        <div className="flex items-center justify-between gap-2">
          <span className="text-[12px] font-semibold text-blue-600 uppercase tracking-wider">
            Carenda
          </span>
          {/* Subscription badge + contract limit */}
          <div className="flex items-center gap-2 shrink-0">
            <span className="text-[12px] text-slate-500 font-medium">
              {user?.plan === "standard"
                ? `${dashboard?.active_contracts_count || 0} ta (Cheksiz)`
                : `${dashboard?.active_contracts_count || 0} / ${user?.free_max_contracts ?? 3} shartnoma`}
            </span>
            <button
              type="button"
              onClick={() => router.push("/subscription")}
              className={`px-2.5 py-0.5 text-xs font-semibold rounded-full transition cursor-pointer flex items-center gap-1 shadow-2xs ${
                user?.is_frozen
                  ? "bg-rose-100 hover:bg-rose-200 text-rose-800 border border-rose-200"
                  : user?.plan === "standard"
                  ? "bg-blue-100 hover:bg-blue-200 text-blue-800 border border-blue-200/60"
                  : "bg-emerald-100 hover:bg-emerald-200 text-emerald-800 border border-emerald-200/60"
              }`}
              title="Tariflar va obuna"
            >
              <span>
                {user?.is_frozen
                  ? "Muzlatilgan"
                  : user?.plan === "standard"
                  ? "Standart"
                  : "Free"}
              </span>
              <span className="text-[12px] opacity-70 font-bold">›</span>
            </button>
          </div>
        </div>

        <h1
          suppressHydrationWarning
          className="text-xl font-extrabold text-slate-900 leading-tight truncate"
        >
          {identity.fullName}
        </h1>

        {/* Role badge, tenant code and Telegram username share one wrapping row */}
        <div className="flex items-center gap-1.5 flex-wrap">
          <span
            suppressHydrationWarning
            className="px-2 py-0.5 text-[12px] font-bold uppercase bg-blue-100 text-blue-800 rounded-md"
          >
            Arendator
          </span>
          {user?.tenant_code && (
            <button
              type="button"
              onClick={handleCopyTenantCode}
              className="inline-flex items-center gap-1.5 px-2.5 py-0.5 text-xs font-mono font-bold bg-blue-50 hover:bg-blue-100 text-blue-700 border border-blue-200 rounded-lg transition active:scale-95"
              title="Arendator kodi (nusxalash uchun bosing)"
            >
              {copiedCode ? (
                <Check className="w-3.5 h-3.5 text-emerald-600" />
              ) : (
                <Copy className="w-3.5 h-3.5" />
              )}
              <span>{user.tenant_code}</span>
            </button>
          )}
          {identity.username && (
            <a
              href={`https://t.me/${identity.username}`}
              target="_blank"
              rel="noopener noreferrer"
              className="inline-flex items-center gap-1 text-xs font-bold text-sky-700 hover:text-sky-800 bg-sky-50 hover:bg-sky-100 px-2.5 py-0.5 rounded-lg border border-sky-200/80 transition"
              title="Telegram profili"
            >
              <span>@{identity.username}</span>
            </a>
          )}
        </div>
      </div>

      {/* Urgent Frozen / Expired Subscription Enforcement Banner */}
      {user && (user.is_frozen || user.is_subscription_active === false) && (
        <div
          onClick={() => router.push("/subscription")}
          className="bg-gradient-to-r from-rose-600 to-red-600 text-white p-4 rounded-2xl shadow-md space-y-2.5 cursor-pointer hover:brightness-105 transition"
        >
          <div className="flex items-start gap-3">
            <div className="p-2 bg-white/20 rounded-xl shrink-0">
              <AlertCircle className="w-5 h-5 text-white" />
            </div>
            <div className="flex-1 min-w-0">
              <h3 className="font-bold text-sm">
                {user.is_frozen ? "❄️ Hisobingiz muzlatilgan" : "⚠️ Obuna muddati tugagan"}
              </h3>
              <p className="text-xs text-rose-100 mt-0.5 leading-relaxed">
                {user.is_frozen
                  ? "Yangi shartnoma tuzish va tahrirlash vaqtincha cheklangan. Paynet orqali to'lov qilib faollashtiring."
                  : "Free sinov yoki Standart obuna muddatingiz tugadi. Davom etish uchun Standart tarifga o'ting."}
              </p>
            </div>
          </div>
          <div className="flex items-center justify-end">
            <span className="inline-flex items-center gap-1.5 px-3 py-1.5 bg-white text-rose-700 font-bold text-xs rounded-xl shadow-xs">
              <Zap className="w-3.5 h-3.5" />
              <span>Obunani faollashtirish</span>
              <ChevronRight className="w-3.5 h-3.5" />
            </span>
          </div>
        </div>
      )}

      {/* Skeletons while initial dashboard data is loading */}
      {!dashboard ? (
        <div className="space-y-3 animate-pulse">
          <div className="h-44 bg-white/70 border border-slate-100 rounded-3xl p-5 shadow-xs flex flex-col justify-between">
            <div className="h-4 bg-slate-200 rounded w-1/3" />
            <div className="h-8 bg-slate-200 rounded w-1/2" />
            <div className="h-3 bg-slate-200 rounded w-full" />
            <div className="h-6 bg-slate-200 rounded w-full" />
          </div>
          <div className="grid grid-cols-2 gap-2.5">
            {[1, 2, 3, 4].map((i) => (
              <div
                key={i}
                className="h-24 bg-white/70 border border-slate-100 rounded-2xl p-4 shadow-xs space-y-2"
              >
                <div className="h-3 bg-slate-200 rounded w-2/3" />
                <div className="h-5 bg-slate-200 rounded w-1/2" />
                <div className="h-2.5 bg-slate-200 rounded w-3/4" />
              </div>
            ))}
          </div>
          <div className="grid grid-cols-2 gap-2">
            <div className="h-11 bg-slate-200 rounded-2xl" />
            <div className="h-11 bg-slate-200 rounded-2xl" />
          </div>
          <div className="h-40 bg-white/70 border border-slate-100 rounded-3xl" />
        </div>
      ) : (
        <>
          {/* 2. Primary Financial Hero Card (All-time Collected & Portfolio Overview) */}
          <div className="bg-gradient-to-br from-slate-900 via-indigo-950 to-blue-950 text-white px-4 py-4 rounded-3xl shadow-md border border-indigo-900/40 space-y-2.5">
            <div className="flex items-center justify-between text-xs text-indigo-200 font-medium">
              <span className="flex items-center gap-1.5 font-semibold uppercase tracking-wider text-[12px] text-blue-300">
                <TrendingUp className="w-4 h-4 text-emerald-400" />
                Jami yig&apos;ilgan tushum
              </span>
              <span className="px-2.5 py-0.5 rounded-full bg-emerald-500/20 text-emerald-300 border border-emerald-500/30 font-bold text-[12px]">
                {overallProgress}% yig&apos;ildi
              </span>
            </div>

            {/* Collected amount across all contracts */}
            <div>
              <p className="text-3xl font-black tracking-tight text-white leading-tight">
                {formatUSD(dashboard.total_collected_usd)}
              </p>
              <div className="flex items-center justify-between text-[12px] text-indigo-200/80 pt-0.5 flex-wrap gap-x-3 gap-y-0.5">
                <span>
                  Jami shartnoma qiymati: <strong className="text-white font-bold">{formatUSD(dashboard.total_expected_usd)}</strong>
                </span>
                <span className="text-rose-300 font-semibold">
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

            {/* Left to collect this month (active count is already on its KPI card) */}
            {thisMonthRemainingNum > 0 && (
              <div className="flex items-center gap-1.5 text-[12px]">
                <span className="text-indigo-300">Bu oy kutilmoqda:</span>
                <span className="font-bold text-emerald-300">
                  {formatUSD(dashboard.this_month_remaining_usd || "0.00")}
                </span>
              </div>
            )}
          </div>

          {/* 3. KPI Summary Grid (2x2) */}
          <div className="grid grid-cols-2 gap-2.5">
            {/* Card 1: Active Contracts */}
            <div
              {...cardProps(() => onOpenContracts("active"))}
              className="bg-white px-3 py-2.5 rounded-2xl border border-slate-100 shadow-xs space-y-0.5 cursor-pointer transition active:scale-98 hover:border-blue-200"
            >
              <div className="flex items-center text-xs">
                <span className="font-semibold text-slate-700 flex items-center gap-1.5 min-w-0">
                  <FileText className="w-4 h-4 text-blue-600 shrink-0" aria-hidden />
                  <span className="truncate">Faol shartnomalar</span>
                </span>
              </div>
              <p className="text-xl font-extrabold text-slate-900">
                {dashboard.active_contracts_count || 0} ta
              </p>
              <p className="text-[12px] text-slate-400 flex items-center justify-between">
                <span>Jami: {totalContracts} ta</span>
                <span className="text-blue-600 font-semibold flex items-center">
                  Ko&apos;rish <ChevronRight className="w-2.5 h-2.5" />
                </span>
              </p>
            </div>

            {/* Card 2: Overdue Payments */}
            <div
              {...cardProps(() => showList("overdue"))}
              className={`px-3 py-2.5 rounded-2xl border shadow-xs space-y-0.5 cursor-pointer transition active:scale-98 ${
                overdueCount > 0
                  ? "bg-rose-50/70 border-rose-200/80 hover:border-rose-300"
                  : "bg-white border-slate-100 hover:border-slate-200"
              }`}
            >
              <div className="flex items-center text-xs">
                <span className="font-semibold text-rose-800 flex items-center gap-1.5 min-w-0">
                  <AlertCircle className="w-4 h-4 text-rose-600 shrink-0" aria-hidden />
                  <span className="truncate">Muddati o&apos;tgan</span>
                </span>
              </div>
              <p className="text-xl font-extrabold text-rose-600">
                {overdueCount} ta shartnoma
              </p>
              <p className="text-[12px] text-rose-700/80 font-medium">
                Qarz: {formatUSD(dashboard.total_overdue_usd || "0.00")}
              </p>
            </div>

            {/* Card 3: Upcoming Payments (Next 7 Days) */}
            <div
              {...cardProps(() => showList("upcoming"))}
              className={`px-3 py-2.5 rounded-2xl border shadow-xs space-y-0.5 cursor-pointer transition active:scale-98 ${
                upcomingCount > 0
                  ? "bg-amber-50/70 border-amber-200/80 hover:border-amber-300"
                  : "bg-white border-slate-100 hover:border-slate-200"
              }`}
            >
              <div className="flex items-center text-xs">
                <span className="font-semibold text-amber-800 flex items-center gap-1.5 min-w-0">
                  <CalendarClock className="w-4 h-4 text-amber-700 shrink-0" aria-hidden />
                  <span className="truncate">Yaqin 7 kunda</span>
                </span>
              </div>
              <p className="text-xl font-extrabold text-amber-800">
                {upcomingCount} ta to&apos;lov
              </p>
              <p className="text-[12px] text-amber-700/80 font-medium">
                Kutilmoqda: {formatUSD(dashboard.total_upcoming_usd || "0.00")}
              </p>
            </div>

            {/* Card 4: Completed Contracts */}
            <div
              {...cardProps(() => onOpenContracts("closed"))}
              className="bg-emerald-50/60 px-3 py-2.5 rounded-2xl border border-emerald-100 shadow-xs space-y-0.5 cursor-pointer transition active:scale-98 hover:border-emerald-200"
            >
              <div className="flex items-center text-xs">
                <span className="font-semibold text-emerald-800 flex items-center gap-1.5 min-w-0">
                  <CheckCircle2 className="w-4 h-4 text-emerald-600 shrink-0" aria-hidden />
                  <span className="truncate">Yopilgan</span>
                </span>
              </div>
              <p className="text-xl font-extrabold text-emerald-800">
                {dashboard.completed_contracts_count || 0} ta
              </p>
              <p className="text-[12px] text-emerald-700/80 font-medium flex items-center justify-between">
                <span>Arxivda</span>
                <span className="text-emerald-700 font-semibold flex items-center">
                  Ko&apos;rish <ChevronRight className="w-2.5 h-2.5" />
                </span>
              </p>
            </div>
          </div>

          {/* 4. Quick Actions Bar */}
          <div className="grid grid-cols-2 gap-2">
            <button
              type="button"
              onClick={() => onNavigateTab("contract")}
              className="flex items-center justify-center gap-2 py-3 px-3.5 bg-blue-600 hover:bg-blue-700 active:scale-98 text-white rounded-2xl text-xs font-bold shadow-xs transition cursor-pointer"
            >
              <PlusCircle className="w-4 h-4 shrink-0" />
              <span>Yangi shartnoma</span>
            </button>

            <button
              type="button"
              onClick={handleDownloadExcel}
              disabled={downloadingExcel}
              className="flex items-center justify-center gap-2 py-3 px-3.5 bg-white hover:bg-slate-50 active:scale-98 text-slate-700 border border-slate-200/90 rounded-2xl text-xs font-semibold shadow-2xs transition disabled:opacity-50 cursor-pointer"
            >
              <FileSpreadsheet className="w-4 h-4 text-emerald-600 shrink-0" />
              <span className="truncate">
                {downloadingExcel ? "Tayyorlanmoqda..." : "Excel hisobot"}
              </span>
            </button>
          </div>

          {/* 5. "Diqqat talab qiladi" Actionable Section with Segmented Tabs */}
          <div id="attention-list" className="space-y-2.5 pt-1 scroll-mt-4">
            <div className="flex items-center justify-between px-1">
              <h2 className="text-base font-extrabold text-slate-900">
                Diqqat talab qiladi
              </h2>
            </div>

            {/* Segmented Filter Buttons */}
            <div className="grid grid-cols-2 gap-1.5 p-1 bg-slate-100/90 rounded-2xl">
              <button
                type="button"
                onClick={() => setActiveListTab("overdue")}
                className={`py-2 px-3 rounded-xl text-xs font-bold transition flex items-center justify-center gap-1.5 cursor-pointer ${
                  activeListTab === "overdue"
                    ? "bg-white text-rose-700 shadow-xs"
                    : "text-slate-600 hover:text-slate-900"
                }`}
              >
                <AlertCircle className="w-3.5 h-3.5 text-rose-500 shrink-0" />
                <span>Muddati o&apos;tgan</span>
                <span
                  className={`px-1.5 py-0.2 rounded-full text-[12px] ${
                    activeListTab === "overdue"
                      ? "bg-rose-100 text-rose-700 font-bold"
                      : "bg-slate-200 text-slate-600 font-semibold"
                  }`}
                >
                  {overdueCount}
                </span>
              </button>

              <button
                type="button"
                onClick={() => setActiveListTab("upcoming")}
                className={`py-2 px-3 rounded-xl text-xs font-bold transition flex items-center justify-center gap-1.5 cursor-pointer ${
                  activeListTab === "upcoming"
                    ? "bg-white text-amber-800 shadow-xs"
                    : "text-slate-600 hover:text-slate-900"
                }`}
              >
                <CalendarClock className="w-3.5 h-3.5 text-amber-600 shrink-0" />
                <span>Yaqin to&apos;lovlar</span>
                <span
                  className={`px-1.5 py-0.2 rounded-full text-[12px] ${
                    activeListTab === "upcoming"
                      ? "bg-amber-100 text-amber-800 font-bold"
                      : "bg-slate-200 text-slate-600 font-semibold"
                  }`}
                >
                  {upcomingCount}
                </span>
              </button>
            </div>

            {/* TAB 1: Overdue Payments List */}
            {activeListTab === "overdue" && (
              <div className="space-y-2.5">
                {overdueList.length === 0 ? (
                  <div className="flex items-center gap-3 px-4 py-3 bg-white border border-slate-100 rounded-2xl shadow-xs">
                    <div className="w-9 h-9 bg-emerald-100 text-emerald-600 rounded-full flex items-center justify-center shrink-0">
                      <ShieldCheck className="w-5 h-5" />
                    </div>
                    <div className="min-w-0">
                      <h3 className="font-semibold text-slate-900 text-sm">
                        Qarzdorliklar mavjud emas
                      </h3>
                      <p className="text-xs text-slate-500">
                        Barcha to&apos;lovlar o&apos;z vaqtida amalga oshirilgan.
                      </p>
                    </div>
                  </div>
                ) : (
                  overdueList.map((item) => (
                    <div
                      key={item.id}
                      className="p-4 bg-white border border-rose-100/90 rounded-2xl shadow-xs flex flex-col gap-3 transition hover:border-rose-300"
                    >
                      <div className="flex items-start justify-between gap-2">
                        <div className="space-y-0.5">
                          <div className="flex items-center gap-2">
                            <span className="font-bold text-slate-900 text-sm">
                              {item.car_name}
                            </span>
                            <span className="px-1.5 py-0.5 text-[12px] font-mono font-semibold bg-slate-100 text-slate-700 rounded">
                              {item.plate_number}
                            </span>
                          </div>
                          <p className="text-xs text-slate-600 font-medium capitalize">
                            👤 {item.driver_name}
                          </p>
                        </div>

                        <div className="flex flex-col items-end">
                          <span className="text-sm font-extrabold text-rose-600">
                            {formatUSD(item.overdue_total ?? item.remaining_amount)}
                          </span>
                          <span className="text-[12px] text-slate-400">
                            {(item.overdue_months ?? 1) > 1
                              ? `${item.overdue_months} oylik qarz`
                              : "qarz"}
                          </span>
                        </div>
                      </div>

                      {item.comment && (
                        <div className="flex items-start gap-2 px-3 py-2 bg-amber-50/90 border border-amber-200/80 rounded-xl text-xs text-amber-900">
                          <MessageSquare className="w-3.5 h-3.5 text-amber-600 shrink-0 mt-0.5" />
                          <div className="min-w-0 flex-1">
                            <span className="font-semibold text-[12px] text-amber-700 uppercase tracking-wide block">
                              Izoh:
                            </span>
                            <span className="text-xs break-words leading-tight">
                              {item.comment}
                            </span>
                          </div>
                        </div>
                      )}

                      <div className="flex items-center justify-between text-xs pt-2 border-t border-slate-50 flex-wrap gap-2">
                        <div className="flex items-center gap-1.5 text-rose-600 font-medium">
                          <Clock className="w-3.5 h-3.5 shrink-0" />
                          <span>
                            {item.days_overdue === 0 ? (
                              <span className="font-bold text-amber-600">
                                Bugun to&apos;lov kuni ({formatDate(item.due_date)})
                              </span>
                            ) : (
                              <>
                                {(item.overdue_months ?? 1) > 1 ? "Eng eski muddat" : "Muddati"}:{" "}
                                {formatDate(item.due_date)} (
                                <span className="font-bold">
                                  {item.days_overdue} kun kechikdi
                                </span>
                                )
                              </>
                            )}
                          </span>
                        </div>

                        <div className="flex items-center gap-2">
                          {item.driver_phone && (
                            <a
                              href={`tel:${cleanPhoneNumber(item.driver_phone)}`}
                              onClick={(e) => e.stopPropagation()}
                              className="p-2 bg-blue-50 hover:bg-blue-100 active:scale-95 text-blue-600 rounded-lg border border-blue-200/60 transition cursor-pointer flex items-center justify-center shadow-2xs"
                              title="Haydovchiga qo'ng'iroq qilish"
                            >
                              <Phone className="w-3.5 h-3.5" />
                            </a>
                          )}
                          {item.can_pay === false ? (
                            <button
                              type="button"
                              disabled
                              className="px-3 py-1.5 bg-slate-100 text-slate-400 font-semibold rounded-lg text-xs cursor-not-allowed select-none border border-slate-200 flex items-center gap-1 opacity-80"
                              title="Oldingi oylar to'lovi to'liq yopilmaguncha bu oyni to'lab bo'lmaydi"
                            >
                              <Lock className="w-3.5 h-3.5 text-slate-400" />
                              Oldingi oy to&apos;lanmagan
                            </button>
                          ) : (
                            <button
                              type="button"
                              onClick={() => onPaymentClick(item)}
                              className="px-3 py-1.5 bg-blue-600 hover:bg-blue-700 active:scale-95 text-white font-semibold rounded-lg shadow-xs text-xs transition cursor-pointer"
                            >
                              To&apos;lov qabul qilish
                            </button>
                          )}
                        </div>
                      </div>
                    </div>
                  ))
                )}
              </div>
            )}

            {/* TAB 2: Upcoming Payments (Next 7 Days) */}
            {activeListTab === "upcoming" && (
              <div className="space-y-2.5">
                {upcomingList.length === 0 ? (
                  <div className="flex items-center gap-3 px-4 py-3 bg-white border border-slate-100 rounded-2xl shadow-xs">
                    <div className="w-9 h-9 bg-amber-100 text-amber-700 rounded-full flex items-center justify-center shrink-0">
                      <Calendar className="w-5 h-5" />
                    </div>
                    <div className="min-w-0">
                      <h3 className="font-semibold text-slate-900 text-sm">
                        Yaqin to&apos;lovlar yo&apos;q
                      </h3>
                      <p className="text-xs text-slate-500">
                        Keyingi 7 kun ichida kutilayotgan to&apos;lovlar mavjud emas.
                      </p>
                    </div>
                  </div>
                ) : (
                  upcomingList.map((item) => (
                    <div
                      key={item.id}
                      className="p-4 bg-white border border-amber-100/90 rounded-2xl shadow-xs flex flex-col gap-3 transition hover:border-amber-300"
                    >
                      <div className="flex items-start justify-between gap-2">
                        <div className="space-y-0.5">
                          <div className="flex items-center gap-2">
                            <span className="font-bold text-slate-900 text-sm">
                              {item.car_name}
                            </span>
                            <span className="px-1.5 py-0.5 text-[12px] font-mono font-semibold bg-slate-100 text-slate-700 rounded">
                              {item.plate_number}
                            </span>
                          </div>
                          <p className="text-xs text-slate-600 font-medium capitalize">
                            👤 {item.driver_name}
                          </p>
                        </div>

                        <div className="flex flex-col items-end">
                          <span className="text-sm font-extrabold text-blue-600">
                            {formatUSD(item.remaining_amount)}
                          </span>
                          <span className="text-[12px] text-slate-400">
                            kutilmoqda
                          </span>
                        </div>
                      </div>

                      {item.comment && (
                        <div className="flex items-start gap-2 px-3 py-2 bg-amber-50/90 border border-amber-200/80 rounded-xl text-xs text-amber-900">
                          <MessageSquare className="w-3.5 h-3.5 text-amber-600 shrink-0 mt-0.5" />
                          <div className="min-w-0 flex-1">
                            <span className="font-semibold text-[12px] text-amber-700 uppercase tracking-wide block">
                              Izoh:
                            </span>
                            <span className="text-xs break-words leading-tight">
                              {item.comment}
                            </span>
                          </div>
                        </div>
                      )}

                      <div className="flex items-center justify-between text-xs pt-2 border-t border-slate-50 flex-wrap gap-2">
                        <div className="flex items-center gap-1.5 text-amber-700 font-medium">
                          <CalendarClock className="w-3.5 h-3.5 shrink-0 text-amber-600" />
                          <span>
                            {item.days_until_due === 0 ? (
                              <span className="font-bold text-amber-700">
                                Bugun to&apos;lov kuni ({formatDate(item.due_date)})
                              </span>
                            ) : item.days_until_due === 1 ? (
                              <span className="font-bold text-blue-700">
                                Ertaga ({formatDate(item.due_date)})
                              </span>
                            ) : (
                              <>
                                Sana: {formatDate(item.due_date)} (
                                <span className="font-bold text-slate-700">
                                  {item.days_until_due} kundan keyin
                                </span>
                                )
                              </>
                            )}
                          </span>
                        </div>

                        <div className="flex items-center gap-2">
                          {item.driver_phone && (
                            <a
                              href={`tel:${cleanPhoneNumber(item.driver_phone)}`}
                              onClick={(e) => e.stopPropagation()}
                              className="p-2 bg-blue-50 hover:bg-blue-100 active:scale-95 text-blue-600 rounded-lg border border-blue-200/60 transition cursor-pointer flex items-center justify-center shadow-2xs"
                              title="Haydovchiga qo'ng'iroq qilish"
                            >
                              <Phone className="w-3.5 h-3.5" />
                            </a>
                          )}
                          {item.can_pay === false ? (
                            <button
                              type="button"
                              disabled
                              className="px-3 py-1.5 bg-slate-100 text-slate-400 font-semibold rounded-lg text-xs cursor-not-allowed select-none border border-slate-200 flex items-center gap-1 opacity-80"
                              title="Oldingi oylar to'lovi to'liq yopilmaguncha bu oyni to'lab bo'lmaydi"
                            >
                              <Lock className="w-3.5 h-3.5 text-slate-400" />
                              Oldingi oy to&apos;lanmagan
                            </button>
                          ) : (
                            <button
                              type="button"
                              onClick={() => onPaymentClick(item)}
                              className="px-3 py-1.5 bg-blue-600 hover:bg-blue-700 active:scale-95 text-white font-semibold rounded-lg shadow-xs text-xs transition cursor-pointer"
                            >
                              To&apos;lov qabul qilish
                            </button>
                          )}
                        </div>
                      </div>
                    </div>
                  ))
                )}
              </div>
            )}
          </div>

          {/* 6. Empty State if No Contracts exist at all */}
          {totalContracts === 0 && (
            <button
              type="button"
              onClick={() => onNavigateTab("contract")}
              className="w-full flex items-center gap-3 px-4 py-3 bg-blue-50/60 border border-blue-100 rounded-2xl text-left transition hover:border-blue-200 active:scale-98 cursor-pointer"
            >
              <div className="w-9 h-9 bg-blue-100 text-blue-600 rounded-full flex items-center justify-center shrink-0">
                <FileText className="w-5 h-5" />
              </div>
              <div className="min-w-0 flex-1">
                <h3 className="font-bold text-slate-900 text-sm">
                  Hali shartnoma yo&apos;q
                </h3>
                <p className="text-xs text-slate-600">
                  Birinchi shartnomani tuzib, hisob-kitoblarni boshlang.
                </p>
              </div>
              <ChevronRight className="w-4 h-4 text-blue-600 shrink-0" />
            </button>
          )}
        </>
      )}
    </div>
  );
}

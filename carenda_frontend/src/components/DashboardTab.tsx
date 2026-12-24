"use client";

import React, { useState } from "react";
import type { ContractFilter } from "@/components/CarsTab";
import { useRouter } from "next/navigation";
import {
  AlertCircle,
  Clock,
  Phone,
  MessageSquare,
  Lock,
  CalendarClock,
  CalendarCheck,
  FileText,
  ChevronRight,
  UserPlus,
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
import { resolveUserIdentity } from "@/lib/identity";
import { useTelegramFullscreen } from "@/lib/useTelegramFullscreen";

interface DashboardTabProps {
  user: User | null;
  dashboard: DashboardResponse | null;
  /** Why the last reload failed; null when it did not. */
  refreshFailed: "network" | "login" | null;
  onRefresh: () => Promise<void>;
  onPaymentClick: (payment: OverduePaymentItem | UpcomingPaymentItem) => void;
  onRemind: (payment: OverduePaymentItem) => void;
  onInvite: () => void;
  onAddContract: () => void;
  onOpenReport: () => void;
  /** Opens the contracts tab pre-filtered. */
  onOpenContracts: (filter: ContractFilter) => void;
}

type ListTab = "overdue" | "upcoming";
type PaymentItem = OverduePaymentItem | UpcomingPaymentItem;

const VISIBLE_ROWS = 3;

// An old cached dashboard lacks the monthly amounts: "$0.00" would be a false statement.
const monthAmount = (value: string | undefined) => (value === undefined ? "—" : formatUSD(value));

function CarLine({
  item,
  amount,
  amountClass,
  caption,
}: {
  item: PaymentItem;
  amount: string;
  amountClass: string;
  caption: string;
}) {
  return (
    <div className="flex items-start justify-between gap-2">
      <div className="space-y-0.5 min-w-0">
        <div className="flex items-center gap-2 flex-wrap">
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

      <div className="flex flex-col items-end shrink-0">
        <span className={`text-sm font-extrabold whitespace-nowrap ${amountClass}`}>
          {formatUSD(amount)}
        </span>
        <span className="text-[12px] text-slate-400">{caption}</span>
      </div>
    </div>
  );
}

function NoteBox({ item }: { item: PaymentItem }) {
  if (!item.comment) return null;
  return (
    <div className="flex items-start gap-2 px-3 py-2 bg-amber-50/90 border border-amber-200/80 rounded-xl text-xs text-amber-900">
      <MessageSquare className="w-3.5 h-3.5 text-amber-600 shrink-0 mt-0.5" />
      <div className="min-w-0 flex-1">
        <span className="font-semibold text-[12px] text-amber-700 uppercase tracking-wide block">
          {item.comment_date ? `Izoh · ${formatDate(item.comment_date)}` : "Izoh:"}
        </span>
        <span className="text-xs break-words leading-tight">
          {item.comment}
        </span>
      </div>
    </div>
  );
}

function PromiseLine({ item }: { item: OverduePaymentItem }) {
  if (!item.promised_date) return null;
  const date = formatDate(item.promised_date);
  const days = item.promised_in_days;

  let text = `Va'da qilingan sana: ${date}`;
  let color = "text-blue-700 font-medium";
  if (days === 0) {
    text = `Va'da qilingan sana: bugun (${date})`;
    color = "text-amber-700 font-bold";
  } else if (typeof days === "number" && days < 0) {
    text = `Va'da qilingan sana o'tdi: ${date} (${-days} kun oldin)`;
    color = "text-rose-600 font-bold";
  } else if (typeof days === "number") {
    text += ` (${days} kun qoldi)`;
  }

  return (
    <div className={`flex items-start gap-1.5 text-xs ${color}`}>
      <CalendarCheck className="w-3.5 h-3.5 shrink-0 mt-px" aria-hidden />
      <span className="min-w-0 break-words">{text}</span>
    </div>
  );
}

function CallButton({ phone }: { phone: string }) {
  if (!phone) return null;
  return (
    <a
      href={`tel:${cleanPhoneNumber(phone)}`}
      className="w-10 min-h-10 shrink-0 bg-blue-50 hover:bg-blue-100 active:scale-95 text-blue-600 rounded-lg border border-blue-200/60 transition cursor-pointer flex items-center justify-center shadow-2xs"
      title="Haydovchiga qo'ng'iroq qilish"
      aria-label="Haydovchiga qo'ng'iroq qilish"
    >
      <Phone className="w-3.5 h-3.5" />
    </a>
  );
}

function PayButton({
  item,
  onClick,
}: {
  item: PaymentItem;
  onClick: (payment: PaymentItem) => void;
}) {
  if (item.can_pay === false) {
    return (
      <button
        type="button"
        disabled
        className="flex-1 min-w-0 min-h-10 px-1 bg-slate-100 text-slate-400 font-semibold rounded-lg text-xs leading-tight cursor-not-allowed select-none border border-slate-200 flex items-center justify-center gap-1 opacity-80"
        title="Oldingi oylar to'lovi to'liq yopilmaguncha bu oyni to'lab bo'lmaydi"
      >
        <Lock className="w-3.5 h-3.5 text-slate-400 shrink-0" />
        Oldingi oy to&apos;lanmagan
      </button>
    );
  }
  return (
    <button
      type="button"
      onClick={() => onClick(item)}
      className="flex-1 min-w-0 min-h-10 px-1 bg-blue-600 hover:bg-blue-700 active:scale-95 text-white font-semibold rounded-lg shadow-xs text-xs leading-tight transition cursor-pointer"
    >
      To&apos;lov qabul qilish
    </button>
  );
}

function OverdueCard({
  item,
  onPaymentClick,
  onRemind,
}: {
  item: OverduePaymentItem;
  onPaymentClick: (payment: PaymentItem) => void;
  onRemind: (payment: OverduePaymentItem) => void;
}) {
  const installments = item.installments ?? [];
  const months = installments.length || item.overdue_months || 1;

  return (
    <div className="p-4 bg-white border border-rose-100/90 rounded-2xl shadow-xs flex flex-col gap-3 transition hover:border-rose-300">
      <CarLine
        item={item}
        amount={item.overdue_total ?? item.remaining_amount}
        amountClass="text-rose-600"
        caption={months > 1 ? `${months} oylik qarz` : "qarz"}
      />
      <NoteBox item={item} />
      <PromiseLine item={item} />

      {installments.length > 1 ? (
        <ul className="px-3 py-2 bg-rose-50/70 rounded-xl space-y-1 text-xs">
          {installments.map((row) => (
            <li key={row.id} className="flex items-center justify-between gap-2">
              <span className="text-rose-700 font-medium">
                {formatDate(row.due_date)} ·{" "}
                {row.days_overdue === 0 ? "bugun to'lov kuni" : `${row.days_overdue} kun kechikdi`}
              </span>
              <span className="font-bold text-slate-900 whitespace-nowrap">
                {formatUSD(row.remaining_amount)}
              </span>
            </li>
          ))}
        </ul>
      ) : (
        <div className="flex items-center gap-1.5 text-xs text-rose-600 font-medium">
          <Clock className="w-3.5 h-3.5 shrink-0" />
          <span>
            {item.days_overdue === 0 ? (
              <span className="font-bold text-amber-600">
                Bugun to&apos;lov kuni ({formatDate(item.due_date)})
              </span>
            ) : (
              <>
                {months > 1 ? "Eng eski muddat" : "Muddati"}: {formatDate(item.due_date)} (
                <span className="font-bold">{item.days_overdue} kun kechikdi</span>)
              </>
            )}
          </span>
        </div>
      )}

      <div className="flex items-stretch gap-1.5 pt-3 border-t border-slate-50">
        <CallButton phone={item.driver_phone} />
        <button
          type="button"
          onClick={() => onRemind(item)}
          disabled={item.reminded_today}
          className="flex-1 min-w-0 min-h-10 px-1 bg-white hover:bg-blue-50 active:scale-95 text-blue-700 border border-blue-200 font-semibold rounded-lg text-xs leading-tight transition cursor-pointer disabled:bg-slate-50 disabled:text-slate-500 disabled:border-slate-200 disabled:cursor-default"
        >
          {item.reminded_today ? "✓ Bugun yuborildi" : "Eslatma yuborish"}
        </button>
        <PayButton item={item} onClick={onPaymentClick} />
      </div>
    </div>
  );
}

function UpcomingCard({
  item,
  onPaymentClick,
}: {
  item: UpcomingPaymentItem;
  onPaymentClick: (payment: PaymentItem) => void;
}) {
  return (
    <div className="p-4 bg-white border border-amber-100/90 rounded-2xl shadow-xs flex flex-col gap-3 transition hover:border-amber-300">
      <CarLine item={item} amount={item.remaining_amount} amountClass="text-blue-600" caption="kutilmoqda" />
      <NoteBox item={item} />

      <div className="flex items-center gap-1.5 text-xs text-amber-700 font-medium">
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

      <div className="flex items-stretch gap-1.5 pt-3 border-t border-slate-50">
        <CallButton phone={item.driver_phone} />
        <PayButton item={item} onClick={onPaymentClick} />
      </div>
    </div>
  );
}

export function DashboardTab({
  user,
  dashboard,
  refreshFailed,
  onRefresh,
  onPaymentClick,
  onRemind,
  onInvite,
  onAddContract,
  onOpenReport,
  onOpenContracts,
}: DashboardTabProps) {
  const router = useRouter();
  const isFullscreen = useTelegramFullscreen();
  const [retrying, setRetrying] = useState(false);
  // Used only while both lists have rows; overdue comes first.
  const [pickedListTab, setPickedListTab] = useState<ListTab>("overdue");
  const [expanded, setExpanded] = useState(false);

  const identity = resolveUserIdentity(user);
  const overdueList = dashboard?.overdue_payments || [];
  const upcomingList = dashboard?.upcoming_payments || [];
  const overdueCount = dashboard?.overdue_count ?? overdueList.length;
  const upcomingCount = dashboard?.upcoming_count ?? upcomingList.length;
  const hasBothLists = overdueCount > 0 && upcomingCount > 0;
  const activeListTab: ListTab = hasBothLists
    ? pickedListTab
    : overdueCount > 0
      ? "overdue"
      : "upcoming";
  const listLength = activeListTab === "overdue" ? overdueList.length : upcomingList.length;
  const visibleRows = expanded ? listLength : VISIBLE_ROWS;

  const showList = (tab: ListTab) => {
    setPickedListTab(tab);
    setExpanded(false);
  };

  const totalContracts =
    dashboard?.total_contracts_count ??
    (dashboard?.active_contracts_count || 0) +
      (dashboard?.completed_contracts_count || 0);

  // Subscription button in the header
  const isExpired = user?.is_subscription_active === false;
  const maxContracts = user?.free_max_contracts ?? 3;
  const activeCount = dashboard?.active_contracts_count;
  const isFreeFull = activeCount !== undefined && activeCount >= maxContracts;
  const [planLabel, planClass] = user?.is_frozen
    ? ["Muzlatilgan", "bg-rose-100 hover:bg-rose-200 text-rose-800 border-rose-200"]
    : isExpired
      ? ["Muddati tugagan", "bg-rose-100 hover:bg-rose-200 text-rose-800 border-rose-200"]
      : user?.plan === "standard"
        ? [
            activeCount === undefined ? "Standart" : `Standart · ${activeCount} ta`,
            "bg-blue-100 hover:bg-blue-200 text-blue-800 border-blue-200/60",
          ]
        : [
            activeCount === undefined ? "Free" : `Free · ${activeCount}/${maxContracts}`,
            isFreeFull
              ? "bg-amber-100 hover:bg-amber-200 text-amber-800 border-amber-200"
              : "bg-emerald-100 hover:bg-emerald-200 text-emerald-800 border-emerald-200/60",
          ];

  const handleRetry = () => {
    setRetrying(true);
    void onRefresh().finally(() => setRetrying(false));
  };

  return (
    <div className="space-y-3">
      {/* 1. Header: brand (in fullscreen it is in the top panel), name and the plan */}
      <div className="bg-white px-4 py-3 rounded-3xl border border-slate-100 shadow-xs space-y-1">
        {!isFullscreen && (
          <span className="block text-[12px] font-semibold text-blue-600 uppercase tracking-wider">
            Carenda
          </span>
        )}

        <div className="flex items-center justify-between gap-2">
          <h1
            suppressHydrationWarning
            className="min-w-0 text-xl font-extrabold text-slate-900 leading-tight truncate"
          >
            {identity.fullName}
          </h1>
          <button
            type="button"
            onClick={() => router.push("/subscription")}
            className={`shrink-0 whitespace-nowrap min-h-9 px-3 text-xs font-semibold rounded-full border transition cursor-pointer shadow-2xs ${planClass}`}
            title="Tariflar va obuna"
          >
            {planLabel} ›
          </button>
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

      {refreshFailed && (
        <div role="status" className="flex items-center gap-2 px-3 py-2 bg-amber-50 border border-amber-200 rounded-2xl text-xs text-amber-900">
          <span className="flex-1 min-w-0">
            {refreshFailed === "login"
              ? "Kirish muddati tugagan. Ilovani yopib, botdan qayta oching."
              : "Ma'lumotlar yangilanmadi. Internet aloqasini tekshiring."}
          </span>
          {refreshFailed === "network" && (
            <button
              type="button"
              onClick={handleRetry}
              disabled={retrying}
              className="shrink-0 min-h-9 px-3 bg-white border border-amber-200 rounded-xl font-semibold text-amber-800 transition active:scale-95 disabled:opacity-50 cursor-pointer"
            >
              Qayta urinish
            </button>
          )}
        </div>
      )}

      {!dashboard ? (
        // With a failed load the notice above stands in: the skeleton would never end.
        !refreshFailed && (
          <div className="space-y-3 animate-pulse">
            {[1, 2].map((i) => (
              <div key={i} className="h-36 bg-white/70 border border-slate-100 rounded-2xl p-4 shadow-xs space-y-3">
                <div className="h-4 bg-slate-200 rounded w-1/2" />
                <div className="h-3 bg-slate-200 rounded w-1/3" />
                <div className="h-10 bg-slate-200 rounded-lg w-full" />
              </div>
            ))}
            <div className="h-24 bg-white/70 border border-slate-100 rounded-2xl p-4 shadow-xs space-y-3">
              <div className="h-4 bg-slate-200 rounded w-1/4" />
              <div className="h-7 bg-slate-200 rounded w-full" />
            </div>
            <div className="h-14 bg-white/70 border border-slate-100 rounded-2xl shadow-xs" />
          </div>
        )
      ) : (
        <>
          {/* 2. Who owes money and what to do */}
          {(overdueCount > 0 || upcomingCount > 0) && (
            <div id="attention-list" className="space-y-2.5 scroll-mt-4">
              <div className="flex items-baseline justify-between flex-wrap gap-x-2 px-0.5">
                <h2 className="text-base font-extrabold text-slate-900">
                  Diqqat talab qiladi
                </h2>
                <p className="ml-auto flex items-baseline gap-1 whitespace-nowrap">
                  <span className="text-[12px] text-slate-500">
                    {activeListTab === "overdue" ? "Muddati o'tgan" : "Yaqin 7 kunda"}
                  </span>
                  <span
                    className={`text-sm font-extrabold ${
                      activeListTab === "overdue" ? "text-rose-600" : "text-amber-700"
                    }`}
                  >
                    {formatUSD(
                      activeListTab === "overdue"
                        ? dashboard.total_overdue_usd
                        : dashboard.total_upcoming_usd
                    )}
                  </span>
                </p>
              </div>

              {hasBothLists && (
                <div className="grid grid-cols-2 gap-1.5 p-1 bg-slate-100/90 rounded-2xl">
                  <button
                    type="button"
                    onClick={() => showList("overdue")}
                    aria-pressed={activeListTab === "overdue"}
                    className={`min-h-9 px-2 rounded-xl text-xs font-bold transition flex items-center justify-center gap-1.5 cursor-pointer ${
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
                    onClick={() => showList("upcoming")}
                    aria-pressed={activeListTab === "upcoming"}
                    className={`min-h-9 px-2 rounded-xl text-xs font-bold transition flex items-center justify-center gap-1.5 cursor-pointer ${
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
              )}

              <div className="space-y-2.5">
                {activeListTab === "overdue"
                  ? overdueList
                      .slice(0, visibleRows)
                      .map((item) => (
                        <OverdueCard
                          key={item.id}
                          item={item}
                          onPaymentClick={onPaymentClick}
                          onRemind={onRemind}
                        />
                      ))
                  : upcomingList
                      .slice(0, visibleRows)
                      .map((item) => (
                        <UpcomingCard key={item.id} item={item} onPaymentClick={onPaymentClick} />
                      ))}
              </div>

              {listLength > VISIBLE_ROWS && (
                <button
                  type="button"
                  onClick={() => setExpanded((value) => !value)}
                  aria-expanded={expanded}
                  className="w-full py-2.5 bg-white hover:bg-slate-50 text-blue-600 border border-slate-200/90 rounded-2xl text-xs font-semibold shadow-2xs transition cursor-pointer"
                >
                  {expanded ? "Kamroq ko'rsatish" : `Barchasini ko'rish (${listLength})`}
                </button>
              )}
            </div>
          )}

          {totalContracts === 0 ? (
            <div className="bg-white p-4 rounded-2xl border border-slate-100 shadow-xs space-y-3">
              <div className="space-y-1">
                <h2 className="font-bold text-slate-900 text-sm">Birinchi shartnomani qo&apos;shing</h2>
                <p className="text-xs text-slate-600 leading-relaxed">
                  Avval ijarachini taklif qiling. U bog&apos;langach, shu yerda shartnoma tuzasiz.
                </p>
              </div>
              <button
                type="button"
                onClick={onAddContract}
                className="w-full py-3 px-4 bg-blue-600 hover:bg-blue-700 active:scale-98 text-white rounded-2xl text-xs font-bold shadow-xs transition cursor-pointer"
              >
                Shartnoma qo&apos;shish
              </button>
            </div>
          ) : (
            <>
              {/* 3. This month; opens the report */}
              <button
                type="button"
                onClick={onOpenReport}
                className="block w-full bg-white p-4 rounded-2xl border border-slate-100 shadow-xs space-y-2 text-left transition active:scale-98 hover:border-blue-200 cursor-pointer"
              >
                <span className="flex items-center justify-between">
                  <span className="text-sm font-extrabold text-slate-900">Bu oy</span>
                  <span className="text-xs font-semibold text-blue-600">Hisobot ›</span>
                </span>
                <span className="grid grid-cols-2 gap-3">
                  <span className="block min-w-0">
                    <span className="block text-[12px] text-slate-500">Yig&apos;ilgan</span>
                    <span className="block text-lg font-extrabold text-emerald-600 whitespace-nowrap">
                      {monthAmount(dashboard.this_month_received_usd)}
                    </span>
                  </span>
                  <span className="block min-w-0">
                    <span className="block text-[12px] text-slate-500">Kutilayotgan</span>
                    <span className="block text-lg font-extrabold text-slate-900 whitespace-nowrap">
                      {monthAmount(dashboard.this_month_pending_usd)}
                    </span>
                  </span>
                </span>
              </button>

              {/* 4. Active contracts */}
              <button
                type="button"
                onClick={() => onOpenContracts("active")}
                className="w-full flex items-center gap-2 bg-white px-4 py-3.5 rounded-2xl border border-slate-100 shadow-xs text-left transition active:scale-98 hover:border-blue-200 cursor-pointer"
              >
                <FileText className="w-4 h-4 text-blue-600 shrink-0" aria-hidden />
                <span className="flex-1 min-w-0 truncate text-xs font-semibold text-slate-700">
                  Faol shartnomalar
                </span>
                <span className="text-sm font-extrabold text-slate-900 whitespace-nowrap">
                  {dashboard.active_contracts_count || 0} ta
                </span>
                <span className="text-xs font-semibold text-blue-600 whitespace-nowrap">Ko&apos;rish ›</span>
              </button>
            </>
          )}

          {user?.invite_link && (
            <button
              type="button"
              onClick={onInvite}
              className="w-full flex items-center justify-center gap-2 py-3 px-4 bg-white hover:bg-blue-50 active:scale-98 text-blue-700 border border-blue-200 rounded-2xl text-xs font-bold shadow-2xs transition cursor-pointer"
            >
              <UserPlus className="w-4 h-4 shrink-0" />
              <span>Ijarachi taklif qilish</span>
            </button>
          )}
        </>
      )}
    </div>
  );
}

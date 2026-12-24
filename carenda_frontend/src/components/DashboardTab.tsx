"use client";

import React, { useState } from "react";
import type { ContractFilter } from "@/components/CarsTab";
import { useRouter } from "next/navigation";
import {
  CalendarCheck,
  CalendarClock,
  ChevronRight,
  FileText,
  Lock,
  MessageSquare,
  Phone,
  Plus,
  UserPlus,
} from "lucide-react";
import {
  DashboardResponse,
  OverduePaymentItem,
  UpcomingPaymentItem,
  User,
} from "@/types/fleet";
import { cleanPhoneNumber, formatDate, formatUSD } from "@/lib/utils";
import { cx } from "@/lib/cx";
import { resolveUserIdentity } from "@/lib/identity";
import { useLeaving } from "@/lib/useLeaving";
import { useTelegramFullscreen } from "@/lib/useTelegramFullscreen";
import { Button, buttonClass, DrawnCheck } from "@/components/ui/Button";
import { Card, TapCard } from "@/components/ui/Card";
import { EmptyState } from "@/components/ui/EmptyState";
import { Meter } from "@/components/ui/Meter";
import { Notice } from "@/components/ui/Notice";
import { Loading, Skeleton } from "@/components/ui/Skeleton";
import { StaleNotice } from "@/components/ui/StaleNotice";
import { Tabs } from "@/components/ui/Tabs";

/** What has just been done with a debt in the payment window. */
export interface Settled {
  contractId: number;
  change: "paid" | "postponed";
}

interface DashboardTabProps {
  user: User | null;
  dashboard: DashboardResponse | null;
  /** What the last load failed with; null when it did not. */
  loadError: unknown;
  settled: Settled | null;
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
/** From here on the debt is marked more strongly. */
const LONG_OVERDUE_DAYS = 30;

const NO_ROWS: never[] = [];

// An old cached dashboard lacks the monthly amounts: "$0.00" would be a false statement.
const monthAmount = (value: string | undefined) => (value === undefined ? "—" : formatUSD(value));

/** The square on the left of a card: how many days have passed or are left. */
function DaysBox({ days, tone }: { days: number; tone: "late" | "soon" }) {
  const word = days === 0 ? "Bugun" : tone === "soon" && days === 1 ? "Ertaga" : null;
  return (
    <p
      className={cx(
        "num grid size-12 shrink-0 place-content-center rounded-control text-center leading-none",
        tone === "soon" || days === 0
          ? "bg-warn-soft text-warn-ink"
          : days >= LONG_OVERDUE_DAYS
            ? "bg-debt-fill text-white"
            : "bg-debt-soft text-debt-ink"
      )}
    >
      {word ? (
        <span className="text-xs font-semibold">{word}</span>
      ) : (
        <>
          <b className="text-[19px] font-bold">{days}</b>
          <span className="mt-0.5 text-xs font-semibold">kun</span>
        </>
      )}
    </p>
  );
}

/** Takes the place of the days when the debt has just been settled. */
function SettledBox({ change }: { change: Settled["change"] }) {
  return (
    <span
      className={cx(
        "grid size-12 shrink-0 place-items-center rounded-control",
        change === "paid" ? "bg-paid-fill text-white" : "bg-soft text-ink"
      )}
    >
      {change === "paid" ? (
        <DrawnCheck className="size-[26px]" />
      ) : (
        <CalendarClock className="size-6 animate-rise" aria-hidden="true" />
      )}
    </span>
  );
}

function Remarks({ item }: { item: PaymentItem }) {
  const promised = "promised_date" in item ? item.promised_date : null;
  const promisedIn = "promised_in_days" in item ? item.promised_in_days : null;
  if (!item.comment && !promised) return null;

  const date = formatDate(promised);
  const isBroken = typeof promisedIn === "number" && promisedIn < 0;
  return (
    <div className="mt-3 grid gap-[7px] rounded-control bg-soft px-3 py-2.5 text-sm leading-[1.35]">
      {item.comment && (
        <p className="grid grid-cols-[17px_minmax(0,1fr)] gap-[9px]">
          <MessageSquare className="mt-px size-[17px] text-mute" aria-hidden="true" />
          <span className="break-words">
            {item.comment}{" "}
            {item.comment_date && <time className="num text-mute">{formatDate(item.comment_date)}</time>}
          </span>
        </p>
      )}
      {promised && (
        <p className={cx("grid grid-cols-[17px_minmax(0,1fr)] gap-[9px]", isBroken && "font-semibold text-debt-ink")}>
          <CalendarCheck className={cx("mt-px size-[17px]", !isBroken && "text-mute")} aria-hidden="true" />
          <span>
            {isBroken ? (
              `Va'da qilingan sana o'tdi: ${date}`
            ) : promisedIn === 0 ? (
              `Va'da: bugun (${date})`
            ) : (
              <>
                Va&apos;da: {date}{" "}
                {typeof promisedIn === "number" && <span className="text-mute">({promisedIn} kun qoldi)</span>}
              </>
            )}
          </span>
        </p>
      )}
    </div>
  );
}

function CallButton({ item }: { item: PaymentItem }) {
  if (!item.driver_phone) return null;
  const label = `${item.driver_name}: qo'ng'iroq qilish`;
  return (
    <a
      href={`tel:${cleanPhoneNumber(item.driver_phone)}`}
      className={buttonClass({ look: "soft", square: true })}
      title={label}
      aria-label={label}
    >
      <Phone className="size-5" aria-hidden="true" />
    </a>
  );
}

function PayButton({ item, onClick }: { item: PaymentItem; onClick: (payment: PaymentItem) => void }) {
  if (item.can_pay === false) {
    return (
      <Button disabled icon={Lock} className="flex-1 px-1.5!" title="Oldingi oylar to'liq to'langach ochiladi">
        Oldingi oy to&apos;lanmagan
      </Button>
    );
  }
  return (
    <Button look="main" onClick={() => onClick(item)} className="flex-1 px-1.5!">
      To&apos;lov qabul qilish
    </Button>
  );
}

function DebtCard({
  item,
  settled,
  onPaymentClick,
  onRemind,
}: {
  item: PaymentItem;
  /** Set while the card is on its way out after a payment. */
  settled?: Settled["change"];
  onPaymentClick: (payment: PaymentItem) => void;
  onRemind: (payment: OverduePaymentItem) => void;
}) {
  const overdue = "days_overdue" in item ? item : null;
  const months = overdue?.installments ?? [];
  const amount = overdue?.overdue_total ?? item.remaining_amount;
  const days = overdue ? overdue.days_overdue : (item as UpcomingPaymentItem).days_until_due;

  return (
    <Card className="p-4">
      <div className="grid grid-cols-[48px_minmax(0,1fr)_auto] items-center gap-3">
        {settled ? <SettledBox change={settled} /> : <DaysBox days={days} tone={overdue ? "late" : "soon"} />}
        <div>
          <h3 className="line-clamp-2 text-base leading-tight font-semibold capitalize">{item.driver_name}</h3>
          <p className="mt-0.5 text-sm leading-[1.3] text-mute">
            {item.car_name} · <span className="num">{item.plate_number}</span>
          </p>
        </div>
        <div className="text-right">
          <b
            key={settled ?? amount}
            className={cx(
              "num block animate-rise text-[17px] leading-tight font-bold",
              settled === "paid" ? "text-paid" : overdue && !settled ? "text-debt" : "text-ink"
            )}
          >
            {formatUSD(amount)}
          </b>
          <span className={cx("num mt-0.5 block text-[13px]", settled === "paid" ? "text-paid" : "text-mute")}>
            {settled === "paid"
              ? "to'landi"
              : settled === "postponed"
                ? "1 oyga surildi"
                : months.length > 1
                  ? `${months.length} oylik qarz`
                  : formatDate(item.due_date)}
          </span>
        </div>
      </div>

      {months.length > 1 && (
        <ul className="mt-3 text-sm">
          {months.map((row) => (
            <li key={row.id} className="flex justify-between gap-2.5 border-t border-line py-2 last:pb-0">
              <span className="num">
                {formatDate(row.due_date)}{" "}
                <span className="text-mute">
                  · {row.days_overdue === 0 ? "bugun" : `${row.days_overdue} kun kechikdi`}
                </span>
              </span>
              <b className="num font-semibold">{formatUSD(row.remaining_amount)}</b>
            </li>
          ))}
        </ul>
      )}

      <Remarks item={item} />

      <div className="mt-3.5 flex gap-2">
        <CallButton item={item} />
        {overdue &&
          (overdue.reminded_today ? (
            <Button
              disabled
              title="Bugun eslatma yuborilgan"
              className="px-3! bg-paid-soft! text-paid! opacity-100!"
            >
              Yuborildi
            </Button>
          ) : (
            <Button
              look="second"
              onClick={() => onRemind(overdue)}
              aria-label={`${item.driver_name}: eslatma yuborish`}
              className="px-3!"
            >
              Eslatma
            </Button>
          ))}
        <PayButton item={item} onClick={onPaymentClick} />
      </div>
    </Card>
  );
}

function HomeSkeleton() {
  return (
    <Loading className="space-y-3 pt-5">
      <Skeleton className="h-[86px] w-[70%]" />
      <Skeleton className="h-11" small />
      {[1, 2, 3].map((i) => (
        <Skeleton key={i} className="h-44" />
      ))}
    </Loading>
  );
}

export function DashboardTab({
  user,
  dashboard,
  loadError,
  settled,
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
  const overdueList = dashboard?.overdue_payments ?? NO_ROWS;
  const upcomingList = dashboard?.upcoming_payments ?? NO_ROWS;
  const overdueRows = useLeaving<OverduePaymentItem>(overdueList);
  const upcomingRows = useLeaving<UpcomingPaymentItem>(upcomingList);
  const overdueCount = dashboard?.overdue_count ?? overdueList.length;
  const upcomingCount = dashboard?.upcoming_count ?? upcomingList.length;

  const hasBothLists = overdueRows.length > 0 && upcomingRows.length > 0;
  const activeListTab: ListTab = hasBothLists
    ? pickedListTab
    : overdueRows.length > 0
      ? "overdue"
      : "upcoming";
  const isOverdueTab = activeListTab === "overdue";
  const rows: { row: PaymentItem; leaving: boolean }[] = isOverdueTab ? overdueRows : upcomingRows;
  const listLength = isOverdueTab ? overdueList.length : upcomingList.length;
  const total = isOverdueTab ? dashboard?.total_overdue_usd : dashboard?.total_upcoming_usd;
  const shownRows = expanded ? rows : rows.slice(0, VISIBLE_ROWS);

  const showList = (tab: ListTab) => {
    setPickedListTab(tab);
    setExpanded(false);
  };

  const totalContracts =
    dashboard?.total_contracts_count ??
    (dashboard?.active_contracts_count || 0) + (dashboard?.completed_contracts_count || 0);

  // Subscription button in the header
  const isExpired = user?.is_subscription_active === false;
  const maxContracts = user?.free_max_contracts ?? 3;
  const activeCount = dashboard?.active_contracts_count;
  const isStandard = user?.plan === "standard";
  const isFreeFull = !isStandard && activeCount !== undefined && activeCount >= maxContracts;
  const [planLabel, planLook]: [string, "danger" | "card"] = user?.is_frozen
    ? ["Muzlatilgan", "danger"]
    : isExpired
      ? ["Muddati tugagan", "danger"]
      : isStandard
        ? [activeCount === undefined ? "Standart" : `Standart · ${activeCount} ta`, "card"]
        : [activeCount === undefined ? "Free" : `Free · ${activeCount}/${maxContracts}`, "card"];

  const received = parseFloat(dashboard?.this_month_received_usd || "0") || 0;
  const pending = parseFloat(dashboard?.this_month_pending_usd || "0") || 0;

  const handleRetry = () => {
    setRetrying(true);
    void onRefresh().finally(() => setRetrying(false));
  };

  return (
    <>
      {/* 1. The name and the plan; in fullscreen the brand is in the top panel */}
      <header className="flex items-center justify-between gap-3 px-0.5">
        <div className="min-w-0">
          {!isFullscreen && <p className="text-[13px] font-semibold text-brand-ink">Carenda</p>}
          <h1
            suppressHydrationWarning
            className="truncate text-[25px] leading-[1.2] font-bold tracking-[-.02em]"
          >
            {identity.fullName}
          </h1>
        </div>
        <Button
          size="s"
          look={planLook}
          onClick={() => router.push("/subscription")}
          title="Tariflar va obuna"
          className={cx("num shrink-0 pr-2!", planLook === "card" && isFreeFull && "bg-warn-soft! text-warn-ink!")}
        >
          {planLabel}
          <ChevronRight className="-ml-1 size-4 shrink-0" aria-hidden="true" />
        </Button>
      </header>

      {user && (user.is_frozen || isExpired) && (
        <Notice
          tone="debt"
          reveal={false}
          className="mt-4 rounded-card! p-4"
          title={user.is_frozen ? "Hisobingiz muzlatilgan" : "Obuna muddati tugagan"}
          action={
            <Button size="s" look="main" onClick={() => router.push("/subscription")}>
              {user.is_frozen ? "Batafsil" : "Obunani faollashtirish"}
            </Button>
          }
        >
          {user.is_frozen
            ? "Shartnoma tuzish va to'lov kiritish vaqtincha yopiq. Qayta ochish uchun administrator bilan bog'laning."
            : "Tarif muddati tugadi. Davom etish uchun Standart tarifga o'ting."}
        </Notice>
      )}

      {loadError !== null && (
        <div className="mt-4">
          <StaleNotice error={loadError} onRetry={handleRetry} busy={retrying} />
        </div>
      )}

      {!dashboard ? (
        // With a failed load the notice above stands in: the skeleton would never end.
        loadError === null && <HomeSkeleton />
      ) : (
        <>
          {/* 2. Who owes money and what to do */}
          {rows.length > 0 && (
            <section id="attention-list" aria-labelledby="attention-title" className="scroll-mt-4">
              <div className="px-0.5 pt-5.5 pb-3.5">
                <h2 id="attention-title" className="text-base font-semibold">
                  Diqqat talab qiladi
                </h2>
                <p
                  key={`${activeListTab} ${total}`}
                  className={cx(
                    "num mt-0.5 animate-rise text-[40px] leading-[1.1] font-bold tracking-[-.03em]",
                    isOverdueTab && "text-debt"
                  )}
                >
                  {formatUSD(total)}
                </p>
                <p className="mt-1 text-sm text-mute">
                  {isOverdueTab
                    ? `${overdueCount} ta shartnomada muddati o'tgan qarz`
                    : `Yaqin 7 kunda ${upcomingCount} ta to'lov`}
                </p>
              </div>

              {hasBothLists && (
                <Tabs<ListTab>
                  label="Ro'yxat turi"
                  value={activeListTab}
                  onChange={showList}
                  items={[
                    { id: "overdue", label: "Muddati o'tgan", count: overdueCount, tone: "debt" },
                    { id: "upcoming", label: "Yaqin to'lovlar", count: upcomingCount, tone: "warn" },
                  ]}
                />
              )}

              <ul key={activeListTab} className={cx("mt-3", hasBothLists && "animate-rise")}>
                {shownRows.map(({ row, leaving }) => (
                  <li key={row.contract_id} className={cx("mb-3 animate-rise", leaving && "leaving")}>
                    <DebtCard
                      item={row}
                      settled={leaving && settled?.contractId === row.contract_id ? settled.change : undefined}
                      onPaymentClick={onPaymentClick}
                      onRemind={onRemind}
                    />
                  </li>
                ))}
              </ul>

              {listLength > VISIBLE_ROWS && (
                <Button look="ghost" wide aria-expanded={expanded} onClick={() => setExpanded((value) => !value)}>
                  {expanded ? "Kamroq ko'rsatish" : `Barchasini ko'rish (${listLength})`}
                </Button>
              )}
            </section>
          )}

          {totalContracts === 0 ? (
            <Card className="mt-5">
              <EmptyState
                icon={FileText}
                title="Birinchi shartnomani qo'shing"
                text="Avval ijarachini taklif qiling. U bog'langach, shu yerda shartnoma tuzasiz."
                action={
                  <Button look="main" icon={Plus} onClick={onAddContract}>
                    Shartnoma qo&apos;shish
                  </Button>
                }
              />
            </Card>
          ) : (
            <>
              {/* 3. This month; opens the report */}
              <TapCard onClick={onOpenReport} className={cx("p-4", rows.length > 0 ? "mt-3" : "mt-5")}>
                <span className="flex items-center justify-between font-semibold">
                  Bu oy
                  <span className="inline-flex items-center gap-0.5 text-sm text-mute">
                    Hisobot
                    <ChevronRight className="size-4" aria-hidden="true" />
                  </span>
                </span>
                <span className="my-3 grid grid-cols-2 gap-3">
                  <span className="min-w-0">
                    <b className="num block text-[22px] leading-[1.15] font-bold tracking-[-.02em] text-paid">
                      {monthAmount(dashboard.this_month_received_usd)}
                    </b>
                    <span className="text-[13px] text-mute">Yig&apos;ilgan</span>
                  </span>
                  <span className="min-w-0">
                    <b className="num block text-[22px] leading-[1.15] font-bold tracking-[-.02em]">
                      {monthAmount(dashboard.this_month_pending_usd)}
                    </b>
                    <span className="text-[13px] text-mute">Kutilayotgan</span>
                  </span>
                </span>
                <Meter part={received / (received + pending || 1)} />
              </TapCard>

              {/* 4. Active contracts */}
              <TapCard
                onClick={() => onOpenContracts("active")}
                className="mt-3 grid min-h-[58px] grid-cols-[20px_minmax(0,1fr)_auto] items-center gap-3 px-4 font-semibold"
              >
                <FileText className="size-5 text-mute" aria-hidden="true" />
                <span className="truncate">Faol shartnomalar</span>
                <span className="num inline-flex items-center gap-0.5 text-sm text-mute">
                  {dashboard.active_contracts_count || 0} ta
                  <ChevronRight className="size-4" aria-hidden="true" />
                </span>
              </TapCard>
            </>
          )}

          {user?.invite_link && (
            <Button look="second" size="l" wide icon={UserPlus} onClick={onInvite} className="mt-3">
              Ijarachi taklif qilish
            </Button>
          )}
        </>
      )}
    </>
  );
}

"use client";

import React, { useCallback, useEffect, useRef, useState } from "react";
import { CarFront, ChevronLeft, ChevronRight } from "lucide-react";
import { DashboardResponse, MonthReport } from "@/types/fleet";
import { getMonthReport } from "@/lib/api";
import { cx } from "@/lib/cx";
import { formatMonth, formatUSD, shiftMonth } from "@/lib/utils";
import { useBackButton } from "@/lib/useBackButton";
import { IconButton } from "@/components/ui/Button";
import { Card } from "@/components/ui/Card";
import { EmptyState } from "@/components/ui/EmptyState";
import { Fact, Facts } from "@/components/ui/Facts";
import { LoadError } from "@/components/ui/LoadError";
import { Meter } from "@/components/ui/Meter";
import { PageHeader } from "@/components/ui/PageHeader";
import { Loading, Skeleton } from "@/components/ui/Skeleton";
import { StaleNotice } from "@/components/ui/StaleNotice";

interface ReportTabProps {
  dashboard: DashboardResponse | null;
  onBack: () => void;
}

/** The received money of one month, month by month, with the cars it came from. */
function MonthSection({ dashboard }: { dashboard: DashboardResponse }) {
  // null: the current month, whichever it is when the answer comes
  const [month, setMonth] = useState<string | null>(null);
  const [report, setReport] = useState<MonthReport | null>(null);
  const [loadError, setLoadError] = useState<unknown>(null);
  const [retrying, setRetrying] = useState(false);
  const lastLoad = useRef(0);

  // Promise chain so state is only set in callbacks. The old figures stay until the new ones
  // arrive, and an answer that comes after a newer one is dropped.
  const fetchReport = useCallback((): Promise<void> => {
    const load = ++lastLoad.current;
    return getMonthReport(month ?? undefined)
      .then((data) => {
        if (load !== lastLoad.current) return;
        setLoadError(null);
        setReport(data);
      })
      .catch((err: unknown) => {
        if (load === lastLoad.current) setLoadError(err);
      })
      .finally(() => setRetrying(false));
  }, [month]);

  // Again when the home page numbers are reloaded: money may have come in
  useEffect(() => {
    fetchReport();
  }, [fetchReport, dashboard]);

  const retry = () => {
    setRetrying(true);
    void fetchReport();
  };

  if (!report) {
    return loadError !== null ? (
      <LoadError error={loadError} onRetry={retry} busy={retrying} />
    ) : (
      <Loading>
        <Skeleton className="h-11" small />
        <Skeleton className="h-36" />
        <Skeleton className="h-40" />
      </Loading>
    );
  }

  const chosen = month ?? report.last_month;
  // The figures on the screen are still those of another month
  const isBehind = report.month !== chosen;
  const isCurrent = report.month === report.last_month;
  const total = parseFloat(report.received_usd);

  const show = (step: number) => {
    const next = shiftMonth(chosen, step);
    setLoadError(null);
    setMonth(next === report.last_month ? null : next);
  };

  return (
    <div className="space-y-3">
      <div className="flex items-center justify-between gap-2">
        <IconButton
          icon={ChevronLeft}
          label="Oldingi oy"
          look="card"
          disabled={chosen <= report.first_month}
          onClick={() => show(-1)}
        />
        <h2 aria-live="polite" className="num text-[17px] font-bold">
          {formatMonth(chosen)}
        </h2>
        <IconButton
          icon={ChevronRight}
          label="Keyingi oy"
          look="card"
          disabled={chosen >= report.last_month}
          onClick={() => show(1)}
        />
      </div>

      {loadError !== null && <StaleNotice error={loadError} onRetry={retry} busy={retrying} />}

      <div aria-busy={isBehind} className={cx("space-y-3 transition-opacity duration-200", isBehind && "opacity-50")}>
        <Card className="p-4">
          <h3 className="font-semibold">Yig&apos;ilgan</h3>
          <p className="num mt-0.5 mb-3 text-[34px] leading-[1.15] font-bold tracking-[-.02em] text-paid">
            {formatUSD(report.received_usd)}
          </p>
          <Facts className="border-t border-line pt-3">
            <Fact label="Oylik to'lovlardan">{formatUSD(report.received_installments_usd)}</Fact>
            <Fact label="Boshlang'ich to'lovlardan">{formatUSD(report.received_initial_usd)}</Fact>
            {isCurrent && (
              <>
                <Fact label={`Kutilayotgan (${dashboard.this_month_pending_count ?? 0} ta to'lov)`}>
                  {formatUSD(dashboard.this_month_pending_usd ?? "0.00")}
                </Fact>
                <Fact label={`Muddati o'tgan (${dashboard.overdue_count ?? 0} ta shartnoma)`} tone="debt">
                  {formatUSD(dashboard.total_overdue_usd ?? "0.00")}
                </Fact>
              </>
            )}
          </Facts>
          {isCurrent && (
            <p className="mt-3 text-[13px] leading-snug text-mute">
              Yig&apos;ilgan: shu oyda qabul qilingan pullar. Kutilayotgan: muddati bugundan oy oxirigacha bo&apos;lgan
              to&apos;lovlar.
            </p>
          )}
        </Card>

        <Card className="p-4">
          <h3 className="font-semibold">Mashinalar bo&apos;yicha</h3>
          {report.cars.length === 0 ? (
            <EmptyState icon={CarFront} title="Bu oyda tushum yo'q" className="py-6!" />
          ) : (
            <ul className="mt-3 space-y-3">
              {report.cars.map((car) => (
                <li key={car.car_id}>
                  <div className="mb-1.5 flex items-start justify-between gap-3">
                    <div className="min-w-0">
                      <p className="text-[15px] leading-snug font-semibold break-words">{car.car_name}</p>
                      <p className="num text-[13px] text-mute">{car.plate_number}</p>
                    </div>
                    <p className="num shrink-0 text-[15px] leading-snug font-bold">{formatUSD(car.received_usd)}</p>
                  </div>
                  <Meter part={total > 0 ? parseFloat(car.received_usd) / total : 0} className="h-1.5!" />
                </li>
              ))}
            </ul>
          )}
        </Card>
      </div>
    </div>
  );
}

export function ReportTab({ dashboard, onBack }: ReportTabProps) {
  useBackButton(onBack);

  const totalExpectedNum = parseFloat(dashboard?.total_expected_usd || "0");
  const totalCollectedNum = parseFloat(dashboard?.total_collected_usd || "0");
  const overallProgress =
    totalExpectedNum > 0
      ? Math.min(100, Math.round((totalCollectedNum / totalExpectedNum) * 1000) / 10)
      : 0;

  return (
    <>
      <PageHeader title="Hisobot" subtitle="Tushum, qarz va shu oy natijasi" onBack={onBack} />

      {!dashboard ? (
        <Loading>
          <Skeleton className="h-56" />
          <Skeleton className="h-72" />
          <Skeleton className="h-28" />
        </Loading>
      ) : (
        <div className="space-y-3">
          <Card className="p-4">
            <h2 className="font-semibold">Jami yig&apos;ilgan</h2>
            <p className="num mt-0.5 text-[40px] leading-[1.1] font-bold tracking-[-.03em] text-paid">
              {formatUSD(dashboard.total_collected_usd)}
            </p>
            <p className="mt-1 mb-3 text-sm text-mute">{overallProgress}% yig&apos;ildi</p>
            <div
              role="progressbar"
              aria-valuenow={overallProgress}
              aria-valuemin={0}
              aria-valuemax={100}
              aria-label="Yig'ilgan ulush"
            >
              <Meter part={overallProgress / 100} />
            </div>
            <Facts className="mt-4 border-t border-line pt-3">
              <Fact label="Jami shartnoma qiymati">{formatUSD(dashboard.total_expected_usd)}</Fact>
              <Fact label="Qoldiq qarz" tone="debt">
                {formatUSD(dashboard.total_remaining_usd)}
              </Fact>
            </Facts>
          </Card>

          <MonthSection dashboard={dashboard} />

          <Card className="p-4">
            <h2 className="mb-3 font-semibold">Shartnomalar</h2>
            <Facts>
              <Fact label="Faol">{dashboard.active_contracts_count ?? 0} ta</Fact>
              <Fact label="Yopilgan">{dashboard.completed_contracts_count ?? 0} ta</Fact>
            </Facts>
          </Card>
        </div>
      )}
    </>
  );
}

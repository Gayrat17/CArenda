"use client";

import React from "react";
import { DashboardResponse } from "@/types/fleet";
import { formatUSD } from "@/lib/utils";
import { useBackButton } from "@/lib/useBackButton";
import { Card } from "@/components/ui/Card";
import { Fact, Facts } from "@/components/ui/Facts";
import { Meter } from "@/components/ui/Meter";
import { PageHeader } from "@/components/ui/PageHeader";
import { Loading, Skeleton } from "@/components/ui/Skeleton";

interface ReportTabProps {
  dashboard: DashboardResponse | null;
  onBack: () => void;
}

/** One of the sums that make up the line above it. */
function Part({ label, value }: { label: string; value: string }) {
  return (
    <div className="flex items-baseline justify-between gap-3 pb-2 pl-3 text-sm text-mute last:pb-2.5">
      <dt className="min-w-0">{label}</dt>
      <dd className="num text-right">{value}</dd>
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

          <Card className="p-4">
            <h2 className="mb-3 font-semibold">Bu oy</h2>
            <Facts>
              <Fact label="Yig'ilgan" tone="paid">
                {formatUSD(dashboard.this_month_received_usd ?? "0.00")}
              </Fact>
              <Part
                label="Oylik to'lovlardan"
                value={formatUSD(dashboard.this_month_received_installments_usd ?? "0.00")}
              />
              <Part
                label="Boshlang'ich to'lovlardan"
                value={formatUSD(dashboard.this_month_received_initial_usd ?? "0.00")}
              />
              <Fact label={`Kutilayotgan (${dashboard.this_month_pending_count ?? 0} ta to'lov)`}>
                {formatUSD(dashboard.this_month_pending_usd ?? "0.00")}
              </Fact>
              <Fact label={`Muddati o'tgan (${dashboard.overdue_count ?? 0} ta shartnoma)`} tone="debt">
                {formatUSD(dashboard.total_overdue_usd ?? "0.00")}
              </Fact>
            </Facts>
            <p className="mt-3 text-[13px] leading-snug text-mute">
              Yig&apos;ilgan: shu oyda qabul qilingan pullar. Kutilayotgan: muddati bugundan oy oxirigacha bo&apos;lgan
              to&apos;lovlar.
            </p>
          </Card>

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
